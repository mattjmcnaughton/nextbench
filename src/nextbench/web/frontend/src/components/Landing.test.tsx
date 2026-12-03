import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Landing } from "./Landing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function ask(email: string) {
  const form = screen.getAllByRole("button", { name: "Request access" })[0].closest("form");
  if (!form) throw new Error("no form");
  fireEvent.change(within(form).getByLabelText("Email"), { target: { value: email } });
  fireEvent.submit(form);
  return form;
}

it("sends the email and the empty hidden field, then confirms without the form", async () => {
  const fetch = vi.fn(
    async () => new Response(JSON.stringify({ requested: true }), { status: 202 }),
  );
  vi.stubGlobal("fetch", fetch);
  render(<Landing signInHref="/auth/login" />);
  ask("jordan@example.test");
  expect(await screen.findByText("You’re on the list.")).toBeInTheDocument();
  const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(path).toBe("/api/access-requests");
  expect(init.method).toBe("POST");
  expect(JSON.parse(String(init.body))).toEqual({ email: "jordan@example.test", website: "" });
  // The closing form is separate and still there.
  expect(screen.getAllByRole("button", { name: "Request access" })).toHaveLength(1);
});

it("keeps the form and says why when the request is refused", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid request" }), { status: 422 }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Rate limit exceeded" }), { status: 429 }),
      ),
  );
  render(<Landing signInHref="/auth/login" />);
  const form = ask("jordan@example.test");
  expect((await within(form).findByRole("alert")).textContent).toBe("Enter a valid email.");
  fireEvent.submit(form);
  expect(
    await within(form).findByText("Too many requests right now. Try again later."),
  ).toBeInTheDocument();
  expect(screen.queryByText("You’re on the list.")).toBeNull();
});

it("tells a refused person their email is not listed and focuses the request form", () => {
  render(<Landing signInHref="/auth/login" refused />);
  expect(
    screen.getByRole("heading", { level: 1, name: "That email isn’t on the list yet." }),
  ).toBeInTheDocument();
  expect(document.activeElement).toBe(screen.getAllByLabelText("Email")[0]);
});
