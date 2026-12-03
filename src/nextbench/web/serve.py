"""Static file serving for the frontend in production."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"


def mount_frontend(app: FastAPI) -> None:
    """Mount the frontend static files if the dist directory exists.

    In production, the frontend is built to `web/frontend/dist/` and served
    as static files. In development, the frontend dev server runs separately.
    """
    if FRONTEND_DIST.is_dir():

        @app.get("/{path:path}", include_in_schema=False)
        async def frontend(path: str):
            if path.split("/", 1)[0] in {
                "api",
                "auth",
                "oauth",
                "mcp",
                ".well-known",
                "healthz",
                "readyz",
            }:
                raise HTTPException(404, "Not found")
            candidate = (FRONTEND_DIST / path).resolve()
            if (
                candidate.is_relative_to(FRONTEND_DIST.resolve())
                and candidate.is_file()
            ):
                return FileResponse(candidate)
            if Path(path).suffix:
                raise HTTPException(404, "Not found")
            # Public profile pages are shareable but not for search indexes (P8).
            headers = {"X-Robots-Tag": "noindex"} if path.startswith("@") else None
            return FileResponse(FRONTEND_DIST / "index.html", headers=headers)
