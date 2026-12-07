import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  CommandQueue,
  type Me,
  type ProfileSettings,
  type Snapshot,
  apiFetch,
  unsafe,
  visibleProjects,
} from "../lib/api";
import { Landing } from "./Landing";
import { ProjectEditor } from "./ProjectEditor";
import { Settings } from "./Settings";
import { Weekly } from "./Weekly";

export function Workspace() {
  const client = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: ({ signal }) => apiFetch<Me>("/api/me", { signal }),
    retry: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
  });
  const config = useQuery({
    queryKey: ["config"],
    queryFn: () => apiFetch<{ demo_mode: boolean }>("/api/config"),
    retry: false,
    enabled: me.isError,
    refetchOnWindowFocus: false,
  });
  const [loginError, setLoginError] = useState("");
  if (me.isPending)
    return (
      <div className="welcome">
        <Brand />
        <h1>Making room…</h1>
        <output>Opening your workspace.</output>
      </div>
    );
  if (me.isError)
    return (
      <Landing
        signInHref="/auth/login"
        refused={new URLSearchParams(window.location.search).get("refused") === "not_invited"}
      >
        {!(me.error instanceof ApiError && me.error.status === 401) && (
          <p role="alert">
            {me.error.message}{" "}
            <button type="button" onClick={() => me.refetch()}>
              Try again
            </button>
          </p>
        )}
        {config.data?.demo_mode === true && (
          <>
            <p className="helper">Explore the operator-configured synthetic demo workspace.</p>
            <button
              type="button"
              onClick={async () => {
                try {
                  await apiFetch("/auth/demo", unsafe("POST", "", {}));
                  client.clear();
                  window.location.assign("/");
                } catch (error) {
                  setLoginError(
                    error instanceof Error ? error.message : "Demo sign-in is unavailable.",
                  );
                }
              }}
            >
              Open local demo
            </button>
          </>
        )}
        {loginError && <p role="alert">{loginError}</p>}
      </Landing>
    );
  return <Authenticated key={me.data.user.id} me={me.data} />;
}

function Brand() {
  return (
    <div className="brand">
      <img className="logo" src="/nextbench.svg" alt="" />
      <strong>Nextbench</strong>
      <span className="brand-divider">/</span>
      <span>Workspace</span>
    </div>
  );
}

