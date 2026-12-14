import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Memberships } from "./Memberships";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const plan = {
  id: "p1",
  name: "Monthly",
  duration_value: 1,
  duration_unit: "months",
  price: "50.00",
  benefits: [],
  branch_ids: [],
};
const current = {
  id: "s1",
  plan_id: "p1",
  plan_name: "Monthly",
  status: "active",
  start_date: "2027-01-01",
  end_date: "2027-01-31",
  days_remaining: 12,
  price: "50.00",
  currency: "INR",
  benefits: ["Sauna"],
  branch_ids: [],
  freeze_days_allowed: 7,
  freezes: [],
};
const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

function show(...granted: string[]) {
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return json({ data: current });
    if (path.endsWith("/membership-plans")) return json({ data: [plan] });
    return json({ data: { entitled: true, reason: "Active membership.", subscriptions: [current] } });
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <Memberships base="/t" path="/t/members/m1" branches={[]} can={permissions(...granted)}
      onChange={() => {}} />,
  );
  return () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
}

test("shows validity, days left and benefits, and renews at the plan price", async () => {
  const posts = show("subscription:manage");

  expect(await screen.findByText("May train today.")).toBeTruthy();
  expect(screen.getByText(/12 days left/)).toBeTruthy();
  expect(screen.getByText(/Includes Sauna/)).toBeTruthy();
  // Front-desk staff get no cancel, suspend, extend or price controls.
  expect(screen.queryByRole("button", { name: "Cancel membership" })).toBeNull();
  expect(screen.queryByLabelText(/Agreed price/)).toBeNull();

  await screen.findByRole("option", { name: /Monthly/ });
  fireEvent.click(screen.getByRole("button", { name: "Renew or add" }));

  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0][0]).toBe("/api/v1/t/members/m1/subscriptions");
  expect(JSON.parse(String(posts()[0][1]!.body))).toEqual({
    plan_id: "p1",
    start_date: null,
    price: null,
  });
});

test("cancelling needs a reason", async () => {
  const posts = show("subscription:manage", "subscription:admin");
  const cancel = await screen.findByRole("button", { name: "Cancel membership" });

  expect((cancel as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Moved" } });
  fireEvent.click(cancel);

  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0][0]).toBe("/api/v1/t/members/m1/subscriptions/s1/cancel");
});
