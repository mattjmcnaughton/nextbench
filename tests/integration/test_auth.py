"""Authentication against the public app with a real database."""

import asyncio
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException, Request
from jwt.algorithms import RSAAlgorithm

from nextbench.app import create_app
from nextbench.config import Settings
from nextbench.db import write_transaction
from nextbench.models import auth as m
from nextbench.models.portfolio import portfolios, projects, users
from nextbench.repositories import auth as repo
from nextbench.security import cookie_name, digest, now, resolve_actor, validate_actor
from nextbench.services import browser_auth


@pytest_asyncio.fixture
async def auth_app(database_url):
    settings = Settings(
        environment="test",
        demo_mode=True,
        base_url="http://testserver",
        database_url=database_url,
        csrf_secret="test-csrf-secret",
        auth0_issuer="https://id.example/",
        auth0_client_id="nextbench",
        allowed_emails="person@example.test",
    )
    app = create_app(settings=settings)

    @app.get("/auth-test/read")
    async def read(request: Request):
        actor = await resolve_actor(request)
        return {"user": actor.user_id, "kind": actor.kind}

    # Appending after the production SPA fallback would test the SPA, not auth.
    app.router.routes.insert(0, app.router.routes.pop())

    @app.post("/auth-test/write")
    async def write(request: Request):
        actor = await resolve_actor(request, required_scope="portfolio:write")
        async with write_transaction(app.state.engine) as connection:
            await validate_actor(connection, actor)
        return {"ok": True}

    app.router.routes.insert(0, app.router.routes.pop())
    started, stop = asyncio.Event(), asyncio.Event()

    async def run_lifespan():
        # pytest-asyncio may enter/exit async fixtures in different tasks;
        # AnyIO's MCP cancel scope must stay in one task.
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()

    lifespan = asyncio.create_task(run_lifespan())
    await started.wait()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=settings.base_url,
            follow_redirects=False,
        ) as client:
            yield app, client
    finally:
        stop.set()
        await lifespan


async def demo_login(client):
    response = await client.post("/auth/demo", headers={"Origin": "http://testserver"})
    assert response.status_code == 200, response.text
    me = await client.get("/api/me")
    assert me.status_code == 200, me.text
    return {"Origin": "http://testserver", "X-CSRF-Token": me.json()["csrf_token"]}


async def new_key(client, headers, scope="portfolio:read"):
    result = await client.post(
        "/api/keys",
        headers=headers,
        json={"name": "Test key", "scope": scope, "expires_in_days": None},
    )
    assert result.status_code == 201, result.text
    return result.json()


async def test_demo_sessions_keys_csrf_logout(auth_app):
    app, client = auth_app
    assert (await client.post("/auth/demo")).status_code == 403
    headers = await demo_login(client)
    raw_cookie = client.cookies[cookie_name(app.state.settings)]
    async with app.state.engine.connect() as connection:
        session = await repo.one(
            connection, m.browser_sessions, token_digest=digest(raw_cookie)
        )
        assert session and raw_cookie not in str(dict(session))
        assert len(await repo.rows(connection, portfolios)) == 1
        assert await repo.rows(connection, projects) == []
    assert (
        await client.post("/api/keys", json={"name": "X", "scope": "portfolio:read"})
    ).status_code == 403
    key = await new_key(client, headers)
    assert (await client.get("/api/keys")).json()["keys"] == [
        {k: v for k, v in key.items() if k != "token"}
    ]
    bearer = {"Authorization": "Bearer " + key["token"]}
    assert (await client.get("/auth-test/read", headers=bearer)).status_code == 200
    assert (await client.post("/auth-test/write", headers=bearer)).status_code == 403
    assert (await client.get("/api/keys", headers=bearer)).status_code == 401
    assert (
        await client.patch(
            "/api/keys/" + key["id"], headers=headers, json={"name": "Renamed"}
        )
    ).status_code == 200
    wrong_origin = {**headers, "Origin": "http://evil.example"}
    assert (
        await client.delete("/api/keys/" + key["id"], headers=wrong_origin)
    ).status_code == 403
    assert (
        await client.delete("/api/keys/" + key["id"], headers=headers)
    ).status_code == 204
    assert (await client.get("/auth-test/read", headers=bearer)).status_code == 401
    assert (await client.post("/auth/logout", headers=headers)).status_code == 200
    client.cookies.set(cookie_name(app.state.settings), raw_cookie)
    assert (await client.get("/api/me")).status_code == 401


