import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Assistant } from "./Assistant";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("a proposed booking happens only when the person confirms it", async () => {
  const waiting = {
    id: "c1",
    title: "Book Asha",
    messages: [{ role: "user", text: "Book Asha" }],
    pending: { action_id: "a1", summary: "Book Asha into Yoga." },
  };
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    let data: unknown = [];
    if (path.endsWith("/assistant")) data = { available: true, examples: [] };
    else if (path.endsWith("/messages")) data = waiting;
    else if (path.endsWith("/decision"))
      data = {
        ...waiting,
        pending: null,
        messages: [...waiting.messages, { role: "assistant", text: "Done. They are booked." }],
      };
    return new Response(JSON.stringify({ data }));
  });
  vi.stubGlobal("fetch", fetch);
  const posts = () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
  render(<Assistant gymId="g1" />);

  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Book Asha" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Book Asha into Yoga.")).toBeTruthy();
  expect(posts()).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

  expect(await screen.findByText("Done. They are booked.")).toBeTruthy();
  expect(posts()[1][0]).toBe("/api/v1/tenants/g1/assistant/conversations/c1/decision");
  expect(JSON.parse(String(posts()[1][1]!.body))).toEqual({ action_id: "a1", approve: true });
  expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
});
