"""Nextbench's public-client OAuth server, separate from browser Auth0 OIDC."""

import asyncio
import hmac
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from fastapi import HTTPException

from nextbench.db import write_transaction
from nextbench.models import auth as m
from nextbench.repositories import auth as repo
from nextbench.security import canonical_scope, digest, now, revalidate_actor, token
from nextbench.services.browser_auth import pkce_challenge

ACCESS_TTL = 3_600_000
IDLE_TTL = 30 * 86_400_000
FAMILY_TTL = 90 * 86_400_000
MAX_METADATA_BYTES = 5120


class OAuthError(Exception):
    def __init__(self, error, description="Request rejected"):
        self.error, self.description = error, description
        super().__init__(description)


@dataclass(frozen=True)
class ClientMetadata:
    client_id: str
    client_name: str
    redirect_uris: tuple[str, ...]


def valid_redirect(uri):
    try:
        p = urlsplit(uri)
        _ = p.port
        return (
            0 < len(uri) <= 2048
            and not any(ord(c) <= 32 or ord(c) == 127 for c in uri)
            and "\\" not in uri
            and p.username is None
            and p.password is None
            and not p.fragment
            and bool(p.hostname)
            and (
                p.scheme == "https"
                or (p.scheme == "http" and p.hostname in {"localhost", "127.0.0.1"})
            )
        )
    except ValueError:
        return False


def redirect_allowed(client, uri):
    if not valid_redirect(uri):
        return False
    if uri in client.redirect_uris:
        return True
    asked = urlsplit(uri)
    if asked.scheme != "http" or asked.hostname not in {"localhost", "127.0.0.1"}:
        return False
    return any(
        (p := urlsplit(registered)).scheme == "http"
        and p.hostname == asked.hostname
        and p.path == asked.path
        and p.query == asked.query
        for registered in client.redirect_uris
    )


def is_client_id_url(value):
    try:
        p = urlsplit(value)
        _ = p.port
        return (
            len(value) <= 2048
            and p.scheme == "https"
            and bool(p.hostname)
            and p.path not in {"", "/"}
            and not p.fragment
            and p.username is None
            and p.password is None
            and "\\" not in value
            and not any(ord(c) <= 32 or ord(c) == 127 for c in value)
        )
    except ValueError:
        return False


async def _resolve(host, port):
    records = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    return [str(row[4][0]) for row in records]


class HttpMetadataFetcher:
    """Resolve once, reject any private address, pin IP and preserve TLS hostname."""

    def __init__(self, resolve=_resolve, transport=None):
        self.resolve, self.transport = resolve, transport

    async def fetch(self, url):
        if not is_client_id_url(url):
            raise OAuthError("invalid_client", "HTTPS metadata URL required")
        try:
            async with asyncio.timeout(5):
                parts = urlsplit(url)
                host, port = parts.hostname, parts.port or 443
                addresses = await self.resolve(host, port)
                if not addresses or not all(
                    ipaddress.ip_address(a).is_global for a in addresses
                ):
                    raise OAuthError("invalid_client", "Metadata host must be public")
                ip = ipaddress.ip_address(addresses[0])
                netloc = f"[{ip}]" if ip.version == 6 else str(ip)
                target = parts._replace(netloc=f"{netloc}:{port}").geturl()
                async with (
                    httpx.AsyncClient(
                        timeout=5,
                        follow_redirects=False,
                        trust_env=False,
                        transport=self.transport,
                    ) as client,
                    client.stream(
                        "GET",
                        target,
                        headers={
                            "Host": parts.netloc,
                            "Accept": "application/json",
                            "Accept-Encoding": "identity",
                        },
                        extensions={"sni_hostname": host},
                    ) as response,
                ):
                    if response.status_code != 200:
                        raise OAuthError("invalid_client", "Metadata fetch rejected")
                    if (
                        response.headers.get("content-encoding", "identity")
                        != "identity"
                    ):
                        raise OAuthError(
                            "invalid_client", "Compressed metadata rejected"
                        )
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=1024):
                        body.extend(chunk)
                        if len(body) > MAX_METADATA_BYTES:
                            raise OAuthError("invalid_client", "Metadata too large")
                doc = json.loads(body)
                if not isinstance(doc, dict):
                    raise ValueError("object required")
                return doc
        except (OSError, TimeoutError, httpx.HTTPError, ValueError) as exc:
            raise OAuthError("invalid_client", "Metadata unavailable") from exc


async def get_metadata_fetcher():
    """Dependency seam for a bounded fake without bypassing protocol validation."""
    return HttpMetadataFetcher()


