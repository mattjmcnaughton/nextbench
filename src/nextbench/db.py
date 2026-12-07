"""Database connections and explicit single-writer transactions.

Production runs on Postgres (Neon); SQLite remains the local default. Both keep
the same contract: one portfolio/auth writer at a time, so revision
compare-and-increment, single-use codes and refresh rotation never interleave.
"""

import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import MetaData, event
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

# A connection returned this recently is reused without a liveness ping.
RECENT_SECONDS = 10

# Arbitrary constant naming Nextbench's single application write lock.
WRITE_LOCK_KEY = 0x4E455854  # "NEXT"


def make_engine(url: str) -> AsyncEngine:
    engine = create_async_engine(url, hide_parameters=True)

    # Neon closes idle connections, so a connection idle for a while is pinged
    # and replaced if dead. A ping costs three round trips on asyncpg and every
    # request checks out twice, so one returned moments ago is reused unpinged.
    @event.listens_for(engine.sync_engine, "checkin")
    def returned(_dbapi_connection, record):
        record.info["returned_at"] = time.monotonic()

    @event.listens_for(engine.sync_engine, "checkout")
    def ping_idle(dbapi_connection, record, _proxy):
        returned_at = record.info.pop("returned_at", None)
        if returned_at is not None and time.monotonic() - returned_at < RECENT_SECONDS:
            return
        try:
            engine.dialect.do_ping(dbapi_connection)
        except Exception as exc:
            raise DisconnectionError from exc

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine.sync_engine, "connect")
        def configure(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=FULL")
            cursor.close()

    return engine


@asynccontextmanager
async def read_transaction(engine: AsyncEngine) -> AsyncGenerator[AsyncConnection]:
    """One coherent snapshot across several queries."""
    async with engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            await connection.exec_driver_sql("BEGIN")
        else:
            await connection.execution_options(isolation_level="REPEATABLE READ")
        yield connection


@asynccontextmanager
async def write_transaction(engine: AsyncEngine) -> AsyncGenerator[AsyncConnection]:
    async with engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            await connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            # The driver begins the transaction; the lock is released at
            # commit/rollback and serializes writers like BEGIN IMMEDIATE.
            # Like SQLite's busy_timeout: give up (503) rather than queue forever.
            await connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            await connection.exec_driver_sql(
                f"SELECT pg_advisory_xact_lock({WRITE_LOCK_KEY})"
            )
        try:
            yield connection
            await connection.commit()
        except BaseException:
            await connection.rollback()
            raise
