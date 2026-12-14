import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemberTrainer, Staff } from "./Staff";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
const viewer = (granted: string[], isTrainer = false) => ({
  can: permissions(...granted),
  gymWide: false,
  isOwner: false,
  isTrainer,
});

function fakeApi(routes: Record<string, unknown>) {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    const key = Object.keys(routes).find((k) => path.split("?")[0].endsWith(k));
    return json({ data: key ? routes[key] : [] });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

test("a trainer sees their members and nothing about other staff", async () => {
  const member = { id: "m1", member_code: "M000001", full_name: "Asha", phone: "+91 1" };
  const fetch = fakeApi({
    "/my/members": [member],
    "/my/members/m1": {
      ...member,
      emergency_contact_name: "Ravi",
      emergency_contact_phone: "+91 2",
      may_train: false,
      membership: "No current membership.",
      visits: [],
    },
  });
  render(<Staff gymId="g1" viewer={viewer(["member:read_assigned"], true)} />);

  fireEvent.click(await screen.findByRole("button", { name: "M000001" }));

  expect(await screen.findByText("No current membership.")).toBeTruthy();
  expect(screen.getByText(/Ravi/)).toBeTruthy();
  expect(fetch.mock.calls.some(([path]) => path.includes("/staff"))).toBe(false);
});

test("a member is given a trainer", async () => {
  const fetch = fakeApi({
    "/trainer": { current: null, current_available: false, history: [] },
    "/trainers": [{ id: "t1", full_name: "Coach", specializations: ["Yoga"], members: 2 }],
  });
  render(
    <MemberTrainer
      base="/t"
      path="/t/members/m1"
      branchId="b1"
      can={permissions("trainer:assign")}
      onChange={() => {}}
    />,
  );
  await screen.findByRole("option", { name: "Coach (2 members; Yoga)" });

  fireEvent.change(screen.getByLabelText("Assign"), { target: { value: "t1" } });
  fireEvent.click(screen.getByRole("button", { name: "Assign trainer" }));

  await vi.waitFor(() =>
    expect(fetch.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true),
  );
  const [path, init] = fetch.mock.calls.find(([, i]) => i?.method === "PUT")!;
  expect(path).toBe("/api/v1/t/members/m1/trainer");
  expect(JSON.parse(String(init!.body))).toEqual({ trainer_id: "t1", reason: null });
});
