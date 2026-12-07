export interface Step {
  id: string;
  project_id: string;
  text: string;
  due_on: string | null;
  completed_at: string | number | null;
  position: number;
}
export interface Project {
  id: string;
  name: string;
  stage: string;
  summary: string;
  repository_url: string;
  direction: string;
  notes: string;
  visibility: Visibility;
  position: number;
  next_steps: Step[];
}
export type Visibility = "private" | "summary" | "full";
export interface ProfileSettings {
  handle: string | null;
  public_display_name: string | null;
  profile_public: boolean;
}
export interface PublicOwner {
  handle: string;
  display_name: string;
}
export interface PublicProject {
  id: string;
  name: string;
  stage: string;
  summary: string;
  repository_url: string | null;
  visibility: "summary" | "full";
  direction?: string;
  next_steps?: { text: string; due_on: string | null }[];
  recently_done?: { text: string; completed_on: string }[];
}
export interface PublicProfile {
  owner: PublicOwner;
  projects: PublicProject[];
}
export interface Goal {
  id: string;
  text: string;
  project_id: string | null;
  week_start_on: string;
  completed_at: string | number | null;
  position: number;
}
export interface Snapshot {
  portfolio: { id: string; time_zone: string; revision: number };
  projects: Project[];
  weekly_goals: Goal[];
  current_week: string;
  stages: string[];
}
export interface Me {
  user: { id: string; display_name: string; email: string };
  csrf_token: string;
  demo_mode: boolean;
}
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, { ...init, credentials: init.credentials ?? "include" });
  if (!response.ok) {
    let message = `Request failed (${response.status}). Please try again.`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (typeof body.error === "string") message = body.error;
    } catch {
      /* Status is still useful when a proxy returns HTML. */
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export function unsafe(method: string, csrf: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  };
}

// A single writer reads the latest accepted revision when each command starts.
// A conflict or an unconfirmed (lost) response blocks later queued writes until
// the user explicitly reloads. Writes use the mounted session; only a 401/403,
// which the server returns before changing anything, re-checks identity, and a
// rotated CSRF token for the same owner is retried once.
export class CommandQueue {
  private tail: Promise<unknown> = Promise.resolve();
  private conflicted = false;
  private controller = new AbortController();
  constructor(
    private snapshot: () => Snapshot,
    private csrf: () => string,
    private accept: (snapshot: Snapshot) => void,
    private authorize?: (signal: AbortSignal) => Promise<void>,
  ) {}
  dispose() {
    this.controller.abort();
  }
  private checkActive() {
    if (this.controller.signal.aborted)
      throw new ApiError(401, "This workspace session has ended.");
  }
  reload() {
    this.conflicted = false;
  }
  run(operation: string, args: unknown, options?: { expectedRevision: number }): Promise<Snapshot> {
    const next = this.tail.then(async () => {
      this.checkActive();
      if (this.conflicted)
        throw new ApiError(
          412,
          "Reload the portfolio before saving again. Your draft is retained.",
        );
      try {
        const revision = this.snapshot().portfolio.revision;
        if (operation === "import_replace" && options?.expectedRevision === undefined)
          throw new ApiError(409, "A fresh backup preview is required before replacement.");
        if (options && options.expectedRevision !== revision)
          throw new ApiError(
            409,
            "Backup preview expired. Preview the backup again before replacement.",
          );
        const send = () =>
          apiFetch<Snapshot>(`/api/commands/${operation}`, {
            ...unsafe("POST", this.csrf(), args),
            signal: this.controller.signal,
            headers: {
              ...unsafe("POST", this.csrf()).headers,
              "If-Match": `"${options?.expectedRevision ?? revision}"`,
            },
          }).catch((error) => {
            if (error instanceof ApiError) throw error;
            this.checkActive();
            throw new ApiError(
              0,
              "The server did not confirm this change, so it may or may not have been saved. Reload the latest portfolio to check. Your draft is retained.",
            );
          });
        let result: Snapshot;
        try {
          result = await send();
        } catch (error) {
          if (!(error instanceof ApiError && [401, 403].includes(error.status) && this.authorize))
            throw error;
          const csrf = this.csrf();
          await this.authorize(this.controller.signal);
          this.checkActive();
          if (this.csrf() === csrf) throw error;
          result = await send();
        }
        this.checkActive();
        this.accept(result);
        return result;
      } catch (error) {
        if (error instanceof ApiError && [0, 412, 428].includes(error.status))
          this.conflicted = true;
        throw error;
      }
    });
    this.tail = next.catch(() => undefined);
    return next;
  }
}
export type Command = (
  operation: string,
  args: unknown,
  options?: { expectedRevision: number },
) => Promise<boolean>;
export function visibleProjects(projects: Project[], stage: string, search: string) {
  const query = search.trim().normalize("NFKC").toLocaleLowerCase();
  return projects.filter(
    (p) =>
      (stage === "All" || p.stage === stage) &&
      [p.name, p.summary, p.direction, p.stage]
        .join(" ")
        .normalize("NFKC")
        .toLocaleLowerCase()
        .includes(query),
  );
}
export function isMonday(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && new Date(`${value}T12:00:00Z`).getUTCDay() === 1;
}
export function shiftWeek(value: string, days: number) {
  const date = new Date(`${value}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
