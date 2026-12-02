import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Snapshot } from "../lib/api";
import { Weekly } from "./Weekly";

afterEach(cleanup);
it("copies only explicitly selected unfinished goals to a later Monday and never moves completed goals", async () => {
  const snapshot: Snapshot = {
    portfolio: { id: "p", revision: 1, time_zone: "Pacific/Auckland" },
    projects: [],
    current_week: "2026-11-30",
    stages: [],
    weekly_goals: [
      {
        id: "g1",
        text: "Write outline",
        project_id: null,
        week_start_on: "2026-11-30",
        completed_at: null,
        position: 0,
      },
      {
        id: "g2",
        text: "Try the flow",
        project_id: null,
        week_start_on: "2026-11-30",
        completed_at: null,
        position: 1,
      },
      {
        id: "g3",
        text: "Publish notes",
        project_id: null,
        week_start_on: "2026-11-30",
        completed_at: 1796083200000,
        position: 2,
      },
    ],
  };
  const command = vi.fn(async () => true);
  const { rerender } = render(<Weekly snapshot={snapshot} command={command} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Complete goal: Try the flow" }));
  await waitFor(() =>
    expect(command).toHaveBeenCalledWith("update_goal", {
      goal_id: "g2",
      fields: { completed: true },
    }),
  );
  rerender(
    <Weekly
      snapshot={{
        ...snapshot,
        weekly_goals: snapshot.weekly_goals.map((g) =>
          g.id === "g2" ? { ...g, completed_at: 1796083200000 } : g,
        ),
      }}
      command={command}
    />,
  );
  expect(
    screen
      .getAllByRole("textbox", { name: "Goal text" })
      .map((el) => (el as HTMLInputElement).value),
  ).toEqual(["Write outline", "Try the flow", "Publish notes"]);
  fireEvent.click(screen.getByRole("checkbox", { name: "Write outline" }));
  fireEvent.change(screen.getByLabelText("Copy to Monday"), { target: { value: "2026-12-08" } });
  expect(screen.getByRole("button", { name: "Copy selected goals" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Copy to Monday"), { target: { value: "2026-12-07" } });
  fireEvent.click(screen.getByRole("button", { name: "Copy selected goals" }));
  await waitFor(() =>
    expect(command).toHaveBeenCalledWith("carry_forward", {
      goal_ids: ["g1"],
      week_start_on: "2026-12-07",
    }),
  );
  expect(screen.getAllByRole("textbox", { name: "Goal text" })).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: "Move goal down: Write outline" }));
  expect(command).toHaveBeenLastCalledWith("move_goal", { goal_id: "g1", before_goal_id: "g3" });
});
