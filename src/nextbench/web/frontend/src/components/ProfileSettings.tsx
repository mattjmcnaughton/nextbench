import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ApiError,
  type ProfileSettings,
  type Project,
  type Snapshot,
  apiFetch,
  unsafe,
} from "../lib/api";

export function ProfileSettingsForm({
  initial,
  projects,
  busy = false,
  error,
  onSave,
}: {
  initial: ProfileSettings;
  projects: Pick<Project, "visibility">[];
  busy?: boolean;
  error?: string;
  onSave: (settings: ProfileSettings) => void;
}) {
  const claimed = initial.handle;
  const [handle, setHandle] = useState(initial.handle ?? "");
  const [name, setName] = useState(initial.public_display_name ?? "");
  const [isPublic, setPublic] = useState(initial.profile_public);
  const typed = handle.trim().toLowerCase();
  const count = (level: string) => projects.filter((p) => p.visibility === level).length;
  return (
    <form
      className="editor"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({
          handle: claimed ?? (typed || null),
          public_display_name: name.trim() || null,
          profile_public: isPublic,
        });
      }}
    >
      <label>
        Handle
        <input
          value={handle}
          onChange={(e) => setHandle(e.target.value)}
          placeholder="lowercase letters, numbers and dashes"
          readOnly={!!claimed}
          autoComplete="off"
          pattern="[A-Za-z0-9\-]{3,30}"
        />
      </label>
      <p className="helper pp-tight">
        {claimed
          ? `Your profile is at /@${claimed}. Handles are permanent and can’t be changed or released.`
          : "3–30 characters. Handles are permanent: choose carefully."}
      </p>
      <label>
        Public name
        <input
          value={name}
          maxLength={100}
          onChange={(e) => setName(e.target.value)}
          placeholder="Shown at the top of your profile"
        />
      </label>
      <label className="pp-switch">
        <input
          type="checkbox"
          checked={isPublic}
          disabled={!claimed && !typed}
          onChange={(e) => setPublic(e.target.checked)}
        />
        <span>
          <strong>Profile is public</strong>
          <span className="helper">
            {!claimed && !typed
              ? "Choose a handle first."
              : isPublic
                ? "Anyone with the link can see your Summary and Full projects. Search engines are asked not to index it."
                : "Off: every profile link shows “Nothing here.” Your project choices are kept."}
          </span>
        </span>
      </label>
      {claimed && (
        <div className="import-preview">
          <strong>Sharing is live.</strong> Edits to a shared project’s summary, direction and next
          steps appear on your profile as soon as they save.
          <br />
          {count("full")} Full · {count("summary")} Summary · {count("private")} Private
          {initial.profile_public && (
            <>
              <br />
              <a
                className="button-link pp-visitor"
                href={`/@${claimed}`}
                target="_blank"
                rel="noreferrer"
              >
                View as a visitor ↗
              </a>
            </>
          )}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="savebar">
        <output className="helper">
          {!claimed && typed ? `You’ll claim /@${typed}. This can’t be undone.` : ""}
        </output>
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Saving…" : claimed || !typed ? "Save profile" : "Claim handle and save"}
        </button>
      </div>
    </form>
  );
}

function message(error: unknown) {
  if (error instanceof ApiError && error.status === 409) return "That handle is already taken.";
  if (error instanceof ApiError && error.status === 422 && error.message.startsWith("Request"))
    return "Choose a handle before turning your profile on.";
  return error instanceof Error ? error.message : "Please try again.";
}

/** Browser-only: bearer credentials can't claim a handle or switch the profile on. */
export function ProfileSettingsPanel({
  ownerId,
  csrf,
  authorize,
  snapshot,
}: {
  ownerId: string;
  csrf: string;
  authorize: (signal?: AbortSignal) => Promise<void>;
  snapshot: Snapshot;
}) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const settings = useQuery({
    queryKey: ["profile", ownerId],
    queryFn: ({ signal }) => apiFetch<ProfileSettings>("/api/profile", { signal }),
    retry: false,
  });
  async function save(next: ProfileSettings) {
    setBusy(true);
    setError(undefined);
    try {
      await authorize();
      const saved = await apiFetch<ProfileSettings>("/api/profile", unsafe("PUT", csrf, next));
      client.setQueryData(["profile", ownerId], saved);
      client.setQueryData<Snapshot>(
        ["portfolio", ownerId],
        (current) => current && { ...current, portfolio: { ...current.portfolio, ...saved } },
      );
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel">
      <div className="detail-inner">
        <h2>Public profile</h2>
        <p className="copy">
          Share what you’re building. Each project chooses Private, Summary or Full in its editor;
          everything starts Private. Notes and weekly goals are never shown.
        </p>
        {settings.isPending && <output className="helper">Loading…</output>}
        {settings.isError && <p role="alert">{settings.error.message}</p>}
        {settings.data && (
          <ProfileSettingsForm
            key={JSON.stringify(settings.data)}
            initial={{
              handle: settings.data.handle ?? null,
              public_display_name: settings.data.public_display_name ?? null,
              profile_public: settings.data.profile_public === true,
            }}
            projects={snapshot.projects}
            busy={busy}
            error={error}
            onSave={save}
          />
        )}
      </div>
    </section>
  );
}
