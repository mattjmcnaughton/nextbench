"""Portfolio-scoped reads and collision-free dense ordering."""

from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select, update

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
    # Positive disjoint range respects both UNIQUE and nonnegative CHECK throughout.
    maximum = (
        await connection.execute(
            select(table.c.position)
            .where(predicate)
            .order_by(table.c.position.desc())
            .limit(1)
        )
    ).scalar() or 0
    await connection.execute(
        update(table).where(predicate).values(position=table.c.position + maximum + 1)
    )
    for position, row_id in enumerate(ids):
        await connection.execute(
            update(table)
            .where(predicate, table.c.id == row_id)
            .values(position=position)
        )
