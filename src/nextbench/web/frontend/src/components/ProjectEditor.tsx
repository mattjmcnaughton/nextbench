import { useState } from "react";
import { useDraftField } from "../hooks/useDraftField";
import type { Command, ProfileSettings, Project, Step, Visibility } from "../lib/api";
import { VisibilityControl } from "./VisibilityControl";

export function ProjectEditor({
  project,
  stages,
  command,
  profile = {},
}: {
  project: Project;
  stages: string[];
  command: Command;
  profile?: Partial<ProfileSettings>;
}) {
  // This component is keyed by project id. Snapshot refreshes must never reset a draft.
  const [draft, setDraft] = useState(() => ({
    name: project.name,
    stage: project.stage,
    summary: project.summary ?? "",
    repository_url: project.repository_url ?? "",
    direction: project.direction ?? "",
    notes: project.notes ?? "",
    visibility: (project.visibility ?? "private") as Visibility,
  }));
  const [saved, setSaved] = useState(draft);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [step, setStep] = useState("");
  const [due, setDue] = useState("");
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const field = (key: keyof typeof draft, value: string) =>
    setDraft((d) => ({ ...d, [key]: value }));
  return (
    <div className="detail-inner">
      <div className="detail-top">
        <div>
          <span className="section-caption">Project details</span>
          <h2>{project.name}</h2>
        </div>
        <span className="pill">{project.stage}</span>
      </div>
      {project.repository_url && /^https?:\/\//i.test(project.repository_url) && (
        <a className="repo" href={project.repository_url} target="_blank" rel="noreferrer">
          Open repository ↗
        </a>
      )}
      <form
        className="editor"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const submitted = { ...draft };
          const fields = Object.fromEntries(
            Object.entries(submitted).filter(
              ([key, value]) => value !== saved[key as keyof typeof saved],
            ),
          );
          if (await command("update_project", { project_id: project.id, fields }))
            setSaved(submitted);
          setBusy(false);
        }}
      >
        <div className="field-pair">
          <label>
            Name
            <input required value={draft.name} onChange={(e) => field("name", e.target.value)} />
          </label>
          <label>
            Stage
            <select value={draft.stage} onChange={(e) => field("stage", e.target.value)}>
              {stages.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        </div>
        <label>
          Summary
          <textarea
            rows={2}
            value={draft.summary}
            onChange={(e) => field("summary", e.target.value)}
            placeholder="What is this project?"
          />
        </label>
        <label>
          Repository URL
          <input
            type="url"
            value={draft.repository_url}
            onChange={(e) => field("repository_url", e.target.value)}
            placeholder="https://…"
          />
        </label>
        <label>
          Direction
          <textarea
            rows={3}
            value={draft.direction}
            onChange={(e) => field("direction", e.target.value)}
            placeholder="Where should this go next?"
          />
        </label>
        <label>
          Notes{" "}
          <span className="pp-private-tag" aria-hidden="true">
            always private
          </span>
          <textarea
            rows={4}
            value={draft.notes}
            onChange={(e) => field("notes", e.target.value)}
            placeholder="Context, questions, and decisions. Only you decide what comes next."
          />
        </label>
        <VisibilityControl
          name={`visibility-${project.id}`}
          value={draft.visibility}
          onChange={(value) => field("visibility", value)}
          profile={profile}
        />
        <div className="savebar">
          <output className="helper">
            {dirty ? "Unsaved changes · kept while you explore" : "All changes saved"}
          </output>
          <button type="submit" className="primary" disabled={busy || !dirty}>
            {busy ? "Saving…" : "Save changes"}
          </button>
        </div>
      </form>
      <div className="draft-reset">
        {confirmReset ? (
          <>
            <p>Discard this project’s unsaved field edits and use the latest loaded values?</p>
            <button
              type="button"
              onClick={() => {
                const latest = {
                  name: project.name,
                  stage: project.stage,
                  summary: project.summary ?? "",
                  repository_url: project.repository_url ?? "",
                  direction: project.direction ?? "",
                  notes: project.notes ?? "",
                  visibility: (project.visibility ?? "private") as Visibility,
                };
                setDraft(latest);
                setSaved(latest);
                setConfirmReset(false);
              }}
            >
              Discard edits, use latest values
            </button>
            <button type="button" onClick={() => setConfirmReset(false)}>
              Keep editing
            </button>
          </>
        ) : (
          <button type="button" className="text-button" onClick={() => setConfirmReset(true)}>
            Use latest loaded values…
          </button>
        )}
      </div>
      <section className="block">
        <h3>
          Next steps{" "}
          <span className="count">
            {project.next_steps.filter((s) => !s.completed_at).length} remaining
          </span>
        </h3>
        <ul className="tasks">
          {project.next_steps.map((s) => (
            <StepRow key={s.id} step={s} command={command} />
          ))}
        </ul>
        {!project.next_steps.length && (
          <p className="helper">A small, concrete step makes a good place to start.</p>
        )}
        <form
          className="inline-form"
          onSubmit={async (e) => {
            e.preventDefault();
            if (
              await command("add_step", { project_id: project.id, text: step, due_on: due || null })
            ) {
              setStep((current) => (current === step ? "" : current));
              setDue((current) => (current === due ? "" : current));
            }
          }}
        >
          <input
            aria-label="New next step"
            required
            value={step}
            onChange={(e) => setStep(e.target.value)}
            placeholder="Add a concrete next step"
          />
          <input
            aria-label={`Due date for new step in ${project.name}`}
            type="date"
            value={due}
            onChange={(e) => setDue(e.target.value)}
          />
          <button type="submit">Add step</button>
        </form>
      </section>
      <section className="block danger-zone">
        {confirmDelete ? (
          <>
            <p>
              Delete “{project.name}” and its next steps? Weekly goals will be kept without a
              project link.
            </p>
            <button
              className="danger"
              type="button"
              onClick={() => command("delete_project", { project_id: project.id, confirm: true })}
            >
              Confirm deletion
            </button>
            <button type="button" onClick={() => setConfirmDelete(false)}>
              Cancel
            </button>
          </>
        ) : (
          <button
            type="button"
            className="text-button danger"
            onClick={() => setConfirmDelete(true)}
          >
            Delete project…
          </button>
        )}
      </section>
    </div>
  );
}

