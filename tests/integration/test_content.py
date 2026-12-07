"""Real-database contracts through the shared public application operations."""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import event, insert, text

from nextbench.db import make_engine, read_transaction, write_transaction
from nextbench.models.auth import browser_sessions
from nextbench.models.portfolio import portfolios, users
from nextbench.security import CONTENT_SCOPES, Actor
from nextbench.services.content import backup_from_snapshot, execute, preview, read


@pytest.fixture
async def portfolio(database_url):
    engine = make_engine(database_url)
    async with engine.begin() as connection:
        for uid in ["alice", "bob"]:
            await connection.execute(
                insert(users).values(
                    id=uid, issuer="test", subject=uid, created_at=1, updated_at=1
                )
            )
            await connection.execute(
                insert(portfolios).values(
                    id=uid,
                    owner_user_id=uid,
                    time_zone="America/New_York",
                    revision=0,
                    created_at=1,
                    updated_at=1,
                )
            )
            await connection.execute(
                insert(browser_sessions).values(
                    id=uid,
                    user_id=uid,
                    token_digest=uid,
                    created_at=1,
                    expires_at=9999999999999,
                )
            )

    def actor(uid):
        return Actor(
            user_id=uid,
            portfolio_id=uid,
            kind="browser",
            credential_id=uid,
            scopes=CONTENT_SCOPES,
        )

    yield engine, actor("alice"), actor("bob")
    await engine.dispose()


async def command(engine, actor, operation, args):
    state = await read(engine, actor)
    return await execute(engine, actor, operation, args, state["portfolio"]["revision"])


async def test_full_order_goals_completion_and_cross_user_rollback(portfolio):
    engine, alice, bob = portfolio
    ids = []
    for name, stage in [
        ("A", "Stable"),
        ("hidden-X", "Tooling"),
        ("B", "Stable"),
        ("hidden-Y", "Tooling"),
        ("C", "Stable"),
    ]:
        state = await command(
            engine, alice, "create_project", {"name": name, "stage": stage}
        )
        ids.append(state["projects"][-1]["id"])
    state = await command(
        engine,
        alice,
        "move_project",
        {"project_id": ids[4], "before_project_id": ids[2]},
    )
    assert [p["name"] for p in state["projects"]] == [
        "A",
        "hidden-X",
        "C",
        "B",
        "hidden-Y",
    ]
    state = await command(
        engine, alice, "move_project", {"project_id": ids[2], "direction": "up"}
    )
    assert [p["name"] for p in state["projects"]] == [
        "A",
        "hidden-X",
        "B",
        "C",
        "hidden-Y",
    ]
    assert [p["position"] for p in state["projects"]] == list(range(5))
    foreign = await command(engine, bob, "create_project", {"name": "Bob secret"})
    revision = state["portfolio"]["revision"]
    for op, args in [
        (
            "update_project",
            {"project_id": foreign["projects"][0]["id"], "fields": {"name": "stolen"}},
        ),
        (
            "move_project",
            {"project_id": ids[0], "before_project_id": foreign["projects"][0]["id"]},
        ),
        (
            "create_goal",
            {
                "text": "Foreign link",
                "project_id": foreign["projects"][0]["id"],
                "week_start_on": "2026-11-30",
            },
        ),
    ]:
        with pytest.raises(HTTPException) as exc:
            await execute(engine, alice, op, args, revision)
        assert exc.value.status_code == 404
    assert (await read(engine, alice))["portfolio"]["revision"] == revision
    state = await command(
        engine,
        alice,
        "create_goal",
        {"text": "Keep this goal", "project_id": ids[2], "week_start_on": "2026-11-30"},
    )
    gid = state["weekly_goals"][0]["id"]
    state = await command(
        engine,
        alice,
        "carry_forward",
        {"goal_ids": [gid], "week_start_on": "2026-12-07"},
    )
    assert [g["week_start_on"] for g in state["weekly_goals"]] == [
        "2026-11-30",
        "2026-12-07",
    ]
    assert state["weekly_goals"][0]["id"] == gid
    state = await command(
        engine, alice, "update_goal", {"goal_id": gid, "fields": {"completed": True}}
    )
    completed = state["weekly_goals"][0]["completed_at"]
    state = await command(
        engine, alice, "update_goal", {"goal_id": gid, "fields": {"completed": True}}
    )
    assert state["weekly_goals"][0]["completed_at"] == completed
    state = await command(
        engine, alice, "delete_project", {"project_id": ids[2], "confirm": True}
    )
    assert len(state["weekly_goals"]) == 2 and all(
        g["project_id"] is None for g in state["weekly_goals"]
    )
    assert state["weekly_goals"][0]["text"] == "Keep this goal"
    assert (await read(engine, bob))["projects"][0]["name"] == "Bob secret"


