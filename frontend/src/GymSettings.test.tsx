import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { GymSettings } from "./GymSettings";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const branch = { id: "b1", code: "NORTH", name: "North", status: "active" };

function fakeApi(data: Record<string, unknown> = {}) {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    const key = path.replace("/api/v1/tenants/g1", "").split("?")[0];
    const fallback: Record<string, unknown> = {
      "/branches": [branch],
      "/opening-hours": { follows_gym: false, intervals: [] },
      "/branches/b1/opening-hours": { follows_gym: true, intervals: [] },
      "/policies": {},
      "/branches/b1/policies": { overrides: {} },
      "/profile": {},
    };
    return new Response(JSON.stringify({ data: data[key] ?? fallback[key] ?? [] }));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });

test("saves the opening hours that were entered", async () => {
  const fetch = fakeApi();
  render(<GymSettings gymId="g1" can={permissions("config:manage")} />);
  fireEvent.click(screen.getByRole("tab", { name: "Hours and rules" }));

  fireEvent.click(await screen.findByRole("button", { name: "Add opening time" }));
  fireEvent.change(screen.getByLabelText("Closes"), { target: { value: "21:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save hours" }));

  await waitFor(() => {
    const put = fetch.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(put?.[0]).toBe("/api/v1/tenants/g1/opening-hours");
    expect(JSON.parse(String(put![1]!.body))).toEqual({
      intervals: [{ weekday: 0, opens: "06:00", closes: "21:00" }],
    });
  });
});

test("a branch-only admin starts on their branch and sees no gym-wide settings", async () => {
  const fetch = fakeApi();
  render(<GymSettings gymId="g1" can={permissions("branch:configure")} />);

  expect(await screen.findByText("This branch follows the gym-wide hours.")).toBeTruthy();
  expect(screen.queryByRole("option", { name: "Whole gym" })).toBeNull();
  expect(screen.queryByRole("tab", { name: "Gym profile" })).toBeNull();
  fireEvent.click(screen.getByRole("tab", { name: "Branches" }));
  expect(screen.queryByRole("button", { name: "Add branch" })).toBeNull();
  expect(fetch.mock.calls.some(([path]) => path.endsWith("/profile"))).toBe(false);
});
