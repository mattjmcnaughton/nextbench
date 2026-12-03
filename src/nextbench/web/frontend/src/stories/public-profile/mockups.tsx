/**
 * Design mockups for the public profile (scoping doc P1–P9). They are static and
 * presentational: nothing here is wired to the API, and the app does not import them.
 * Every name and project below is synthetic.
 */
import "./mockups.css";

export type Visibility = "private" | "summary" | "full";

export interface MockStep {
  text: string;
  due_on?: string;
  completed_on?: string;
}

export interface MockProject {
  id: string;
  name: string;
  stage: string;
  summary: string;
  repository_url?: string;
  direction: string;
  visibility: Visibility;
  next_steps: MockStep[];
}

export interface MockProfile {
  handle: string;
  display_name: string;
  updated_on: string;
}

export const profile: MockProfile = {
  handle: "samrivera",
  display_name: "Sam Rivera",
  updated_on: "Dec 2, 2026",
};

/** The owner's full private order. Private projects never reach a visitor. */
export const projects: MockProject[] = [
  {
    id: "lantern",
    name: "Lantern",
    stage: "Improving",
    summary: "A reading queue that turns saved articles into a weekly digest.",
    repository_url: "https://github.com/example/lantern",
    direction:
      "Make the digest worth opening: better grouping by theme, and a quieter email that links back instead of inlining everything.",
    visibility: "full",
    next_steps: [
      { text: "Group digest items by theme", due_on: "Dec 6" },
      { text: "Draft the plain-text email layout" },
      { text: "Try a Sunday-evening send time", due_on: "Dec 13" },
      { text: "Ship RSS import for Feedly exports", completed_on: "Nov 28" },
      { text: "Fix duplicate saves from the share sheet", completed_on: "Nov 21" },
    ],
  },
  {
    id: "budget-notes",
    name: "Household budget notes",
    stage: "Tooling",
    summary: "Private spreadsheets and scripts.",
    direction: "",
    visibility: "private",
    next_steps: [{ text: "Reconcile November" }],
  },
  {
    id: "tidepool",
    name: "Tidepool",
    stage: "Pre-release",
    summary: "Shared grocery lists that sort themselves by store aisle.",
    repository_url: "https://github.com/example/tidepool",
    direction: "Get three households using it daily before a public launch.",
    visibility: "summary",
    next_steps: [{ text: "Invite the second test household" }],
  },
  {
    id: "quarry",
    name: "Quarry",
    stage: "Incubator",
    summary: "A command-line tool for asking questions of a folder of CSV files.",
    repository_url: "https://github.com/example/quarry",
    direction:
      "Prove the core loop on real exports before adding any UI. DuckDB under the hood; plain SQL out.",
    visibility: "full",
    next_steps: [
      { text: "Load a folder of CSVs into one session" },
      { text: "Write the `quarry ask` prompt contract" },
      { text: "Benchmark on a 2 GB export", completed_on: "Nov 30" },
    ],
  },
  {
    id: "fieldnotes",
    name: "Fieldnotes",
    stage: "Stable",
    summary: "My static-site notebook. Markdown in, small fast pages out.",
    repository_url: "https://github.com/example/fieldnotes",
    direction: "Maintenance only.",
    visibility: "summary",
    next_steps: [],
  },
  {
    id: "garden",
    name: "Garden planner",
    stage: "Considering",
    summary: "Maybe: plan raised beds from a photo of the yard.",
    direction: "",
    visibility: "private",
    next_steps: [],
  },
];

const visible = (list: MockProject[]) => list.filter((p) => p.visibility !== "private");
const open = (p: MockProject) => p.next_steps.filter((s) => !s.completed_on);
const done = (p: MockProject) => p.next_steps.filter((s) => s.completed_on);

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

