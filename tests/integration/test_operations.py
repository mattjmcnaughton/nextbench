"""Post-restore invalidation removes every credential and keeps content."""

import os

import pytest
from sqlalchemy import func, insert, select, text

from nextbench import db
from nextbench.db import make_engine
from nextbench.models.auth import api_keys, browser_sessions
from nextbench.models.portfolio import portfolios, projects, users
from nextbench.operations import invalidate_credentials


async def test_invalidate_credentials_keeps_content(database_url):
    engine = make_engine(database_url)
    async with engine.begin() as connection:
        await connection.execute(
            insert(users).values(
                id="u", issuer="test", subject="s", created_at=1, updated_at=1
            )
        )
        await connection.execute(
            insert(portfolios).values(
                id="p", owner_user_id="u", created_at=1, updated_at=1
            )
        )
        await connection.execute(
            insert(projects).values(
                id="x",
                portfolio_id="p",
                name="Restored content",
                stage="Stable",
                position=0,
                created_at=1,
                updated_at=1,
            )
        )
        await connection.execute(
            insert(browser_sessions).values(
                id="s", user_id="u", token_digest="digest", created_at=1, expires_at=100
            )
        )
        await connection.execute(
            insert(api_keys).values(
                id="k",
                user_id="u",
                portfolio_id="p",
                name="Key",
                scope="portfolio:read",
                token_digest="key-digest",
                created_at=1,
            )
        )
    await invalidate_credentials(engine)
    async with engine.connect() as connection:
        for table in (browser_sessions, api_keys):
            count = select(func.count()).select_from(table)
            assert (await connection.execute(count)).scalar() == 0
        names = (await connection.execute(select(projects.c.name))).scalars().all()
        assert names == ["Restored content"]
    await engine.dispose()


def database_url_is_postgres():
    return os.environ.get("NEXTBENCH_TEST_DATABASE_URL", "").startswith("postgresql")


@pytest.mark.skipif(
    not database_url_is_postgres(), reason="needs a Postgres server to drop sessions"
)
async def test_a_dropped_idle_connection_is_replaced_without_failing(
    database_url, monkeypatch
):
    # Neon closes idle connections; the next request must not see that.
    monkeypatch.setattr(db, "RECENT_SECONDS", 0)
    engine = make_engine(database_url)
    try:
        async with engine.connect() as connection:
            pid = (await connection.execute(text("SELECT pg_backend_pid()"))).scalar()
        admin = make_engine(database_url)
        async with admin.connect() as connection:
            await connection.execute(text(f"SELECT pg_terminate_backend({pid})"))
        await admin.dispose()
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT 1"))).scalar() == 1
    finally:
        await engine.dispose()
