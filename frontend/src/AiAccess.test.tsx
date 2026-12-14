import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { AiAccess } from "./AiAccess";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("a new token is read-only by default and its secret is shown once", async () => {
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    const data = init?.method === "POST" ? { token: "gfm_secret" } : [];
    const meta = path.includes("tool-calls") ? { total: 0 } : undefined;
    return new Response(JSON.stringify({ data, meta }));
  });
  vi.stubGlobal("fetch", fetch);
  render(<AiAccess gymId="g1" />);

  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Desk" } });
  fireEvent.click(screen.getByRole("button", { name: "Create token" }));

  expect(await screen.findByText("gfm_secret")).toBeTruthy();
  const post = fetch.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(post[0]).toBe("/api/v1/tenants/g1/agent-tokens");
  expect(JSON.parse(String(post[1]!.body))).toEqual({
    name: "Desk",
    days: 30,
    allow_writes: false,
  });
});
