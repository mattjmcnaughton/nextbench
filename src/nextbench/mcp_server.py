"""SDK Streamable HTTP transport; content tools share the HTTP services."""

from contextvars import ContextVar
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field, StrictInt
from starlette.responses import JSONResponse

from nextbench.controllers.content import import_preview, list_projects
from nextbench.dtos.content import COMMANDS
from nextbench.security import resolve_actor
from nextbench.services import content

current_request: ContextVar[Request] = ContextVar("mcp_request")


def make_mcp(settings):
    host = urlsplit(settings.base_url).netloc
    server = FastMCP(
        "Nextbench",
        instructions=(
            "Private project portfolio. Read revision before writes; "
            "never retry a stale write silently."
        ),
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        max_request_body_size=11 * 1024 * 1024,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[host],
            allowed_origins=[settings.base_url.rstrip("/")],
        ),
    )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def portfolio(query: str = "", stage: str | None = None) -> dict:
        """Read portfolio/settings/revision and content; optionally filter projects."""
        request = current_request.get()
        return await list_projects(
            request.app.state.engine, await resolve_actor(request), query, stage
        )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def export_backup() -> dict:
        """Export complete portable content, excluding credentials/ownership."""
        request = current_request.get()
        return content.backup_from_snapshot(
            await content.read(request.app.state.engine, await resolve_actor(request))
        )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def preview_import(backup: dict) -> dict:
        """Validate backup; return digest, counts and revision before replacement."""
        request = current_request.get()
        return await import_preview(
            request.app.state.engine, await resolve_actor(request), backup
        )

    def register(operation, schema):
        async def mutation(
            args, expected_revision: Annotated[StrictInt, Field(ge=0, lt=2**63 - 1)]
        ) -> dict:
            request = current_request.get()
            scope = (
                "portfolio:import"
                if operation == "import_replace"
                else "portfolio:delete"
                if operation.startswith("delete_")
                else "portfolio:write"
            )
            try:
                actor = await resolve_actor(request, required_scope=scope)
                return await content.execute(
                    request.app.state.engine,
                    actor,
                    operation,
                    args.model_dump(exclude_unset=True),
                    expected_revision,
                )
            except HTTPException as exc:
                # Preserve actionable conflict codes without internal details.
                raise ValueError(f"HTTP {exc.status_code}: {exc.detail}") from exc

        mutation.__annotations__["args"] = schema
        server.add_tool(
            mutation,
            name=operation,
            description=(
                f"{operation.replace('_', ' ').capitalize()}. "
                "Uses the same validation and authorization as HTTP. "
                "expected_revision is required. Deletes/import require confirm=true."
            ),
            annotations=ToolAnnotations(
                readOnlyHint=False,
                destructiveHint=operation.startswith("delete_")
                or operation == "import_replace",
                idempotentHint=False,
                openWorldHint=False,
            ),
        )

    for operation, schema in COMMANDS.items():
        register(operation, schema)
    return server


class MCPAuthentication:
    """Authenticate every transport request, not just an initialized SDK session."""

    def __init__(self, app, root_app):
        self.app, self.root_app = app, root_app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_scope = {**scope, "app": self.root_app}
        request = Request(request_scope, receive)
        try:
            if not request.headers.get("authorization"):
                raise HTTPException(401, "Bearer credential required")
            await resolve_actor(request, required_scope=None)
        except HTTPException as exc:
            response = JSONResponse(
                {"detail": exc.detail},
                status_code=exc.status_code,
                headers={
                    "WWW-Authenticate": 'Bearer resource_metadata="'
                    + self.root_app.state.settings.base_url.rstrip("/")
                    + '/.well-known/oauth-protected-resource/mcp"',
                    "Cache-Control": "no-store",
                },
            )
            return await response(scope, receive, send)
        token = current_request.set(request)
        try:
            await self.app(scope, receive, send)
        finally:
            current_request.reset(token)
