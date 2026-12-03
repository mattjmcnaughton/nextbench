# Nextbench

**Make room for what's next.** Nextbench is a private home for every software
project you are building: one ordered list, each project's direction and next
steps, and a short weekly checklist. It works with MCP, so Claude, Codex and
any other MCP client can read and update the same list you do.

**[Request access on the Nextbench homepage →](https://nextbench.mattjmcnaughton.com)**

Nextbench is invite only, and each portfolio belongs to one person. Leave your
email on the homepage; once it is approved, sign in at the same address.

![The Nextbench homepage](docs/screenshots/landing.png)

## Why use it

- **An order you choose.** Every project sits in one list, in the order you set.
  Seven stages (Improving, Stable, Pre-release, Incubator, On deck, Considering,
  Tooling) add context without ranking anything for you, and filtering never
  reshuffles your order.
- **The next step, always visible.** Each project keeps its summary, direction,
  notes, repository link and dated next steps, so you pick up where you left off
  instead of rebuilding context.
- **A weekly checklist.** Choose this week's goals, link them to projects, and
  carry unfinished ones forward. Last week's record stays as it was.
- **Your agents work from the same list.** Ask Claude "what should I work on this
  afternoon?" or have Codex add a next step when it finishes a task.
- **Safe to share with agents.** API keys can be limited to read, write, delete or
  import, agents use the same validated operations as the app, and a conflicting
  edit keeps your draft for review instead of overwriting it.
- **A backup you own.** Export the whole portfolio as JSON at any time.

![Portfolio: the ordered project list and one project's details and next steps](docs/screenshots/portfolio.png)

![Weekly checklist with goals linked to projects](docs/screenshots/weekly.png)

![Settings: scoped API keys for MCP clients](docs/screenshots/settings.png)

The screenshots use the synthetic demo portfolio described below; the projects are
fictional. [How they were captured](docs/screenshots/README.md).

## Connect an MCP client

The MCP endpoint is:

```text
https://nextbench.mattjmcnaughton.com/mcp
```

It uses streamable HTTP and needs either OAuth sign-in or an API key; your
browser session alone never authorizes it. Its tools are `portfolio`,
`export_backup`, `preview_import` and the content commands in
[API and MCP](docs/api.md#mcp). There is no SQL tool.

**OAuth.** Add the endpoint as a remote MCP server and the client opens a browser
to sign in and approve access. Nextbench publishes OAuth discovery and supports
client metadata documents and dynamic registration. Clients usually request full
content access, including import; use an API key to limit what an agent can do.
Revoke a client in **Settings & access → OAuth connections**.

```sh
# Claude Code: add, then run /mcp in a session to sign in
claude mcp add --transport http nextbench https://nextbench.mattjmcnaughton.com/mcp

# Codex: add starts sign-in; run `codex mcp login nextbench` if it didn't
codex mcp add nextbench --url https://nextbench.mattjmcnaughton.com/mcp
```

In Claude Desktop or claude.ai, add a custom connector with the same URL.

**API key.** In **Settings & access → API keys**, create a key with only the
access the client needs and copy it; it is shown once. Put it in the
`NEXTBENCH_API_KEY` environment variable (for example from a password manager)
and send it as a bearer token:

```toml
# ~/.codex/config.toml
[mcp_servers.nextbench]
url = "https://nextbench.mattjmcnaughton.com/mcp"
bearer_token_env_var = "NEXTBENCH_API_KEY"
```

```sh
# Claude Code stores the expanded header, so the key is saved in its config
claude mcp add --transport http nextbench https://nextbench.mattjmcnaughton.com/mcp \
  --header "Authorization: Bearer $NEXTBENCH_API_KEY"
```

Every write names the portfolio revision it read. A stale write is refused, so an
agent rereads and tries again deliberately rather than overwriting your changes.

## Approving access requests

Emails left on the homepage are stored once each and never logged; the form
gives the same answer whether or not an email was already requested or
approved. A request is not an admission. To list them, run this in a trusted
terminal with the production `NEXTBENCH_DATABASE_URL`:

```sh
uv run python -m nextbench.access_requests
```

To let someone in, add their email to `NEXTBENCH_ALLOWED_EMAILS` and redeploy.
Someone who signs in before then is sent back to the homepage with the form.

## How it is built

React + FastAPI, Postgres (Neon) in production and SQLite locally, Auth0 browser
sign-in, scoped API keys, and an app-issued OAuth MCP server. No arbitrary SQL or
shared portfolios.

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

The backend tests use file-backed SQLite by default, or Postgres when
`NEXTBENCH_TEST_DATABASE_URL` is set, and the real MCP SDK transport.
Frontend tests exercise state and HTTP contracts with mocked HTTP; real browser
verification is separate. No live external authentication test runs automatically.

See [architecture and operations](docs/architecture.md),
[API and MCP](docs/api.md), and [development](docs/development.md).
The Dockerfile is a local build artifact, not deployment authorization. Production
requires HTTPS, configured Auth0 admission, Postgres (Neon), explicit migrations
and provider restore history. Nothing creates or changes an Auth0 tenant automatically.

## License

[MIT](LICENSE)
