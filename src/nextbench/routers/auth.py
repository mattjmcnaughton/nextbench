"""Browser login and browser-only credential management HTTP surface."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from nextbench.dtos.auth import AccessRequest, KeyCreate, KeyName
from nextbench.security import check_origin, cookie_name, csrf_token, resolve_actor
from nextbench.services import browser_auth as service

router = APIRouter()


@router.get("/api/config")
async def public_config(request: Request):
    settings = request.app.state.settings
    return {
        "demo_mode": settings.demo_mode and settings.environment in {"local", "test"}
    }


def private_json(value, status_code=200):
    return JSONResponse(
        value, status_code=status_code, headers={"Cache-Control": "no-store"}
    )


def set_cookie(response, settings, raw, *, binding=False):
    response.set_cookie(
        cookie_name(settings, binding=binding),
        raw,
        httponly=True,
        secure=settings.base_url.startswith("https://"),
        samesite="lax",
        path="/",
        max_age=600 if binding else 43200,
    )


def clear_cookie(response, settings, *, binding=False):
    """Delete with the attributes the cookie was set with: browsers ignore a
    ``__Host-`` deletion without Secure, which leaves the cookie in place."""
    response.delete_cookie(
        cookie_name(settings, binding=binding),
        httponly=True,
        secure=settings.base_url.startswith("https://"),
        samesite="lax",
        path="/",
    )


@router.get("/auth/login")
async def login(request: Request, return_to: str = "/"):
    url, binding = await service.begin_login(
        request.app.state.engine, request.app.state.settings, return_to
    )
    response = RedirectResponse(
        url, status_code=302, headers={"Cache-Control": "no-store"}
    )
    set_cookie(response, request.app.state.settings, binding, binding=True)
    return response


@router.get("/auth/callback")
async def callback(request: Request, state: str = "", code: str = ""):
    settings = request.app.state.settings
    if not state or not code or len(state) > 256 or len(code) > 4096:
        raise HTTPException(401, "Invalid callback")
    try:
        raw, return_path = await service.finish_login(
            request.app.state.engine,
            settings,
            state,
            request.cookies.get(cookie_name(settings, binding=True), ""),
            code,
        )
    except HTTPException as error:
        if error.detail != service.NOT_ADMITTED:
            raise
        # A person, not a script, lands here: offer the access request form.
        response = RedirectResponse(
            "/?refused=not_invited",
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )
        clear_cookie(response, settings, binding=True)
        return response
    response = RedirectResponse(
        return_path, status_code=303, headers={"Cache-Control": "no-store"}
    )
    clear_cookie(response, settings, binding=True)
    set_cookie(response, settings, raw)
    return response


@router.post("/api/access-requests", status_code=202)
async def access_request(request: Request, data: AccessRequest):
    """The one write that needs no sign-in. Admission is still the allowlist."""
    check_origin(request)
    if not data.website:
        await service.request_access(
            request.app.state.engine, request.app.state.settings, data.email
        )
    return private_json({"requested": True}, 202)


@router.post("/auth/demo")
async def demo(request: Request):
    check_origin(request)
    raw = await service.admit_identity(
        request.app.state.engine, request.app.state.settings, {}, demo=True
    )
    response = private_json({"ok": True})
    set_cookie(response, request.app.state.settings, raw)
    return response


@router.post("/auth/logout")
async def logout(request: Request):
    actor = await resolve_actor(request, browser_only=True)
    await service.logout(request.app.state.engine, actor)
    response = private_json({"ok": True})
    clear_cookie(response, request.app.state.settings)
    return response


@router.get("/api/me")
async def me(request: Request):
    actor = await resolve_actor(request, browser_only=True)
    settings = request.app.state.settings
    return private_json(
        {
            "user": await service.account(request.app.state.engine, actor),
            "csrf_token": csrf_token(request.cookies[cookie_name(settings)], settings),
            "demo_mode": settings.demo_mode,
        }
    )


@router.get("/api/keys")
async def keys(request: Request):
    actor = await resolve_actor(request, browser_only=True)
    return private_json(
        {"keys": await service.list_credentials(request.app.state.engine, actor)}
    )


@router.post("/api/keys", status_code=201)
async def create_key(request: Request, data: KeyCreate):
    actor = await resolve_actor(request, browser_only=True)
    return private_json(
        await service.create_key(request.app.state.engine, actor, data), 201
    )


@router.patch("/api/keys/{identifier}")
async def rename_key(request: Request, identifier: str, data: KeyName):
    actor = await resolve_actor(request, browser_only=True)
    await service.manage_credential(
        request.app.state.engine, actor, identifier, name=data.name
    )
    return private_json({"ok": True})


@router.delete("/api/keys/{identifier}")
async def revoke_key(request: Request, identifier: str):
    actor = await resolve_actor(request, browser_only=True)
    await service.manage_credential(request.app.state.engine, actor, identifier)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/api/connections")
async def connections(request: Request):
    actor = await resolve_actor(request, browser_only=True)
    return private_json(
        {
            "connections": await service.list_credentials(
                request.app.state.engine, actor, connections=True
            )
        }
    )


@router.delete("/api/connections/{identifier}")
async def revoke_connection(request: Request, identifier: str):
    actor = await resolve_actor(request, browser_only=True)
    await service.manage_credential(
        request.app.state.engine, actor, identifier, connections=True
    )
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