function Authenticated({ me }: { me: Me }) {
  const client = useQueryClient();
  const meRef = useRef(me);
  meRef.current = me;
  const portfolio = useQuery({
    queryKey: ["portfolio", me.user.id],
    queryFn: ({ signal }) => apiFetch<Snapshot>("/api/portfolio", { signal }),
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
    refetchOnWindowFocus: false,
  });
  // Browser-only profile settings; the editor's visibility helper reads them.
  const profile = useQuery({
    queryKey: ["profile", me.user.id],
    queryFn: ({ signal }) => apiFetch<ProfileSettings>("/api/profile", { signal }),
    retry: false,
  });
  const snapshotRef = useRef(portfolio.data);
  snapshotRef.current = portfolio.data;
  const [error, setError] = useState<unknown>();
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(0);
  const [tab, setTab] = useState("portfolio");
  const [selected, setSelected] = useState<string>();
  const [search, setSearch] = useState("");
  const [stage, setStage] = useState("All");
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [newStage, setNewStage] = useState("Incubator");
  const [dragged, setDragged] = useState<string | null>(null);
  const [editorEpoch, setEditorEpoch] = useState(0);
  const [previewEpoch, setPreviewEpoch] = useState(0);
  const queue = useRef<CommandQueue | null>(null);
  const authorize = useCallback(
    async (signal?: AbortSignal) => {
      const identity = await apiFetch<Me>("/api/me", { signal });
      if (signal?.aborted) throw new ApiError(401, "This workspace session has ended.");
      client.setQueryData(["me"], identity);
      if (identity.user.id !== me.user.id)
        throw new ApiError(
          401,
          "The signed-in account changed. Reopen your workspace before saving.",
        );
      meRef.current = identity;
    },
    [client, me.user.id],
  );
  useEffect(() => {
    const writer = new CommandQueue(
      () => {
        if (!snapshotRef.current) throw new Error("Portfolio has not loaded.");
        return snapshotRef.current;
      },
      () => meRef.current.csrf_token,
      (next) => {
        snapshotRef.current = next;
        client.setQueryData(["portfolio", me.user.id], next);
      },
      authorize,
    );
    queue.current = writer;
    return () => {
      writer.dispose();
      for (const resource of ["portfolio", "keys", "connections"])
        void client.cancelQueries({ queryKey: [resource, me.user.id] });
    };
  }, [client, me.user.id, authorize]);
  // Status 0: the write's response was lost, so its outcome is unknown.
  const unconfirmed = error instanceof ApiError && error.status === 0;
  const conflict = unconfirmed || (error instanceof ApiError && [412, 428].includes(error.status));
  async function command(operation: string, args: unknown, options?: { expectedRevision: number }) {
    setPending((p) => p + 1);
    setNotice("");
    try {
      if (!queue.current) throw new Error("Workspace is not ready.");
      await queue.current.run(operation, args, options);
      setError(undefined);
      setNotice("Changes saved.");
      if (operation === "import_replace") setEditorEpoch((n) => n + 1);
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setPending((p) => p - 1);
    }
  }
  const snapshot = portfolio.data;
  const selectedId = snapshot?.projects.some((p) => p.id === selected)
    ? selected
    : snapshot?.projects[0]?.id;
  const visible = snapshot ? visibleProjects(snapshot.projects, stage, search) : [];
  return (
    <div className="shell">
      <header className="top">
        <Brand />
        <div className="top-actions">
          <span className="user-name">{me.user.display_name}</span>
          <button
            type="button"
            onClick={async () => {
              try {
                await apiFetch("/auth/logout", unsafe("POST", me.csrf_token, {}));
                client.clear();
                window.location.replace("/");
              } catch (e) {
                setError(e);
              }
            }}
          >
            Sign out
          </button>
        </div>
      </header>
      <main>
        <div className="intro">
          <div>
            <h1>Make room for what’s next.</h1>
            <p className="subtitle">
              Your projects, ideas, and the next steps that move them forward.
            </p>
          </div>
          <div className="intro-right">
            {me.demo_mode ? "Demo workspace · synthetic content" : "Your working portfolio"}
            <br />
            {snapshot
              ? `${snapshot.projects.length} projects, one clear picture`
              : "A little space to think"}
          </div>
        </div>
        <nav className="tabs" aria-label="Workspace views">
          {[
            ["portfolio", "Portfolio"],
            ["weekly", "Weekly checklist"],
            ["settings", "Settings & access"],
          ].map(([id, label]) => (
            <button
              type="button"
              key={id}
              aria-current={tab === id ? "page" : undefined}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
          <output className="sync-status">
            {pending
              ? "Saving…"
              : notice || (snapshot ? `Revision ${snapshot.portfolio.revision}` : "")}
          </output>
        </nav>
        {error !== undefined && (
          <div className="warning" role="alert">
            <strong>
              {unconfirmed
                ? "That change was not confirmed. Your unsaved drafts are still here."
                : conflict
                  ? "The portfolio changed elsewhere. Your unsaved drafts are still here."
                  : "That change could not be completed."}
            </strong>
            <p>{error instanceof Error ? error.message : "Please try again."}</p>
            {conflict && (
              <button
                type="button"
                disabled={pending > 0}
                onClick={async () => {
                  const result = await portfolio.refetch();
                  if (result.isSuccess) {
                    snapshotRef.current = result.data;
                    queue.current?.reload();
                    setPreviewEpoch((n) => n + 1);
                    setError(undefined);
                    setNotice(
                      "Latest portfolio loaded. Review your retained drafts, then save explicitly.",
                    );
                  }
                }}
              >
                Reload latest portfolio, keep drafts
              </button>
            )}
            <button type="button" onClick={() => setError(undefined)}>
              Dismiss
            </button>
          </div>
        )}
        {portfolio.isPending && <output className="panel empty">Loading your portfolio…</output>}
        {portfolio.isError && (
          <div className="warning" role="alert">
            Could not load your portfolio.{" "}
            <button type="button" onClick={() => portfolio.refetch()}>
              Try again
            </button>
          </div>
        )}
        {snapshot && (
          <>
            <div hidden={tab !== "portfolio"} className="layout">
              <section className="panel">
                <div className="listhead">
                  <div className="list-title">
                    <h2>The portfolio</h2>
                    <button
                      type="button"
                      className="primary"
                      onClick={() => setCreating(!creating)}
                    >
                      + New project
                    </button>
                  </div>
                  <p className="count">
                    {visible.length} of {snapshot.projects.length} projects · your order, not a
                    ranking
                  </p>
                  {creating && (
                    <form
                      className="new-project"
                      onSubmit={async (e) => {
                        e.preventDefault();
                        const before = new Set(snapshot.projects.map((p) => p.id));
                        if (await command("create_project", { name, stage: newStage })) {
                          const created = snapshotRef.current?.projects.find(
                            (p) => !before.has(p.id),
                          );
                          if (created) setSelected(created.id);
                          setName("");
                          setCreating(false);
                        }
                      }}
                    >
                      <label>
                        Project name
                        <input
                          required
                          disabled={pending > 0}
                          autoComplete="off"
                          value={name}
                          onChange={(e) => setName(e.target.value)}
                          placeholder="A new possibility"
                        />
                      </label>
                      <label>
                        Stage
                        <select
                          disabled={pending > 0}
                          value={newStage}
                          onChange={(e) => setNewStage(e.target.value)}
                        >
                          {snapshot.stages.map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      </label>
                      <button type="submit" className="primary" disabled={pending > 0}>
                        Create project
                      </button>
                      <button type="button" onClick={() => setCreating(false)}>
                        Cancel
                      </button>
                    </form>
                  )}
                  <label className="search-label">
                    Search projects
                    <input
                      className="search"
                      type="search"
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder="Name, summary, direction, or stage"
                    />
                  </label>
                  <div className="filters" aria-label="Filter by stage">
                    {["All", ...snapshot.stages].map((s) => (
                      <button
                        key={s}
                        type="button"
                        className="filter"
                        aria-pressed={stage === s}
                        onClick={() => setStage(s)}
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                  <p className="helper">
                    Drag to insert before a project. Alt + ↑ / ↓ or the arrow buttons move through
                    the full list, even when filtered.
                  </p>
                </div>
                <div className="list">
                  {visible.map((p) => {
                    const index = snapshot.projects.findIndex((item) => item.id === p.id);
                    return (
                      <div
                        key={p.id}
                        className={`row-wrap ${selectedId === p.id ? "selected" : ""} ${dragged === p.id ? "dragging" : ""}`}
                        draggable
                        onDragStart={(e) => {
                          setDragged(p.id);
                          e.dataTransfer.setData("text/plain", p.id);
                        }}
                        onDragEnd={() => setDragged(null)}
                        onDragOver={(e) => {
                          e.preventDefault();
                          e.dataTransfer.dropEffect = "move";
                        }}
                        onDrop={(e) => {
                          e.preventDefault();
                          if (dragged && dragged !== p.id)
                            void command("move_project", {
                              project_id: dragged,
                              before_project_id: p.id,
                            });
                          setDragged(null);
                        }}
                      >
                        <span className="drag-handle" aria-hidden="true">
                          ⠿
                        </span>
                        <button
                          type="button"
                          className="row"
                          aria-label={`Open ${p.name}`}
                          aria-current={selectedId === p.id ? "true" : undefined}
                          onClick={() => setSelected(p.id)}
                          onKeyDown={(e) => {
                            if (e.altKey && ["ArrowUp", "ArrowDown"].includes(e.key)) {
                              e.preventDefault();
                              void command("move_project", {
                                project_id: p.id,
                                direction: e.key === "ArrowUp" ? "up" : "down",
                              });
                            }
                          }}
                        >
                          <span className="row-main">
                            <span className="row-name">{p.name}</span>
                            <span className="row-sub">
                              {p.summary || "An idea with room to grow"}
                            </span>
                          </span>
                          <span
                            className={`pill ${["Pre-release", "On deck"].includes(p.stage) ? "warm" : ""}`}
                          >
                            {p.stage}
                          </span>
                        </button>
                        <div className="row-order">
                          <button
                            type="button"
                            disabled={index === 0}
                            aria-label={`Move ${p.name} up`}
                            onClick={() =>
                              command("move_project", { project_id: p.id, direction: "up" })
                            }
                          >
                            ↑
                          </button>
                          <button
                            type="button"
                            disabled={index === snapshot.projects.length - 1}
                            aria-label={`Move ${p.name} down`}
                            onClick={() =>
                              command("move_project", { project_id: p.id, direction: "down" })
                            }
                          >
                            ↓
                          </button>
                        </div>
                      </div>
                    );
                  })}
                  {!visible.length && (
                    <div className="empty">
                      <h3>
                        {snapshot.projects.length
                          ? "Nothing matches just yet."
                          : "Every project starts with a little room."}
                      </h3>
                      <p>
                        {snapshot.projects.length
                          ? "Try another search or stage. Your full portfolio order stays intact."
                          : "Add your first project. Capture where it stands, where it’s going, and one next step."}
                      </p>
                    </div>
                  )}
                </div>
                {!!visible.length && (
                  <div
                    className="list-end"
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      if (dragged)
                        void command("move_project", {
                          project_id: dragged,
                          before_project_id: null,
                        });
                      setDragged(null);
                    }}
                  >
                    Drop here to move to the end of the full portfolio
                  </div>
                )}
              </section>
              <aside className="panel detail" aria-label="Project editor">
                {snapshot.projects.map((p) => (
                  <div key={`${editorEpoch}:${p.id}`} hidden={p.id !== selectedId}>
                    <ProjectEditor
                      project={p}
                      stages={snapshot.stages}
                      command={command}
                      profile={profile.data ?? {}}
                    />
                  </div>
                ))}
                {!snapshot.projects.length && (
                  <div className="empty">
                    <span className="empty-sprout" aria-hidden="true">
                      ✳
                    </span>
                    <h2>A place for what’s next.</h2>
                    <p>
                      Choose “New project” to begin.
                      <br />
                      Nothing is ranked. You set the order.
                    </p>
                  </div>
                )}
              </aside>
            </div>
            <div hidden={tab !== "weekly"}>
              <Weekly key={editorEpoch} snapshot={snapshot} command={command} />
            </div>
            {tab === "settings" && (
              <Settings
                ownerId={me.user.id}
                authorize={authorize}
                previewEpoch={previewEpoch}
                snapshot={snapshot}
                command={command}
                csrf={me.csrf_token}
                report={setError}
              />
            )}
          </>
        )}
      </main>
      <footer className="footer">
        <span>Nextbench · A working portfolio</span>
        <span>Small steps. Room to think.</span>
      </footer>
    </div>
  );
}
