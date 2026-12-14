import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { PlatformAdmin, slugFor } from "./PlatformAdmin";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { email: "admin@example.com", full_name: "Ada Admin" };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const gym = (id: string, status: string) => ({ id, name: `Gym ${id}`, slug: `gym-${id}`, status });

function fakeApi() {
  const fetch = vi.fn(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") return json({ data: gym("9", "pending") }, 201);
    const gyms = [gym("1", "pending"), gym("2", "active"), gym("3", "deactivated")];
    return json({ data: gyms, meta: { total: gyms.length } });
  });
  vi.stubGlobal("fetch", fetch);
  const posts = () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
  return { posts };
}

test("derives a valid short name", () => {
  expect(slugFor("  Café Fitness & Co. ")).toBe("cafe-fitness-co");
  expect(slugFor(`${"a".repeat(62)} gym`)).toBe("a".repeat(62));
});

test("creates a gym with the administrator as the suggested owner", async () => {
  const { posts } = fakeApi();
  const onChange = vi.fn();
  render(<PlatformAdmin me={me} onChange={onChange} />);

  fireEvent.change(screen.getByLabelText("Gym name"), { target: { value: "Iron House" } });
  fireEvent.click(screen.getByRole("button", { name: "Create gym" }));

  expect(await screen.findByText("Gym created and owner invited.")).toBeTruthy();
  const [path, init] = posts()[0];
  expect(path).toBe("/api/v1/platform/tenants");
  expect(JSON.parse(String(init!.body))).toEqual({
    name: "Iron House",
    slug: "iron-house",
    owner: { email: "admin@example.com", full_name: "Ada Admin" },
  });
  expect(onChange).toHaveBeenCalled();
});

test("offers activation only for gyms that can be activated", async () => {
  const { posts } = fakeApi();
  render(<PlatformAdmin me={me} onChange={() => {}} />);

  const buttons = await screen.findAllByRole("button", { name: "Activate" });
  expect(buttons).toHaveLength(1);
  fireEvent.click(buttons[0]);

  expect(await screen.findByText("Gym 1 is active.")).toBeTruthy();
  expect(posts()[0][0]).toBe("/api/v1/platform/tenants/1/activate");
});
