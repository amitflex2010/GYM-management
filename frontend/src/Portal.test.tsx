import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const account = (role: string, permissions: string[]) => ({
  email: "p@example.com",
  full_name: "Pat",
  is_platform_admin: false,
  gyms: [
    { tenant: { id: "g1", name: "Iron House" }, roles: [{ role, branch_id: null, permissions }] },
  ],
});
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const data = (value: unknown) => json({ data: value });
const page = (items: unknown[], total = items.length) => json({ data: items, meta: { total } });

const HOURS = {
  source: "gym_schedule",
  is_closed: false,
  holiday_name: null,
  intervals: [{ opens: "06:00", closes: "22:00" }],
};
const VISITS = {
  visits: 41,
  members: 38,
  not_checked_out: 4,
  by_hour: [{ hour: 7, visits: 9 }],
  last_7_days: [{ date: "2026-12-15", visits: 41 }],
};

function fakeApi(me: unknown, expired = () => false) {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    if (path.startsWith("/health")) return json({});
    if (expired()) return json({ error: { code: "not_authenticated", message: "Sign in." } }, 401);
    if (path.endsWith("/auth/me")) return data(me);
    if (path.endsWith("/branches"))
      return data([{ id: "b1", name: "North", status: "active", timezone: null }]);
    if (path.endsWith("/profile"))
      return json({ error: { code: "forbidden", message: "Not allowed." } }, 403);
    if (path.endsWith("/regional"))
      return data({ timezone: "UTC", currency: "INR", locale: "en-IN" });
    if (path.endsWith("/hours")) return data(HOURS);
    if (path.includes("/attendance/summary")) return data(VISITS);
    if (path.includes("/renewals")) {
      const asha = { member_id: "m1", full_name: "Asha Rao", plan_name: "Monthly" };
      return page([{ ...asha, end_date: "2030-01-01" }], 3);
    }
    if (path.includes("/billing/summary")) {
      const last = new URL(path, "http://x").searchParams.get("last")!;
      const recent = Date.now() - Date.parse(last) < 3 * 86_400_000;
      const net = recent ? "3000.00" : "2000.00";
      return data({ currency: "INR", net_collected: net, outstanding: "0", by_method: [] });
    }
    if (path.includes("/billing/dues"))
      return page([{ member_id: "m2", full_name: "Bo Lin", due: "1180.00", since: "2026-12-01" }]);
    if (path.includes("/visits?") || path.includes("/members?")) return page([]);
    return data([]);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const asked = (fetch: ReturnType<typeof fakeApi>, part: string) =>
  fetch.mock.calls.some(([path]) => path.includes(part));

test("the front desk sees the day and what needs attention, but no financial report", async () => {
  const permissions = [
    "member:read",
    "attendance:read",
    "attendance:record",
    "billing:read",
    "class:read",
  ];
  const fetch = fakeApi(account("receptionist", permissions));
  render(<App />);

  expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeTruthy();
  expect(await screen.findByText("Visits today")).toBeTruthy();

  fireEvent.click(screen.getByRole("link", { name: "Today" }));

  expect(await screen.findByRole("link", { name: "Asha Rao" })).toBeTruthy();
  expect(await screen.findByText("₹1,180.00")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Check someone in" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Reports" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Reminders" })).toBeNull();
  expect(asked(fetch, "/billing/summary")).toBe(false);
});

test("a trainer's home screen asks for no member or money data", async () => {
  const fetch = fakeApi(account("trainer", []));
  render(<App />);

  await screen.findByText("Classes today");
  expect(screen.queryByRole("alert")).toBeNull();

  expect(asked(fetch, "/my/classes")).toBe(true);
  for (const part of ["/renewals", "/billing", "/attendance", "/visits", "/members"]) {
    expect(asked(fetch, part)).toBe(false);
  }
  expect(screen.queryByRole("link", { name: "Members" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Dashboard" })).toBeNull();
});

test("the owner lands on the dashboard, with money against the month before", async () => {
  const fetch = fakeApi(account("gym_owner", ["member:read", "billing:read", "billing:admin"]));
  render(<App />);

  expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeTruthy();
  expect(await screen.findByText("Collected, last 30 days")).toBeTruthy();
  expect(await screen.findByText("+50.0%")).toBeTruthy();
  expect(asked(fetch, "/billing/summary")).toBe(true);
});

test("a new gym with no branch is told what to do, not shown an empty page", async () => {
  const fetch = fakeApi(account("gym_owner", ["member:read", "branch:manage"]));
  const answer = fetch.getMockImplementation()!;
  fetch.mockImplementation(async (path, init) =>
    path.endsWith("/branches") ? data([]) : answer(path, init),
  );
  render(<App />);

  expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeTruthy();
  expect(await screen.findByRole("link", { name: "Add a branch" })).toBeTruthy();
  expect(asked(fetch, "/members")).toBe(false);
});

test("with a single branch there is no dropdown, only the gym's name", async () => {
  fakeApi(account("receptionist", ["member:read", "attendance:read"]));
  render(<App />);

  await screen.findByText("Visits today");

  expect(screen.queryByRole("combobox", { name: "Branch" })).toBeNull();
  expect(screen.getByText("Branch").nextSibling?.textContent).toBe("Iron House");
});

test("an ended session returns to sign-in and says why", async () => {
  let expired = false;
  fakeApi(account("receptionist", ["member:read"]), () => expired);
  render(<App />);
  const renewals = await screen.findByRole("link", { name: "Renewals" });

  expired = true;
  fireEvent.click(renewals);

  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
  expect(screen.getByText("Your session ended. Sign in again to continue.")).toBeTruthy();
});

test("AI access is in the menu only for those an owner has turned it on for", async () => {
  const off = account("receptionist", ["member:read"]);
  fakeApi(off);
  render(<App />);
  await screen.findByRole("heading", { name: "Dashboard" });
  expect(screen.queryByRole("link", { name: "AI access" })).toBeNull();
  expect(screen.getByRole("link", { name: "Assistant" })).toBeTruthy();
  cleanup();

  fakeApi({ ...off, gyms: [{ ...off.gyms[0], ai_access: true }] });
  render(<App />);
  expect(await screen.findByRole("link", { name: "AI access" })).toBeTruthy();
});
