import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { type Command, type Snapshot, apiFetch, unsafe } from "../lib/api";
import { ProfileSettingsPanel } from "./ProfileSettings";

interface Key {
  id: string;
  name: string;
  scope: string;
  created_at: string | number;
  expires_at: string | number | null;
  revoked_at: string | number | null;
}
interface Connection {
  id: string;
  name?: string;
  client_name?: string;
  scope?: string;
  created_at?: string | number;
}
interface Preview {
  digest: string;
  expected_revision: number;
  epoch: number;
  summary: { projects: number; next_steps: number; weekly_goals: number };
}
export function Settings({
  snapshot,
  command,
  csrf,
  report,
  ownerId,
  authorize,
  previewEpoch,
}: {
  snapshot: Snapshot;
  command: Command;
  csrf: string;
  report: (error: unknown) => void;
  ownerId: string;
  authorize: (signal?: AbortSignal) => Promise<void>;
  previewEpoch: number;
}) {
  const client = useQueryClient();
  const controller = useRef(new AbortController());
  useEffect(() => {
    const active = new AbortController();
    controller.current = active;
    return () => active.abort();
  }, []);
  const [zone, setZone] = useState(snapshot.portfolio.time_zone);
  const [backup, setBackup] = useState<unknown>();
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [scope, setScope] = useState("portfolio:read");
  const [expiry, setExpiry] = useState("30");
  const [token, setToken] = useState("");
  const previewValid =
    preview?.expected_revision === snapshot.portfolio.revision && preview.epoch === previewEpoch;
  const keys = useQuery({
    queryKey: ["keys", ownerId],
    queryFn: ({ signal }) => apiFetch<{ keys: Key[] }>("/api/keys", { signal }),
    retry: false,
  });
  const connections = useQuery({
    queryKey: ["connections", ownerId],
    queryFn: ({ signal }) =>
      apiFetch<{ connections: Connection[] }>("/api/connections", { signal }),
    retry: false,
  });
  async function accountRequest(path: string, method: string, body?: unknown) {
    setBusy(true);
    try {
      const signal = controller.current.signal;
      await authorize(signal);
      if (signal.aborted) return false;
      const result = await apiFetch<{ token?: string }>(path, {
        ...unsafe(method, csrf, body),
        signal,
      });
      if (signal.aborted) return false;
      if (result?.token) setToken(result.token);
      await client.invalidateQueries({
        queryKey: [path.includes("connections") ? "connections" : "keys", ownerId],
      });
      return true;
    } catch (error) {
      report(error);
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function loadPreview(value: unknown) {
    const signal = controller.current.signal;
    await authorize(signal);
    if (signal.aborted) return;
    const result = await apiFetch<Preview>("/api/import/preview", {
      ...unsafe("POST", csrf, value),
      signal,
    });
    if (!signal.aborted) {
      setBackup(value);
      setPreview({ ...result, epoch: previewEpoch });
    }
  }
  return (
    <div className="settings-grid">
      <section className="panel">
        <div className="detail-inner">
          <h2>Your workspace</h2>
          <form
            className="editor"
            onSubmit={(e) => {
              e.preventDefault();
              void command("update_settings", { time_zone: zone });
            }}
          >
            <label>
              Time zone
              <input
                required
                value={zone}
                onChange={(e) => setZone(e.target.value)}
                placeholder="America/New_York"
              />
            </label>
            <p className="helper">
              Use an IANA time zone. Weekly planning follows your portfolio’s time zone; due dates
              remain calendar dates.
            </p>
            <button type="submit" className="primary">
              Save time zone
            </button>
          </form>
          <section className="block">
            <h3>A backup you own</h3>
            <p className="copy">
              Export your complete portfolio, next steps, and weekly goals. Keys and sign-in
              credentials are not content backups.
            </p>
            <button
              type="button"
              onClick={async () => {
                try {
                  await authorize(controller.current.signal);
                  const data = await apiFetch<unknown>("/api/backup");
                  const url = URL.createObjectURL(
                    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
                  );
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = "nextbench-backup.json";
                  a.click();
                  setTimeout(() => URL.revokeObjectURL(url), 1000);
                } catch (error) {
                  report(error);
                }
              }}
            >
              Export backup
            </button>
          </section>
          <section className="block">
            <h3>Replace from a backup</h3>
            <p className="copy">
              Preview first. Importing replaces all current portfolio content. Export a backup
              before continuing.
            </p>
            <label className="file-label">
              Choose JSON backup
              <input
                type="file"
                accept=".json,application/json"
                disabled={busy}
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  setPreview(undefined);
                  setBackup(undefined);
                  if (!file) return;
                  setBusy(true);
                  try {
                    const value: unknown = JSON.parse(await file.text());
                    await loadPreview(value);
                  } catch (error) {
                    report(error);
                  } finally {
                    setBusy(false);
                    e.target.value = "";
                  }
                }}
              />
            </label>
            {preview && (
              <div className="import-preview">
                <h4>Replacement preview</h4>
                <p>
                  {preview.summary.projects} projects · {preview.summary.next_steps} next steps ·{" "}
                  {preview.summary.weekly_goals} weekly goals
                </p>
                <p>This replaces your current content. This cannot be undone without a backup.</p>
                <p>Previewed at revision {preview.expected_revision}.</p>
                {!previewValid && (
                  <>
                    <p role="alert">
                      This preview expired. Preview again after portfolio changes or a conflict
                      reload.
                    </p>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        try {
                          await loadPreview(backup);
                        } catch (error) {
                          report(error);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      Refresh preview
                    </button>
                  </>
                )}
                <button
                  className="danger"
                  type="button"
                  disabled={busy || !previewValid}
                  onClick={async () => {
                    setBusy(true);
                    if (
                      await command(
                        "import_replace",
                        {
                          backup,
                          digest: preview.digest,
                          confirm: true,
                        },
                        { expectedRevision: preview.expected_revision },
                      )
                    ) {
                      setPreview(undefined);
                      setBackup(undefined);
                    }
                    setBusy(false);
                  }}
                >
                  Confirm replacement
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPreview(undefined);
                    setBackup(undefined);
                  }}
                >
                  Cancel
                </button>
              </div>
            )}
          </section>
        </div>
      </section>
      <section className="panel">
        <div className="detail-inner">
          <h2>Connected tools</h2>
          <p className="copy">
            Give an API or MCP client the access it needs. Create keys here in the browser; treat
            them like passwords.
          </p>
          <h3>API keys</h3>
          {keys.isError && (
            <p role="alert">
              Could not load keys.{" "}
              <button type="button" onClick={() => keys.refetch()}>
                Retry
              </button>
            </p>
          )}
          {keys.isPending && <p className="helper">Loading keys…</p>}
          <ul className="access-list">
            {keys.data?.keys.map((key) => (
              <li key={key.id}>
                <KeyEntry item={key} busy={busy} request={accountRequest} />
              </li>
            ))}
          </ul>
          {keys.data?.keys.length === 0 && <p className="helper">No API keys yet.</p>}
          <form
            className="editor block"
            onSubmit={async (e) => {
              e.preventDefault();
              if (
                await accountRequest("/api/keys", "POST", {
                  name,
                  scope,
                  expires_in_days: expiry === "never" ? null : 30,
                })
              )
                setName((current) => (current === name ? "" : current));
            }}
          >
            <label>
              Key name
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="My planning assistant"
              />
            </label>
            <label>
              Access
              <select value={scope} onChange={(e) => setScope(e.target.value)}>
                <option value="portfolio:read">Read portfolio</option>
                <option value="portfolio:read portfolio:write">Read and write portfolio</option>
                <option value="portfolio:read portfolio:write portfolio:delete">
                  Read, write, and delete content
                </option>
                <option value="portfolio:read portfolio:write portfolio:delete portfolio:import">
                  Full content access, including import
                </option>
              </select>
            </label>
            <label>
              Expiration
              <select value={expiry} onChange={(e) => setExpiry(e.target.value)}>
                <option value="30">30 days</option>
                <option value="never">Never expires</option>
              </select>
            </label>
            <button type="submit" className="primary" disabled={busy}>
              Create key
            </button>
          </form>
          {token && (
            <div className="token-box" aria-live="polite">
              <h3>Copy your key now</h3>
              <p>This key is shown only once. It disappears when you leave this page.</p>
              <textarea aria-label="New API key (shown once)" readOnly value={token} />
              <button
                type="button"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(token);
                  } catch (error) {
                    report(error);
                  }
                }}
              >
                Copy key
              </button>
              <button type="button" onClick={() => setToken("")}>
                I’ve saved it
              </button>
            </div>
          )}
          <section className="block">
            <h3>OAuth connections</h3>
            {connections.isError && (
              <p role="alert">
                Could not load connections.{" "}
                <button type="button" onClick={() => connections.refetch()}>
                  Retry
                </button>
              </p>
            )}
            {connections.isPending && <p className="helper">Loading connections…</p>}
            {connections.data?.connections.length === 0 && (
              <p className="helper">No connected clients.</p>
            )}
            <ul className="access-list">
              {connections.data?.connections.map((c) => (
                <li key={c.id}>
                  <strong>{c.name ?? c.client_name ?? "Connected client"}</strong>
                  <p className="helper">{c.scope}</p>
                  <Revoke
                    label="Disconnect"
                    busy={busy}
                    action={() =>
                      accountRequest(`/api/connections/${encodeURIComponent(c.id)}`, "DELETE")
                    }
                  />
                </li>
              ))}
            </ul>
          </section>
        </div>
      </section>
      <ProfileSettingsPanel
        ownerId={ownerId}
        csrf={csrf}
        authorize={authorize}
        snapshot={snapshot}
      />
    </div>
  );
}

