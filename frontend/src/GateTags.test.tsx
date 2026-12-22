import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { GateTags } from "./GateTags";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("a new tag shows its link once, and retiring is offered for active tags", async () => {
  const active = {
    id: "t1",
    name: "Front door",
    created_by_name: "Jim",
    created_at: "2026-12-20T10:00:00Z",
    last_used_at: null,
    retired_at: null,
  };
  const fetch = vi.fn(async (_path: string, init?: RequestInit) => {
    const data = init?.method === "POST" ? { ...active, link: "gymflow://tap?c=gft_secret" } : [active];
    return new Response(JSON.stringify({ data }));
  });
  vi.stubGlobal("fetch", fetch);
  render(<GateTags base="/tenants/g1" branches={[{ id: "b1", name: "Main" }]} />);

  expect(await screen.findByText("Front door")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Retire" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Side door" } });
  fireEvent.click(screen.getByRole("button", { name: "Create tag" }));

  expect(await screen.findByText("gymflow://tap?c=gft_secret")).toBeTruthy();
  const post = fetch.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(post[0]).toBe("/api/v1/tenants/g1/branches/b1/gate-tags");
  expect(JSON.parse(String(post[1]!.body))).toEqual({ name: "Side door" });
});