async def test_concurrent_writes_one_winner_and_no_lost_update(portfolio):
    engine, alice, _ = portfolio
    results = await asyncio.gather(
        *[
            execute(engine, alice, "create_project", {"name": name}, 0)
            for name in ["First", "Second"]
        ],
        return_exceptions=True,
    )
    assert sum(isinstance(result, dict) for result in results) == 1
    loser = next(result for result in results if isinstance(result, HTTPException))
    assert loser.status_code == 412
    state = await read(engine, alice)
    assert state["portfolio"]["revision"] == 1 and len(state["projects"]) == 1
    if engine.dialect.name != "sqlite":
        return
    async with engine.connect() as connection:
        for pragma, expected in [
            ("foreign_keys", 1),
            ("journal_mode", "wal"),
            ("busy_timeout", 5000),
            ("synchronous", 2),
        ]:
            assert (
                await connection.execute(text(f"PRAGMA {pragma}"))
            ).scalar() == expected


async def test_write_transactions_never_overlap(portfolio):
    # Single-use codes and refresh rotation read then write without row locks,
    # so a second writer must not start until the first commits.
    engine, _, _ = portfolio
    events = []
    first_entered = asyncio.Event()

    async def writer(name, hold):
        async with write_transaction(engine) as connection:
            events.append(f"{name} start")
            first_entered.set()
            await connection.execute(text("SELECT 1"))
            await asyncio.sleep(hold)
            events.append(f"{name} end")

    first = asyncio.create_task(writer("first", 0.5))
    await first_entered.wait()
    await asyncio.gather(first, writer("second", 0))
    assert events == ["first start", "first end", "second start", "second end"]


async def test_backup_roundtrip_new_ids_and_atomic_bad_import(portfolio):
    engine, alice, bob = portfolio
    state = await command(
        engine,
        alice,
        "create_project",
        {"name": "Orbit", "direction": "", "notes": "\nkeep whitespace\n"},
    )
    pid = state["projects"][0]["id"]
    state = await command(
        engine,
        alice,
        "add_step",
        {"project_id": pid, "text": "Leap day", "due_on": "2028-02-29"},
    )
    state = await command(
        engine,
        alice,
        "create_goal",
        {"text": "Goal", "project_id": pid, "week_start_on": "2026-11-30"},
    )
    backup = backup_from_snapshot(state)
    backup["projects"][0]["next_steps"][0]["completed_at"] = 0
    backup["weekly_goals"][0]["completed_at"] = 0
    copied = await command(
        engine,
        bob,
        "import_replace",
        {"backup": backup, "digest": preview(backup)["digest"], "confirm": True},
    )
    assert copied["projects"][0]["id"] != pid
    assert copied["projects"][0]["notes"] == "\nkeep whitespace\n"
    assert copied["projects"][0]["next_steps"][0]["due_on"] == "2028-02-29"
    assert copied["weekly_goals"][0]["project_id"] == copied["projects"][0]["id"]
    copied = await command(
        engine,
        bob,
        "update_step",
        {
            "step_id": copied["projects"][0]["next_steps"][0]["id"],
            "fields": {"completed": True},
        },
    )
    copied = await command(
        engine,
        bob,
        "update_goal",
        {
            "goal_id": copied["weekly_goals"][0]["id"],
            "fields": {"completed": True},
        },
    )
    assert copied["projects"][0]["next_steps"][0]["completed_at"] == 0
    assert copied["weekly_goals"][0]["completed_at"] == 0
    for wrong in [
        {**backup, "project_order": []},
        {**backup, "time_zone": "Unknown/Zone"},
    ]:
        with pytest.raises(HTTPException):
            await command(
                engine,
                bob,
                "import_replace",
                {"backup": wrong, "digest": preview(backup)["digest"], "confirm": True},
            )
    assert await read(engine, bob) == copied
    assert (await read(engine, alice))["projects"][0]["id"] == pid


