"""HTTP adapters to the same content operations exposed through MCP."""

from typing import Annotated

from fastapi import APIRouter, Body, Request, Response

from nextbench.controllers.content import import_preview, list_projects, parse_revision
from nextbench.security import resolve_actor
from nextbench.services import content

router = APIRouter(prefix="/api", tags=["portfolio"])


@router.get("/portfolio")
async def get_portfolio(request: Request, response: Response):
    actor = await resolve_actor(request)
    result = await content.read(request.app.state.engine, actor)
    response.headers["ETag"] = f'"{result["portfolio"]["revision"]}"'
    return result


@router.get("/projects")
async def get_projects(request: Request, q: str = "", stage: str | None = None):
    return await list_projects(
        request.app.state.engine, await resolve_actor(request), q, stage
    )


@router.post("/commands/{operation}")
async def command(
    operation: str, request: Request, response: Response, args: Annotated[dict, Body()]
):
    scope = (
        "portfolio:import"
        if operation == "import_replace"
        else "portfolio:delete"
        if operation.startswith("delete_")
        else "portfolio:write"
    )
    actor = await resolve_actor(request, required_scope=scope)
    result = await content.execute(
        request.app.state.engine,
        actor,
        operation,
        args,
        parse_revision(request.headers.get("if-match")),
    )
    response.headers["ETag"] = f'"{result["portfolio"]["revision"]}"'
    return result


@router.get("/backup")
async def backup(request: Request, response: Response):
    result = content.backup_from_snapshot(
        await content.read(request.app.state.engine, await resolve_actor(request))
    )
    response.headers["Content-Disposition"] = (
        'attachment; filename="nextbench-backup.json"'
    )
    return result


@router.post("/import/preview")
async def preview(request: Request, args: Annotated[dict, Body()]):
    return await import_preview(
        request.app.state.engine, await resolve_actor(request), args
    )
