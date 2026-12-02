"""Post-restore invalidation removes every credential and keeps content."""

from sqlalchemy import func, insert, select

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
