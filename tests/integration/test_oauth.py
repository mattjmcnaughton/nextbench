"""Public HTTP OAuth lifecycle, binding, races and metadata SSRF defenses."""

import asyncio
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from nextbench.app import create_app
from nextbench.db import write_transaction
from nextbench.models import auth as m
from nextbench.models.portfolio import users
from nextbench.operations import cleanup_database
from nextbench.repositories import auth as repo
from nextbench.security import now
from nextbench.services import oauth
from nextbench.services.browser_auth import pkce_challenge
from tests.integration.test_auth import demo_login

pytest_plugins = ["tests.integration.test_auth"]

RESOURCE = "http://testserver/mcp"
REDIRECT = "http://127.0.0.1:49152/callback"
VERIFIER = "v" * 64


async def test_registration_serialized_metadata_limit(auth_app):
    _app, client = auth_app
    unicode_uri = "https://client.example/" + "é" * 2000
    response = await client.post(
        "/oauth/register",
        json={
            "client_name": "Unicode client",
            "redirect_uris": [unicode_uri] * 10,
        },
    )
    assert response.status_code == 201
    assert response.json()["redirect_uris"] == [unicode_uri] * 10
    escaped_uri = "https://client.example/" + '"' * 2000
    response = await client.post(
        "/oauth/register",
        json={
            "client_name": "Escaping client",
            "redirect_uris": [escaped_uri] * 10,
        },
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_client_metadata"


async def register(client, redirect="http://127.0.0.1/callback"):
    response = await client.post(
        "/oauth/register",
        json={"client_name": "<script>Client</script>", "redirect_uris": [redirect]},
    )
    assert response.status_code == 201, response.text
    return response.json()["client_id"]


def authorize_params(client_id, **overrides):
    return {
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "code_challenge_method": "S256",
        "code_challenge": pkce_challenge(VERIFIER),
        "scope": "portfolio:read offline_access",
        "resource": RESOURCE,
        "state": "client-state",
        **overrides,
    }


async def consent(client, headers, client_id=None, **params):
    client_id = client_id or await register(client)
    response = await client.get(
        "/oauth/authorize", params=authorize_params(client_id, **params)
    )
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    page = await client.get(location)
    assert page.status_code == 200
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"
    assert "&lt;script&gt;" in page.text
    assert "<script>Client" not in page.text
    assert "unsafe-inline" not in page.headers["content-security-policy"]
    assert "Local application" in page.text
    # Only the requested permissions are described, in plain language.
    if params.get("scope") is None:
        assert "Read your portfolio" in page.text
        assert "Stay connected" in page.text
        assert "Delete content" not in page.text
    return client_id, parse_qs(urlsplit(location).query)["request_id"][0]


async def approved_code(client, headers, **params):
    client_id, identifier = await consent(client, headers, **params)
    response = await client.post(
        "/oauth/consent",
        headers=headers,
        data={"request_id": identifier, "approve": "yes"},
    )
    assert response.status_code == 200, response.text
    result = parse_qs(urlsplit(response.json()["redirect"]).query)
    assert result["iss"] == ["http://testserver"]
    assert result["state"] == ["client-state"]
    return {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": result["code"][0],
        "redirect_uri": REDIRECT,
        "resource": RESOURCE,
        "code_verifier": VERIFIER,
    }


async def mcp(client, access):
    return await client.post(
        "/mcp",
        headers={
            "Authorization": "Bearer " + access,
            "Accept": "application/json, text/event-stream",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
    )


async def test_discovery_refresh_oldest_replay_and_mcp_only(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    metadata = (await client.get("/.well-known/oauth-authorization-server")).json()
    assert metadata["issuer"] == "http://testserver"
    assert metadata["client_id_metadata_document_supported"] is True
    assert metadata["code_challenge_methods_supported"] == ["S256"]
    assert (await client.get("/.well-known/oauth-protected-resource/mcp")).json()[
        "resource"
    ] == RESOURCE
    params = await approved_code(client, headers)
    response = await client.post("/oauth/token", data=params)
    assert response.status_code == 200, response.text
    tokens = response.json()
    assert tokens["expires_in"] == 3600
    assert "no-store" in response.headers["cache-control"]
    oldest = tokens["refresh_token"]
    assert (await mcp(client, tokens["access_token"])).status_code == 200
    assert (
        await client.get(
            "/api/portfolio",
            headers={"Authorization": "Bearer " + tokens["access_token"]},
        )
    ).status_code == 401
    assert (
        await client.get(
            "/api/connections",
            headers={"Authorization": "Bearer " + tokens["access_token"]},
        )
    ).status_code == 401
    for _ in range(3):
        previous = tokens["access_token"]
        response = await client.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": params["client_id"],
                "resource": RESOURCE,
            },
        )
        assert response.status_code == 200, response.text
        tokens = response.json()
        assert (await mcp(client, previous)).status_code == 401
    async with app.state.engine.connect() as connection:
        history = await repo.rows(connection, m.oauth_refresh_tokens)
        assert len(history) == 4 and sum(r["used_at"] is None for r in history) == 1
        assert all(oldest not in str(dict(r)) for r in history)
        connection_row = (await repo.rows(connection, m.oauth_connections))[0]
        assert (
            connection_row["absolute_expires_at"] - connection_row["created_at"]
            == oauth.FAMILY_TTL
        )
    # Spent tokens may expire before their family: cleanup must retain their
    # digests so even the oldest stolen refresh token still revokes descendants.
    await cleanup_database(app.state.engine, current=now() + 31 * 86_400_000)
    replay = await client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": oldest,
            "client_id": params["client_id"],
            "resource": RESOURCE,
        },
    )
    assert replay.status_code == 400
    assert replay.json()["error"] == "invalid_grant"
    assert (await mcp(client, tokens["access_token"])).status_code == 401