@pytest.mark.parametrize(
    "authorization", ["", "Bearer", "Basic abc", "Bearer bad", "Bearer a b"]
)
async def test_explicit_bad_bearer_never_falls_back(auth_app, authorization):
    _, client = auth_app
    await demo_login(client)
    assert (
        await client.get("/auth-test/read", headers={"Authorization": authorization})
    ).status_code == 401
    response = await client.post("/mcp", headers={"Authorization": authorization})
    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["www-authenticate"]


async def test_duplicate_bearer_and_disabled_user(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    key = await new_key(client, headers, "portfolio:write")
    auth = {"Authorization": "Bearer " + key["token"]}
    assert (await client.post("/auth-test/write", headers=auth)).status_code == 200
    assert (
        await client.get(
            "/auth-test/read",
            headers=[("Authorization", "Bearer bad"), ("Authorization", "Bearer bad")],
        )
    ).status_code == 401
    uid = (await client.get("/api/me")).json()["user"]["id"]
    async with write_transaction(app.state.engine) as connection:
        await repo.change(connection, users, uid, disabled_at=now())
    assert (await client.post("/auth-test/write", headers=auth)).status_code == 401
    assert (await client.get("/api/me")).status_code == 401


@pytest.mark.parametrize(
    "scope",
    ["offline_access", "admin", "portfolio:delete", "portfolio:read portfolio:import"],
)
async def test_key_scope_restrictions(auth_app, scope):
    _, client = auth_app
    headers = await demo_login(client)
    assert (
        await client.post(
            "/api/keys", headers=headers, json={"name": "X", "scope": scope}
        )
    ).status_code == 422


async def test_identity_admission_and_concurrent_provisioning(auth_app):
    app, _ = auth_app
    settings, engine = app.state.settings, app.state.engine
    claims = {
        "iss": settings.auth0_issuer,
        "sub": "subject-one",
        "email": "person@example.test",
        "email_verified": True,
    }
    for invalid in (
        {**claims, "email_verified": False},
        {**claims, "email": "other@test"},
        {**claims, "iss": "https://evil/"},
    ):
        with pytest.raises(HTTPException) as exc:
            await browser_auth.admit_identity(engine, settings, invalid)
        assert exc.value.status_code == 403
    async with engine.connect() as connection:
        assert await repo.rows(connection, users) == []
    await asyncio.gather(
        *(browser_auth.admit_identity(engine, settings, claims) for _ in range(2))
    )
    # Email case never matters, on either side of the allowlist.
    await browser_auth.admit_identity(
        engine,
        settings,
        {**claims, "sub": "subject-two", "email": "Person@Example.TEST"},
    )
    async with engine.connect() as connection:
        assert len(await repo.rows(connection, users)) == 2
        assert len(await repo.rows(connection, portfolios)) == 2


class OIDCProvider:
    """Real RSA signed ID tokens over a deterministic provider HTTP transport."""

    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claims = {}
        self.challenge = ""
        self.token_requests = 0

    def handle(self, request):
        issuer = "https://id.example/"
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": issuer,
                    "authorization_endpoint": issuer + "authorize",
                    "token_endpoint": issuer + "token",
                    "jwks_uri": issuer + "jwks",
                },
            )
        if request.url.path == "/jwks":
            jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
            return httpx.Response(
                200, json={"keys": [{**jwk, "kid": "test", "alg": "RS256"}]}
            )
        if request.url.path == "/token":
            self.token_requests += 1
            data = parse_qs(request.content.decode())
            assert (
                browser_auth.pkce_challenge(data["code_verifier"][0]) == self.challenge
            )
            assert data["redirect_uri"] == ["http://testserver/auth/callback"]
            claims = {
                "iss": issuer,
                "aud": "nextbench",
                "sub": "oidc-subject",
                "email": "person@example.test",
                "email_verified": True,
                "iat": now() // 1000,
                "exp": now() // 1000 + 300,
                **self.claims,
            }
            return httpx.Response(
                200,
                json={
                    "id_token": jwt.encode(
                        claims, self.key, algorithm="RS256", headers={"kid": "test"}
                    )
                },
            )
        return httpx.Response(404)


