"""Operator-only maintenance: expired-state cleanup and post-restore invalidation.

Operational backups are the database provider's restore history (Neon on
production). After restoring, run `invalidate-credentials` before serving traffic
so an older recovery point cannot resurrect revoked sessions, keys or grants.
"""

import argparse
import asyncio
import time
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from nextbench.db import make_engine, write_transaction

CREDENTIAL_TABLES = (
    "oauth_codes",
    "oauth_refresh_tokens",
    "oauth_requests",
    "oauth_connections",
    "api_keys",
    "browser_sessions",
    "login_transactions",
)


async def invalidate_credentials(engine: AsyncEngine) -> None:
    """Remove every session, key and OAuth grant; content is untouched."""
    async with write_transaction(engine) as connection:
        for table in CREDENTIAL_TABLES:
            await connection.execute(text(f"DELETE FROM {table}"))


async def cleanup_database(engine: AsyncEngine, *, current: int | None = None):
    """Keep spent codes/refresh history until their family's absolute expiry."""
    current = time.time_ns() // 1_000_000 if current is None else current
    async with write_transaction(engine) as connection:

        async def run(sql, **params):
            await connection.execute(text(sql), params)

        for table in ("login_transactions", "oauth_requests"):
            await run(f"DELETE FROM {table} WHERE expires_at <= :now", now=current)
        await run(
            "DELETE FROM oauth_codes WHERE "
            "(connection_id IS NULL AND expires_at <= :now AND created_at <= :hour) "
            "OR connection_id IN "
            "(SELECT id FROM oauth_connections WHERE absolute_expires_at <= :now)",
            # Consent rate accounting includes unused codes from the last hour.
            now=current,
            hour=current - 3_600_000,
        )
        await run(
            "DELETE FROM oauth_connections WHERE absolute_expires_at <= :now",
            now=current,
        )
        for table in ("browser_sessions", "api_keys"):
            await run(
                f"DELETE FROM {table} WHERE expires_at <= :now OR revoked_at <= :day",
                now=current,
                day=current - 86_400_000,
            )
        await run(
            "DELETE FROM oauth_clients WHERE created_at < :cutoff "
            "AND id NOT IN (SELECT client_id FROM oauth_connections) "
            "AND id NOT IN (SELECT client_id FROM oauth_codes) "
            "AND id NOT IN (SELECT client_id FROM oauth_requests)",
            cutoff=current - 30 * 86_400_000,
        )


async def _run(operation: str, confirmed: bool) -> str:
    from nextbench.config import settings

    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite" and not Path(url.database or "").is_file():
        raise SystemExit(f"No database at {url.database}; set NEXTBENCH_DATABASE_URL")
    target = f"{url.host or 'local'}/{url.database}"
    if operation == "invalidate-credentials" and not confirmed:
        raise SystemExit(
            f"This removes every session, API key and OAuth grant in {target}. "
            "Rerun with --yes to confirm."
        )
    engine = make_engine(settings.database_url)
    try:
        if operation == "cleanup":
            await cleanup_database(engine)
            return f"{target}: expired authentication state removed."
        await invalidate_credentials(engine)
        return f"{target}: all sessions, API keys and OAuth grants removed."
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["cleanup", "invalidate-credentials"])
    parser.add_argument("--yes", action="store_true", help="confirm invalidation")
    args = parser.parse_args()
    print(asyncio.run(_run(args.operation, args.yes)))


if __name__ == "__main__":
    main()
