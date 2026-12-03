# Development

Run `.agents/setup` to install pinned Python/uv/Node/pnpm dependencies. The script
does not seed content, create credentials or start services. It is idempotent;
tracked changes must be delivered before future orbs inherit them. See README
for the same-origin built frontend and explicit synthetic demo workflow.

## Configuration

Settings use the `NEXTBENCH_` prefix and optional ignored `.env` file. Supply
actual secrets through environment/secret management, never tracked source:

| Variable | Purpose |
| --- | --- |
| ENVIRONMENT | local, test or production |
| DATABASE_URL | `sqlite+aiosqlite:///./nextbench.db` locally; `postgresql+asyncpg://…?ssl=verify-full` on Neon (set `PGSSLROOTCERT` to a CA bundle) |
| BASE_URL | Exact public browser origin; also OAuth issuer and MCP resource base |
| AUTH0_ISSUER | Auth0 tenant HTTPS issuer including trailing slash |
| AUTH0_CLIENT_ID / AUTH0_CLIENT_SECRET | Confidential regular-web-app OIDC credentials |
| ALLOWED_EMAILS | Comma-separated verified-email admission allowlist |
| CSRF_SECRET | Strong random deployment secret |
| ACCESS_REQUESTS_PER_HOUR | New homepage access requests stored per hour across all visitors (default 100) |
| DEMO_MODE | false normally; production rejects true |

Production rejects missing authentication configuration or a non-HTTPS base URL.
Configure Auth0 callback `{BASE_URL}/auth/callback` manually after authorization;
nothing changes tenant configuration. Authentication is separate from admission:
allowlisting an email does not merge issuer+subject identities.

For hot reload, run `just dev-be` and `just dev-fe`. Vite proxies `/api` and
`/auth` without rewriting Origin. Set the backend BASE_URL to the browser's Vite
origin in this mode. For OAuth/MCP integration and video use the single-origin
built frontend. In an orb, persistent processes must use Amp supervised services.

## Storybook

`just storybook-fe` serves Storybook on port 6006 and `just build-storybook-fe`
builds it into `src/nextbench/web/frontend/storybook-static/` (ignored). Stories
live beside their code as `*.stories.tsx`; design mockups that are not wired to
the app live under `src/stories/` and use synthetic data only.

## Verification

`just gate-expensive` runs formatting, lint, type checks, frontend/unit tests,
integration and ASGI/MCP transport tests on SQLite. To run the database tests on
Postgres, as the CI `postgres` job does, point `NEXTBENCH_TEST_DATABASE_URL` at a
server whose user can create databases; each test gets a fresh database that is
dropped afterwards:

```sh
NEXTBENCH_TEST_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:5432/postgres \
  uv run pytest tests/unit tests/integration tests/e2e
```

`pnpm --dir
src/nextbench/web/frontend build` includes route generation before TypeScript.
Generated routes/build artifacts are excluded from lint. `just test-external`
is an optional extension point: no live external-service tests are included.

Run `uv run alembic upgrade head` and `uv run alembic check` against a disposable
database to verify migration/schema alignment. Never test downgrade on live data.
Both package managers use frozen lockfiles in setup, CI and containers; dependency
updates must preserve seven-day minimum release age and review install scripts.

## Local container verification (not deployment)

`docker build -t nextbench:local .` builds pinned frontend/backend stages.
The final image runs as UID 1000 with one worker. Provide a Postgres
`NEXTBENCH_DATABASE_URL` and authentication settings, run `alembic upgrade head`
explicitly with the migration-owner credential, then start the image. Migrations are not an
automatic startup side effect. Access logging is disabled to avoid logging OAuth
query secrets. See architecture.md for restore and cleanup.
