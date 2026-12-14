import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Classes } from "./Classes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });
const viewer = (granted: string[], isTrainer = false) => ({
  can: permissions(...granted),
  gymWide: false,
  isTrainer,
});
const session = {
  id: "s1",
  name: "Yoga",
  branch_name: "North",
  trainer_id: "t1",
  trainer_name: "Coach",
  room: null,
  date: "2027-01-04",
  starts: "07:00",
  ends: "08:00",
  capacity: 1,
  booked: 1,
  waiting: 0,
  status: "scheduled",
  cancel_reason: null,
  repeats: false,
  warnings: [],
};
const booking = {
  id: "b1",
  member_id: "m1",
  member_code: "M000001",
  full_name: "Asha",
  phone: "1",
  status: "booked",
  late_cancel: false,
  promoted: false,
  problem: null,
};

function fakeApi() {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    const url = path.split("?")[0];
    let data: unknown = [];
    if (url.endsWith("/branches")) data = [{ id: "n", name: "North", status: "active" }];
    else if (url.endsWith("/candidates"))
      data = [
        { member_id: "m2", member_code: "M000002", full_name: "Ravi", problem: null },
        { member_id: "m3", member_code: "M000003", full_name: "Lee", problem: "No membership." },
      ];
    else if (/class-sessions\/s1(\/bookings)?$/.test(url) || url.includes("/bookings/"))
      data = { session, bookings: [booking] };
    else if (url.endsWith("/class-sessions") || url.endsWith("/my/classes")) data = [session];
    return new Response(JSON.stringify({ data }));
  });
  vi.stubGlobal("fetch", fetch);
  return () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
}

test("reception opens a class and books an eligible member", async () => {
  const posts = fakeApi();
  render(<Classes gymId="g1" viewer={viewer(["class:read", "class:book"])} />);
  fireEvent.click(await screen.findByRole("button", { name: /Yoga/ }));

  expect(screen.queryByText("Cancel this class")).toBeNull();
  fireEvent.change(await screen.findByLabelText(/name, phone/i), { target: { value: "ra" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));

  expect(await screen.findByText("Cannot book: No membership.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Book" }));
  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0][0]).toBe("/api/v1/tenants/g1/class-sessions/s1/bookings");
  expect(JSON.parse(String(posts()[0][1]!.body))).toEqual({ member_id: "m2" });
});

test("a trainer marks attendance but cannot book", async () => {
  const posts = fakeApi();
  render(<Classes gymId="g1" viewer={viewer(["class:attend_own"], true)} />);
  fireEvent.click(await screen.findByRole("button", { name: /Yoga/ }));

  fireEvent.click(await screen.findByRole("button", { name: "Mark attended" }));

  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0][0]).toBe("/api/v1/tenants/g1/bookings/b1/attendance");
  expect(screen.queryByRole("button", { name: "Cancel booking" })).toBeNull();
  expect(screen.queryByText("Book a member")).toBeNull();
});
