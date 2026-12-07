"""Portfolio-scoped reads and collision-free dense ordering."""

from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import case, select, update

from nextbench.models.portfolio import (
    STAGES,
    next_steps,
    portfolios,
    projects,
    weekly_goals,
)


async def owned_row(connection, table, portfolio_id, row_id):
    row = (
        (
            await connection.execute(
                select(table).where(
                    table.c.portfolio_id == portfolio_id,
                    table.c.id == row_id,
                )
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Not found")
    return dict(row)


# Profile settings are browser-only (routers/profile.py); keep them out of the
# snapshot that API keys and MCP read.
SNAPSHOT_PORTFOLIO = tuple(
    c
    for c in portfolios.c
    if c.name not in {"handle", "public_display_name", "profile_public"}
)


async def snapshot(connection, portfolio_id):
    portfolio = (
        (
            await connection.execute(
                select(*SNAPSHOT_PORTFOLIO).where(
                    portfolios.c.id == portfolio_id,
                )
            )
        )
        .mappings()
        .one()
    )
    project_rows = (
        (
            await connection.execute(
                select(projects)
                .where(
                    projects.c.portfolio_id == portfolio_id,
                )
                .order_by(projects.c.position)
            )
        )
        .mappings()
        .all()
    )
    steps = defaultdict(list)
    for row in (
        await connection.execute(
            select(next_steps)
            .where(
                next_steps.c.portfolio_id == portfolio_id,
            )
            .order_by(next_steps.c.position)
        )
    ).mappings():
        steps[row["project_id"]].append(dict(row))
    goals = (
        (
            await connection.execute(
                select(weekly_goals)
                .where(
                    weekly_goals.c.portfolio_id == portfolio_id,
                )
                .order_by(weekly_goals.c.week_start_on, weekly_goals.c.position)
            )
        )
        .mappings()
        .all()
    )
    today = datetime.now(ZoneInfo(portfolio["time_zone"])).date()
    return {
        "portfolio": dict(portfolio),
        "projects": [{**row, "next_steps": steps[row["id"]]} for row in project_rows],
        "weekly_goals": [dict(row) for row in goals],
        "current_week": (today - timedelta(days=today.weekday())).isoformat(),
        "stages": list(STAGES),
    }


async def ordered_ids(connection, table, predicate):
    return list(
        (
            await connection.execute(
                select(table.c.id).where(predicate).order_by(table.c.position)
            )
        ).scalars()
    )


async def assign_positions(connection, table, predicate, ids):
    # Only rows whose position changes are written, in two statements whatever
    # the group size: lift them above every current position, then set their
    # targets, which only they held. Respects UNIQUE and the nonnegative CHECK
    # throughout.
    current = dict(
        (
            await connection.execute(
                select(table.c.id, table.c.position).where(predicate)
            )
        ).all()
    )
    changed = {
        row_id: position
        for position, row_id in enumerate(ids)
        if current[row_id] != position
    }
    if not changed:
        return
    moving = predicate & table.c.id.in_(changed)
    await connection.execute(
        update(table)
        .where(moving)
        .values(position=table.c.position + max(current.values()) + 1)
    )
    await connection.execute(
        update(table).where(moving).values(position=case(changed, value=table.c.id))
    )