function StepRow({ step, command }: { step: Step; command: Command }) {
  const text = useDraftField(step.text);
  const due = useDraftField<string | null>(step.due_on);
  const [busy, setBusy] = useState(false);
  return (
    <li className={`task ${step.completed_at ? "done" : ""}`}>
      <input
        aria-label={`Complete step: ${step.text}`}
        type="checkbox"
        checked={!!step.completed_at}
        onChange={(e) =>
          command("update_step", { step_id: step.id, fields: { completed: e.target.checked } })
        }
      />
      <form
        className="task-content"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const sent = { text: text.value, due: due.value };
          const fields = {
            ...(text.dirty ? { text: sent.text } : {}),
            ...(due.dirty ? { due_on: sent.due } : {}),
          };
          if (
            await command("update_step", {
              step_id: step.id,
              fields,
            })
          ) {
            if ("text" in fields) text.accept(sent.text);
            if ("due_on" in fields) due.accept(sent.due);
          }
          setBusy(false);
        }}
      >
        <input
          aria-label="Step text"
          required
          value={text.value}
          onChange={(e) => text.set(e.target.value)}
        />
        <input
          aria-label={`Due date: ${step.text}`}
          type="date"
          value={due.value ?? ""}
          onChange={(e) => due.set(e.target.value || null)}
        />
        {(text.dirty || due.dirty) && (
          <button type="submit" disabled={busy}>
            Save step
          </button>
        )}
      </form>
      <button
        className="text-button"
        type="button"
        aria-label={`Delete step: ${step.text}`}
        onClick={() => command("delete_step", { step_id: step.id })}
      >
        ×
      </button>
    </li>
  );
}
