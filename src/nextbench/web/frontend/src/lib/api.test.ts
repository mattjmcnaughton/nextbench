import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, CommandQueue, type Snapshot, apiFetch, isMonday, shiftWeek } from "./api";

const empty = (): Snapshot => ({
  portfolio: { id: "p", revision: 1, time_zone: "UTC" },
  projects: [],
  weekly_goals: [],
  current_week: "2026-11-30",
  stages: [],
});
afterEach(() => vi.unstubAllGlobals());
describe("command transport", () => {
  it("binds imports to the reviewed revision even when another queued command advances the snapshot", async () => {
    let current = empty();
    const fetcher = vi.fn(
      async () =>
        new Response(
          JSON.stringify({ ...current, portfolio: { ...current.portfolio, revision: 2 } }),
        ),
    );
    vi.stubGlobal("fetch", fetcher);
    const queue = new CommandQueue(
      () => current,
      () => "csrf",
      (next) => {
        current = next;
      },
    );
    const earlier = queue.run("update_settings", { time_zone: "Europe/London" });
    const imported = queue.run(
      "import_replace",
      { digest: "reviewed", confirm: true },
      { expectedRevision: 1 },
    );
    await earlier;
    await expect(imported).rejects.toMatchObject({ status: 409 });
    expect(fetcher).toHaveBeenCalledTimes(1);
    await expect(queue.run("import_replace", {})).rejects.toMatchObject({ status: 409 });
    expect(fetcher).toHaveBeenCalledTimes(1);
    await queue.run("import_replace", { digest: "fresh", confirm: true }, { expectedRevision: 2 });
    expect(fetcher.mock.calls[1]).toBeDefined();
    expect(vi.mocked(fetch).mock.calls[1][1]?.headers).toMatchObject({ "If-Match": '"2"' });
  });

  it("serializes writes and uses each newly accepted revision without retrying", async () => {
    let current = empty();
    const headers: string[] = [];
    let active = 0;
    let maximum = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_path: string, init: RequestInit) => {
        active++;
        maximum = Math.max(maximum, active);
        expect(init.credentials).toBe("include");
        const h = init.headers as Record<string, string>;
        headers.push(h["If-Match"]);
        expect(h["X-CSRF-Token"]).toBe("csrf");
        await Promise.resolve();
        active--;
        return new Response(
          JSON.stringify({
            ...current,
            portfolio: { ...current.portfolio, revision: current.portfolio.revision + 1 },
          }),
        );
      }),
    );
    const queue = new CommandQueue(
      () => current,
      () => "csrf",
      (next) => {
        current = next;
      },
    );
    await Promise.all([
      queue.run("create_project", { name: "Fern" }),
      queue.run("update_settings", { time_zone: "UTC" }),
    ]);
    expect(maximum).toBe(1);
    expect(headers).toEqual(['"1"', '"2"']);
  });
  it.each([412, 428])(
    "blocks queued writes after a %i conflict until explicit reload",
    async (status) => {
      const fetcher = vi.fn(
        async () => new Response(JSON.stringify({ detail: "Changed elsewhere" }), { status }),
      );
      vi.stubGlobal("fetch", fetcher);
      const queue = new CommandQueue(
        empty,
        () => "csrf",
        () => {},
      );
      const first = queue.run("update_project", {});
      const second = queue.run("update_settings", {});
      await expect(first).rejects.toMatchObject({ status });
      await expect(second).rejects.toMatchObject({ status: 412 });
      expect(fetcher).toHaveBeenCalledTimes(1);
      queue.reload();
      await expect(queue.run("update_settings", {})).rejects.toBeInstanceOf(ApiError);
      expect(fetcher).toHaveBeenCalledTimes(2);
    },
  );
  it("handles empty deletion responses and non-JSON errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(null, { status: 204 }))
        .mockResolvedValueOnce(new Response("proxy error", { status: 502 })),
    );
    await expect(apiFetch("/api/keys/id", { method: "DELETE" })).resolves.toBeUndefined();
    await expect(apiFetch("/api/portfolio")).rejects.toMatchObject({ status: 502 });
  });
});
it("uses UTC calendar arithmetic for Monday navigation over DST and year boundaries", () => {
  expect(isMonday("2026-11-30")).toBe(true);
  expect(isMonday("2026-12-01")).toBe(false);
  expect(isMonday("")).toBe(false);
  expect(shiftWeek("2026-12-28", 7)).toBe("2027-01-04");
  expect(shiftWeek("2026-03-02", 7)).toBe("2026-03-09");
});
