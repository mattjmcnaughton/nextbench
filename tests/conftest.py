"""Each test gets a fresh, empty database with the application schema.

SQLite (a temporary file) by default. Set NEXTBENCH_TEST_DATABASE_URL to a
Postgres server URL whose user can create databases, such as
`postgresql+asyncpg://postgres@127.0.0.1:5432/postgres`, to run the same tests on
Postgres: each test creates its own database there and drops it afterwards.
"""

import asyncio
import os
import uuid

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from nextbench.db import metadata
from nextbench.models import auth, portfolio  # noqa: F401

SERVER_URL = os.environ.get("NEXTBENCH_TEST_DATABASE_URL")


async def _admin(server_url: str, sql: str) -> None:
    engine = create_async_engine(server_url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        await connection.exec_driver_sql(sql)
    await engine.dispose()


async def _create_schema(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    await engine.dispose()


@pytest.fixture
def database_url(tmp_path):
    if SERVER_URL is None:
        url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
        asyncio.run(_create_schema(url))
        yield url
        return
    name = f"nextbench_test_{uuid.uuid4().hex}"
    asyncio.run(_admin(SERVER_URL, f'CREATE DATABASE "{name}"'))
    url = make_url(SERVER_URL).set(database=name).render_as_string(hide_password=False)
    try:
        asyncio.run(_create_schema(url))
        yield url
    finally:
        asyncio.run(_admin(SERVER_URL, f'DROP DATABASE "{name}" WITH (FORCE)'))
