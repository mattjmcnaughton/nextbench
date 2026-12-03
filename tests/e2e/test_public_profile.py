"""Public profile over HTTP: anonymous reads, one 404, browser-only settings."""

from tests.e2e.test_http_mcp import client, key  # noqa: F401


def test_anonymous_reads_and_browser_only_settings(client):  # noqa: F811
    revision = client.get("/api/portfolio").json()["portfolio"]["revision"]
    state = client.post(
        "/api/commands/create_project",
        headers={"If-Match": f'"{revision}"'},
        json={"name": "Shown", "visibility": "full", "notes": "NOTES-CANARY"},
    ).json()
    shown = next(p for p in state["projects"] if p["name"] == "Shown")["id"]

    token = key(client, "portfolio:read portfolio:write")
    bearer = {"Authorization": "Bearer " + token}
    assert client.get("/api/profile", headers=bearer).status_code == 401
    assert (
        client.put(
            "/api/profile", headers=bearer, json={"profile_public": False}
        ).status_code
        == 401
    )
    # Bearer writes can still change a project's visibility like any field.
    revision = client.get("/api/portfolio").json()["portfolio"]["revision"]
    assert (
        client.post(
            "/api/commands/update_project",
            headers={**bearer, "If-Match": f'"{revision}"'},
            json={"project_id": shown, "fields": {"visibility": "summary"}},
        ).status_code
        == 200
    )

    assert client.put(
        "/api/profile", json={"handle": "api", "profile_public": False}
    ).json() == {"detail": "That handle is reserved"}
    response = client.put(
        "/api/profile",
        json={
            "handle": "demo-owner",
            "public_display_name": " Demo ",
            "profile_public": True,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "handle": "demo-owner",
        "public_display_name": "Demo",
        "profile_public": True,
    }
    # Cookie writes still need the exact Origin and CSRF token.
    assert (
        client.put(
            "/api/profile",
            headers={"X-CSRF-Token": "wrong"},
            json={"profile_public": False},
        ).status_code
        == 403
    )

    # Owner cookies never widen a public read.
    assert client.get(f"/api/public/demo-owner/projects/{shown}").status_code == 404

    # Visit anonymously on the same client (and event loop) with no cookies.
    owner_cookies = dict(client.cookies)
    client.cookies.clear()
    page = client.get("/api/public/Demo-Owner")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["x-robots-tag"] == "noindex"
    assert "set-cookie" not in page.headers
    assert "NOTES-CANARY" not in page.text
    assert [p["visibility"] for p in page.json()["projects"]] == ["summary"]
    missing = [
        client.get(path)
        for path in [
            f"/api/public/demo-owner/projects/{shown}",  # Summary, not Full
            "/api/public/nobody-here",
            "/api/public/demo-owner/projects/unknown",
        ]
    ]
    assert {(r.status_code, r.text) for r in missing} == {
        (404, '{"detail":"Not found"}')
    }

    client.cookies.update(owner_cookies)
    assert client.put("/api/profile", json={"profile_public": False}).status_code == 200
    client.cookies.clear()
    assert client.get("/api/public/demo-owner").status_code == 404


def test_bearer_snapshots_omit_profile_settings(client):  # noqa: F811
    assert (
        client.put(
            "/api/profile", json={"handle": "hidden-owner", "profile_public": True}
        ).status_code
        == 200
    )
    token = key(client, "portfolio:read")
    portfolio = client.get(
        "/api/portfolio", headers={"Authorization": "Bearer " + token}
    ).json()["portfolio"]
    assert not {"handle", "public_display_name", "profile_public"} & set(portfolio)
