"""Operator-only WAL-aware backup and credential-invalidating isolated restore."""

import argparse
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def copy_database(source: Path, destination: Path, *, restore=False):
    """Never overwrite a database; restore offline into a new, isolated path."""
    source = source.resolve(strict=True)
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with (
            closing(
                sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
            ) as original,
            closing(sqlite3.connect(destination)) as copied,
        ):
            original.backup(copied)
            copied.execute("PRAGMA foreign_keys=ON")
            if copied.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Backup failed integrity check")
            if copied.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Backup failed foreign-key check")
            if restore:
                # Restoring an old file must never resurrect revoked credentials.
                for table in (
                    "oauth_codes",
                    "oauth_refresh_tokens",
                    "oauth_requests",
                    "oauth_connections",
                    "api_keys",
                    "browser_sessions",
                    "login_transactions",
                ):
                    copied.execute(f"DELETE FROM {table}")
                copied.commit()
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def cleanup_database(path: Path, *, current: int | None = None):
    """Keep spent codes/refresh history until their family's absolute expiry."""
    path = path.resolve(strict=True)
    current = time.time_ns() // 1_000_000 if current is None else current
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for table in ("login_transactions", "oauth_requests"):
                connection.execute(
                    f"DELETE FROM {table} WHERE expires_at <= ?", (current,)
                )
            connection.execute(
                "DELETE FROM oauth_codes WHERE "
                "(connection_id IS NULL AND expires_at <= ? AND created_at <= ?) "
                "OR connection_id IN "
                "(SELECT id FROM oauth_connections WHERE absolute_expires_at <= ?)",
                # Consent rate accounting includes unused codes from the last hour.
                (current, current - 3_600_000, current),
            )
            connection.execute(
                "DELETE FROM oauth_connections WHERE absolute_expires_at <= ?",
                (current,),
            )
            for table in ("browser_sessions", "api_keys"):
                connection.execute(
                    f"DELETE FROM {table} WHERE expires_at <= ? OR revoked_at <= ?",
                    (current, current - 86_400_000),
                )
            connection.execute(
                "DELETE FROM oauth_clients WHERE created_at < ? "
                "AND id NOT IN (SELECT client_id FROM oauth_connections) "
                "AND id NOT IN (SELECT client_id FROM oauth_codes) "
                "AND id NOT IN (SELECT client_id FROM oauth_requests)",
                (current - 30 * 86_400_000,),
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["backup", "restore", "cleanup"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, nargs="?")
    args = parser.parse_args()
    if args.operation == "cleanup":
        if args.destination is not None:
            parser.error("Cleanup takes only the database path")
        cleanup_database(args.source)
        print("Expired authentication state removed; live replay history preserved.")
        return
    if args.destination is None:
        parser.error("Backup and restore require a new destination path")
    copy_database(args.source, args.destination, restore=args.operation == "restore")
    print(
        "Verified isolated copy created. Encrypt before transferring; "
        "never serve a backup file."
    )


if __name__ == "__main__":
    main()
