"""One revision and authorization boundary shared by HTTP and MCP."""

import hashlib
import json
import time
from collections import Counter
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, insert, select, update

from nextbench.db import read_transaction, write_transaction
from nextbench.dtos.content import COMMANDS, Backup
from nextbench.models.portfolio import next_steps, portfolios, projects, weekly_goals
from nextbench.repositories.content import (
    assign_positions,
    ordered_ids,
    owned_row,
    snapshot,
)
from nextbench.security import validate_actor

MAX_BYTES = 10 * 1024 * 1024


def now():
    return time.time_ns() // 1_000_000


def identifier():
    return str(uuid4())


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def backup_from_snapshot(state):
    return {
        "format": "nextbench-portfolio-v1",
        "exported_at": now(),
        "time_zone": state["portfolio"]["time_zone"],
        "projects": [
            {
                key: project[key]
                for key in (
                    "id",
                    "name",
                    "stage",
                    "summary",
                    "repository_url",
                    "direction",
                    "notes",
                    "visibility",
                )
            }
            | {
                "next_steps": [
                    {
                        key: step[key]
                        for key in (
                            "id",
                            "text",
                            "due_on",
                            "completed_at",
                        )
                    }
                    for step in project["next_steps"]
                ]
            }
            for project in state["projects"]
        ],
        "project_order": [project["id"] for project in state["projects"]],
        "weekly_goals": [
            {
                key: goal[key]
                for key in (
                    "id",
                    "text",
                    "project_id",
                    "week_start_on",
                    "completed_at",
                )
            }
            for goal in state["weekly_goals"]
        ],
    }


def validate_backup(raw):
    try:
        backup = Backup.model_validate(raw).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, "Invalid backup: " + str(exc).splitlines()[0]) from exc
    ids = [project["id"] for project in backup["projects"]]
    order = backup["project_order"]
    if len(set(ids)) != len(ids) or len(order) != len(ids) or set(order) != set(ids):
        raise HTTPException(
            422, "Project order must contain each unique project exactly once"
        )
    child_ids = [
        step["id"] for project in backup["projects"] for step in project["next_steps"]
    ]
    goal_ids = [goal["id"] for goal in backup["weekly_goals"]]
    if len(set(child_ids)) != len(child_ids) or len(set(goal_ids)) != len(goal_ids):
        raise HTTPException(422, "Duplicate child IDs")
    if any(
        goal["project_id"] is not None and goal["project_id"] not in ids
        for goal in backup["weekly_goals"]
    ):
        raise HTTPException(422, "Goal links an unknown project")
    if (
        max(
            Counter(goal["week_start_on"] for goal in backup["weekly_goals"]).values(),
            default=0,
        )
        > 1000
    ):
        raise HTTPException(422, "At most 1000 goals per week")
    if len(canonical(backup)) > MAX_BYTES:
        raise HTTPException(413, "Content exceeds the 10 MiB export budget")
    return backup


def preview(raw):
    backup = validate_backup(raw)
    return {
        "digest": hashlib.sha256(canonical(backup)).hexdigest(),
        "summary": {
            "projects": len(backup["projects"]),
            "next_steps": sum(len(p["next_steps"]) for p in backup["projects"]),
            "weekly_goals": len(backup["weekly_goals"]),
        },
    }


async def authorize(connection, actor, scope):
    await validate_actor(connection, actor)
    if scope not in actor.scopes:
        raise HTTPException(
            403, {"error": "insufficient_scope", "required_scope": scope}
        )


async def read(engine, actor):
    # A read transaction gives one coherent revision/content snapshot.
    async with read_transaction(engine) as connection:
        await authorize(connection, actor, "portfolio:read")
        return await snapshot(connection, actor.portfolio_id)


