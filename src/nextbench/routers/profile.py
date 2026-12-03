"""Public profile reads (no authentication) and browser-only owner settings."""

from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Request, Response
from pydantic import ValidationError

from nextbench.dtos.profile import ProfileSettings
from nextbench.security import resolve_actor
from nextbench.services import profile

router = APIRouter(tags=["profile"])
NOT_FOUND = "Not found"


def _found(result, response: Response):
    # The same body for an unknown handle, a profile that is off, and a private,
    # Summary or foreign project. This router never reads or sets cookies.
    response.headers["X-Robots-Tag"] = "noindex"
    if result is None:
        raise HTTPException(404, NOT_FOUND, headers={"X-Robots-Tag": "noindex"})
    return result


@router.get("/api/public/{handle}")
async def public_profile(handle: str, request: Request, response: Response):
    return _found(
        await profile.public_profile(request.app.state.engine, handle), response
    )


@router.get("/api/public/{handle}/projects/{project_id}")
async def public_project(
    handle: str, project_id: str, request: Request, response: Response
):
    return _found(
        await profile.public_project(request.app.state.engine, handle, project_id),
        response,
    )


@router.get("/api/profile")
async def get_settings(request: Request):
    actor = await resolve_actor(request, browser_only=True)
    return await profile.read_settings(request.app.state.engine, actor)


@router.put("/api/profile")
async def put_settings(request: Request, body: Annotated[dict, Body()]):
    actor = await resolve_actor(
        request, required_scope="portfolio:write", browser_only=True
    )
    try:
        settings = ProfileSettings.model_validate(body)
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise HTTPException(422, message) from exc
    return await profile.update_settings(request.app.state.engine, actor, settings)
