import { type FormEvent, type ReactNode, useId, useState } from "react";
import { ApiError, apiFetch } from "../lib/api";

// The signed-out landing page. Every project, step and answer on it is invented.

const preview: [string, string, string][] = [
  ["Waypoint", "On deck", "Ship the saved-route workflow"],
  ["Canopy", "Pre-release", "Finish the planting calendar"],
  ["Meridian", "Improving", "Add weather context to the daily view"],
  ["Fieldnotes", "Stable", "Rewrite the sync-conflict message"],
];

const features: [string, string][] = [
  [
    "An order you choose",
    "Every project in one list, in the order you set. Seven stages, such as Considering, Incubator and Stable, add context without ranking anything for you.",
  ],
  [
    "The next step, always visible",
    "Each project keeps its direction, notes and dated next steps, so you pick up where you left off instead of rebuilding context.",
  ],
  [
    "A weekly checklist",
    "Choose this week's goals, link them to projects, and carry unfinished ones forward without losing last week's record.",
  ],
];

const asks: [string, string][] = [
  [
    "What should I work on this afternoon?",
    "Waypoint is first in your order. Its next step is “Ship the saved-route workflow”, due Thursday.",
  ],
  [
    "Add “Test fractions” as a next step on Juniper.",
    "Added to Juniper. Your portfolio is saved at revision 42.",
  ],
  [
    "Carry last week's unfinished goals forward.",
    "Carried 1 goal into this week. The original stays in last week.",
  ],
];

const versus: [string, string][] = [
  ["Filters and sorting reshuffle the list", "Your order holds, even while filtering"],
  ["Hundreds of tickets per project", "A direction and a few next steps"],
  ["Your AI agent can't see it", "Claude, Codex or any MCP client reads and edits it"],
  ["Edits silently overwrite each other", "Conflicting edits keep your draft for review"],
];

const warm = (stage: string) => (["Pre-release", "On deck"].includes(stage) ? "pill warm" : "pill");

/** A picture of the workspace, not controls: nothing in it can be clicked. */
function Preview() {
  return (
    <figure className="panel ld-preview" aria-label="Example portfolio">
      <div className="ld-preview-head">
        <span>Portfolio</span>
        <span className="count">14 projects</span>
      </div>
      <ol className="ld-rows">
        {preview.map(([name, stage, step], index) => (
          <li key={name}>
            <span className="ld-rank" aria-hidden="true">
              {index + 1}
            </span>
            <span className="row-main">
              <span className="row-name">{name}</span>
              <span className="row-sub">Next: {step}</span>
            </span>
            <span className={warm(stage)}>{stage}</span>
          </li>
        ))}
      </ol>
      <div className="ld-agent">
        <span className="ld-who">Claude · via MCP</span>
        Moved Waypoint to the top and added “Print a route to one page”.
      </div>
    </figure>
  );
}

/** Anyone signed out may leave an email. The answer never says whether it was already listed. */
function RequestForm({ autoFocus }: { autoFocus?: boolean }) {
  const id = useId();
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setState("sending");
    setError("");
    try {
      await apiFetch("/api/access-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: form.get("email"), website: form.get("website") ?? "" }),
      });
      setState("sent");
    } catch (failure) {
      setState("idle");
      setError(
        failure instanceof ApiError && failure.status === 422
          ? "Enter a valid email."
          : failure instanceof ApiError && failure.status === 429
            ? "Too many requests right now. Try again later."
            : "Could not send. Try again.",
      );
    }
  }
  if (state === "sent")
    return (
      <output className="ld-sent">
        <strong>You’re on the list.</strong> You’ll hear back when your email is approved.
      </output>
    );
  return (
    <form className="ld-form" onSubmit={(e) => void submit(e)}>
      <label className="sr-only" htmlFor={`${id}-email`}>
        Email
      </label>
      <input
        id={`${id}-email`}
        name="email"
        type="email"
        required
        maxLength={320}
        autoComplete="email"
        placeholder="you@example.com"
        // biome-ignore lint/a11y/noAutofocus: Only after a refused sign-in, where the form is the next step.
        autoFocus={autoFocus}
      />
      {/* Hidden from people; a bot that fills it in is answered but not stored. */}
      <input name="website" className="ld-trap" tabIndex={-1} autoComplete="off" aria-hidden />
      <button type="submit" className="primary" disabled={state === "sending"}>
        Request access
      </button>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}

