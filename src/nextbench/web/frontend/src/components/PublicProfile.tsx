import { useQuery } from "@tanstack/react-query";
import {
  ApiError,
  type PublicOwner,
  type PublicProfile,
  type PublicProject,
  apiFetch,
} from "../lib/api";

/** Owner's calendar date (ISO) as "Dec 6"; never shifted by the visitor's zone. */
export function shortDate(iso: string) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

const PREVIEW = 3;

function StagePill({ stage }: { stage: string }) {
  return (
    <span className={`pill ${["Pre-release", "On deck"].includes(stage) ? "warm" : ""}`}>
      {stage}
    </span>
  );
}

function PublicTop({ handle }: { handle: string }) {
  return (
    <header className="top">
      <div className="brand">
        <span className="logo" aria-hidden="true">
          ✳
        </span>
        <strong>Nextbench</strong>
        <span className="brand-divider">/</span>
        <span>@{handle}</span>
      </div>
      <a className="pp-quiet-link" href="/">
        Keep your own portfolio →
      </a>
    </header>
  );
}

function Repo({ url }: { url: string | null }) {
  if (!url || !/^https?:\/\//i.test(url)) return null;
  return (
    <a className="repo" href={url} target="_blank" rel="noreferrer">
      {url.replace(/^https?:\/\//i, "")} ↗
    </a>
  );
}

function Steps({ project, preview }: { project: PublicProject; preview?: boolean }) {
  const next = project.next_steps ?? [];
  const done = project.recently_done ?? [];
  return (
    <div className="pp-steps">
      <div>
        <h4>
          Up next <span className="count">{next.length}</span>
        </h4>
        {next.length ? (
          <ul className="pp-list">
            {(preview ? next.slice(0, PREVIEW) : next).map((s, index) => (
              <li key={`${index}:${s.text}`}>
                <span className="pp-dot" aria-hidden="true" />
                <span>{s.text}</span>
                {s.due_on && <span className="pp-date">by {shortDate(s.due_on)}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="helper">Nothing queued right now.</p>
        )}
      </div>
      <div>
        <h4>
          Recently done <span className="count">last 30 days</span>
        </h4>
        {done.length ? (
          <ul className="pp-list pp-done">
            {(preview ? done.slice(0, PREVIEW) : done).map((s, index) => (
              <li key={`${index}:${s.text}`}>
                <span className="pp-check" aria-hidden="true">
                  ✓
                </span>
                <span>{s.text}</span>
                <span className="pp-date">{shortDate(s.completed_on)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="helper">Nothing finished in the last 30 days.</p>
        )}
      </div>
    </div>
  );
}

function Footer() {
  return (
    <footer className="footer">
      <span>Shared from Nextbench · A working portfolio</span>
      <span>Notes and weekly goals stay private.</span>
    </footer>
  );
}

const projectHref = (owner: PublicOwner, id: string) =>
  `/@${owner.handle}/projects/${encodeURIComponent(id)}`;

/** `/@handle`: visible projects in the owner's order, Summary and Full mixed. */
export function ProfileView({ profile }: { profile: PublicProfile }) {
  const { owner, projects } = profile;
  return (
    <div className="shell">
      <PublicTop handle={owner.handle} />
      <main>
        <div className="intro">
          <div>
            <h1>{owner.display_name}</h1>
            <p className="subtitle">What I’m building, what’s next, and what just got done.</p>
          </div>
          <div className="intro-right">
            @{owner.handle}
            <br />
            {projects.length} {projects.length === 1 ? "project" : "projects"}
          </div>
        </div>
        {projects.length ? (
          <ol className="pp-cards">
            {projects.map((p) =>
              p.visibility === "full" ? (
                <li key={p.id} className="panel pp-card">
                  <div className="pp-card-head">
                    <h2>
                      <a href={projectHref(owner, p.id)}>{p.name}</a>
                    </h2>
                    <StagePill stage={p.stage} />
                  </div>
                  {p.summary && <p className="copy">{p.summary}</p>}
                  <Repo url={p.repository_url} />
                  {p.direction && (
                    <div className="pp-direction">
                      <h4>Direction</h4>
                      <p className="copy">{p.direction}</p>
                    </div>
                  )}
                  <Steps project={p} preview />
                  {((p.next_steps?.length ?? 0) > PREVIEW ||
                    (p.recently_done?.length ?? 0) > PREVIEW) && (
                    <a className="pp-quiet-link" href={projectHref(owner, p.id)}>
                      See all of {p.name} →
                    </a>
                  )}
                </li>
              ) : (
                <li key={p.id} className="panel pp-card pp-card-summary">
                  <div className="pp-card-head">
                    <h3>{p.name}</h3>
                    <StagePill stage={p.stage} />
                  </div>
                  {p.summary && <p className="copy">{p.summary}</p>}
                  <Repo url={p.repository_url} />
                </li>
              ),
            )}
          </ol>
        ) : (
          <div className="panel empty">
            <h3>Nothing shared yet.</h3>
            <p>Check back soon.</p>
          </div>
        )}
      </main>
      <Footer />
    </div>
  );
}

/** `/@handle/projects/:id`: Full projects only; anything else is the 404. */
export function ProjectView({ owner, project }: { owner: PublicOwner; project: PublicProject }) {
  return (
    <div className="shell">
      <PublicTop handle={owner.handle} />
      <main className="pp-project">
        <a className="pp-quiet-link pp-back" href={`/@${owner.handle}`}>
          ← {owner.display_name}
        </a>
        <div className="panel detail-inner">
          <div className="detail-top">
            <div>
              <span className="section-caption">Project</span>
              <h2>{project.name}</h2>
            </div>
            <StagePill stage={project.stage} />
          </div>
          {project.summary && <p className="copy">{project.summary}</p>}
          <Repo url={project.repository_url} />
          {project.direction && (
            <section className="block">
              <h3>Direction</h3>
              <p className="copy">{project.direction}</p>
            </section>
          )}
          <section className="block">
            <Steps project={project} />
          </section>
        </div>
      </main>
      <Footer />
    </div>
  );
}

/** One page for every missing case: unknown handle, profile off, hidden project. */
export function PublicNotFound() {
  return (
    <div className="welcome">
      <div className="brand">
        <span className="logo" aria-hidden="true">
          ✳
        </span>
        <strong>Nextbench</strong>
      </div>
      <h1>Nothing here.</h1>
      <p>This profile or project isn’t shared, or it doesn’t exist.</p>
      <a className="primary button-link" href="/">
        Go to Nextbench
      </a>
    </div>
  );
}

function Loading() {
  return (
    <div className="welcome">
      <output>Loading…</output>
    </div>
  );
}

function Failed({ error, retry }: { error: Error; retry: () => void }) {
  if (error instanceof ApiError && error.status === 404) return <PublicNotFound />;
  return (
    <div className="welcome">
      <p role="alert">
        {error.message}{" "}
        <button type="button" onClick={retry}>
          Try again
        </button>
      </p>
    </div>
  );
}

const publicQuery = { retry: false, refetchOnWindowFocus: false } as const;

export function PublicProfilePage({ handle }: { handle: string }) {
  const profile = useQuery({
    ...publicQuery,
    queryKey: ["public", handle],
    queryFn: ({ signal }) =>
      apiFetch<PublicProfile>(`/api/public/${encodeURIComponent(handle)}`, {
        signal,
        credentials: "omit",
      }),
  });
  if (profile.isPending) return <Loading />;
  if (profile.isError) return <Failed error={profile.error} retry={() => profile.refetch()} />;
  return <ProfileView profile={profile.data} />;
}

export function PublicProjectPage({ handle, projectId }: { handle: string; projectId: string }) {
  const result = useQuery({
    ...publicQuery,
    queryKey: ["public", handle, projectId],
    queryFn: ({ signal }) =>
      apiFetch<{ owner: PublicOwner; project: PublicProject }>(
        `/api/public/${encodeURIComponent(handle)}/projects/${encodeURIComponent(projectId)}`,
        { signal, credentials: "omit" },
      ),
  });
  if (result.isPending) return <Loading />;
  if (result.isError) return <Failed error={result.error} retry={() => result.refetch()} />;
  return <ProjectView owner={result.data.owner} project={result.data.project} />;
}
