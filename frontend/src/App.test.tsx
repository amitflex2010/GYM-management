import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

type Reply = [status: number, body?: unknown];

/** Answers by path; anything not listed is "not signed in". */
function fakeApi(replies: Record<string, Reply>) {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    const [status, body] = replies[path] ?? [401, { error: { code: "not_authenticated" } }];
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const fill = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

test.each([
  [200, { status: "ready" }, "API and database are ready."],
  [503, { error: { code: "not_ready" } }, "API is running, but the database is unavailable."],
  [502, {}, "API is unreachable."],
])("shows the status for HTTP %i", async (status, body, message) => {
  fakeApi({ "/health/ready": [status, body] });

  render(<App />);

  expect(await screen.findByText(message)).toBeTruthy();
});

test("signs in and shows the gyms of the account", async () => {
  const me = {
    email: "owner@example.com",
    full_name: "Olive",
    is_platform_admin: false,
    gyms: [
      {
        tenant: { id: "1", name: "Iron House" },
        roles: [{ role: "gym_owner", permissions: ["branch:configure"] }],
      },
    ],
  };
  fakeApi({ "/api/v1/auth/login": [200, { data: me }] });
  render(<App />);
  await screen.findByRole("heading", { name: "Sign in" });

  fill(/email/i, "owner@example.com");
  fill(/password/i, "correct horse battery");
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByText(/Signed in as Olive, gym owner/)).toBeTruthy();
  expect(screen.getByText("Iron House")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
});

test("shows why sign-in failed", async () => {
  const error = { code: "invalid_credentials", message: "Invalid email or password." };
  fakeApi({ "/api/v1/auth/login": [401, { error }] });
  render(<App />);
  await screen.findByRole("heading", { name: "Sign in" });

  fill(/email/i, "owner@example.com");
  fill(/password/i, "wrong");
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByText("Invalid email or password.")).toBeTruthy();
});

test("uses the token from a reset link once and removes it from the address", async () => {
  window.location.hash = "#/reset-password?token=abc123";
  const fetch = fakeApi({ "/api/v1/auth/password-reset/confirm": [204] });
  render(<App />);

  fill(/new password/i, "a long enough password");
  fireEvent.click(screen.getByRole("button", { name: "Save password" }));

  expect(await screen.findByText("Password changed. Sign in below.")).toBeTruthy();
  const call = fetch.mock.calls.find(([path]) => path.includes("confirm"))!;
  expect(JSON.parse(String(call[1]!.body))).toEqual({
    token: "abc123",
    new_password: "a long enough password",
  });
  expect(window.location.hash).toBe("");
});

test("only platform administrators are offered gym administration", async () => {
  const me = { email: "a@example.com", full_name: "Ada", is_platform_admin: true, gyms: [] };
  fakeApi({ "/api/v1/auth/me": [200, { data: me }] });
  render(<App />);

  expect(await screen.findByRole("link", { name: "Manage gyms" })).toBeTruthy();

  cleanup();
  fakeApi({ "/api/v1/auth/me": [200, { data: { ...me, is_platform_admin: false } }] });
  render(<App />);

  await screen.findByText(/Signed in as Ada/);
  expect(screen.queryByRole("link", { name: "Manage gyms" })).toBeNull();
});