async def test_budget_and_multi_goal_copy_failures_rollback(portfolio, monkeypatch):
    from nextbench.services import content

    engine, alice, _ = portfolio
    state = await command(engine, alice, "create_project", {"name": "Small"})
    pid = state["projects"][0]["id"]
    monkeypatch.setattr(
        content, "MAX_BYTES", len(content.canonical(backup_from_snapshot(state))) + 10
    )
    with pytest.raises(HTTPException) as exc:
        await command(
            engine,
            alice,
            "update_project",
            {"project_id": pid, "fields": {"notes": "X" * 100}},
        )
    assert exc.value.status_code == 413 and await read(engine, alice) == state
    monkeypatch.setattr(content, "MAX_BYTES", 10 * 1024 * 1024)
    state = await command(
        engine, alice, "create_goal", {"text": "First", "week_start_on": "2026-11-30"}
    )
    gid = state["weekly_goals"][0]["id"]
    with pytest.raises(HTTPException):
        await command(
            engine,
            alice,
            "carry_forward",
            {"goal_ids": [gid, "not-owned"], "week_start_on": "2026-12-07"},
        )
    assert await read(engine, alice) == state


async def test_reads_see_one_snapshot(portfolio):
    # A content read is several queries; a commit between them must not show.
    engine, alice, _ = portfolio
    async with read_transaction(engine) as connection:
        count = text("SELECT count(*) FROM projects")
        before = (await connection.execute(count)).scalar_one()
        await execute(engine, alice, "create_project", {"name": "Late"}, 0)
        assert (await connection.execute(count)).scalar() == before
    assert len((await read(engine, alice))["projects"]) == before + 1


async def test_nul_text_is_rejected_not_stored(portfolio):
    # Postgres text cannot hold NUL; both databases must refuse it the same way.
    engine, alice, _ = portfolio
    with pytest.raises(HTTPException) as caught:
        await execute(engine, alice, "create_project", {"name": "a\x00b"}, 0)
    assert caught.value.status_code == 422
    assert (await read(engine, alice))["portfolio"]["revision"] == 0


async def test_reordering_cost_does_not_grow_with_the_portfolio(portfolio):
    engine, alice, _ = portfolio
    statements = []
    event.listen(
        engine.sync_engine,
        "before_cursor_execute",
        lambda *args: statements.append(args[2]),
    )

    async def cost(operation, args):
        state = await read(engine, alice)
        statements.clear()
        state = await execute(
            engine, alice, operation, args, state["portfolio"]["revision"]
        )
        return len(statements), [p["name"] for p in state["projects"]]

    async def costs(count):
        await command(engine, alice, "import_replace", replacement(count))
        ids = [p["id"] for p in (await read(engine, alice))["projects"]]
        swap = await cost("move_project", {"project_id": ids[1], "direction": "up"})
        insert_before = await cost(
            "move_project", {"project_id": ids[-1], "before_project_id": ids[0]}
        )
        removal = await cost("delete_project", {"project_id": ids[0], "confirm": True})
        return swap, insert_before, removal

    small, large = await costs(4), await costs(40)
    # Same names and order rules at both sizes; the large list only adds a tail.
    assert small[0][1] == ["P1", "P0", "P2", "P3"]
    assert small[1][1] == ["P1", "P3", "P0", "P2"]
    assert small[2][1] == ["P1", "P3", "P2"]
    assert large[2][1][:5] == ["P1", "P39", "P2", "P3", "P4"]
    assert [n for n, _ in small] == [n for n, _ in large]
    positions = [p["position"] for p in (await read(engine, alice))["projects"]]
    assert positions == list(range(39))


def replacement(count):
    backup = {
        "format": "nextbench-portfolio-v1",
        "exported_at": 1,
        "time_zone": "America/New_York",
        "projects": [
            {
                "id": f"p{i}",
                "name": f"P{i}",
                "stage": "Stable",
                "summary": "",
                "repository_url": "",
                "direction": "",
                "notes": "",
                "visibility": "private",
                "next_steps": [],
            }
            for i in range(count)
        ],
        "project_order": [f"p{i}" for i in range(count)],
        "weekly_goals": [],
    }
    return {"backup": backup, "digest": preview(backup)["digest"], "confirm": True}
