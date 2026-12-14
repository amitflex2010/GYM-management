import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function respondWith(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
}

test.each([
  [200, { status: "ready" }, "API and database are ready."],
  [503, { error: { code: "not_ready" } }, "API is running, but the database is unavailable."],
  [502, {}, "API is unreachable."],
])("shows the status for HTTP %i", async (status, body, message) => {
  respondWith(status, body);

  render(<App />);

  expect(await screen.findByText(message)).toBeTruthy();
});
