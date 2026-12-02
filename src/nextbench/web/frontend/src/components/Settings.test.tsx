import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Snapshot } from "../lib/api";
import { Settings } from "./Settings";

const snapshot: Snapshot = {
  portfolio: { id: "p", revision: 4, time_zone: "UTC" },
  projects: [],
  weekly_goals: [],
  current_week: "2026-11-30",
  stages: [],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mount(command = vi.fn(async () => true)) {
  const report = vi.fn();
  const result = render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <Settings
        ownerId="owner"
        authorize={async () => {}}
        previewEpoch={0}
        snapshot={snapshot}
        command={command}
        csrf="csrf"
        report={report}
      />
    </QueryClientProvider>,
  );
  return { ...result, report, command };
}
const json = (value: unknown) => new Response(JSON.stringify(value));

it("requires fresh previews after portfolio changes and conflict reloads, including a same-revision reload", async () => {
  let revision = 4;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path === "/api/import/preview"
        ? json({
            digest: `digest-${revision}`,
            expected_revision: revision,
            summary: { projects: 1, next_steps: 0, weekly_goals: 0 },
          })
        : json(path === "/api/keys" ? { keys: [] } : { connections: [] }),
    ),
  );
  const client = new QueryClient();
  const command = vi.fn(async () => false);
  const ui = (epoch: number) => (
    <QueryClientProvider client={client}>
      <Settings
        snapshot={{ ...snapshot, portfolio: { ...snapshot.portfolio, revision } }}
        ownerId="owner"
        authorize={async () => {}}
        previewEpoch={epoch}
        command={command}
        csrf="csrf"
        report={vi.fn()}
      />
    </QueryClientProvider>
  );
  const { rerender } = render(ui(0));
  const file = new File(["{}"], "backup.json", { type: "application/json" });
  Object.defineProperty(file, "text", { value: async () => "{}" });
  fireEvent.change(screen.getByLabelText("Choose JSON backup"), { target: { files: [file] } });
  await screen.findByText("Previewed at revision 4.");
  expect(screen.getByRole("button", { name: "Confirm replacement" })).toBeEnabled();
  revision = 5;
  rerender(ui(0));
  expect(screen.getByRole("button", { name: "Confirm replacement" })).toBeDisabled();
  expect(command).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Refresh preview" }));
  await screen.findByText("Previewed at revision 5.");
  expect(screen.getByRole("button", { name: "Confirm replacement" })).toBeEnabled();
  rerender(ui(1));
  expect(screen.getByRole("button", { name: "Confirm replacement" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Refresh preview" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Confirm replacement" })).toBeEnabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Confirm replacement" }));
  expect(command).toHaveBeenCalledWith(
    "import_replace",
    { backup: {}, digest: "digest-5", confirm: true },
    { expectedRevision: 5 },
  );
});

it("previews imports without writing, requires explicit replacement, and retains preview after a failed command", async () => {
  const requests: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      requests.push({ path, init });
      if (path === "/api/import/preview")
        return json({
          digest: "reviewed-digest",
          expected_revision: 4,
          summary: { projects: 2, next_steps: 3, weekly_goals: 1 },
        });
      return json(path === "/api/keys" ? { keys: [] } : { connections: [] });
    }),
  );
  const command = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  mount(command);
  const backup = { format: "test-backup", projects: [] };
  const file = new File([JSON.stringify(backup)], "backup.json", { type: "application/json" });
  Object.defineProperty(file, "text", { value: async () => JSON.stringify(backup) });
  fireEvent.change(screen.getByLabelText("Choose JSON backup"), { target: { files: [file] } });
  await screen.findByText("Replacement preview");
  expect(command).not.toHaveBeenCalled();
  const preview = requests.find((r) => r.path === "/api/import/preview");
  expect(preview?.init?.credentials).toBe("include");
  expect(preview?.init?.headers).toMatchObject({ "X-CSRF-Token": "csrf" });
  expect(JSON.parse(String(preview?.init?.body))).toEqual(backup);
  fireEvent.click(screen.getByRole("button", { name: "Confirm replacement" }));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  expect(command).toHaveBeenCalledWith(
    "import_replace",
    {
      backup,
      digest: "reviewed-digest",
      confirm: true,
    },
    { expectedRevision: 4 },
  );
  expect(screen.getByText("Replacement preview")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Confirm replacement" }));
  await waitFor(() => expect(screen.queryByText("Replacement preview")).not.toBeInTheDocument());
});

it("renders millisecond key timestamps, creates scoped keys with CSRF, shows the secret once, and confirms revocation", async () => {
  const requests: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      requests.push({ path, init });
      if (init?.method === "POST") return json({ id: "new-key", token: "nbk_test-only" });
      if (init?.method === "DELETE") return new Response(null, { status: 204 });
      return json(
        path === "/api/keys"
          ? {
              keys: [
                {
                  id: "existing",
                  name: "Read client",
                  scope: "portfolio:read",
                  created_at: 1796083200000,
                  expires_at: null,
                  revoked_at: null,
                },
              ],
            }
          : { connections: [] },
      );
    }),
  );
  mount();
  await screen.findByDisplayValue("Read client");
  expect(screen.getByText(/Created 2026-12-01/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Key name"), { target: { value: "My assistant" } });
  fireEvent.change(screen.getByLabelText("Access"), {
    target: { value: "portfolio:read portfolio:write portfolio:delete portfolio:import" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create key" }));
  const secret = await screen.findByLabelText("New API key (shown once)");
  expect(secret).toHaveValue("nbk_test-only");
  const created = requests.find((r) => r.init?.method === "POST");
  expect(created?.path).toBe("/api/keys");
  expect(created?.init?.headers).toMatchObject({ "X-CSRF-Token": "csrf" });
  expect(JSON.parse(String(created?.init?.body))).toEqual({
    name: "My assistant",
    scope: "portfolio:read portfolio:write portfolio:delete portfolio:import",
    expires_in_days: 30,
  });
  fireEvent.click(screen.getByRole("button", { name: "I’ve saved it" }));
  expect(screen.queryByLabelText("New API key (shown once)")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Revoke key…" }));
  expect(requests.filter((r) => r.init?.method === "DELETE")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
  await waitFor(() => expect(requests.filter((r) => r.init?.method === "DELETE")).toHaveLength(1));
  expect(requests.find((r) => r.init?.method === "DELETE")?.path).toBe("/api/keys/existing");
});