async def test_code_replay_and_restart_persistence(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    params = await approved_code(client, headers)
    restarted = create_app(settings=app.state.settings)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restarted), base_url="http://testserver"
        ) as other:
            response = await other.post("/oauth/token", data=params)
            assert response.status_code == 200, response.text
        access = response.json()["access_token"]
        assert (await mcp(client, access)).status_code == 200
        assert (await client.post("/oauth/token", data=params)).status_code == 400
        assert (await mcp(client, access)).status_code == 401
    finally:
        await restarted.state.engine.dispose()


async def test_cleanup_keeps_recent_unused_codes_for_consent_limit(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    client_id = await register(client)
    for _ in range(10):
        await approved_code(client, headers, client_id=client_id)
    await cleanup_database(app.state.engine, current=now() + 600_000)
    _, identifier = await consent(client, headers, client_id=client_id)
    response = await client.post(
        "/oauth/consent",
        headers=headers,
        data={"request_id": identifier, "approve": "yes"},
    )
    assert response.status_code == 503
    assert response.json()["error"] == "temporarily_unavailable"
    await cleanup_database(app.state.engine, current=now() + 7_200_000)
    async with app.state.engine.connect() as connection:
        assert await repo.rows(connection, m.oauth_codes) == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("resource", RESOURCE + "/"),
        ("client_id", "wrong"),
        ("redirect_uri", "http://localhost:49152/callback"),
        ("code_verifier", "x" * 64),
    ],
)
async def test_code_binding_rejects_without_issuing(auth_app, field, value):
    app, client = auth_app
    headers = await demo_login(client)
    params = await approved_code(client, headers)
    denied = await client.post("/oauth/token", data={**params, field: value})
    assert denied.status_code == 400 and denied.json()["error"] == "invalid_grant"
    async with app.state.engine.connect() as connection:
        assert await repo.rows(connection, m.oauth_connections) == []
    assert (await client.post("/oauth/token", data=params)).status_code == 200


