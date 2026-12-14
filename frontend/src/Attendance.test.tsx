import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Attendance } from "./Attendance";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const candidate = {
  member_id: "m1",
  member_code: "M000001",
  full_name: "Asha Rao",
  status: "active",
  home_branch: "North",
  allowed: true,
  reason: "Active membership.",
  may_override: false,
};
const visit = {
  id: "v1",
  member_code: "M000001",
  full_name: "Asha Rao",
  branch_name: "North",
  visit_date: "2027-01-01",
  in_time: "07:30",
  out_time: null,
  duration_minutes: null,
  override_reason: null,
  cancel_reason: null,
};

function fakeApi(found: typeof candidate) {
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return json({ data: { visit, duplicate: false } }, 201);
    if (path.endsWith("/branches"))
      return json({ data: [{ id: "b1", name: "North", status: "active" }] });
    if (path.includes("/check-in-candidates")) return json({ data: [found] });
    if (path.includes("/attendance/summary")) {
      const summary = { date: "2027-01-01", visits: 1, members: 1, not_checked_out: 1 };
      return json({ data: { ...summary, by_branch: [], by_hour: [], last_7_days: [] } });
    }
    return json({ data: [visit], meta: { total: 1 } });
  });
  vi.stubGlobal("fetch", fetch);
  return () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
}

async function find() {
  fireEvent.change(await screen.findByLabelText(/name, phone/i), { target: { value: "asha" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
}

test("staff find a member and check them in", async () => {
  const posts = fakeApi(candidate);
  render(<Attendance gymId="g1" can={permissions("attendance:read", "attendance:record")} />);
  await find();

  fireEvent.click(await screen.findByRole("button", { name: "Check in" }));

  expect(await screen.findByText("Asha Rao checked in at 07:30.")).toBeTruthy();
  expect(posts()[0][0]).toBe("/api/v1/tenants/g1/branches/b1/check-ins");
  expect(JSON.parse(String(posts()[0][1]!.body))).toEqual({
    member_id: "m1",
    override_reason: null,
  });
});

test("admitting an ineligible member needs a reason", async () => {
  const posts = fakeApi({
    ...candidate,
    allowed: false,
    reason: "No current membership.",
    may_override: true,
  });
  render(<Attendance gymId="g1" can={permissions("attendance:read", "attendance:record")} />);
  await find();

  const admit = await screen.findByRole("button", { name: "Admit anyway" });
  expect(screen.queryByRole("button", { name: "Check in" })).toBeNull();
  expect((admit as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText(/reason to admit/i), { target: { value: "Trial" } });
  fireEvent.click(admit);

  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(JSON.parse(String(posts()[0][1]!.body)).override_reason).toBe("Trial");
});
