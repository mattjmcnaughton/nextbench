"""OAuth discovery, public registration, session-bound consent and token exchange."""

from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from nextbench.dtos.auth import ClientRegistration
from nextbench.security import CONTENT_SCOPES, cookie_name, csrf_token, resolve_actor
from nextbench.services import browser_auth
from nextbench.services import oauth as service
from nextbench.web import consent as pages

router = APIRouter()
PRIVATE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def error_response(exc):
    return JSONResponse(
        {"error": exc.error, "error_description": exc.description},
        status_code=503 if exc.error == "temporarily_unavailable" else 400,
        headers=PRIVATE,
    )


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def resource_metadata(request: Request):
    base = request.app.state.settings.base_url.rstrip("/")
    return {
        "resource": base + "/mcp",
        "authorization_servers": [base],
        "scopes_supported": sorted(CONTENT_SCOPES),
        "bearer_methods_supported": ["header"],
    }


@router.get("/.well-known/oauth-authorization-server")
async def server_metadata(request: Request):
    base = request.app.state.settings.base_url.rstrip("/")
    return {
        "issuer": base,
        "authorization_endpoint": base + "/oauth/authorize",
        "token_endpoint": base + "/oauth/token",
        "registration_endpoint": base + "/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "scopes_supported": sorted(CONTENT_SCOPES | {"offline_access"}),
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


@router.post("/oauth/register")
async def register(request: Request, data: ClientRegistration):
    try:
        return JSONResponse(
            await service.register_client(request.app.state.engine, data),
            status_code=201,
            headers=PRIVATE,
        )
    except service.OAuthError as exc:
        return error_response(exc)


@router.get("/oauth/authorize")
async def authorize(
    request: Request,
    fetcher: Annotated[Any, Depends(service.get_metadata_fetcher)],
):
    try:
        actor = await resolve_actor(request, browser_only=True)
    except HTTPException as exc:
        if exc.status_code == 401 and not request.headers.getlist("authorization"):
            if len(request.url.query) > 8000:
                return error_response(service.OAuthError("invalid_request"))
            return_path = "/oauth/authorize?" + request.url.query
            return RedirectResponse(
                "/auth/login?" + urlencode({"return_to": return_path}),
                status_code=302,
                headers=PRIVATE,
            )
        raise
    try:
        params = dict(request.query_params)
        if any(len(request.query_params.getlist(k)) != 1 for k in request.query_params):
            raise service.OAuthError("invalid_request", "Duplicate parameter")
        client = await service.resolve_client(
            request.app.state.engine, params.get("client_id", ""), fetcher
        )
        identifier = await service.begin_authorization(
            request.app.state.engine, request.app.state.settings, actor, client, params
        )
        return RedirectResponse(
            "/oauth/consent?" + urlencode({"request_id": identifier}),
            status_code=303,
            headers=PRIVATE,
        )
    except service.OAuthError as exc:
        return error_response(exc)


CONSENT_HEADERS = {
    **PRIVATE,
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; "
        "base-uri 'none'"
    ),
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


@router.get("/oauth/consent")
async def consent(request: Request, request_id: str):
    try:
        actor = await resolve_actor(request, browser_only=True)
        record = await service.get_consent(request.app.state.engine, actor, request_id)
        account = await browser_auth.account(request.app.state.engine, actor)
    except HTTPException as exc:
        if exc.status_code not in {401, 404}:
            raise
        # Same status and protections as before, but a page a person can act on.
        return HTMLResponse(
            pages.error_page(exc.status_code),
            status_code=exc.status_code,
            headers=CONSENT_HEADERS,
        )
    settings = request.app.state.settings
    csrf = csrf_token(request.cookies[cookie_name(settings)], settings)
    return HTMLResponse(
        pages.consent_page(record, account, request_id, csrf), headers=CONSENT_HEADERS
    )


@router.get("/oauth/consent.js")
async def consent_script():
    # The native form is submitted with the same session-bound CSRF header as the SPA.
    return Response(pages.SCRIPT, media_type="text/javascript", headers=PRIVATE)


@router.get("/oauth/consent.css")
async def consent_styles():
    return Response(pages.STYLES, media_type="text/css", headers=PRIVATE)


async def bounded_form(request):
    if (
        request.headers.get("content-type", "").split(";", 1)[0]
        != "application/x-www-form-urlencoded"
    ):
        raise service.OAuthError("invalid_request", "Form encoding required")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 16384:
            raise service.OAuthError("invalid_request", "Request too large")
    # Decode only the bounded body, without accepting multipart or duplicate fields.
    from urllib.parse import parse_qsl

    try:
        pairs = parse_qsl(
            body.decode("utf-8"), keep_blank_values=True, max_num_fields=32
        )
    except (ValueError, UnicodeError) as exc:
        raise service.OAuthError("invalid_request") from exc
    if len({k for k, _ in pairs}) != len(pairs):
        raise service.OAuthError("invalid_request", "Duplicate parameter")
    return dict(pairs)


@router.post("/oauth/consent")
async def approve(request: Request):
    actor = await resolve_actor(request, browser_only=True)
    try:
        params = await bounded_form(request)
        if params.get("approve") not in {"yes", "no"}:
            raise service.OAuthError("invalid_request")
        record, code = await service.approve(
            request.app.state.engine,
            actor,
            params.get("request_id", ""),
            params["approve"] == "yes",
        )
        values = {"iss": request.app.state.settings.base_url.rstrip("/")}
        if record["state"] is not None:
            values["state"] = record["state"]
        values.update({"code": code} if code else {"error": "access_denied"})
        redirect = (
            record["redirect_uri"]
            + ("&" if urlsplit(record["redirect_uri"]).query else "?")
            + urlencode(values)
        )
        return JSONResponse({"redirect": redirect}, headers=PRIVATE)
    except service.OAuthError as exc:
        return error_response(exc)


@router.post("/oauth/token")
async def exchange(request: Request):
    try:
        if request.headers.getlist("authorization"):
            raise service.OAuthError("invalid_client", "Only public clients supported")
        params = await bounded_form(request)
        if "client_secret" in params or "client_assertion" in params:
            raise service.OAuthError("invalid_client", "Only public clients supported")
        if params.get("grant_type") == "authorization_code":
            result = await service.exchange_code(
                request.app.state.engine, request.app.state.settings, params
            )
        elif params.get("grant_type") == "refresh_token":
            result = await service.refresh(
                request.app.state.engine, request.app.state.settings, params
            )
        else:
            raise service.OAuthError("unsupported_grant_type")
        return JSONResponse(result, headers=PRIVATE)
    except service.OAuthError as exc:
        return error_response(exc)
    except ValueError:
        return error_response(service.OAuthError("invalid_scope"))
