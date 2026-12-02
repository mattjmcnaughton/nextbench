"""Transport-independent content orchestration."""

from fastapi import HTTPException

from nextbench.services import content


def parse_revision(header: str | None) -> int | None:
    if header is None:
        return None
    if not (
        header.startswith('"')
        and header.endswith('"')
        and len(header) <= 21
        and header[1:-1].isascii()
        and header[1:-1].isdigit()
    ):
        raise HTTPException(400, "If-Match must be a quoted portfolio revision")
    return int(header[1:-1])


async def list_projects(engine, actor, query="", stage=None):
    state = await content.read(engine, actor)
    needle = query.casefold()
    state["projects"] = [
        project
        for project in state["projects"]
        if (stage is None or project["stage"] == stage)
        and needle
        in " ".join(
            project[key]
            for key in (
                "name",
                "summary",
                "direction",
                "stage",
            )
        ).casefold()
    ]
    return state


async def import_preview(engine, actor, backup):
    state = await content.read(engine, actor)
    return {
        **content.preview(backup),
        "expected_revision": state["portfolio"]["revision"],
    }
