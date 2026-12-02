"""Real ASGI HTTP + SDK transport behavior on the same file-backed application."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from nextbench.app import create_app
from nextbench.config import Settings
from nextbench.db import metadata


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "app.db"
    engine = create_engine(f"sqlite:///{path}")
    metadata.create_all(engine)
    engine.dispose()
    app = create_app(
        Settings(
            environment="test",
            base_url="http://testserver",
            demo_mode=True,
            database_url=f"sqlite+aiosqlite:///{path}",
        )
    )
    with TestClient(app) as browser:
        assert (
            browser.post(
                "/auth/demo", headers={"Origin": "http://testserver"}
            ).status_code
            == 200
        )
        csrf = browser.get("/api/me").json()["csrf_token"]
        browser.headers.update({"Origin": "http://testserver", "X-CSRF-Token": csrf})
        yield browser


def key(client, scope):
    result = client.post(
        "/api/keys",
        json={"name": "Transport test", "scope": scope, "expires_in_days": 1},
    )
    assert result.status_code == 201, result.text
    return result.json()["token"]


def call(client, token, name, arguments):
    response = client.post(
        "/mcp",
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_sdk_parity_strict_revisions_and_explicit_bearer_authority(client):
    token = key(client, "portfolio:read portfolio:write")
    assert (
        client.post(
            "/api/commands/create_project", json={"name": "Missing revision"}
        ).status_code
        == 428
    )
    state = client.post(
        "/api/commands/create_project",
        headers={"If-Match": '"0"'},
        json={"name": "HTTP project", "notes": "Private canary"},
    ).json()
    pid = state["projects"][0]["id"]
    for revision in [True, "1", 1.0, -1, 2**63]:
        result = call(
            client,
            token,
            "update_project",
            {
                "expected_revision": revision,
                "args": {"project_id": pid, "fields": {"name": "Invalid"}},
            },
        )
        assert result.get("isError") is True
    result = call(
        client,
        token,
        "update_project",
        {
            "expected_revision": 1,
            "args": {"project_id": pid, "fields": {"name": "MCP saved"}},
        },
    )
    assert result.get("isError") is not True
    saved = client.get("/api/portfolio").json()
    assert saved["projects"][0]["name"] == "MCP saved"
    assert saved["projects"][0]["notes"] == "Private canary"
    assert saved["portfolio"]["revision"] == 2
    stale = call(
        client,
        token,
        "update_project",
        {
            "expected_revision": 1,
            "args": {"project_id": pid, "fields": {"name": "Lost update"}},
        },
    )
    assert stale.get("isError") is True and "412" in str(stale)
    for authorization in ["Bearer invalid", "Basic invalid"]:
        assert (
            client.get(
                "/api/portfolio", headers={"Authorization": authorization}
            ).status_code
            == 401
        )
    read_only = key(client, "portfolio:read")
    assert (
        client.post(
            "/api/commands/update_project",
            headers={"If-Match": '"2"', "Authorization": "Bearer " + read_only},
            json={"project_id": pid, "fields": {"notes": "stolen authority"}},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/keys", headers={"Authorization": "Bearer " + token}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/commands/delete_project",
            headers={"If-Match": '"2"', "Authorization": "Bearer " + token},
            json={"project_id": pid, "confirm": True},
        ).status_code
        == 403
    )
    write_only = key(client, "portfolio:write")
    result = call(
        client,
        write_only,
        "create_project",
        {"expected_revision": 2, "args": {"name": "Write only"}},
    )
    assert result.get("isError") is not True and "Private canary" not in str(result)
    assert (
        client.get(
            "/api/portfolio", headers={"Authorization": "Bearer " + write_only}
        ).status_code
        == 403
    )


def test_discovery_no_cookie_only_mcp_and_rollback_on_confirmation_failure(client):
    response = client.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}
    )
    assert (
        response.status_code == 401
        and "resource_metadata=" in response.headers["www-authenticate"]
    )
    metadata_response = client.get("/.well-known/oauth-protected-resource/mcp")
    assert metadata_response.json()["resource"] == "http://testserver/mcp"
    state = client.post(
        "/api/commands/create_project",
        headers={"If-Match": '"0"'},
        json={"name": "Keep"},
    ).json()
    pid = state["projects"][0]["id"]
    response = client.post(
        "/api/commands/delete_project",
        headers={"If-Match": '"1"'},
        json={"project_id": pid},
    )
    assert response.status_code == 422
    assert client.get("/api/portfolio").json() == state
    assert client.get("/api/not-real").status_code == 404
    assert (
        client.post(
            "/api/commands/create_project",
            headers={"If-Match": '"1"', "Origin": "https://evil.example"},
            json={"name": "CSRF"},
        ).status_code
        == 403
    )