def metadata_client(client_id, doc):
    uris = doc.get("redirect_uris")
    if (
        doc.get("client_id") != client_id
        or doc.get("token_endpoint_auth_method", "none") != "none"
        or not isinstance(uris, list)
        or not 1 <= len(uris) <= 10
        or not all(isinstance(uri, str) and valid_redirect(uri) for uri in uris)
    ):
        raise OAuthError("invalid_client", "Invalid public client metadata")
    name = doc.get("client_name", urlsplit(client_id).hostname)
    if not isinstance(name, str) or not name.strip():
        raise OAuthError("invalid_client", "Invalid client name")
    return ClientMetadata(client_id, name[:80], tuple(uris))


async def resolve_client(engine, client_id, fetcher):
    if is_client_id_url(client_id):
        return metadata_client(client_id, await fetcher.fetch(client_id))
    # No fall back from a failed metadata fetch to registry lookup.
    async with engine.connect() as connection:
        row = await repo.one(connection, m.oauth_clients, id=client_id)
    if not row or row["revoked_at"] is not None:
        raise OAuthError("invalid_client")
    return ClientMetadata(
        row["id"], row["client_name"], tuple(json.loads(row["redirect_uris"]))
    )


async def register_client(engine, data):
    redirect_json = json.dumps(data.redirect_uris, ensure_ascii=False)
    if (
        data.token_endpoint_auth_method != "none"
        or data.response_types != ["code"]
        or not set(data.grant_types) <= {"authorization_code", "refresh_token"}
        or "authorization_code" not in data.grant_types
        or not all(valid_redirect(uri) for uri in data.redirect_uris)
        or len(redirect_json) > 22000
    ):
        raise OAuthError("invalid_client_metadata")
    identifier = "nbc_" + token()
    async with write_transaction(engine) as connection:
        # Hard bounded registry: no unbounded attacker-controlled disk growth.
        if len(await repo.rows(connection, m.oauth_clients)) >= 1000:
            raise OAuthError("temporarily_unavailable", "Registration capacity reached")
        await repo.add(
            connection,
            m.oauth_clients,
            id=identifier,
            client_name=data.client_name,
            redirect_uris=redirect_json,
            created_at=now(),
        )
    # OAuth registration wire timestamps, unlike application metadata, use seconds.
    return {
        **data.model_dump(),
        "client_id": identifier,
        "client_id_issued_at": now() // 1000,
    }


async def begin_authorization(engine, settings, actor, client, params):
    if actor.kind != "browser":
        raise HTTPException(403, "Browser required")
    if not redirect_allowed(client, params.get("redirect_uri", "")):
        raise OAuthError("invalid_request", "Unregistered redirect URI")
    if (
        params.get("response_type") != "code"
        or params.get("code_challenge_method") != "S256"
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", params.get("code_challenge", ""))
        or params.get("resource") != settings.base_url.rstrip("/") + "/mcp"
    ):
        raise OAuthError(
            "invalid_request", "Code, S256 and exact MCP resource required"
        )
    try:
        scope = canonical_scope(params.get("scope", "portfolio:read"), oauth=True)
    except ValueError as exc:
        raise OAuthError("invalid_scope") from exc
    if len(params.get("state", "")) > 1024:
        raise OAuthError("invalid_request", "State too large")
    identifier, current = token(), now()
    async with write_transaction(engine) as connection:
        await revalidate_actor(connection, actor)
        requests = await repo.rows(
            connection, m.oauth_requests, session_id=actor.credential_id
        )
        for row in requests:
            if row["expires_at"] <= current:
                await repo.remove(connection, m.oauth_requests, row["id"])
        if sum(r["expires_at"] > current for r in requests) >= 20:
            raise OAuthError("temporarily_unavailable", "Too many pending requests")
        await repo.add(
            connection,
            m.oauth_requests,
            id=identifier,
            session_id=actor.credential_id,
            portfolio_id=actor.portfolio_id,
            client_id=client.client_id,
            client_name=client.client_name,
            redirect_uri=params["redirect_uri"],
            state=params.get("state"),
            resource=params["resource"],
            scope=scope,
            code_challenge=params["code_challenge"],
            created_at=current,
            expires_at=current + 600_000,
        )
    return identifier


async def consent_request(connection, actor, identifier):
    await revalidate_actor(connection, actor)
    row = await repo.one(
        connection,
        m.oauth_requests,
        id=identifier,
        session_id=actor.credential_id,
        portfolio_id=actor.portfolio_id,
    )
    if not row or row["expires_at"] <= now() or row["consumed_at"] is not None:
        raise HTTPException(404, "Consent request expired or invalid")
    return row


async def get_consent(engine, actor, identifier):
    async with engine.connect() as connection:
        return await consent_request(connection, actor, identifier)