function Steps({ project, linkMore }: { project: MockProject; linkMore?: boolean }) {
  const next = open(project);
  const recent = done(project);
  const shownNext = linkMore ? next.slice(0, 3) : next;
  return (
    <div className="pp-steps">
      <div>
        <h4>
          Up next <span className="count">{next.length}</span>
        </h4>
        {next.length ? (
          <ul className="pp-list">
            {shownNext.map((s) => (
              <li key={s.text}>
                <span className="pp-dot" aria-hidden="true" />
                <span>{s.text}</span>
                {s.due_on && <span className="pp-date">by {s.due_on}</span>}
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
        {recent.length ? (
          <ul className="pp-list pp-done">
            {recent.map((s) => (
              <li key={s.text}>
                <span className="pp-check" aria-hidden="true">
                  ✓
                </span>
                <span>{s.text}</span>
                <span className="pp-date">{s.completed_on}</span>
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

/** `/@handle`: the visible projects in the owner's order, Summary and Full mixed. */
export function PublicProfilePage({
  owner = profile,
  list = projects,
}: {
  owner?: MockProfile;
  list?: MockProject[];
}) {
  const shown = visible(list);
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
            {shown.length} projects · updated {owner.updated_on}
          </div>
        </div>
        {shown.length ? (
          <ol className="pp-cards">
            {shown.map((p) =>
              p.visibility === "full" ? (
                <li key={p.id} className="panel pp-card">
                  <div className="pp-card-head">
                    <h2>
                      <a href={`/@${owner.handle}/projects/${p.id}`}>{p.name}</a>
                    </h2>
                    <StagePill stage={p.stage} />
                  </div>
                  <p className="copy">{p.summary}</p>
                  {p.repository_url && (
                    <a className="repo" href={p.repository_url}>
                      {p.repository_url.replace("https://", "")} ↗
                    </a>
                  )}
                  {p.direction && (
                    <div className="pp-direction">
                      <h4>Direction</h4>
                      <p className="copy">{p.direction}</p>
                    </div>
                  )}
                  <Steps project={p} linkMore />
                  {open(p).length > 3 && (
                    <a className="pp-quiet-link" href={`/@${owner.handle}/projects/${p.id}`}>
                      All {open(p).length} next steps →
                    </a>
                  )}
                </li>
              ) : (
                <li key={p.id} className="panel pp-card pp-card-summary">
                  <div className="pp-card-head">
                    <h3>{p.name}</h3>
                    <StagePill stage={p.stage} />
                  </div>
                  <p className="copy">{p.summary}</p>
                  {p.repository_url && (
                    <a className="repo" href={p.repository_url}>
                      {p.repository_url.replace("https://", "")} ↗
                    </a>
                  )}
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
      <footer className="footer">
        <span>Shared from Nextbench · A working portfolio</span>
        <span>Notes and weekly goals stay private.</span>
      </footer>
    </div>
  );
}

/** `/@handle/projects/:id`, Full projects only; Summary and Private return the 404. */
export function PublicProjectPage({
  owner = profile,
  project = projects[0],
}: {
  owner?: MockProfile;
  project?: MockProject;
}) {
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
          <p className="copy">{project.summary}</p>
          {project.repository_url && (
            <a className="repo" href={project.repository_url}>
              {project.repository_url.replace("https://", "")} ↗
            </a>
          )}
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
      <footer className="footer">
        <span>Shared from Nextbench · A working portfolio</span>
        <span>Updated {owner.updated_on}</span>
      </footer>
    </div>
  );
}

/** One body for every missing case: unknown handle, profile off, Private or Summary project. */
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

const LEVELS: { value: Visibility; label: string; detail: string }[] = [
  { value: "private", label: "Private", detail: "Only you. Not on your profile." },
  {
    value: "summary",
    label: "Summary",
    detail: "Name, stage, summary and repository link.",
  },
  {
    value: "full",
    label: "Full",
    detail: "Summary, plus direction, open next steps and steps done in the last 30 days.",
  },
];

/** The control that would sit in the project editor, above the Save bar. */
export function VisibilityControl({
  value,
  profileOn = true,
  handle = profile.handle,
}: {
  value: Visibility;
  profileOn?: boolean;
  handle?: string | null;
}) {
  return (
    <fieldset className="pp-visibility">
      <legend>On your public profile</legend>
      <div className="pp-levels">
        {LEVELS.map((level) => (
          <label key={level.value} className={value === level.value ? "pp-level on" : "pp-level"}>
            <input
              type="radio"
              name="visibility"
              value={level.value}
              defaultChecked={value === level.value}
            />
            <span>
              <strong>{level.label}</strong>
              <span>{level.detail}</span>
            </span>
          </label>
        ))}
      </div>
      <p className="helper">
        {!handle
          ? "Set up your profile in Settings before anything can be seen."
          : !profileOn
            ? "Your profile is off, so nothing is visible yet. This setting is kept for when you turn it on."
            : value === "private"
              ? "Notes and weekly goals are never shown publicly."
              : `Changes show on nextbench.mattjmcnaughton.com/@${handle} as soon as you save. Notes and weekly goals are never shown.`}
      </p>
    </fieldset>
  );
}

/** The editor around the control, abbreviated to the fields near it. */
export function EditorWithVisibility({
  project = projects[0],
  profileOn = true,
  handle = profile.handle,
}: {
  project?: MockProject;
  profileOn?: boolean;
  handle?: string | null;
}) {
  return (
    <div className="pp-frame">
      <aside className="panel detail" aria-label="Project editor">
        <div className="detail-inner">
          <div className="detail-top">
            <div>
              <span className="section-caption">Project</span>
              <h2>{project.name}</h2>
            </div>
            <StagePill stage={project.stage} />
          </div>
          <div className="editor">
            <label>
              Summary
              <textarea rows={2} defaultValue={project.summary} />
            </label>
            <label>
              Direction
              <textarea rows={3} defaultValue={project.direction} />
            </label>
            <label>
              Notes <span className="pp-private-tag">always private</span>
              <textarea rows={2} defaultValue="Pricing thoughts, people to ask, half-ideas." />
            </label>
            <VisibilityControl value={project.visibility} profileOn={profileOn} handle={handle} />
            <div className="savebar">
              <output className="helper">All changes saved</output>
              <button type="submit" className="primary" disabled>
                Save changes
              </button>
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}

/** The new Settings panel, beside API keys and connected apps. */
export function ProfileSettings({
  state,
  list = projects,
}: {
  state: "new" | "on" | "off";
  list?: MockProject[];
}) {
  const claimed = state !== "new";
  const counts = {
    full: list.filter((p) => p.visibility === "full").length,
    summary: list.filter((p) => p.visibility === "summary").length,
    private: list.filter((p) => p.visibility === "private").length,
  };
  return (
    <div className="pp-frame pp-settings">
      <section className="panel detail-inner">
        <h2>Public profile</h2>
        <p className="copy">
          Share what you’re building. Each project chooses Private, Summary or Full in its editor;
          everything starts Private. Notes and weekly goals are never shown.
        </p>
        <div className="editor">
          <label>
            Handle
            <input
              defaultValue={claimed ? profile.handle : ""}
              placeholder="lowercase letters, numbers and dashes"
              readOnly={claimed}
            />
          </label>
          <p className="helper pp-tight">
            {claimed
              ? `Your address is nextbench.mattjmcnaughton.com/@${profile.handle}. Handles are permanent and can’t be changed or released.`
              : "3–30 characters. Handles are permanent: choose carefully."}
          </p>
          <label>
            Public name
            <input
              defaultValue={claimed ? profile.display_name : ""}
              placeholder="Shown at the top of your profile"
            />
          </label>
          <label className="pp-switch">
            <input type="checkbox" defaultChecked={state === "on"} disabled={!claimed} />
            <span>
              <strong>Profile is public</strong>
              <span className="helper">
                {state === "on"
                  ? "Anyone with the link can see your Summary and Full projects. Search engines are asked not to index it."
                  : state === "off"
                    ? "Off: every profile link shows “Nothing here.” Your project choices are kept."
                    : "Choose a handle first."}
              </span>
            </span>
          </label>
          {claimed && (
            <div className="import-preview">
              <strong>Sharing is live.</strong> Edits to a shared project’s summary, direction and
              next steps appear on your profile as soon as they save.
              <br />
              {counts.full} Full · {counts.summary} Summary · {counts.private} Private
              <br />
              <button type="button">View as a visitor ↗</button>
            </div>
          )}
          <div className="savebar">
            <output className="helper">{claimed ? "All changes saved" : ""}</output>
            <button type="submit" className="primary">
              {claimed ? "Save profile" : "Claim handle"}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
