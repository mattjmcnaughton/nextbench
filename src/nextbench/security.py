"""Credential resolution with explicit bearer precedence and live ownership checks."""

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request

from nextbench.models import auth as m
from nextbench.repositories import auth as repo

CONTENT_SCOPES = frozenset(
    {"portfolio:read", "portfolio:write", "portfolio:delete", "portfolio:import"}
)


def now():
    """UTC epoch milliseconds for persisted application timestamps."""
    return time.time_ns() // 1_000_000


def token():
    return secrets.token_urlsafe(32)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def parse_scopes(value: str, *, oauth=False):
    scopes = frozenset(value.split())
    allowed = CONTENT_SCOPES | ({"offline_access"} if oauth else set())
    if not scopes or not scopes <= allowed or not scopes & CONTENT_SCOPES:
        raise ValueError("Unsupported scope")
    if "portfolio:delete" in scopes and "portfolio:write" not in scopes:
        raise ValueError("Delete requires write")
    if "portfolio:import" in scopes and not scopes >= CONTENT_SCOPES:
        raise ValueError("Import requires read, write and delete")
    return scopes


def canonical_scope(value, *, oauth=False):
    return " ".join(sorted(parse_scopes(value, oauth=oauth)))


@dataclass(frozen=True)
class Actor:
    user_id: str
    portfolio_id: str
    kind: str
    credential_id: str
    scopes: frozenset[str]


def cookie_name(settings, *, binding=False):
    prefix = "__Host-" if settings.base_url.startswith("https://") else ""
    return prefix + ("nextbench_login" if binding else "nextbench_session")


def csrf_token(raw_session, settings):
    return hmac.new(
        settings.csrf_secret.get_secret_value().encode(),
        raw_session.encode(),
        hashlib.sha256,
    ).hexdigest()


def check_origin(request):
    if request.headers.getlist("origin") != [
        request.app.state.settings.base_url.rstrip("/")
    ]:
        raise HTTPException(403, "Untrusted origin")


def check_csrf(request, supplied=None):
    check_origin(request)
    settings = request.app.state.settings
    raw = request.cookies.get(cookie_name(settings), "")
    value = (
        supplied if supplied is not None else request.headers.get("x-csrf-token", "")
    )
    if not raw or not hmac.compare_digest(
        value.encode(), csrf_token(raw, settings).encode()
    ):
        raise HTTPException(403, "Invalid CSRF token")


def unauthorized(request):
    headers = {}
    if request.url.path.rstrip("/") == "/mcp":
        metadata = (
            request.app.state.settings.base_url.rstrip("/")
            + "/.well-known/oauth-protected-resource/mcp"
        )
        headers["WWW-Authenticate"] = (
            f'Bearer resource_metadata="{metadata}", scope="portfolio:read"'
        )
    return HTTPException(401, "Invalid or missing credential", headers=headers)


async def revalidate_actor(connection, actor, required_scope="portfolio:read"):
    """Services call this again inside the transaction that changes content."""
    if not await repo.live_owner(connection, actor.user_id, actor.portfolio_id):
        raise HTTPException(401, "Account or ownership is no longer active")
    table = {
        "browser": m.browser_sessions,
        "api_key": m.api_keys,
        "mcp_oauth": m.oauth_connections,
    }.get(actor.kind)
    row = (
        await repo.one(connection, table, id=actor.credential_id)
        if table is not None
        else None
    )
    current = now()
    if not row or row["user_id"] != actor.user_id or row["revoked_at"] is not None:
        raise HTTPException(401, "Credential revoked")
    expiry = (
        row["access_expires_at"] if actor.kind == "mcp_oauth" else row["expires_at"]
    )
    if expiry is not None and expiry <= current:
        raise HTTPException(401, "Credential expired")
    if actor.kind == "mcp_oauth" and row["absolute_expires_at"] <= current:
        raise HTTPException(401, "Credential expired")
    if actor.kind != "browser" and row["portfolio_id"] != actor.portfolio_id:
        raise HTTPException(401, "Credential ownership changed")
    scopes = (
        CONTENT_SCOPES
        if actor.kind == "browser"
        else parse_scopes(row["scope"], oauth=True)
    )
    if not actor.scopes <= scopes:
        raise HTTPException(403, "insufficient_scope")
    if required_scope and (
        required_scope not in scopes or required_scope not in actor.scopes
    ):
        raise HTTPException(403, "insufficient_scope")
    return actor


async def validate_actor(connection, actor):
    """Revalidate authority on a caller-owned transaction without opening another."""
    return await revalidate_actor(connection, actor, required_scope=None)


async def resolve_actor(
    request: Request, required_scope="portfolio:read", browser_only=False
) -> Actor:
    engine, settings = request.app.state.engine, request.app.state.settings
    auth = request.headers.getlist("authorization")
    async with engine.connect() as connection:
        if auth:
            parts = auth[0].split()
            if (
                len(auth) != 1
                or len(parts) != 2
                or parts[0].lower() != "bearer"
                or browser_only
            ):
                raise unauthorized(request)
            row = await repo.one(connection, m.api_keys, token_digest=digest(parts[1]))
            kind = "api_key"
            if row is None:
                row = await repo.one(
                    connection, m.oauth_connections, access_digest=digest(parts[1])
                )
                kind = "mcp_oauth"
                if row is not None and (
                    request.url.path.rstrip("/") != "/mcp"
                    or row["resource"] != settings.base_url.rstrip("/") + "/mcp"
                ):
                    raise unauthorized(request)
            if row is None:
                raise unauthorized(request)
            actor = Actor(
                row["user_id"],
                row["portfolio_id"],
                kind,
                row["id"],
                parse_scopes(row["scope"], oauth=True),
            )
        else:
            raw = request.cookies.get(cookie_name(settings), "")
            row = (
                await repo.one(connection, m.browser_sessions, token_digest=digest(raw))
                if raw
                else None
            )
            owner = await repo.live_owner(connection, row["user_id"]) if row else None
            if row is None or not owner:
                raise unauthorized(request)
            actor = Actor(
                row["user_id"], owner[1]["id"], "browser", row["id"], CONTENT_SCOPES
            )
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                check_csrf(request)
        try:
            return await revalidate_actor(connection, actor, required_scope)
        except HTTPException as exc:
            if exc.status_code == 401:
                raise unauthorized(request) from exc
            raise
