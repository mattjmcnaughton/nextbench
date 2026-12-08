"""Browser OIDC admission, opaque sessions, and browser-only credentials."""

import base64
import hashlib
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx
import jwt
from fastapi import HTTPException
from sqlalchemy import func, select

from nextbench.db import write_transaction
from nextbench.models import auth as m
from nextbench.models.portfolio import portfolios, users
from nextbench.repositories import auth as repo
from nextbench.security import digest, now, revalidate_actor, token

# The callback sends a person refused here back to the homepage to request access.
NOT_ADMITTED = "Identity not admitted"


def pkce_challenge(verifier):
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )


def oidc_http_client():
    """Bounded provider HTTP transport; tests supply an in-process OIDC provider."""
    return httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False)


async def oidc_document(settings):
    if not settings.auth0_issuer.startswith("https://") or not settings.auth0_client_id:
        raise HTTPException(503, "Sign-in is not configured")
    try:
        async with oidc_http_client() as client:
            response = await client.get(
                settings.auth0_issuer.rstrip("/") + "/.well-known/openid-configuration"
            )
            response.raise_for_status()
            doc = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Identity provider unavailable") from exc
    if (
        not isinstance(doc, dict)
        or doc.get("issuer") != settings.auth0_issuer
        or any(
            not isinstance(doc.get(key), str) or not doc[key].startswith("https://")
            for key in ("authorization_endpoint", "token_endpoint", "jwks_uri")
        )
    ):
        raise HTTPException(503, "Invalid identity provider configuration")
    return doc


async def begin_login(engine, settings, return_path="/"):
    try:
        parts = urlsplit(return_path)
    except ValueError as exc:
        raise HTTPException(400, "Invalid return path") from exc
    if (
        len(return_path) > 8192
        or parts.scheme
        or parts.netloc
        or parts.fragment
        or parts.path not in {"/", "/oauth/authorize"}
        or any(ord(c) <= 32 or ord(c) == 127 for c in return_path)
        or "\\" in return_path
    ):
        raise HTTPException(400, "Invalid return path")
    doc = await oidc_document(settings)
    state, binding, nonce, verifier = (token() for _ in range(4))
    async with write_transaction(engine) as connection:
        await repo.purge_expired(connection, m.login_transactions, now())
        if len(await repo.rows(connection, m.login_transactions)) >= 1000:
            raise HTTPException(503, "Sign-in capacity reached; try later")
        await repo.add(
            connection,
            m.login_transactions,
            id=str(uuid4()),
            state_digest=digest(state),
            binding_digest=digest(binding),
            nonce=nonce,
            pkce_verifier=verifier,
            return_path=return_path,
            created_at=now(),
            expires_at=now() + 600_000,
        )
    url = (
        doc["authorization_endpoint"]
        + "?"
        + urlencode(
            {
                "client_id": settings.auth0_client_id,
                "response_type": "code",
                "redirect_uri": settings.base_url.rstrip("/") + "/auth/callback",
                "scope": "openid email profile",
                "state": state,
                "nonce": nonce,
                "code_challenge": pkce_challenge(verifier),
                "code_challenge_method": "S256",
            }
        )
    )
    return url, binding


async def finish_login(engine, settings, state, binding, code):
    async with write_transaction(engine) as connection:
        transaction = await repo.one(
            connection,
            m.login_transactions,
            state_digest=digest(state),
            binding_digest=digest(binding),
        )
        if transaction:
            await repo.remove(connection, m.login_transactions, transaction["id"])
    if not transaction or transaction["expires_at"] <= now():
        raise HTTPException(401, "Invalid login transaction")
    try:
        doc = await oidc_document(settings)
        async with oidc_http_client() as client:
            response = await client.post(
                doc["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": settings.auth0_client_id,
                    "client_secret": settings.auth0_client_secret.get_secret_value(),
                    "redirect_uri": settings.base_url.rstrip("/") + "/auth/callback",
                    "code_verifier": transaction["pkce_verifier"],
                },
            )
            response.raise_for_status()
            id_token = response.json()["id_token"]
            jwks = await client.get(doc["jwks_uri"])
            jwks.raise_for_status()
        header = jwt.get_unverified_header(id_token)
        keys = jwt.PyJWKSet.from_dict(jwks.json()).keys
        key = next(
            k.key
            for k in keys
            if k.key_id == header.get("kid") and k.algorithm_name == "RS256"
        )
        claims = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=settings.auth0_client_id,
            issuer=settings.auth0_issuer,
            options={"require": ["exp", "iat", "sub", "iss", "aud", "nonce"]},
        )
        if claims["nonce"] != transaction["nonce"]:
            raise ValueError("nonce")
        if (
            isinstance(claims["aud"], list)
            and len(claims["aud"]) > 1
            and claims.get("azp") != settings.auth0_client_id
        ):
            raise ValueError("authorized party")
    except (
        httpx.HTTPError,
        jwt.PyJWTError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        StopIteration,
    ) as exc:
        raise HTTPException(401, "Identity provider verification failed") from exc
    raw = await admit_identity(engine, settings, claims)
    return raw, transaction["return_path"]


