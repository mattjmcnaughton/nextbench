"""Online backup includes WAL writes; restore cannot resurrect credentials."""

import sqlite3
from contextlib import closing

import pytest
from sqlalchemy import create_engine, insert

from nextbench.db import metadata
from nextbench.models.auth import browser_sessions
from nextbench.models.portfolio import portfolios, users
from nextbench.operations import copy_database


def test_online_backup_and_isolated_restore(tmp_path):
    source, backup, restored = [
        tmp_path / name for name in ("live.db", "backup.db", "restore.db")
    ]
    engine = create_engine(f"sqlite:///{source}")
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            insert(users).values(
                id="u", issuer="test", subject="s", created_at=1, updated_at=1
            )
        )
        connection.execute(
            insert(portfolios).values(
                id="p", owner_user_id="u", created_at=1, updated_at=1
            )
        )
        connection.execute(
            insert(browser_sessions).values(
                id="s", user_id="u", token_digest="digest", created_at=1, expires_at=100
            )
        )
    with closing(sqlite3.connect(source)) as live:
        live.execute("PRAGMA journal_mode=WAL")
        live.execute(
            "INSERT INTO projects"
            "(id,portfolio_id,name,stage,position,created_at,updated_at) "
            "VALUES('x','p','WAL content','Stable',0,1,1)"
        )
        live.commit()
        copy_database(source, backup)
    copy_database(backup, restored, restore=True)
    assert backup.stat().st_mode & 0o777 == 0o600
    with (
        closing(sqlite3.connect(backup)) as copied,
        closing(sqlite3.connect(restored)) as recovered,
    ):
        assert (
            copied.execute("SELECT count(*) FROM browser_sessions").fetchone()[0] == 1
        )
        assert (
            recovered.execute("SELECT count(*) FROM browser_sessions").fetchone()[0]
            == 0
        )
        assert (
            recovered.execute("SELECT name FROM projects").fetchone()[0]
            == "WAL content"
        )
        assert recovered.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with pytest.raises(FileExistsError):
        copy_database(source, backup)
    engine.dispose()