function KeyEntry({
  item,
  busy,
  request,
}: {
  item: Key;
  busy: boolean;
  request: (path: string, method: string, body?: unknown) => Promise<boolean>;
}) {
  const [name, setName] = useState(item.name);
  return (
    <>
      <form
        className="inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          void request(`/api/keys/${encodeURIComponent(item.id)}`, "PATCH", { name });
        }}
      >
        <input
          aria-label="API key name"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button type="submit" disabled={busy || name === item.name}>
          Rename
        </button>
      </form>
      <p className="helper">
        {item.scope}
        <br />
        Created {timestampDate(item.created_at)} ·{" "}
        {item.revoked_at
          ? "Revoked"
          : item.expires_at
            ? `Expires ${timestampDate(item.expires_at)}`
            : "No expiration"}
      </p>
      {!item.revoked_at && (
        <Revoke
          label="Revoke key"
          busy={busy}
          action={() => request(`/api/keys/${encodeURIComponent(item.id)}`, "DELETE")}
        />
      )}
    </>
  );
}
function timestampDate(value: string | number) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unknown date" : date.toISOString().slice(0, 10);
}

function Revoke({
  label,
  busy,
  action,
}: { label: string; busy: boolean; action: () => Promise<boolean> }) {
  const [confirm, setConfirm] = useState(false);
  return confirm ? (
    <div>
      <span>Remove this access? </span>
      <button
        type="button"
        className="danger"
        disabled={busy}
        onClick={async () => {
          if (await action()) setConfirm(false);
        }}
      >
        Confirm
      </button>
      <button type="button" onClick={() => setConfirm(false)}>
        Cancel
      </button>
    </div>
  ) : (
    <button type="button" className="text-button danger" onClick={() => setConfirm(true)}>
      {label}…
    </button>
  );
}
