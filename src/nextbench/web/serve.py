"""Static file serving for the frontend in production."""

import gzip
import mimetypes
from functools import cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse

FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
# Vite names every file under assets/ by its content hash, so a URL never
# changes meaning: browsers may keep it, and HTTPBoundary leaves it cacheable.
ASSET_HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "Vary": "Accept-Encoding",
}


@cache
def gzipped(path: Path) -> bytes:
    return gzip.compress(path.read_bytes(), mtime=0)


def mount_frontend(app: FastAPI) -> None:
    """Mount the frontend static files if the dist directory exists.

    In production, the frontend is built to `web/frontend/dist/` and served
    as static files. In development, the frontend dev server runs separately.
    """
    if FRONTEND_DIST.is_dir():

        @app.get("/{path:path}", include_in_schema=False)
        async def frontend(path: str, request: Request):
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
                if not path.startswith("assets/"):
                    return FileResponse(candidate)
                if "gzip" not in request.headers.get("accept-encoding", ""):
                    return FileResponse(candidate, headers=ASSET_HEADERS)
                return Response(
                    gzipped(candidate),
                    media_type=mimetypes.guess_type(candidate.name)[0],
                    headers={**ASSET_HEADERS, "Content-Encoding": "gzip"},
                )
            if Path(path).suffix:
                raise HTTPException(404, "Not found")
            # Public profile pages are shareable but not for search indexes (P8).
            headers = {"X-Robots-Tag": "noindex"} if path.startswith("@") else None
            return FileResponse(FRONTEND_DIST / "index.html", headers=headers)