async def execute(engine, actor, operation, raw, expected_revision):
    model = COMMANDS.get(operation)
    if model is None:
        raise HTTPException(404, "Unknown content operation")
    try:
        parsed = model.model_validate(raw)
        args = parsed.model_dump(
            exclude_unset=operation
            not in {
                "create_project",
                "create_goal",
                "add_step",
            }
        )
    except ValidationError as exc:
        raise HTTPException(
            422, "Invalid command: " + str(exc).splitlines()[0]
        ) from exc
    if expected_revision is None:
        raise HTTPException(428, {"error": "revision_required"})
    if type(expected_revision) is not int or not 0 <= expected_revision < 2**63 - 1:
        raise HTTPException(422, "Revision must be a nonnegative 64-bit integer")
    scope = (
        "portfolio:import"
        if operation == "import_replace"
        else "portfolio:delete"
        if operation.startswith("delete_")
        else "portfolio:write"
    )
    async with write_transaction(engine) as connection:
        await authorize(connection, actor, scope)
        if scope in {"portfolio:delete", "portfolio:import"}:
            await authorize(connection, actor, "portfolio:write")
        if scope == "portfolio:import":
            await authorize(connection, actor, "portfolio:read")
            await authorize(connection, actor, "portfolio:delete")
        pid = actor.portfolio_id
        changed = await connection.execute(
            update(portfolios)
            .where(
                portfolios.c.id == pid,
                portfolios.c.revision == expected_revision,
            )
            .values(revision=portfolios.c.revision + 1, updated_at=now())
        )
        if changed.rowcount != 1:
            current = (
                await connection.execute(
                    select(portfolios.c.revision).where(portfolios.c.id == pid)
                )
            ).scalar()
            raise HTTPException(
                412, {"error": "revision_conflict", "current_revision": current}
            )
        await mutate(connection, pid, operation, args)
        state = await snapshot(connection, pid)
        # Every mutation must still be portable through its own validated export.
        validate_backup(backup_from_snapshot(state))
        return (
            state
            if "portfolio:read" in actor.scopes
            else {
                "portfolio": {"revision": state["portfolio"]["revision"]},
            }
        )


async def add(connection, table, pid, values, predicate):
    ids = await ordered_ids(connection, table, predicate)
    if len(ids) >= 1000:
        raise HTTPException(422, "Ordered group is limited to 1000 records")
    stamp = now()
    await connection.execute(
        insert(table).values(
            id=identifier(),
            portfolio_id=pid,
            position=len(ids),
            created_at=stamp,
            updated_at=stamp,
            **values,
        )
    )


