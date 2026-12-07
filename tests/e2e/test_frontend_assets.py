"""Hashed frontend assets are cached and compressed; all else stays private."""

import gzip

from fastapi.testclient import TestClient

from nextbench.app import create_app
from nextbench.config import Settings
from nextbench.web import serve


def test_hashed_assets_cache_and_compress_but_pages_stay_no_store(
    tmp_path, monkeypatch, database_url
):
    script = b"console.log('nextbench');" * 200
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-Ab12.js").write_bytes(script)
    (tmp_path / "index.html").write_text("<!doctype html><title>Nextbench</title>")
    (tmp_path / "favicon.ico").write_bytes(b"icon")
    monkeypatch.setattr(serve, "FRONTEND_DIST", tmp_path)
    app = create_app(Settings(environment="test", database_url=database_url))
    with TestClient(app) as client:
        packed = client.get(
            "/assets/index-Ab12.js", headers={"Accept-Encoding": "gzip, br"}
        )
        plain = client.get("/assets/index-Ab12.js", headers={"Accept-Encoding": ""})
        for response in (packed, plain):
            assert response.status_code == 200
            assert response.headers.get_list("cache-control") == [
                "public, max-age=31536000, immutable"
            ]
            assert response.content == script
            assert response.headers["content-type"].startswith("text/javascript")
        assert packed.headers["content-encoding"] == "gzip"
        assert int(packed.headers["content-length"]) == len(gzip.compress(script))
        assert "content-encoding" not in plain.headers

        for path in ["/", "/favicon.ico", "/assets/missing.js", "/api/me"]:
            response = client.get(path, headers={"Accept-Encoding": "gzip"})
            assert response.headers.get_list("cache-control") == ["no-store"], path
            assert "content-encoding" not in response.headers, path
