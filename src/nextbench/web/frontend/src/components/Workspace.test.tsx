import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Project, Snapshot } from "../lib/api";
import { Workspace } from "./Workspace";

const project = (id: string, name: string, stage: string): Project => ({
  id,
  name,
  stage,
  summary: `${name} summary`,
  direction: "A clear direction",
  notes: "private needle",
  visibility: "private",
  repository_url: "",
  position: 0,
  next_steps: [],
});
let snapshot: Snapshot;
let conflict: boolean;
let writes: { path: string; args: Record<string, unknown>; headers: Record<string, string> }[];
let requests: string[];
let csrf: string;
// Lets a test hold, fail, or lose a command's response.
let respond: ((path: string) => Promise<Response>) | undefined;
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });
function mount() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <Workspace />
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  snapshot = {
    portfolio: { id: "portfolio", revision: 1, time_zone: "UTC" },
    projects: [
      project("a", "Fern", "Improving"),
      project("b", "Moss", "Stable"),
      project("c", "Clover", "Improving"),
    ],
    weekly_goals: [],
    current_week: "2026-11-30",
    stages: [
      "Improving",
      "Stable",
      "Pre-release",
      "Incubator",
      "On deck",
      "Considering",
      "Tooling",
    ],
  };
  conflict = false;
  writes = [];
  requests = [];
  csrf = "csrf-test";
  respond = undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      requests.push(`${init?.method ?? "GET"} ${path}`);
      if (path === "/api/me")
        return json({
          user: { id: "owner", display_name: "Demo owner", email: "owner@example.test" },
          csrf_token: csrf,
          demo_mode: true,
        });
      if (path === "/api/portfolio") return json(snapshot);
      if (path === "/api/profile")
        return json({ handle: null, public_display_name: null, profile_public: false });
      if (path === "/api/keys") return json({ keys: [] });
      if (path === "/api/connections") return json({ connections: [] });
      if (path.startsWith("/api/commands/")) {
        const args = JSON.parse(String(init?.body));
        writes.push({ path, args, headers: init?.headers as Record<string, string> });
        if (respond) return respond(path);
        if (conflict) return json({ detail: "Revision conflict" }, 412);
        if (path.endsWith("update_project"))
          snapshot = {
            ...snapshot,
            projects: snapshot.projects.map((p) =>
              p.id === args.project_id ? { ...p, ...args.fields } : p,
            ),
          };
        snapshot = {
          ...snapshot,
          portfolio: { ...snapshot.portfolio, revision: snapshot.portfolio.revision + 1 },
        };
        return json(snapshot);
      }
      throw new Error(`Unexpected request ${path}`);
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("portfolio behavior", () => {
  it.each([true, false])(
    "shows demo sign-in only when public config explicitly enables it (%s)",
    async (demo_mode) => {
      vi.stubGlobal(
        "fetch",
        vi.fn(async (path: string) =>
          path === "/api/me" ? json({ detail: "Unauthorized" }, 401) : json({ demo_mode }),
        ),
      );
      mount();
      for (const link of await screen.findAllByRole("link", { name: "Sign in" }))
        expect(link).toHaveAttribute("href", "/auth/login");
      await waitFor(() =>
        expect(fetch).toHaveBeenCalledWith(
          "/api/config",
          expect.objectContaining({ credentials: "include" }),
        ),
      );
      if (demo_mode)
        expect(await screen.findByRole("button", { name: "Open local demo" })).toBeInTheDocument();
      else
        expect(screen.queryByRole("button", { name: "Open local demo" })).not.toBeInTheDocument();
    },
  );

  it("keeps the first keystroke and dirty drafts across snapshots, project navigation, and tabs", async () => {
    mount();
    await screen.findByRole("button", { name: "Open Fern" });
    const notes = screen.getByRole("textbox", { name: "Notes" });
    fireEvent.change(notes, { target: { value: "x" } });
    expect(notes).toHaveValue("x");
    // A reorder accepts a fresh full snapshot while an editor is dirty.
    fireEvent.click(screen.getByRole("button", { name: "Move Fern down" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(notes).toHaveValue("x");
    fireEvent.click(screen.getByRole("button", { name: "Open Moss" }));
    fireEvent.click(screen.getByRole("button", { name: "Open Fern" }));
    expect(screen.getByRole("textbox", { name: "Notes" })).toHaveValue("x");
    fireEvent.click(screen.getByRole("button", { name: "Weekly checklist" }));
    fireEvent.click(screen.getByRole("button", { name: "Portfolio" }));
    expect(screen.getByRole("textbox", { name: "Notes" })).toHaveValue("x");
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1].args).toMatchObject({ project_id: "a", fields: { notes: "x" } });
    expect(writes[1].headers).toMatchObject({ "If-Match": '"2"', "X-CSRF-Token": "csrf-test" });
  });

  it("filters without changing order and moves against the full list, including keyboard and drag insertion", async () => {
    mount();
    await screen.findByRole("button", { name: "Open Fern" });
    fireEvent.click(screen.getByRole("button", { name: "Improving" }));
    expect(screen.queryByRole("button", { name: "Open Moss" })).not.toBeInTheDocument();
    expect(
      screen
        .getAllByRole("button", { name: /^Open (Fern|Clover)$/ })
        .map((el) => el.getAttribute("aria-label")),
    ).toEqual(["Open Fern", "Open Clover"]);
    fireEvent.click(screen.getByRole("button", { name: "Move Clover up" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].args).toEqual({ project_id: "c", direction: "up" });
    fireEvent.keyDown(screen.getByRole("button", { name: "Open Fern" }), {
      key: "ArrowDown",
      altKey: true,
    });
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1].args).toEqual({ project_id: "a", direction: "down" });
    const dataTransfer = { setData: vi.fn() };
    fireEvent.dragStart(
      screen.getByRole("button", { name: "Open Clover" }).parentElement as HTMLElement,
      { dataTransfer },
    );
    fireEvent.drop(screen.getByRole("button", { name: "Open Fern" }).parentElement as HTMLElement, {
      dataTransfer,
    });
    await waitFor(() => expect(writes).toHaveLength(3));
    expect(writes[2].args).toEqual({ project_id: "c", before_project_id: "a" });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "PRIVATE NEEDLE" } });
    expect(screen.queryByRole("button", { name: "Open Fern" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "FERN SUMMARY" } });
    expect(screen.getByRole("button", { name: "Open Fern" })).toBeInTheDocument();
  });

  it("retains conflicting values, never silently retries, and requires reload then explicit save", async () => {
    mount();
    await screen.findByRole("button", { name: "Open Fern" });
    fireEvent.change(screen.getByRole("textbox", { name: "Direction" }), {
      target: { value: "My unsaved direction" },
    });
    conflict = true;
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await screen.findByRole("alert");
    expect(screen.getByRole("textbox", { name: "Direction" })).toHaveValue("My unsaved direction");
    expect(writes).toHaveLength(1);
    snapshot = { ...snapshot, portfolio: { ...snapshot.portfolio, revision: 8 } };
    conflict = false;
    fireEvent.click(screen.getByRole("button", { name: "Reload latest portfolio, keep drafts" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(writes).toHaveLength(1);
    expect(screen.getByRole("textbox", { name: "Direction" })).toHaveValue("My unsaved direction");
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1].headers["If-Match"]).toBe('"8"');
  });

  it("loads with three reads and saves with one request", async () => {
    mount();
    await screen.findByRole("button", { name: "Open Fern" });
    await waitFor(() => expect(requests).toHaveLength(3));
    expect([...requests].sort()).toEqual(["GET /api/me", "GET /api/portfolio", "GET /api/profile"]);
    requests = [];
    fireEvent.click(screen.getByRole("button", { name: "Weekly checklist" }));
    fireEvent.click(screen.getByRole("button", { name: "Portfolio" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Notes" }), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await screen.findByText("Changes saved.");
    fireEvent.click(screen.getByRole("button", { name: "Move Fern down" }));
    await waitFor(() => expect(screen.getByText("Changes saved.")).toBeInTheDocument());
    await waitFor(() => expect(requests).toHaveLength(2));
    expect(requests).toEqual([
      "POST /api/commands/update_project",
      "POST /api/commands/move_project",
    ]);
  });

  it.each(["confirmed", "lost"])(
    "shows only a pending state until a slow save is %s",
    async (outcome) => {
      let settle!: (response: Response | Error) => void;
      respond = () =>
        new Promise((resolve, reject) => {
          settle = (value) => (value instanceof Error ? reject(value) : resolve(value));
        });
      mount();
      await screen.findByRole("button", { name: "Open Fern" });
      fireEvent.change(screen.getByRole("textbox", { name: "Notes" }), {
        target: { value: "Slow draft" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
      expect(await screen.findByRole("button", { name: "Saving…" })).toBeDisabled();
      const statuses = () => screen.getAllByRole("status").map((el) => el.textContent);
      expect(statuses()).toContain("Saving…");
      expect(statuses()).not.toContain("All changes saved");
      expect(screen.queryByText("Changes saved.")).not.toBeInTheDocument();
      if (outcome === "confirmed") {
        settle(
          json({
            ...snapshot,
            portfolio: { ...snapshot.portfolio, revision: 2 },
            projects: snapshot.projects.map((p) =>
              p.id === "a" ? { ...p, notes: "Slow draft" } : p,
            ),
          }),
        );
        await screen.findByText("Changes saved.");
        expect(screen.queryByRole("alert")).not.toBeInTheDocument();
        return;
      }
      settle(new TypeError("Synthetic lost response"));
      await screen.findByText("That change was not confirmed. Your unsaved drafts are still here.");
      expect(screen.queryByText("Changes saved.")).not.toBeInTheDocument();
      expect(statuses()).not.toContain("All changes saved");
      expect(screen.getByRole("textbox", { name: "Notes" })).toHaveValue("Slow draft");
      // The outcome is unknown, so a second save must not be sent before a reload.
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
      await screen.findByText("Reload the portfolio before saving again. Your draft is retained.");
      expect(writes).toHaveLength(1);
      respond = undefined;
      snapshot = { ...snapshot, portfolio: { ...snapshot.portfolio, revision: 2 } };
      fireEvent.click(screen.getByRole("button", { name: "Reload latest portfolio, keep drafts" }));
      await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
      expect(screen.getByRole("textbox", { name: "Notes" })).toHaveValue("Slow draft");
      fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
      await screen.findByText("Changes saved.");
      expect(writes[1].headers["If-Match"]).toBe('"2"');
    },
  );

  it("renews a rotated CSRF token once and retries the same command", async () => {
    mount();
    await screen.findByRole("button", { name: "Open Fern" });
    csrf = "csrf-renewed";
    respond = async () =>
      writes[writes.length - 1].headers["X-CSRF-Token"] === csrf
        ? json({ ...snapshot, portfolio: { ...snapshot.portfolio, revision: 2 } })
        : json({ detail: "Invalid CSRF token" }, 403);
    requests = [];
    fireEvent.click(screen.getByRole("button", { name: "Move Fern down" }));
    await screen.findByText("Changes saved.");
    expect(requests).toEqual([
      "POST /api/commands/move_project",
      "GET /api/me",
      "POST /api/commands/move_project",
    ]);
    expect(writes.map((w) => [w.args, w.headers["If-Match"], w.headers["X-CSRF-Token"]])).toEqual([
      [{ project_id: "a", direction: "down" }, '"1"', "csrf-test"],
      [{ project_id: "a", direction: "down" }, '"1"', "csrf-renewed"],
    ]);
  });

  it("sends date-only step values unchanged and uses the server's current Monday", async () => {
    mount();
    await screen.findByRole("button", { name: "Open Fern" });
    fireEvent.change(screen.getByRole("textbox", { name: "New next step" }), {
      target: { value: "Try the first flow" },
    });
    fireEvent.change(screen.getByLabelText("Due date for new step in Fern"), {
      target: { value: "2026-12-01" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add step" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].args).toEqual({
      project_id: "a",
      text: "Try the first flow",
      due_on: "2026-12-01",
    });
    fireEvent.click(screen.getByRole("button", { name: "Weekly checklist" }));
    expect(screen.getByLabelText("Week of Monday")).toHaveValue("2026-11-30");
    fireEvent.change(screen.getByRole("textbox", { name: "New weekly goal" }), {
      target: { value: "Ship a little" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add goal" }));
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1].args).toEqual({
      week_start_on: "2026-11-30",
      text: "Ship a little",
      project_id: null,
    });
  });
});