@pytest.mark.parametrize(
    "bad_claim", [None, "nonce", "aud", "iss", "exp", "email_verified"]
)
async def test_oidc_callback_verifies_claims_and_consumes_once(
    auth_app, monkeypatch, bad_claim
):
    app, client = auth_app
    provider = OIDCProvider()
    monkeypatch.setattr(
        browser_auth,
        "oidc_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(provider.handle)),
    )
    login = await client.get(
        "/auth/login", params={"return_to": "/oauth/authorize?state=original"}
    )
    assert login.status_code == 302
    params = parse_qs(urlsplit(login.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    provider.challenge = params["code_challenge"][0]
    provider.claims["nonce"] = params["nonce"][0]
    if bad_claim:
        provider.claims[bad_claim] = {
            "nonce": "bad",
            "aud": "other",
            "iss": "https://evil/",
            "exp": now() // 1000 - 10,
            "email_verified": False,
        }[bad_claim]
    callback = {"state": params["state"][0], "code": "provider-code"}
    assert (
        await client.get("/auth/callback", params={**callback, "state": "bad"})
    ).status_code == 401
    response = await client.get("/auth/callback", params=callback)
    assert response.status_code == (
        303 if bad_claim in {None, "email_verified"} else 401
    )
    if bad_claim is None:
        assert response.headers["location"] == "/oauth/authorize?state=original"
        assert (await client.get("/api/me")).status_code == 200
    else:
        if bad_claim == "email_verified":
            # A person who is not admitted is offered the access request form.
            assert response.headers["location"] == "/?refused=not_invited"
            assert (await client.get("/api/me")).status_code == 401
        async with app.state.engine.connect() as connection:
            assert await repo.rows(connection, users) == []
    assert (await client.get("/auth/callback", params=callback)).status_code == 401
    assert provider.token_requests == 1


async def test_access_requests_store_each_email_once_without_sign_in(auth_app):
    app, client = auth_app
    origin = {"Origin": "http://testserver"}

    async def ask(body, headers=origin):
        return await client.post("/api/access-requests", json=body, headers=headers)

    async def stored():
        async with app.state.engine.connect() as connection:
            return sorted(
                r["email"] for r in await repo.rows(connection, m.access_requests)
            )

    # Trimmed, lowercased, kept once; the answer is the same either way.
    first = await ask({"email": "  Visitor@Example.TEST "})
    assert first.status_code == 202 and first.json() == {"requested": True}
    # An admitted email gets the same answer, so the form reveals nothing.
    for email in ("visitor@example.test", "person@example.test"):
        again = await ask({"email": email})
        assert again.status_code == 202 and again.json() == first.json()
    assert await stored() == ["person@example.test", "visitor@example.test"]

    # The hidden field traps bots: same answer, nothing stored.
    trapped = await ask({"email": "bot@example.test", "website": "spam"})
    assert trapped.status_code == 202 and trapped.json() == first.json()
    for bad in ("no-at-sign", "two@@x.test", ""):
        assert (await ask({"email": bad})).status_code == 422
    assert (await ask({"email": "x@example.test", "name": "x"})).status_code == 422
    # Cross-site posts are refused.
    assert (await ask({"email": "x@example.test"}, {})).status_code == 403
    assert (
        await ask({"email": "x@example.test"}, {"Origin": "https://evil.test"})
    ).status_code == 403
    assert await stored() == ["person@example.test", "visitor@example.test"]

    # The per-address limit (10 a minute) applies to this one public write.
    assert (await ask({"email": "x@example.test"})).status_code == 429

    # Past the hourly cap across all visitors, a new email from another address
    # is refused too; a request is never an admission.
    app.state.settings.access_requests_per_hour = 2
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("192.0.2.7", 4000)),
        base_url="http://testserver",
    ) as other:
        over = await other.post(
            "/api/access-requests", json={"email": "late@example.test"}, headers=origin
        )
    assert over.status_code == 429
    assert over.json()["detail"].startswith("Too many requests right now")
    assert await stored() == ["person@example.test", "visitor@example.test"]
    async with app.state.engine.connect() as connection:
        assert await repo.rows(connection, users) == []


