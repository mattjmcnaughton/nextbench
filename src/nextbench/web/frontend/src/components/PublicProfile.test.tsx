import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Project } from "../lib/api";
import { ProjectEditor } from "./ProjectEditor";
import { PublicProfilePage } from "./PublicProfile";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const project: Project = {
  id: "a",
  name: "Lantern",
  stage: "Stable",
  summary: "",
  repository_url: "",
  direction: "",
  notes: "",
  visibility: "private",
  position: 0,
  next_steps: [],
};

it("saves only the chosen visibility with the project", async () => {
  const command = vi.fn(async () => true);
  render(
    <ProjectEditor
      project={project}
      stages={["Stable"]}
      command={command}
      profile={{ handle: "sam", profile_public: true }}
    />,
  );
  fireEvent.click(screen.getByRole("radio", { name: /^Summary/ }));
  expect(screen.getByText(/Changes show on \/@sam/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(command).toHaveBeenCalledWith("update_project", {
      project_id: "a",
      fields: { visibility: "summary" },
    }),
  );
});

it("shows the same not-found page for any missing profile, not an error", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ detail: "Not found" }), { status: 404 })),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PublicProfilePage handle="nobody-here" />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Nothing here.")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(fetch).toHaveBeenCalledWith("/api/public/nobody-here", expect.anything());
});