export function Landing({
  signInHref,
  refused,
  children,
}: {
  signInHref: string;
  /** Auth0 signed this person in, but their email is not on the list. */
  refused?: boolean;
  children?: ReactNode;
}) {
  const endpoint = `${window.location.origin}/mcp`;
  return (
    <div className="ld">
      <header className="shell top">
        <div className="brand">
          <img className="logo" src="/nextbench.svg" alt="" />
          <strong>Nextbench</strong>
        </div>
        <a className="button-link ld-signin" href={signInHref}>
          Sign in
        </a>
      </header>
      <main className="shell">
        <section className="ld-hero">
          <div>
            <a className="ld-mcp" href="#mcp">
              <strong>Works with MCP</strong> Claude, Codex and any MCP client
            </a>
            {refused ? (
              <>
                <h1>That email isn’t on the list yet.</h1>
                <p className="ld-sub">
                  Leave it here and you’ll hear back when it is approved. Nothing was saved from
                  that sign-in.
                </p>
              </>
            ) : (
              <>
                <h1>Make room for what’s next.</h1>
                <p className="ld-sub">
                  One ordered list of everything you are building, each project with its direction,
                  notes and next steps, plus a weekly checklist. Your AI agents read and update the
                  same list over MCP.
                </p>
              </>
            )}
            <div className="ld-cta">
              <RequestForm autoFocus={refused} />
              <p className="helper">
                Already approved? <a href={signInHref}>Sign in</a>
              </p>
            </div>
            <p className="helper">
              Private by design: each portfolio belongs to one person. Access is invite only.
            </p>
            {children}
          </div>
          <Preview />
        </section>

        <section className="ld-sec" aria-labelledby="ld-why">
          <h2 id="ld-why">Why keep your projects here</h2>
          <div className="ld-cards">
            {features.map(([title, text]) => (
              <article className="panel ld-card" key={title}>
                <h3>{title}</h3>
                <p className="copy">{text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="ld-sec" id="mcp" aria-labelledby="ld-mcp">
          <h2 id="ld-mcp">Your agents work from the same list</h2>
          <p className="copy">
            Nextbench is an MCP server. Connect Claude, Codex or any MCP client with OAuth sign-in
            or a scoped API key, and ask about your projects in plain words. Agents use the same
            validated operations as the app, scoped to your portfolio.
          </p>
          <p className="ld-endpoint">
            <span>MCP endpoint</span>
            <code>{endpoint}</code>
          </p>
          <div className="ld-cards">
            {asks.map(([question, answer]) => (
              <article className="panel ld-card" key={question}>
                <p className="ld-me">{question}</p>
                <p className="copy">{answer}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="ld-sec" aria-labelledby="ld-vs">
          <h2 id="ld-vs">Why not a spreadsheet or an issue tracker?</h2>
          <table className="panel ld-table">
            <thead>
              <tr>
                <th scope="col">Spreadsheets and trackers</th>
                <th scope="col">Nextbench</th>
              </tr>
            </thead>
            <tbody>
              {versus.map(([them, us]) => (
                <tr key={us}>
                  <td>{them}</td>
                  <td>{us}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
      <section className="ld-end" aria-labelledby="ld-end">
        <h2 id="ld-end">Ready to make room?</h2>
        <p className="copy">Nextbench is invite only. Leave your email to request access.</p>
        <RequestForm />
      </section>
    </div>
  );
}