async def approve(engine, actor, identifier, approved):
    current, raw = now(), token()
    async with write_transaction(engine) as connection:
        row = await consent_request(connection, actor, identifier)
        if actor.kind != "browser":
            raise HTTPException(403, "Browser required")
        codes = await repo.rows(connection, m.oauth_codes, user_id=actor.user_id)
        if sum(c["created_at"] > current - 3_600_000 for c in codes) >= 10:
            raise OAuthError("temporarily_unavailable", "Too many approvals")
        await repo.change(connection, m.oauth_requests, identifier, consumed_at=current)
        if approved:
            fields = {
                key: row[key]
                for key in (
                    "portfolio_id",
                    "client_id",
                    "client_name",
                    "redirect_uri",
                    "resource",
                    "scope",
                    "code_challenge",
                )
            }
            await repo.add(
                connection,
                m.oauth_codes,
                id=str(uuid4()),
                user_id=actor.user_id,
                code_digest=digest(raw),
                created_at=current,
                expires_at=current + 60_000,
                **fields,
            )
    return row, raw if approved else None


def valid_verifier(verifier, challenge):
    return bool(
        re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
    ) and hmac.compare_digest(pkce_challenge(verifier), challenge)


async def issue_tokens(connection, grant, *, identifier=None):
    current, access = now(), "nba_" + token()
    absolute = grant["absolute_expires_at"] if identifier else current + FAMILY_TTL
    refresh = "nbr_" + token() if "offline_access" in grant["scope"].split() else None
    values = dict(
        access_digest=digest(access),
        access_expires_at=min(current + ACCESS_TTL, absolute),
        refresh_expires_at=min(current + IDLE_TTL, absolute) if refresh else None,
        updated_at=current,
    )
    if identifier:
        await repo.change(connection, m.oauth_connections, identifier, **values)
    else:
        identifier = str(uuid4())
        fields = {
            key: grant[key]
            for key in (
                "user_id",
                "portfolio_id",
                "client_id",
                "client_name",
                "resource",
                "scope",
            )
        }
        await repo.add(
            connection,
            m.oauth_connections,
            id=identifier,
            created_at=current,
            absolute_expires_at=absolute,
            **fields,
            **values,
        )
    if refresh:
        await repo.add(
            connection,
            m.oauth_refresh_tokens,
            id=str(uuid4()),
            connection_id=identifier,
            token_digest=digest(refresh),
            issued_at=current,
            expires_at=values["refresh_expires_at"],
        )
    result = {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": (values["access_expires_at"] - current) // 1000,
        "scope": grant["scope"],
    }
    if refresh:
        result["refresh_token"] = refresh
    return identifier, result


async def exchange_code(engine, settings, params):
    """Consume, create, and link under one writer lock; commit replay revocation."""
    result = None
    async with write_transaction(engine) as connection:
        grant = await repo.one(
            connection, m.oauth_codes, code_digest=digest(params.get("code", ""))
        )
        if grant and grant["used_at"] is not None:
            if grant["connection_id"]:
                await repo.change(
                    connection,
                    m.oauth_connections,
                    grant["connection_id"],
                    revoked_at=now(),
                )
        elif (
            grant
            and grant["expires_at"] > now()
            and (
                params.get("client_id") == grant["client_id"]
                and params.get("redirect_uri") == grant["redirect_uri"]
                and params.get("resource")
                == grant["resource"]
                == settings.base_url.rstrip("/") + "/mcp"
                and valid_verifier(
                    params.get("code_verifier", ""), grant["code_challenge"]
                )
                and await repo.live_owner(
                    connection, grant["user_id"], grant["portfolio_id"]
                )
            )
        ):
            identifier, result = await issue_tokens(connection, grant)
            await repo.change(
                connection,
                m.oauth_codes,
                grant["id"],
                used_at=now(),
                connection_id=identifier,
            )
    if result is None:
        raise OAuthError("invalid_grant")
    return result


async def refresh(engine, settings, params):
    result = None
    async with write_transaction(engine) as connection:
        history = await repo.one(
            connection,
            m.oauth_refresh_tokens,
            token_digest=digest(params.get("refresh_token", "")),
        )
        grant = (
            await repo.one(connection, m.oauth_connections, id=history["connection_id"])
            if history
            else None
        )
        if grant and history["used_at"] is not None:
            # Every historical digest remains, including the oldest of many rotations.
            await repo.change(
                connection, m.oauth_connections, grant["id"], revoked_at=now()
            )
        elif (
            grant
            and grant["revoked_at"] is None
            and history["expires_at"] > now()
            and grant["absolute_expires_at"] > now()
            and grant["refresh_expires_at"] > now()
            and params.get("client_id") == grant["client_id"]
            and params.get("resource")
            == grant["resource"]
            == settings.base_url.rstrip("/") + "/mcp"
            and (
                "scope" not in params
                or canonical_scope(params["scope"], oauth=True) == grant["scope"]
            )
            and await repo.live_owner(
                connection, grant["user_id"], grant["portfolio_id"]
            )
        ):
            await repo.change(
                connection, m.oauth_refresh_tokens, history["id"], used_at=now()
            )
            _, result = await issue_tokens(connection, grant, identifier=grant["id"])
    if result is None:
        raise OAuthError("invalid_grant")
    return result