async def test_ms_expiry_ownership_and_session_bound_csrf(auth_app, monkeypatch):
    app, client = auth_app
    headers = await demo_login(client)
    before = now()
    response = await client.post(
        "/api/keys",
        headers=headers,
        json={
            "name": "Expires",
            "scope": "portfolio:read",
            "expires_in_days": 1,
        },
    )
    key = response.json()
    assert before <= key["created_at"] <= now()
    assert key["expires_at"] - key["created_at"] == 86_400_000
    raw = client.cookies[cookie_name(app.state.settings)]
    await demo_login(client)
    assert (await client.post("/auth/logout", headers=headers)).status_code == 403
    async with write_transaction(app.state.engine) as connection:
        session = await repo.one(
            connection, m.browser_sessions, token_digest=digest(raw)
        )
        actor = await repo.live_owner(connection, session["user_id"])
        owner_id, portfolio_id = actor[0]["id"], actor[1]["id"]
        await repo.add(
            connection,
            users,
            id="new-owner",
            issuer="test",
            subject="new-owner",
            created_at=now(),
            updated_at=now(),
        )
        await repo.change(
            connection, portfolios, portfolio_id, owner_user_id="new-owner"
        )
    bearer = {"Authorization": "Bearer " + key["token"]}
    assert (await client.get("/api/portfolio", headers=bearer)).status_code == 401
    assert (await client.get("/api/me")).status_code == 401
    # Restore ownership, then advance the clock past the key's millisecond expiry.
    async with write_transaction(app.state.engine) as connection:
        await repo.change(connection, portfolios, portfolio_id, owner_user_id=owner_id)
    assert (await client.get("/api/portfolio", headers=bearer)).status_code == 200
    monkeypatch.setattr("nextbench.security.now", lambda: key["expires_at"])
    assert (await client.get("/api/portfolio", headers=bearer)).status_code == 401


async def test_foreign_key_management_is_404_and_metadata_private(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    key = await new_key(client, headers)
    claims = {
        "iss": app.state.settings.auth0_issuer,
        "sub": "other",
        "email": "person@example.test",
        "email_verified": True,
    }
    raw = await browser_auth.admit_identity(
        app.state.engine, app.state.settings, claims
    )
    client.cookies.clear()
    client.cookies.set(cookie_name(app.state.settings), raw)
    me = await client.get("/api/me")
    other = {"Origin": "http://testserver", "X-CSRF-Token": me.json()["csrf_token"]}
    assert (await client.get("/api/keys")).json() == {"keys": []}
    assert (
        await client.delete("/api/keys/" + key["id"], headers=other)
    ).status_code == 404
    assert (
        await client.patch(
            "/api/keys/" + key["id"], headers=other, json={"name": "Stolen"}
        )
    ).status_code == 404
    assert (
        await client.get(
            "/api/portfolio", headers={"Authorization": "Bearer " + key["token"]}
        )
    ).status_code == 200


@pytest.mark.parametrize(
    "return_to",
    [
        "https://evil.example/",
        "//evil.example/",
        "/\\evil.example/",
        "/oauth/consent",
        "/auth/logout",
    ],
)
async def test_login_rejects_unapproved_return_paths(auth_app, return_to):
    _, client = auth_app
    assert (
        await client.get("/auth/login", params={"return_to": return_to})
    ).status_code == 400


async def test_demo_is_explicitly_gated_and_cookie_flags(auth_app):
    app, client = auth_app
    app.state.settings.demo_mode = False
    assert (
        await client.post("/auth/demo", headers={"Origin": "http://testserver"})
    ).status_code == 404
    app.state.settings.demo_mode = True
    app.state.settings.base_url = "https://testserver"
    response = await client.post(
        "https://testserver/auth/demo", headers={"Origin": "https://testserver"}
    )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "__Host-nextbench_session=" in cookie
    assert all(
        part in cookie for part in ("HttpOnly", "Secure", "SameSite=lax", "Path=/")
    )
    assert "Domain=" not in cookie


async def test_logout_clears_the_host_cookie_so_browsers_drop_it(auth_app):
    app, client = auth_app
    app.state.settings.demo_mode = True
    app.state.settings.base_url = "https://testserver"
    origin = {"Origin": "https://testserver"}
    assert (
        await client.post("https://testserver/auth/demo", headers=origin)
    ).status_code == 200
    me = await client.get("https://testserver/api/me")
    response = await client.post(
        "https://testserver/auth/logout",
        headers={**origin, "X-CSRF-Token": me.json()["csrf_token"]},
    )
    assert response.status_code == 200, response.text
    # Browsers ignore a __Host- deletion without Secure, leaving the session set.
    cleared = response.headers["set-cookie"]
    assert cleared.startswith('__Host-nextbench_session=""')
    assert "Secure" in cleared and "Path=/" in cleared
