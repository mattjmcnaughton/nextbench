"""OAuth discovery, public registration, session-bound consent and token exchange."""

import html
from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from nextbench.dtos.auth import ClientRegistration
from nextbench.security import CONTENT_SCOPES, cookie_name, csrf_token, resolve_actor
from nextbench.services import oauth as service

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


@router.get("/oauth/consent")
async def consent(request: Request, request_id: str):
    actor = await resolve_actor(request, browser_only=True)
    record = await service.get_consent(request.app.state.engine, actor, request_id)
    settings = request.app.state.settings
    csrf = csrf_token(request.cookies[cookie_name(settings)], settings)
    warning = (
        " Local application: another program on this device could claim this callback."
        if urlsplit(record["redirect_uri"]).scheme == "http"
        else ""
    )
    page = f'''<!doctype html><html>
    <head><title>Connect to Nextbench</title></head><body>
    <h1>Connect {html.escape(record["client_name"])}</h1>
    <p>Callback: {html.escape(record["redirect_uri"])}{warning}</p>
    <p>Requested permissions: {html.escape(record["scope"])}</p>
    <p>Delete permits erasing content; import permits replacing your portfolio.</p>
    <form id="consent"><button name="approve" value="yes">Approve</button>
    <button name="approve" value="no">Deny</button></form>
    <div id="data" data-request="{html.escape(request_id, quote=True)}"
         data-csrf="{csrf}"></div>
    <script src="/oauth/consent.js"></script>
    </body></html>'''
    return HTMLResponse(
        page,
        headers={
            **PRIVATE,
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; connect-src 'self'; "
                "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
            ),
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/oauth/consent.js")
async def consent_script():
    # The native form is submitted with the same session-bound CSRF header as the SPA.
    return HTMLResponse(
        """document.getElementById('consent').addEventListener('submit', async e => {
e.preventDefault(); const d = document.getElementById('data').dataset;
const r = await fetch('/oauth/consent', {method:'POST', headers:{
'Content-Type':'application/x-www-form-urlencoded','X-CSRF-Token':d.csrf},
body:new URLSearchParams({request_id:d.request,approve:e.submitter.value})});
if(r.ok) location.assign((await r.json()).redirect);
else document.body.textContent='Consent rejected. Restart the connection.';
});""",
        media_type="text/javascript",
        headers=PRIVATE,
    )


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