async def mutate(connection, pid, operation, args):
    project_scope = projects.c.portfolio_id == pid
    if operation == "create_project":
        await add(connection, projects, pid, args, project_scope)
    elif operation == "update_project":
        await owned_row(connection, projects, pid, args["project_id"])
        await connection.execute(
            update(projects)
            .where(project_scope, projects.c.id == args["project_id"])
            .values(**args["fields"], updated_at=now())
        )
    elif operation == "delete_project":
        row_id = args["project_id"]
        await owned_row(connection, projects, pid, row_id)
        await connection.execute(
            update(weekly_goals)
            .where(
                weekly_goals.c.portfolio_id == pid,
                weekly_goals.c.project_id == row_id,
            )
            .values(project_id=None, updated_at=now())
        )
        await connection.execute(
            delete(projects).where(project_scope, projects.c.id == row_id)
        )
        await assign_positions(
            connection,
            projects,
            project_scope,
            await ordered_ids(connection, projects, project_scope),
        )
    elif operation == "move_project":
        ids = await ordered_ids(connection, projects, project_scope)
        row_id = args["project_id"]
        if row_id not in ids:
            raise HTTPException(404, "Not found")
        direction = args.get("direction")
        if direction:
            old = ids.index(row_id)
            target = max(0, min(len(ids) - 1, old + (-1 if direction == "up" else 1)))
            ids[old], ids[target] = ids[target], ids[old]
        else:
            anchor = args.get("before_project_id")
            if anchor is not None and anchor not in ids:
                raise HTTPException(404, "Not found")
            if anchor != row_id:
                ids.remove(row_id)
                ids.insert(ids.index(anchor) if anchor else len(ids), row_id)
        await assign_positions(connection, projects, project_scope, ids)
    elif operation == "add_step":
        await owned_row(connection, projects, pid, args["project_id"])
        complete = args.pop("completed", False)
        args["completed_at"] = now() if complete else None
        await add(
            connection,
            next_steps,
            pid,
            args,
            next_steps.c.project_id == args["project_id"],
        )
    elif operation == "create_goal":
        if args.get("project_id"):
            await owned_row(connection, projects, pid, args["project_id"])
        await add(
            connection,
            weekly_goals,
            pid,
            args,
            (weekly_goals.c.portfolio_id == pid)
            & (weekly_goals.c.week_start_on == args["week_start_on"]),
        )
    elif operation in {
        "update_step",
        "update_goal",
        "delete_step",
        "delete_goal",
        "move_goal",
    }:
        table = next_steps if "step" in operation else weekly_goals
        row_id = args["step_id" if table is next_steps else "goal_id"]
        row = await owned_row(connection, table, pid, row_id)
        scope = table.c.portfolio_id == pid
        group = (
            scope & (table.c.project_id == row["project_id"])
            if table is next_steps
            else scope & (table.c.week_start_on == row["week_start_on"])
        )
        if operation.startswith("update"):
            fields = args["fields"]
            if fields.get("project_id"):
                await owned_row(connection, projects, pid, fields["project_id"])
            if "completed" in fields:
                fields["completed_at"] = (
                    (row["completed_at"] if row["completed_at"] is not None else now())
                    if fields.pop("completed")
                    else None
                )
            await connection.execute(
                update(table)
                .where(scope, table.c.id == row_id)
                .values(**fields, updated_at=now())
            )
        elif operation.startswith("delete"):
            await connection.execute(delete(table).where(scope, table.c.id == row_id))
            await assign_positions(
                connection, table, group, await ordered_ids(connection, table, group)
            )
        else:
            ids = await ordered_ids(connection, table, group)
            anchor = args.get("before_goal_id")
            if anchor is not None and anchor not in ids:
                raise HTTPException(404, "Not found")
            if anchor != row_id:
                ids.remove(row_id)
                ids.insert(ids.index(anchor) if anchor else len(ids), row_id)
            await assign_positions(connection, table, group, ids)
    elif operation == "carry_forward":
        if len(args["goal_ids"]) != len(set(args["goal_ids"])):
            raise HTTPException(422, "Duplicate goal selection")
        for goal_id in args["goal_ids"]:
            row = await owned_row(connection, weekly_goals, pid, goal_id)
            if (
                row["completed_at"] is not None
                or row["week_start_on"] >= args["week_start_on"]
            ):
                raise HTTPException(422, "Copy only unfinished goals into a later week")
            await add(
                connection,
                weekly_goals,
                pid,
                {
                    "text": row["text"],
                    "project_id": row["project_id"],
                    "week_start_on": args["week_start_on"],
                },
                (weekly_goals.c.portfolio_id == pid)
                & (weekly_goals.c.week_start_on == args["week_start_on"]),
            )
    elif operation == "update_settings":
        await connection.execute(
            update(portfolios).where(portfolios.c.id == pid).values(**args)
        )
    elif operation == "import_replace":
        backup = validate_backup(args["backup"])
        if preview(backup)["digest"] != args["digest"]:
            raise HTTPException(422, "Backup differs from preview")
        await connection.execute(
            delete(weekly_goals).where(weekly_goals.c.portfolio_id == pid)
        )
        await connection.execute(delete(projects).where(project_scope))
        await connection.execute(
            update(portfolios)
            .where(portfolios.c.id == pid)
            .values(time_zone=backup["time_zone"])
        )
        mapping = {old_id: identifier() for old_id in backup["project_order"]}
        by_id = {project["id"]: project for project in backup["projects"]}
        stamp = now()
        for position, old_id in enumerate(backup["project_order"]):
            project = dict(by_id[old_id])
            steps = project.pop("next_steps")
            project["id"] = mapping[old_id]
            await connection.execute(
                insert(projects).values(
                    **project,
                    portfolio_id=pid,
                    position=position,
                    created_at=stamp,
                    updated_at=stamp,
                )
            )
            for index, step in enumerate(steps):
                step = {**step, "id": identifier()}
                await connection.execute(
                    insert(next_steps).values(
                        **step,
                        portfolio_id=pid,
                        project_id=mapping[old_id],
                        position=index,
                        created_at=stamp,
                        updated_at=stamp,
                    )
                )
        positions = Counter()
        for goal in backup["weekly_goals"]:
            goal = {
                **goal,
                "id": identifier(),
                "project_id": mapping.get(goal["project_id"]),
            }
            week = goal["week_start_on"]
            await connection.execute(
                insert(weekly_goals).values(
                    **goal,
                    portfolio_id=pid,
                    position=positions[week],
                    created_at=stamp,
                    updated_at=stamp,
                )
            )
            positions[week] += 1
