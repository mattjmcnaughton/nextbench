# Nextbench frontend

React 19, TanStack Query, and TanStack Router. The green/cream two-pane portfolio
preserves a single user-controlled order, not a ranking. All content comes from the
API; demo content must be seeded by the backend operator.

## Toolchain and checks

Use Node **22.21.1** and pnpm **10.23.0**. From this directory:

```sh
pnpm install --frozen-lockfile
pnpm build
pnpm typecheck
pnpm lint
pnpm test
```

If the installed pnpm differs, use `npx -p node@22.21.1 -p pnpm@10.23.0 pnpm`
instead of `pnpm`. Build/typecheck run Vite's route generation **before** TypeScript.
`src/routeTree.gen.ts`, `dist`, and `.tanstack` are generated and excluded from
Biome. The lockfile is committed. No extra UI library is used.

`pnpm-workspace.yaml` enforces a seven-day package release age. Its reviewed
`allowBuilds` map permits only esbuild's platform-binary installation. The matching
`onlyBuiltDependencies`/`ignoredBuiltDependencies` lists support pnpm 10.23;
Biome ships its platform binary as an optional dependency, and MSW's optional
worker-copy script is unnecessary for these fetch-mocked tests.

## Development / production

`pnpm dev` runs Vite. `/api` and `/auth` proxy to the backend at port 8000 without
rewriting the browser's Origin. Configure the backend's expected public base URL
for the browser origin. Production serves `dist/` from FastAPI on the same origin.
The browser always includes cookies and sends CSRF headers on unsafe requests;
the browser itself supplies Origin. No bearer token is stored in browser storage.
Public `GET /api/config` must return `{demo_mode: boolean}`; demo sign-in appears
only when explicitly enabled, while Auth0 sign-in remains available otherwise.

## Editing and conflicts

Project editors stay mounted by id while switching projects, filters, and views.
Fields initialize once and save explicitly, so receiving a new full snapshot cannot
clobber the first keystroke or a dirty draft. Unsaved drafts are memory-only and
do not survive a page reload or sign-out. A single command queue uses the latest
accepted revision. A 412/428 blocks subsequent writes until explicit reload; the
reload keeps editor drafts and never silently retries the failed command. Review
retained drafts before saving again. Import replacement is explicit and resets
old editors only after success. Logout clears query caches and reloads the page,
discarding all in-memory drafts. API key secrets appear only once in component
state and disappear when leaving Settings.

Portfolio and credential caches are scoped by authenticated user ID. Identity is
refreshed on focus/reconnect and checked again before each queued write. Account
changes unmount the old owner's drafts, abort outgoing requests, retire queued
writes, and ignore late results. A retired response cannot populate another
owner's cache.

Import confirmations carry the preview's `expected_revision`, not the queue's
latest revision. Portfolio changes or conflict reloads expire the preview, and
the queue rechecks the binding when the import actually starts. Step and goal
editors reconcile pristine fields from new snapshots, preserve dirty fields and
typing during saves, and send only per-field dirty patches. Removed project
links become no link without discarding goal text.

## Verification scope

Vitest/Testing Library cover draft preservation, explicit conflict reload, filtered
full-order keyboard/touch/drag command arguments, serialized revisions, headers,
timezone-safe date-only values, account switches with late responses, preview
revision binding, and field-level reconciliation. They mock HTTP, not browser layout. Combined
backend/browser inspection, Auth0 acceptance, screenshots, and video are separate
checks once the server and operator-seeded synthetic portfolio are ready.
