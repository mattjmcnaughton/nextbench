"""FastAPI application factory."""

import time
from collections import OrderedDict
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, InterfaceError, InternalError, OperationalError
from starlette.routing import Route

from nextbench.config import Settings
from nextbench.db import make_engine
from nextbench.logging import configure_logging
from nextbench.mcp_server import MCPAuthentication, make_mcp
from nextbench.routers import auth, content, health, oauth, profile
from nextbench.web.serve import ASSET_HEADERS, mount_frontend


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = settings or Settings()
    engine = make_engine(settings.database_url)
    server = make_mcp(settings)
    server.streamable_http_app()  # Initializes the SDK transport manager.

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging()
        try:
            async with server.session_manager.run():
                yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="nextbench",
        description="Keep track of your own personal software development!",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.engine = engine
    app.state.settings = settings
    app.add_middleware(HTTPBoundary)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _exc: RequestValidationError):
        # Validation errors must not echo keys, codes or private content.
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.exception_handler(OSError)
    @app.exception_handler(DBAPIError)
    async def database_error(_request: Request, exc: Exception):
        if isinstance(exc, DBAPIError):
            sqlstate = getattr(exc.orig, "sqlstate", None)
            if sqlstate == "22021":
                # Postgres text cannot hold NUL; refuse the input, never a 500.
                return JSONResponse({"detail": "Invalid request"}, status_code=400)
            unavailable = (
                isinstance(exc, (OperationalError, InterfaceError, InternalError))
                or exc.connection_invalidated
                or sqlstate == "55P03"  # write lock wait exceeded lock_timeout
            )
            if not unavailable:
                raise exc
        return JSONResponse(
            {"detail": "Database temporarily unavailable; reload before retrying"},
            status_code=503,
            headers={"Retry-After": "1"},
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(oauth.router)
    app.include_router(content.router)
    app.include_router(profile.router)
    app.router.routes.append(
        Route(
            "/mcp",
            MCPAuthentication(server.session_manager.handle_request, app),
            methods=["GET", "POST", "DELETE"],
        )
    )
    mount_frontend(app)
    return app


class HTTPBoundary:
    """Bound bodies before parsing and keep private responses out of caches."""

    def __init__(self, app):
        self.app = app
        self.buckets = OrderedDict()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limits = {
            "/oauth/register": 10,
            "/oauth/token": 120,
            "/oauth/authorize": 60,
            "/oauth/consent": 60,
            "/auth/login": 30,
            "/auth/callback": 60,
            "/auth/demo": 30,
            "/api/access-requests": 10,
        }
        limit = limits.get(scope["path"])
        if scope["path"] == "/api/keys" and scope["method"] == "POST":
            limit = 30
        if limit:
            # One worker; process-local limits reset on restart. Never trust XFF.
            key = ((scope.get("client") or ("unknown",))[0], scope["path"])
            current = time.monotonic()
            start, count = self.buckets.pop(key, (current, 0))
            if current - start >= 60:
                start, count = current, 0
            self.buckets[key] = (start, count + 1)
            if len(self.buckets) > 10_000:
                self.buckets.popitem(last=False)
            if count >= limit:
                return await JSONResponse(
                    {"detail": "Rate limit exceeded"},
                    status_code=429,
                    headers={"Retry-After": "60", "Cache-Control": "no-store"},
                )(scope, receive, send)
        maximum = 11 * 1024 * 1024
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > maximum:
                return await JSONResponse(
                    {"detail": "Request too large"}, status_code=413
                )(scope, receive, send)
            if not message.get("more_body", False):
                break
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        async def private_send(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                    ]
                )
                # Content-hashed frontend assets are public and immutable.
                if not (
                    scope["path"].startswith("/assets/")
                    and message["status"] == 200
                    and (b"cache-control", ASSET_HEADERS["Cache-Control"].encode())
                    in headers
                ):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, bounded_receive, private_send)


app = create_app()