async def admit_identity(engine, settings, claims, *, demo=False):
    """Allowlist BEFORE provisioning; identity is issuer+subject, never email."""
    if demo:
        if not settings.demo_mode or settings.environment not in {"local", "test"}:
            raise HTTPException(404, "Not found")
        claims = {
            "iss": "nextbench:demo",
            "sub": "demo",
            "email": "demo@example.test",
            "name": "Demo",
        }
    elif (
        claims.get("iss") != settings.auth0_issuer
        or claims.get("email_verified") is not True
        or not isinstance(claims.get("email"), str)
        # Email case never matters: compare both sides casefolded.
        or claims["email"].strip().casefold()
        not in {
            e.strip().casefold()
            for e in settings.allowed_emails.split(",")
            if e.strip()
        }
    ):
        raise HTTPException(403, NOT_ADMITTED)
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise HTTPException(403, NOT_ADMITTED)
    raw, current = token(), now()
    async with write_transaction(engine) as connection:
        user = await repo.one(
            connection, users, issuer=claims["iss"], subject=claims["sub"]
        )
        uid = user["id"] if user else str(uuid4())
        if user and user["disabled_at"] is not None:
            raise HTTPException(403, "Account disabled")
        presentation = {
            "email": claims.get("email"),
            "display_name": claims.get("name"),
            "updated_at": current,
        }
        if user:
            await repo.change(connection, users, uid, **presentation)
        else:
            await repo.add(
                connection,
                users,
                id=uid,
                issuer=claims["iss"],
                subject=claims["sub"],
                created_at=current,
                **presentation,
            )
        if not await repo.one(connection, portfolios, owner_user_id=uid):
            await repo.add(
                connection,
                portfolios,
                id=str(uuid4()),
                owner_user_id=uid,
                created_at=current,
                updated_at=current,
            )
        await repo.add(
            connection,
            m.browser_sessions,
            id=str(uuid4()),
            user_id=uid,
            token_digest=digest(raw),
            created_at=current,
            expires_at=current + 43_200_000,
        )
    return raw


async def account(engine, actor):
    if actor.kind != "browser":
        raise HTTPException(403, "Browser required")
    async with engine.connect() as connection:
        await revalidate_actor(connection, actor)
        user = await repo.one(connection, users, id=actor.user_id)
        return {k: user[k] for k in ("id", "display_name", "email")}


KEY_FIELDS = ("id", "name", "scope", "created_at", "expires_at", "revoked_at")
CONNECTION_FIELDS = (
    "id",
    "client_id",
    "client_name",
    "scope",
    "created_at",
    "access_expires_at",
    "refresh_expires_at",
    "absolute_expires_at",
    "revoked_at",
)


async def list_credentials(engine, actor, *, connections=False):
    if actor.kind != "browser":
        raise HTTPException(403, "Browser required")
    async with engine.connect() as connection:
        await revalidate_actor(connection, actor)
        table, fields = (
            (m.oauth_connections, CONNECTION_FIELDS)
            if connections
            else (m.api_keys, KEY_FIELDS)
        )
        records = await repo.rows(
            connection, table, user_id=actor.user_id, portfolio_id=actor.portfolio_id
        )
        return [{k: row[k] for k in fields} for row in records]


async def create_key(engine, actor, data):
    raw, identifier, current = "nbk_" + token(), str(uuid4()), now()
    record = dict(
        id=identifier,
        user_id=actor.user_id,
        portfolio_id=actor.portfolio_id,
        name=data.name,
        scope=data.scope,
        token_digest=digest(raw),
        created_at=current,
        expires_at=current + data.expires_in_days * 86_400_000
        if data.expires_in_days
        else None,
        revoked_at=None,
    )
    async with write_transaction(engine) as connection:
        await revalidate_actor(connection, actor)
        if actor.kind != "browser":
            raise HTTPException(403, "Browser required")
        await repo.add(connection, m.api_keys, **record)
    return {**{k: record[k] for k in KEY_FIELDS}, "token": raw}


async def manage_credential(engine, actor, identifier, *, connections=False, name=None):
    table = m.oauth_connections if connections else m.api_keys
    async with write_transaction(engine) as connection:
        await revalidate_actor(connection, actor)
        if actor.kind != "browser":
            raise HTTPException(403, "Browser required")
        row = await repo.one(
            connection,
            table,
            id=identifier,
            user_id=actor.user_id,
            portfolio_id=actor.portfolio_id,
        )
        if not row:
            raise HTTPException(404, "Not found")
        await repo.change(
            connection,
            table,
            identifier,
            **({"name": name} if name is not None else {"revoked_at": now()}),
        )


async def logout(engine, actor):
    if actor.kind != "browser":
        raise HTTPException(403, "Browser required")
    async with write_transaction(engine) as connection:
        await revalidate_actor(connection, actor)
        await repo.change(
            connection, m.browser_sessions, actor.credential_id, revoked_at=now()
        )


async def request_access(engine, settings, email):
    """Keep one row per email. The answer never says whether it was already
    requested or admitted, and the email is never logged."""
    current = now()
    async with write_transaction(engine) as connection:
        recent = await connection.scalar(
            select(func.count()).where(
                m.access_requests.c.created_at > current - 3_600_000
            )
        )
        if recent >= settings.access_requests_per_hour:
            raise HTTPException(429, "Too many requests right now. Try again later.")
        if not await repo.one(connection, m.access_requests, email=email):
            await repo.add(
                connection,
                m.access_requests,
                id=str(uuid4()),
                email=email,
                created_at=current,
            )


async def list_access_requests(engine):
    async with engine.connect() as connection:
        result = await connection.execute(
            select(m.access_requests.c.email, m.access_requests.c.created_at).order_by(
                m.access_requests.c.created_at, m.access_requests.c.email
            )
        )
        return result.all()
