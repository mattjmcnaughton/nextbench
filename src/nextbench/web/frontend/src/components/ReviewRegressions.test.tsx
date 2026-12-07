import {
  QueryClient,
  QueryClientProvider,
  focusManager,
  onlineManager,
} from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Command, Project, Snapshot } from "../lib/api";
import { ProjectEditor } from "./ProjectEditor";
import { Weekly } from "./Weekly";
import { Workspace } from "./Workspace";

const project = (id: string): Project => ({
  id,
  name: id,
  stage: "Incubator",
  summary: "",
  repository_url: "",
  direction: "",
  notes: "",
  visibility: "private",
  position: 0,
  next_steps: [
    {
      id: "s",
      project_id: id,
      text: "Old step",
      due_on: "2026-12-01",
      completed_at: null,
      position: 0,
    },
  ],
});
const portfolio = (owner = "A"): Snapshot => ({
  portfolio: { id: owner, revision: 1, time_zone: "UTC" },
  projects: [project(owner), project("other")],
  weekly_goals: [
    {
      id: "g",
      text: "Old goal",
      project_id: owner,
      week_start_on: "2026-11-30",
      completed_at: null,
      position: 0,
    },
  ],
  current_week: "2026-11-30",
  stages: ["Incubator"],
});
const json = (value: unknown) => new Response(JSON.stringify(value));
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  focusManager.setFocused(undefined);
  onlineManager.setOnline(true);
});

it("isolates owners on focus/reconnect, retires queued A writes, and ignores a late A response including credentials", async () => {
  let owner = "A";
  const late = deferred<Response>();
  const writes: RequestInit[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path === "/api/me")
        return json({
          user: { id: owner, display_name: owner, email: `${owner}@example.test` },
          csrf_token: owner,
          demo_mode: true,
        });
      if (path === "/api/portfolio") return json(portfolio(owner));
      if (path === "/api/keys")
        return json({
          keys: [
            {
              id: owner,
              name: `${owner} key`,
              scope: "portfolio:read",
              created_at: 0,
              expires_at: null,
              revoked_at: null,
            },
          ],
        });
      if (path === "/api/connections")
        return json({ connections: [{ id: owner, name: `${owner} client` }] });
      if (path.startsWith("/api/commands/")) {
        writes.push(init ?? {});
        return late.promise;
      }
      throw new Error(path);
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <Workspace />
    </QueryClientProvider>,
  );
  await screen.findByRole("button", { name: "Open A" });
  fireEvent.click(screen.getByRole("button", { name: "Settings & access" }));
  await screen.findByDisplayValue("A key");
  expect(screen.getByText("A client")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Portfolio" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Notes" }), {
    target: { value: "A private draft" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  fireEvent.click(screen.getByRole("button", { name: "Move A down" }));
  owner = "B";
  act(() => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
  await screen.findByRole("button", { name: "Open B" });
  expect(writes[0].signal?.aborted).toBe(true);
  expect(screen.getByRole("textbox", { name: "Notes" })).toHaveValue("");
  await act(async () => {
    late.resolve(
      json({ ...portfolio("A"), portfolio: { id: "A", revision: 99, time_zone: "UTC" } }),
    );
    await late.promise;
  });
  expect(writes).toHaveLength(1);
  expect(client.getQueryData<Snapshot>(["portfolio", "B"])?.portfolio.id).toBe("B");
  expect(client.getQueryData<Snapshot>(["portfolio", "A"])?.portfolio.revision).toBe(1);
  expect(client.getQueryData(["portfolio"])).toBeUndefined();
  fireEvent.click(screen.getByRole("button", { name: "Settings & access" }));
  await screen.findByDisplayValue("B key");
  expect(screen.queryByDisplayValue("A key")).not.toBeInTheDocument();
  expect(screen.queryByText("A client")).not.toBeInTheDocument();
  owner = "C";
  act(() => {
    onlineManager.setOnline(false);
    onlineManager.setOnline(true);
  });
  await screen.findByRole("button", { name: "Open C" });
});

it("never retries an old owner's draft after the browser session changes to another account", async () => {
  let owner = "A";
  const writes = vi.fn();
  const requests: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      requests.push(`${init?.method ?? "GET"} ${path}`);
      if (path === "/api/me")
        return json({
          user: { id: owner, display_name: owner, email: "owner@example.test" },
          csrf_token: owner,
          demo_mode: true,
        });
      if (path === "/api/portfolio") return json(portfolio(owner));
      if (path === "/api/profile")
        return json({ handle: null, public_display_name: null, profile_public: false });
      // The server binds CSRF to the session cookie, so A's token is rejected
      // under B's session before anything changes.
      const token = (init?.headers as Record<string, string>)["X-CSRF-Token"];
      if (token !== owner)
        return new Response(JSON.stringify({ detail: "Invalid CSRF token" }), { status: 403 });
      writes();
      return json(portfolio(owner));
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Workspace />
    </QueryClientProvider>,
  );
  await screen.findByRole("button", { name: "Open A" });
  fireEvent.change(screen.getByRole("textbox", { name: "Notes" }), {
    target: { value: "Private A edit" },
  });
  owner = "B";
  requests.length = 0;
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await screen.findByRole("button", { name: "Open B" });
  expect(writes).not.toHaveBeenCalled();
  expect(requests.slice(0, 2)).toEqual(["POST /api/commands/update_project", "GET /api/me"]);
  expect(requests.filter((r) => r.startsWith("POST"))).toHaveLength(1);
});

