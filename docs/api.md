# API and MCP

All private responses are no-store. Errors use HTTP status and `detail` (OAuth
uses `error`/`error_description`). `/healthz` is liveness; `/readyz` requires a
reachable migrated database. REST content lives under `/api`:

| Method/path | Contract |
| --- | --- |
| GET /api/config | Public demo-mode flag only |
| POST /api/access-requests | Public `{email, website}` from the homepage; 202 `{"requested": true}` |
| GET /api/me | Browser identity and session-bound CSRF token |
| GET /api/portfolio | Full owned snapshot and revision ETag |
| GET /api/projects?q=&stage= | Filtered projects in full-list relative order |
| GET /api/backup | Portable `nextbench-portfolio-v1` content JSON |
| POST /api/import/preview | Validate backup, return digest/counts/expected_revision |
| POST /api/commands/{operation} | Validated command JSON plus quoted If-Match revision |

For example, creating a project uses operation `create_project`, JSON
`{"name":"Example","stage":"Incubator"}`, and `If-Match: "0"`. A successful
content read/write response contains `portfolio`, `projects`, `weekly_goals`,
`current_week` and `stages`; write-only credentials receive only portfolio revision.
Browser writes also require `X-CSRF-Token` and exact Origin. A missing revision is
428; a stale revision is 412; validation is 422. Read/review/reapply deliberately
after conflicts rather than automatically retrying a stale command.

Commands and their exact input schemas are in `dtos/content.py`:

- `create_project`, `update_project`, `delete_project`, `move_project`.
- `add_step`, `update_step`, `delete_step`.
- `create_goal`, `update_goal`, `delete_goal`, `move_goal`, `carry_forward`.
- `update_settings`, `import_replace`.

Update commands take an entity id and a `fields` patch. Deletes require
`confirm:true`. `import_replace` requires validated `backup`, matching `digest`,
`confirm:true` and the preview's revision. Never send credentials/ownership in
backup JSON. Request bodies and exported content are bounded.

## Public profiles

A portfolio may publish a profile at `/@{handle}`. Each project has a
`visibility` of `private` (default), `summary` or `full`, set with
`create_project`/`update_project` like any other field (so API keys and MCP can
change it) and carried in backups. Notes and weekly goals are never public.

| Method/path | Contract |
| --- | --- |
| GET /api/public/{handle} | Anonymous. Owner handle/display name and visible projects in full-list order: Summary has id, name, stage, summary, repository_url; Full adds direction, open `next_steps` and steps completed in the last 30 days (`recently_done`, owner-timezone dates) |
| GET /api/public/{handle}/projects/{id} | Anonymous. One Full project |
| GET/PUT /api/profile | Browser session only. `{handle, public_display_name, profile_public}` |

Every missing case (unknown handle, profile off, private, Summary or foreign
project) is the same 404. Public responses are no-store and `X-Robots-Tag:
noindex` and never read or set cookies. Handles are 3–30 lowercase letters,
digits or dashes, unique, reserved words excluded, and are written once: 409
`handle_taken`/`handle_locked`; 422 `handle_required` to turn a profile on
without one. Bearer credentials cannot read or change profile settings.

## Access requests

`POST /api/access-requests` is the one write that needs no sign-in. It requires
the exact Origin, lowercases the email, stores it once and always answers 202
with the same body, so it never reveals whether an email was requested or
admitted. A non-empty hidden `website` field is answered but not stored. It is
limited to 10 per client address a minute and `ACCESS_REQUESTS_PER_HOUR` new
requests an hour overall (429). It never admits anyone; admission is still
`ALLOWED_EMAILS`.

## Browser-only credentials

`GET /auth/login` starts Auth0 sign-in, `/auth/callback` completes it,
`POST /auth/logout` revokes the current session. A verified identity that is not on
the allowlist is redirected from the callback to `/?refused=not_invited`, which
shows the access request form; nothing is provisioned. `/auth/demo` exists only as an
explicit local/test feature and is unusable in production.

`GET/POST /api/keys` lists/creates scoped keys; `PATCH/DELETE /api/keys/{id}`
renames/revokes an owned key. Creation takes `name`, `scope` and
`expires_in_days` (null or 1–3650). Only creation returns the raw `token`.
`GET /api/connections` and `DELETE /api/connections/{id}` manage MCP OAuth grants.
Bearer keys cannot manage keys/connections or mint OAuth credentials.

## MCP

Streamable HTTP endpoint: exact `/mcp` (not `/mcp/`). Requires an explicit bearer
API key or app-issued MCP OAuth access token; cookies alone never authenticate it.
Tools are `portfolio`, `export_backup`, `preview_import`, plus the same named
content commands listed above. Mutation arguments are `{args, expected_revision}`;
revision is a strict nonnegative integer, never a string/boolean/float.
There is no SQL tool or separate weaker MCP authorization implementation.

Discovery is published at `/.well-known/oauth-protected-resource/mcp` (also the
root resource-metadata path) and `/.well-known/oauth-authorization-server`.
Authorization `/oauth/authorize` leads to browser-bound `/oauth/consent`, an
anti-framed HTML page (with `/oauth/consent.js` and `/oauth/consent.css`) that
also renders 401/404 explanations for signed-out or expired requests;
`/oauth/token` accepts authorization_code and rotating refresh_token grants.
Use PKCE S256 and resource `{NEXTBENCH_BASE_URL}/mcp`. CIMD URL clients and a
limited public-client `/oauth/register` fallback are supported. No client-secret,
password or client-credentials grant is offered. `offline_access` requests a
refresh token; content scopes remain explicit and least-privilege.