async def test_consent_csrf_binding_deny_and_replay(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    _, identifier = await consent(client, headers)
    data = {"request_id": identifier, "approve": "yes"}
    assert (await client.post("/oauth/consent", data=data)).status_code == 403
    # A different valid browser session for the same user must not approve it.
    old_cookies = httpx.Cookies(client.cookies)
    other_headers = await demo_login(client)
    assert (
        await client.post("/oauth/consent", headers=other_headers, data=data)
    ).status_code == 404
    client.cookies = old_cookies
    denied = await client.post(
        "/oauth/consent", headers=headers, data={**data, "approve": "no"}
    )
    assert parse_qs(urlsplit(denied.json()["redirect"]).query)["error"] == [
        "access_denied"
    ]
    assert (
        await client.post("/oauth/consent", headers=headers, data=data)
    ).status_code == 404
    # A spent request renders an explanatory page with the same protections.
    spent = await client.get("/oauth/consent", params={"request_id": identifier})
    assert spent.status_code == 404
    assert "This request has expired" in spent.text
    assert spent.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in spent.headers["content-security-policy"]
    async with app.state.engine.connect() as connection:
        assert await repo.rows(connection, m.oauth_codes) == []


@pytest.mark.parametrize(
    "override",
    [
        {"code_challenge_method": "plain"},
        {"resource": "https://evil/mcp"},
        {"scope": "portfolio:delete"},
        {"scope": "portfolio:import portfolio:read"},
        {"redirect_uri": "http://localhost:8000/callback"},
        {"redirect_uri": "http://127.0.0.1:8000/other"},
        {"redirect_uri": "http://user@127.0.0.1:8000/callback"},
    ],
)
async def test_authorization_restrictions(auth_app, override):
    _, client = auth_app
    await demo_login(client)
    identifier = await register(client)
    response = await client.get(
        "/oauth/authorize", params=authorize_params(identifier, **override)
    )
    assert response.status_code == 400 and "location" not in response.headers


async def test_no_offline_and_disconnect(auth_app):
    _, client = auth_app
    headers = await demo_login(client)
    params = await approved_code(client, headers, scope="portfolio:read")
    response = await client.post("/oauth/token", data=params)
    assert "refresh_token" not in response.json()
    access = response.json()["access_token"]
    rows = (await client.get("/api/connections")).json()["connections"]
    assert len(rows) == 1 and rows[0]["refresh_expires_at"] is None
    assert (
        await client.delete("/api/connections/" + rows[0]["id"], headers=headers)
    ).status_code == 204
    assert (await mcp(client, access)).status_code == 401


@pytest.mark.parametrize("grant_type", ["authorization_code", "refresh_token"])
async def test_parallel_redemption_detects_replay(auth_app, grant_type):
    _, client = auth_app
    headers = await demo_login(client)
    params = await approved_code(client, headers)
    if grant_type == "refresh_token":
        initial = (await client.post("/oauth/token", data=params)).json()
        params = {
            "grant_type": grant_type,
            "refresh_token": initial["refresh_token"],
            "client_id": params["client_id"],
            "resource": RESOURCE,
        }
    responses = await asyncio.gather(
        *(client.post("/oauth/token", data=params) for _ in range(2))
    )
    assert sorted(r.status_code for r in responses) == [200, 400]
    winner = next(r for r in responses if r.status_code == 200)
    assert (await mcp(client, winner.json()["access_token"])).status_code == 401


async def test_disabled_user_cannot_refresh(auth_app):
    app, client = auth_app
    headers = await demo_login(client)
    params = await approved_code(client, headers)
    tokens = (await client.post("/oauth/token", data=params)).json()
    uid = (await client.get("/api/me")).json()["user"]["id"]
    async with write_transaction(app.state.engine) as connection:
        await repo.change(connection, users, uid, disabled_at=now())
    assert (await mcp(client, tokens["access_token"])).status_code == 401
    assert (
        await client.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "client_id": params["client_id"],
                "refresh_token": tokens["refresh_token"],
                "resource": RESOURCE,
            },
        )
    ).status_code == 400


@pytest.mark.parametrize(
    "addresses",
    [["127.0.0.1"], ["169.254.169.254"], ["::1"], ["8.8.8.8", "10.0.0.1"], []],
)
async def test_cimd_rejects_any_nonpublic_dns(addresses):
    async def resolve(host, port):
        return addresses

    def never_fetch(request):
        pytest.fail("Private DNS reached HTTP transport")

    fetcher = oauth.HttpMetadataFetcher(
        resolve=resolve, transport=httpx.MockTransport(never_fetch)
    )
    with pytest.raises(oauth.OAuthError):
        await fetcher.fetch("https://client.example/metadata.json")


@pytest.mark.parametrize("kind", ["valid", "redirect", "large", "nonobject"])
async def test_cimd_pins_ip_hostname_caps_body_and_redirects(kind):
    async def resolve(host, port):
        assert host == "client.example" and port == 443
        return ["8.8.8.8"]

    def fetch(request):
        assert request.url.host == "8.8.8.8"
        assert request.headers["Host"] == "client.example"
        assert request.extensions["sni_hostname"] == "client.example"
        if kind == "redirect":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/private"})
        if kind == "large":
            return httpx.Response(200, content=b" " * 5121)
        return httpx.Response(200, json={} if kind == "valid" else [])

    fetcher = oauth.HttpMetadataFetcher(
        resolve=resolve, transport=httpx.MockTransport(fetch)
    )
    if kind == "valid":
        assert await fetcher.fetch("https://client.example/metadata.json") == {}
    else:
        with pytest.raises(oauth.OAuthError):
            await fetcher.fetch("https://client.example/metadata.json")


