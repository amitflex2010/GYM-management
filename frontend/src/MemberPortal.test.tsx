import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const me = {
  email: "asha@example.com",
  full_name: "Asha Rao",
  is_platform_admin: false,
  gyms: [
    {
      tenant: { id: "g1", name: "Iron House" },
      roles: [
        { role: "member", branch_id: "b1", permissions: ["tenant:read", "branch:read", "portal:self"] },
      ],
    },
  ],
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const data = (value: unknown) => json({ data: value });
const page = (items: unknown[]) => json({ data: items, meta: { total: items.length } });

const PLAN = {
  id: "s1",
  plan_name: "Monthly",
  status: "active",
  start_date: "2026-12-01",
  end_date: "2027-01-01",
  days_remaining: 17,
  benefits: [],
};
const HOME = {
  today: "2026-12-15",
  member: { full_name: "Asha Rao", code: "M000001", status: "active", home_branch_name: "North" },
  membership: { entitled: true, reason: "", current_id: "s1", subscriptions: [PLAN] },
  currency: "INR",
  outstanding: "1180.00",
  credit: "0.00",
  upcoming: [],
  visits_last_30_days: 4,
  last_visit: null,
};
const YOGA = {
  id: "c1",
  name: "Yoga",
  branch_name: "North",
  trainer_name: "Coach",
  room: null,
  date: "2026-12-16",
  starts: "10:00",
  ends: "11:00",
  capacity: 2,
  booked: 1,
  waiting: 0,
  mine: null,
  problem: null,
  full: false,
};

function fakeApi(initial: unknown[] = [YOGA], refuse = false) {
  let classes = initial;
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (path.startsWith("/health")) return json({});
    if (path.endsWith("/auth/me")) return data(me);
    if (path.endsWith("/portal")) return data(HOME);
    if (path.includes("/portal/classes?")) {
      return data({ branch_name: "North", booking_days_ahead: 14, cancel_cutoff_minutes: 120, classes });
    }
    if (path.endsWith("/bookings") && init?.method === "POST") {
      if (refuse) {
        const error = { code: "daily_limit", message: "Limit of 1 classes a day reached." };
        return json({ error }, 409);
      }
      classes = [{ ...YOGA, mine: { id: "k1", status: "booked" }, booked: 2 }];
      return data(classes[0]);
    }
    if (path.includes("/portal/bookings")) return page([]);
    if (path.endsWith("/portal/billing")) {
      return data({ currency: "INR", outstanding: "1180.00", credit: "0.00", invoices: [], payments: [] });
    }
    return data([]);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const asked = (fetch: ReturnType<typeof fakeApi>, part: string) =>
  fetch.mock.calls.some(([path]) => path.includes(part));

test("a member lands on their own home, with no staff screens and no staff requests", async () => {
  const fetch = fakeApi();
  render(<App />);

  expect(await screen.findByRole("heading", { name: "Hello, Asha" })).toBeTruthy();
  expect(await screen.findByText("Monthly")).toBeTruthy();
  expect(screen.getByText("₹1,180.00")).toBeTruthy();
  expect(screen.getByText(/17 days left, until/)).toBeTruthy();

  const nav = within(screen.getByRole("navigation", { name: "Member" }));
  expect(nav.getAllByRole("link").map((a) => a.textContent)).toEqual([
    "Home",
    "Classes",
    "Payments",
    "Visits",
    "Workouts",
    "Messages",
    "Assistant",
  ]);
  for (const part of ["/members", "/billing/dues", "/attendance", "/profile", "/users"]) {
    expect(asked(fetch, part)).toBe(false);
  }
  expect(screen.queryByRole("link", { name: "Dashboard" })).toBeNull();
});

test("a member books a class and can then cancel it", async () => {
  const fetch = fakeApi();
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Classes" }));

  fireEvent.click(await screen.findByRole("button", { name: /Book Yoga/ }));

  expect(await screen.findByText("Booked")).toBeTruthy();
  expect(screen.getByRole("button", { name: /Cancel Yoga/ })).toBeTruthy();
  const post = fetch.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(post[0]).toBe("/api/v1/tenants/g1/portal/classes/c1/bookings");
});

test("the gym's reason for refusing a booking is shown as it is", async () => {
  fakeApi([YOGA], true);
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Classes" }));

  fireEvent.click(await screen.findByRole("button", { name: /Book Yoga/ }));

  expect((await screen.findByRole("alert")).textContent).toBe("Limit of 1 classes a day reached.");
});

test("a class the member may not book says why and cannot be pressed", async () => {
  fakeApi([{ ...YOGA, problem: "Your membership has ended." }]);
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Classes" }));

  const book = await screen.findByRole("button", { name: /Book Yoga/ });

  expect((book as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("Your membership has ended.")).toBeTruthy();
});

test("a full class offers the waiting list", async () => {
  fakeApi([{ ...YOGA, booked: 2, full: true }]);
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Classes" }));

  expect(await screen.findByRole("button", { name: /Join the waiting list for Yoga/ })).toBeTruthy();
});

test("payments says there is no online payment and offers none", async () => {
  fakeApi();
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Payments" }));

  expect(await screen.findByText(/Online payment is not available yet/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /pay/i })).toBeNull();
});

test("on a phone the menu opens and closes", async () => {
  fakeApi();
  render(<App />);
  await screen.findByRole("heading", { name: "Hello, Asha" });

  fireEvent.click(screen.getByRole("button", { name: "Menu" }));
  expect(screen.getByRole("button", { name: "Close" }).getAttribute("aria-expanded")).toBe("true");

  fireEvent.click(screen.getByRole("link", { name: "Visits" }));
  expect(screen.getByRole("button", { name: "Menu" })).toBeTruthy();
});
