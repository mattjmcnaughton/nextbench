"""Public profile projection and owner settings on a real database."""

from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update

from nextbench.dtos.profile import ProfileSettings
from nextbench.models.portfolio import next_steps, portfolios
from nextbench.services.content import execute, read
from nextbench.services.profile import public_profile, public_project, update_settings
from tests.integration.test_content import portfolio  # noqa: F401


def ms(iso):
    return int(datetime.fromisoformat(iso).replace(tzinfo=UTC).timestamp() * 1000)


NOW = ms("2026-12-10T12:00:00")


async def command(engine, actor, operation, args):
    state = await read(engine, actor)
    return await execute(engine, actor, operation, args, state["portfolio"]["revision"])


async def publish(engine, actor, handle, on=True):
    return await update_settings(
        engine,
        actor,
        ProfileSettings(handle=handle, public_display_name=None, profile_public=on),
    )


async def test_projection_order_levels_and_recent_window(portfolio):  # noqa: F811
    engine, alice, bob = portfolio
    for name, visibility in [
        ("Full A", "full"),
        ("Private X", "private"),
        ("Summary B", "summary"),
        ("Full C", "full"),
    ]:
        state = await command(
            engine,
            alice,
            "create_project",
            {
                "name": name,
                "visibility": visibility,
                "direction": f"direction canary {name}",
                "notes": "NOTES-CANARY",
            },
        )
    a, x, b, c = [p["id"] for p in state["projects"]]
    for text in ["open first", "late evening", "too old", "open second"]:
        await command(engine, alice, "add_step", {"project_id": a, "text": text})
    await command(engine, alice, "add_step", {"project_id": b, "text": "B step"})
    steps = {
        s["text"]: s["id"]
        for s in (await read(engine, alice))["projects"][0]["next_steps"]
    }
    async with engine.begin() as connection:
        # 04:30 UTC on Dec 7 is still Dec 6 in New York: the owner's day is shown.
        await connection.execute(
            update(next_steps)
            .where(next_steps.c.id == steps["late evening"])
            .values(completed_at=ms("2026-12-07T04:30:00"))
        )
        await connection.execute(
            update(next_steps)
            .where(next_steps.c.id == steps["too old"])
            .values(completed_at=NOW - 31 * 86_400_000)
        )

    assert await public_profile(engine, "alice-h", current=NOW) is None
    await publish(engine, alice, "Alice-H")
    result = await public_profile(engine, "alice-h", current=NOW)
    assert result["owner"] == {"handle": "alice-h", "display_name": "alice-h"}
    assert [p["name"] for p in result["projects"]] == ["Full A", "Summary B", "Full C"]
    full, summary, _ = result["projects"]
    assert set(summary) == {
        "id",
        "name",
        "stage",
        "summary",
        "repository_url",
        "visibility",
    }
    assert set(full) == set(summary) | {"direction", "next_steps", "recently_done"}
    assert full["next_steps"] == [
        {"text": "open first", "due_on": None},
        {"text": "open second", "due_on": None},
    ]
    assert full["recently_done"] == [
        {"text": "late evening", "completed_on": "2026-12-06"}
    ]
    assert "NOTES-CANARY" not in repr(result)
    assert "B step" not in repr(result)
    assert "direction canary Summary B" not in repr(result)
    assert "Private X" not in repr(result)

    assert (await public_project(engine, "alice-h", a, current=NOW))["project"][
        "name"
    ] == "Full A"
    for pid in [b, x, "missing"]:
        assert await public_project(engine, "alice-h", pid) is None

    # Bob's Full project is never reachable under Alice's handle.
    state = await command(
        engine, bob, "create_project", {"name": "Bob full", "visibility": "full"}
    )
    await publish(engine, bob, "bob-h")
    assert await public_project(engine, "alice-h", state["projects"][0]["id"]) is None
    assert await public_project(engine, "bob-h", state["projects"][0]["id"])

    # A disabled owner's profile is gone, like every other access path.
    from nextbench.models.portfolio import users

    async with engine.begin() as connection:
        await connection.execute(
            update(users).where(users.c.id == "bob").values(disabled_at=1)
        )
    assert await public_profile(engine, "bob-h") is None
    assert await public_project(engine, "bob-h", state["projects"][0]["id"]) is None

    # Off means gone on the next read; each project keeps its visibility.
    await publish(engine, alice, None, on=False)
    assert await public_profile(engine, "alice-h") is None
    assert await public_project(engine, "alice-h", a) is None
    assert (await read(engine, alice))["projects"][0]["visibility"] == "full"


async def test_handles_are_unique_permanent_and_required(portfolio):  # noqa: F811
    engine, alice, bob = portfolio
    with pytest.raises(HTTPException) as error:
        await publish(engine, alice, None)
    assert error.value.status_code == 422
    await publish(engine, alice, "shared-name", on=False)
    with pytest.raises(HTTPException) as error:
        await publish(engine, bob, "shared-name")
    assert error.value.detail == {"error": "handle_taken"}
    with pytest.raises(HTTPException) as error:
        await publish(engine, alice, "another-name")
    assert error.value.detail == {"error": "handle_locked"}
    # Resending the same handle, or omitting it, keeps it.
    assert (await publish(engine, alice, "shared-name"))["handle"] == "shared-name"
    assert (await publish(engine, alice, None, on=False))["handle"] == "shared-name"
    for raw in ["ab", "api", "has space", "x" * 31]:
        with pytest.raises(ValueError):
            ProfileSettings(handle=raw, profile_public=False)


async def test_visibility_round_trips_backup_and_never_publishes(portfolio):  # noqa: F811
    from nextbench.services.content import backup_from_snapshot, preview

    engine, alice, bob = portfolio
    await command(
        engine, alice, "create_project", {"name": "Shared", "visibility": "full"}
    )
    backup = backup_from_snapshot(await read(engine, alice))
    assert backup["projects"][0]["visibility"] == "full"
    await command(
        engine,
        bob,
        "import_replace",
        {"backup": backup, "digest": preview(backup)["digest"], "confirm": True},
    )
    assert (await read(engine, bob))["projects"][0]["visibility"] == "full"
    # Bob's import carries no handle or switch, so nothing became public.
    async with engine.connect() as connection:
        row = (
            await connection.execute(
                select(portfolios.c.profile_public, portfolios.c.handle).where(
                    portfolios.c.id == "bob"
                )
            )
        ).one()
    assert tuple(row) == (False, None)
    # Older backups without the field import as private.
    del backup["projects"][0]["visibility"]
    await command(
        engine,
        bob,
        "import_replace",
        {"backup": backup, "digest": preview(backup)["digest"], "confirm": True},
    )
    assert (await read(engine, bob))["projects"][0]["visibility"] == "private"
