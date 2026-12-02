# Nextbench

A private, ordered portfolio of software projects, next steps, and weekly goals.
Seven stages provide context, not a ranking. React + FastAPI, SQLite initially,
Auth0 browser sign-in, scoped API keys, and an app-issued OAuth MCP server.
No Neon, Logfire, OpenRouter, arbitrary SQL, or shared portfolios.

## Local setup

Pinned runtimes: Python **3.12.12**, uv **0.12.9**, Node **22.21.1**,
pnpm **10.23.0**. Both package managers enforce a seven-day release age for
new dependency resolution; frozen lockfiles reproduce the reviewed graph.

```sh
.agents/setup
uv run alembic upgrade head
pnpm --dir src/nextbench/web/frontend build
uv run uvicorn nextbench.app:app --host 0.0.0.0 --port 8000 --no-access-log
```

The built frontend is served by FastAPI on the same origin. Configure Auth0 and
the exact browser origin before signing in; see [development](docs/development.md).
Normal onboarding creates an empty portfolio. An explicit, separate local demo:

```sh
export NEXTBENCH_DATABASE_URL=sqlite+aiosqlite:///./nextbench-demo.db
export NEXTBENCH_DEMO_MODE=true
uv run alembic upgrade head
uv run python -m nextbench.demo
pnpm --dir src/nextbench/web/frontend build
uv run uvicorn nextbench.app:app --host 0.0.0.0 --port 8000 --no-access-log
```

The demo contains 14 fictional projects, 42 steps and 5 weekly goals. It never
asserts current facts about the owner's real projects. Demo mode is forbidden in
production. In an Amp orb, run persistent servers with `amp orb service start`,
not a shell background job, and expose them through an Amp portal.

## Checks

```sh
just gate-expensive
pnpm --dir src/nextbench/web/frontend build
```

The backend transport tests use file-backed SQLite and the real MCP SDK transport.
Frontend tests exercise state and HTTP contracts with mocked HTTP; real browser
verification is separate. No live external authentication test runs automatically.

See [architecture and operations](docs/architecture.md),
[API and MCP](docs/api.md), and [development](docs/development.md).
The Dockerfile is a local build artifact, not deployment authorization. Production
requires HTTPS, configured Auth0 admission, a durable local SQLite volume, explicit
migrations and backups. Nothing creates or changes an Auth0 tenant automatically.

## License

[MIT](LICENSE)
