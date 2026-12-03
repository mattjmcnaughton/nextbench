"""Public profiles: anonymous reads of an explicit projection, and owner settings.

Public reads never call the owner-scoped snapshot. Every query names the handle
and checks, in the same statement, that the profile is on and the project is
visible; a Summary project never reaches the step query. Every missing link
returns None, which the router turns into one identical 404. Notes and weekly
goals are never selected here.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select, update

from nextbench.db import read_transaction, write_transaction
from nextbench.dtos.profile import ProfileSettings, is_handle
from nextbench.models.portfolio import next_steps, portfolios, projects, users
from nextbench.services.content import authorize, now

RECENT_DAYS = 30


def _public_portfolio(handle):
    # A disabled owner cannot sign in to turn the profile off, so it is gone too.
    live_owner = (
        select(users.c.id)
        .where(users.c.id == portfolios.c.owner_user_id, users.c.disabled_at.is_(None))
        .exists()
    )
    return (
        portfolios.c.handle == handle,
        portfolios.c.profile_public.is_(True),
        live_owner,
    )


def _owner(row):
    return {
        "handle": row["handle"],
        "display_name": row["public_display_name"] or row["handle"],
    }


def _summary(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "stage": row["stage"],
        "summary": row["summary"],
        "repository_url": row["repository_url"],
        "visibility": row["visibility"],
    }


async def _steps(connection, project_ids, zone, current):
    """Open steps, and steps completed in the last 30 days, per Full project."""
    cutoff = current - RECENT_DAYS * 86_400_000
    result = {pid: {"next_steps": [], "recently_done": []} for pid in project_ids}
    if not project_ids:
        return result
    rows = (
        await connection.execute(
            select(
                next_steps.c.project_id,
                next_steps.c.text,
                next_steps.c.due_on,
                next_steps.c.completed_at,
            )
            .where(next_steps.c.project_id.in_(project_ids))
            .order_by(next_steps.c.project_id, next_steps.c.position)
        )
    ).mappings()
    done = []
    for row in rows:
        if row["completed_at"] is None:
            result[row["project_id"]]["next_steps"].append(
                {"text": row["text"], "due_on": row["due_on"]}
            )
        elif row["completed_at"] >= cutoff:
            done.append(row)
    # Newest first; dates are the owner's calendar days, never the visitor's.
    for row in sorted(done, key=lambda r: r["completed_at"], reverse=True):
        result[row["project_id"]]["recently_done"].append(
            {
                "text": row["text"],
                "completed_on": datetime.fromtimestamp(row["completed_at"] / 1000, UTC)
                .astimezone(zone)
                .date()
                .isoformat(),
            }
        )
    return result


def _full(row, steps):
    return {**_summary(row), "direction": row["direction"], **steps}


PROJECT_COLUMNS = (
    projects.c.id,
    projects.c.name,
    projects.c.stage,
    projects.c.summary,
    projects.c.repository_url,
    projects.c.direction,
    projects.c.visibility,
)


async def public_profile(engine, handle, current=None):
    if not is_handle(handle):
        return None
    handle = handle.strip().lower()
    current = now() if current is None else current
    async with read_transaction(engine) as connection:
        owner = (
            (
                await connection.execute(
                    select(
                        portfolios.c.id,
                        portfolios.c.handle,
                        portfolios.c.public_display_name,
                        portfolios.c.time_zone,
                    ).where(*_public_portfolio(handle))
                )
            )
            .mappings()
            .first()
        )
        if owner is None:
            return None
        rows = (
            (
                await connection.execute(
                    select(*PROJECT_COLUMNS)
                    .where(
                        projects.c.portfolio_id == owner["id"],
                        projects.c.visibility != "private",
                    )
                    .order_by(projects.c.position)
                )
            )
            .mappings()
            .all()
        )
        full = [row["id"] for row in rows if row["visibility"] == "full"]
        steps = await _steps(connection, full, ZoneInfo(owner["time_zone"]), current)
    return {
        "owner": _owner(owner),
        "projects": [
            _full(row, steps[row["id"]])
            if row["visibility"] == "full"
            else _summary(row)
            for row in rows
        ],
    }


async def public_project(engine, handle, project_id, current=None):
    """Only Full projects have a page; Summary and Private are the same 404."""
    if not is_handle(handle):
        return None
    handle = handle.strip().lower()
    current = now() if current is None else current
    async with read_transaction(engine) as connection:
        row = (
            (
                await connection.execute(
                    select(
                        *PROJECT_COLUMNS,
                        portfolios.c.handle,
                        portfolios.c.public_display_name,
                        portfolios.c.time_zone,
                    )
                    .join(portfolios, portfolios.c.id == projects.c.portfolio_id)
                    .where(
                        *_public_portfolio(handle),
                        projects.c.id == project_id,
                        projects.c.visibility == "full",
                    )
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        steps = await _steps(
            connection, [row["id"]], ZoneInfo(row["time_zone"]), current
        )
    return {"owner": _owner(row), "project": _full(row, steps[row["id"]])}


def _settings(row):
    return {
        "handle": row["handle"],
        "public_display_name": row["public_display_name"],
        "profile_public": row["profile_public"],
    }


async def _owned_portfolio(connection, actor):
    if actor.kind != "browser":
        raise HTTPException(403, "Profile settings are browser-only")
    return (
        (
            await connection.execute(
                select(portfolios).where(portfolios.c.id == actor.portfolio_id)
            )
        )
        .mappings()
        .one()
    )


async def read_settings(engine, actor):
    async with read_transaction(engine) as connection:
        await authorize(connection, actor, "portfolio:read")
        return _settings(await _owned_portfolio(connection, actor))


async def update_settings(engine, actor, settings: ProfileSettings):
    """The handle is written once and never changed or released (P7).

    Sending the current handle again is not a change. The single-writer lock
    serializes claims; the unique constraint is the storage backstop.
    """
    async with write_transaction(engine) as connection:
        await authorize(connection, actor, "portfolio:write")
        row = await _owned_portfolio(connection, actor)
        handle = row["handle"]
        if settings.handle is not None and settings.handle != handle:
            if handle is not None:
                raise HTTPException(409, {"error": "handle_locked"})
            taken = (
                await connection.execute(
                    select(portfolios.c.id).where(
                        portfolios.c.handle == settings.handle
                    )
                )
            ).first()
            if taken:
                raise HTTPException(409, {"error": "handle_taken"})
            handle = settings.handle
        if settings.profile_public and handle is None:
            raise HTTPException(422, {"error": "handle_required"})
        values = {
            "handle": handle,
            "public_display_name": settings.public_display_name,
            "profile_public": settings.profile_public,
        }
        await connection.execute(
            update(portfolios)
            .where(portfolios.c.id == actor.portfolio_id)
            .values(**values, updated_at=now())
        )
        return values