async def test_cimd_authorize_uses_validated_document(auth_app):
    app, client = auth_app
    await demo_login(client)

    class Fetcher:
        async def fetch(self, url):
            return {
                "client_id": url,
                "client_name": "CIMD",
                "redirect_uris": ["http://127.0.0.1/callback"],
                "token_endpoint_auth_method": "none",
            }

    app.dependency_overrides[oauth.get_metadata_fetcher] = lambda: Fetcher()
    response = await client.get(
        "/oauth/authorize",
        params=authorize_params("https://client.example/metadata.json"),
    )
    assert response.status_code == 303


async def test_token_requires_form_and_no_duplicate_fields(auth_app):
    _, client = auth_app
    assert (
        await client.post("/oauth/token", json={"grant_type": "authorization_code"})
    ).json()["error"] == "invalid_request"
    response = await client.post(
        "/oauth/token",
        content="grant_type=refresh_token&grant_type=authorization_code",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"
    response = await client.post(
        "/oauth/token",
        content="x=" + "x" * 16385,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 400


@pytest.mark.parametrize("phase", ["consent", "code", "access", "idle", "absolute"])
async def test_protocol_expiries_use_ms_and_never_extend_absolute(
    auth_app, monkeypatch, phase
):
    app, client = auth_app
    headers = await demo_login(client)
    if phase == "consent":
        _, identifier = await consent(client, headers)
        monkeypatch.setattr(oauth, "now", lambda: now() + 600_001)
        assert (
            await client.post(
                "/oauth/consent",
                headers=headers,
                data={"request_id": identifier, "approve": "yes"},
            )
        ).status_code == 404
        return
    params = await approved_code(client, headers)
    if phase == "code":
        monkeypatch.setattr(oauth, "now", lambda: now() + 60_001)
        assert (await client.post("/oauth/token", data=params)).status_code == 400
        return
    tokens = (await client.post("/oauth/token", data=params)).json()
    async with app.state.engine.connect() as connection:
        family = (await repo.rows(connection, m.oauth_connections))[0]
    if phase == "access":
        monkeypatch.setattr(
            "nextbench.security.now", lambda: family["access_expires_at"]
        )
        assert (await mcp(client, tokens["access_token"])).status_code == 401
        monkeypatch.setattr(oauth, "now", lambda: family["access_expires_at"])
        response = await client.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": params["client_id"],
                "resource": RESOURCE,
            },
        )
        assert response.status_code == 200
        assert (await mcp(client, response.json()["access_token"])).status_code == 200
    else:
        expiry = (
            family["refresh_expires_at"]
            if phase == "idle"
            else family["absolute_expires_at"]
        )
        monkeypatch.setattr(oauth, "now", lambda: expiry)
        response = await client.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": params["client_id"],
                "resource": RESOURCE,
            },
        )
        assert response.status_code == 400
    async with app.state.engine.connect() as connection:
        current = (await repo.rows(connection, m.oauth_connections))[0]
        assert current["absolute_expires_at"] == family["absolute_expires_at"]


@pytest.mark.parametrize(
    "redirect", ["http://localhost/callback", "http://127.0.0.1/callback"]
)
async def test_dcr_loopback_port_variation_and_exact_query(auth_app, redirect):
    _, client = auth_app
    await demo_login(client)
    identifier = await register(client, redirect + "?registered=yes")
    uri = redirect.replace("/callback", ":54321/callback") + "?registered=yes"
    response = await client.get(
        "/oauth/authorize", params=authorize_params(identifier, redirect_uri=uri)
    )
    assert response.status_code == 303
    response = await client.get(
        "/oauth/authorize",
        params=authorize_params(identifier, redirect_uri=uri + "&other=yes"),
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "data",
    [
        {"redirect_uris": ["http://example.com/callback"]},
        {"redirect_uris": ["https://user:password@example.com/callback"]},
        {"redirect_uris": ["https://example.com/callback#fragment"]},
        {
            "redirect_uris": ["https://example.com/callback"],
            "token_endpoint_auth_method": "client_secret_basic",
        },
        {
            "redirect_uris": ["https://example.com/callback"],
            "grant_types": ["client_credentials"],
        },
    ],
)
async def test_registration_rejects_unsafe_or_privileged_clients(auth_app, data):
    _, client = auth_app
    assert (await client.post("/oauth/register", json=data)).status_code == 400
