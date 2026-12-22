import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Members } from "./Members";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const branch = { id: "b1", name: "North", status: "active" };
const asha = {
  id: "m1",
  code: "M000001",
  full_name: "Asha Rao",
  phone: "+919876543210",
  email: null,
  status: "active",
  home_branch_id: "b1",
  joined_on: "2027-01-01",
};
const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function fakeApi(onPost?: (body: Record<string, unknown>) => Response) {
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return onPost!(JSON.parse(String(init.body)));
    if (path.endsWith("/branches")) return json({ data: [branch] });
    if (path.includes("/members?")) return json({ data: [asha], meta: { total: 45 } });
    if (path.endsWith("/members/m1")) return json({ data: asha });
    if (path.endsWith("/history")) return json({ data: [], meta: { total: 0 } });
    if (path.endsWith("/trainer"))
      return json({ data: { current: null, current_available: false, history: [] } });
    return json({ data: [] });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

test("lists members with pages and searches on the server", async () => {
  const fetch = fakeApi();
  render(<Members gymId="g1" can={permissions("member:read")} />);

  expect(await screen.findByText("45 members")).toBeTruthy();
  expect(screen.getByText("Page 1 of 3")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Register member" })).toBeNull();

  fireEvent.change(screen.getByLabelText(/name, phone/i), { target: { value: "ash" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));

  await vi.waitFor(() =>
    expect(fetch.mock.calls.some(([path]) => path.includes("q=ash"))).toBe(true),
  );
});

test("a likely duplicate can be registered after confirming", async () => {
  const bodies: Record<string, unknown>[] = [];
  fakeApi((body) => {
    bodies.push(body);
    if (body.confirm_possible_duplicate) return json({ data: asha }, 201);
    const error = { code: "possible_duplicate", message: "Same name and date of birth." };
    return json({ error }, 409);
  });
  render(<Members gymId="g1" can={permissions("member:read", "member:manage")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Register member" }));
  await screen.findByText("North"); // one branch: shown, not offered

  fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Asha Rao" } });
  fireEvent.change(screen.getByLabelText("Phone"), { target: { value: "9876543210" } });
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  fireEvent.click(await screen.findByRole("button", { name: "Register anyway" }));

  expect(await screen.findByText("M000001 Asha Rao")).toBeTruthy();
  expect(bodies).toHaveLength(2);
  expect(bodies[1]).toMatchObject({ confirm_possible_duplicate: true, email: null });
});

test("front-desk staff are not offered suspend or archive", async () => {
  fakeApi();
  render(<Members gymId="g1" can={permissions("member:read", "member:manage")} />);

  fireEvent.click(await screen.findByRole("button", { name: "M000001" }));

  expect(await screen.findByRole("button", { name: "Set inactive" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Set suspended" })).toBeNull();
});