it("step conflict/reload reconciles pristine due date, patches only dirty text, and preserves typing while save settles", async () => {
  const p = project("A");
  const pending = deferred<boolean>();
  const command = vi
    .fn<Command>()
    .mockResolvedValueOnce(false)
    .mockImplementationOnce(() => pending.promise)
    .mockResolvedValue(true);
  const { rerender } = render(
    <ProjectEditor project={p} stages={["Incubator"]} command={command} />,
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Step text" }), {
    target: { value: "Draft step" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save step" }));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  const remote = { ...p, next_steps: [{ ...p.next_steps[0], due_on: "2026-12-12" }] };
  rerender(<ProjectEditor project={remote} stages={["Incubator"]} command={command} />);
  expect(screen.getByLabelText("Due date: Old step")).toHaveValue("2026-12-12");
  expect(screen.getByRole("textbox", { name: "Step text" })).toHaveValue("Draft step");
  fireEvent.click(screen.getByRole("button", { name: "Save step" }));
  expect(command).toHaveBeenLastCalledWith("update_step", {
    step_id: "s",
    fields: { text: "Draft step" },
  });
  fireEvent.change(screen.getByRole("textbox", { name: "Step text" }), {
    target: { value: "Even newer step" },
  });
  await act(async () => {
    pending.resolve(true);
    await pending.promise;
  });
  rerender(
    <ProjectEditor
      project={{ ...remote, next_steps: [{ ...remote.next_steps[0], text: "Draft step" }] }}
      stages={["Incubator"]}
      command={command}
    />,
  );
  expect(screen.getByRole("textbox", { name: "Step text" })).toHaveValue("Even newer step");
  fireEvent.click(screen.getByRole("button", { name: "Save step" }));
  expect(command).toHaveBeenLastCalledWith("update_step", {
    step_id: "s",
    fields: { text: "Even newer step" },
  });
});

it("goal and new-goal project links reconcile deletion without losing text or submitting the deleted id", async () => {
  const state = portfolio();
  const command = vi.fn<Command>().mockResolvedValue(true);
  const { rerender } = render(<Weekly snapshot={state} command={command} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Goal text" }), {
    target: { value: "Dirty goal" },
  });
  fireEvent.change(screen.getByRole("textbox", { name: "New weekly goal" }), {
    target: { value: "New goal" },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "Project for new goal" }), {
    target: { value: "A" },
  });
  rerender(
    <Weekly
      snapshot={{
        ...state,
        projects: [],
        weekly_goals: [{ ...state.weekly_goals[0], project_id: null }],
      }}
      command={command}
    />,
  );
  expect(screen.getByRole("combobox", { name: "Goal project" })).toHaveValue("");
  expect(screen.getByRole("combobox", { name: "Project for new goal" })).toHaveValue("");
  expect(screen.getByRole("textbox", { name: "Goal text" })).toHaveValue("Dirty goal");
  fireEvent.click(screen.getByRole("button", { name: "Save goal" }));
  expect(command).toHaveBeenLastCalledWith("update_goal", {
    goal_id: "g",
    fields: { text: "Dirty goal" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add goal" }));
  expect(command).toHaveBeenLastCalledWith("create_goal", {
    week_start_on: "2026-11-30",
    text: "New goal",
    project_id: null,
  });
});

it("goal conflict/reload reconciles pristine links and text independently and preserves newer typing after acknowledgment", async () => {
  const state = portfolio();
  const pending = deferred<boolean>();
  const command = vi
    .fn<Command>()
    .mockImplementationOnce(() => pending.promise)
    .mockResolvedValue(true);
  const { rerender } = render(<Weekly snapshot={state} command={command} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Goal text" }), {
    target: { value: "Draft goal" },
  });
  const remote = { ...state, weekly_goals: [{ ...state.weekly_goals[0], project_id: "other" }] };
  rerender(<Weekly snapshot={remote} command={command} />);
  expect(screen.getByRole("combobox", { name: "Goal project" })).toHaveValue("other");
  fireEvent.click(screen.getByRole("button", { name: "Save goal" }));
  expect(command).toHaveBeenLastCalledWith("update_goal", {
    goal_id: "g",
    fields: { text: "Draft goal" },
  });
  fireEvent.change(screen.getByRole("textbox", { name: "Goal text" }), {
    target: { value: "Newer goal" },
  });
  await act(async () => {
    pending.resolve(true);
    await pending.promise;
  });
  expect(screen.getByRole("textbox", { name: "Goal text" })).toHaveValue("Newer goal");
  // Bring the local text back to its accepted value, then edit only the link.
  fireEvent.change(screen.getByRole("textbox", { name: "Goal text" }), {
    target: { value: "Draft goal" },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "Goal project" }), {
    target: { value: "A" },
  });
  rerender(
    <Weekly
      snapshot={{ ...remote, weekly_goals: [{ ...remote.weekly_goals[0], text: "Remote goal" }] }}
      command={command}
    />,
  );
  expect(screen.getByRole("textbox", { name: "Goal text" })).toHaveValue("Remote goal");
  fireEvent.click(screen.getByRole("button", { name: "Save goal" }));
  expect(command).toHaveBeenLastCalledWith("update_goal", {
    goal_id: "g",
    fields: { project_id: "A" },
  });
});
