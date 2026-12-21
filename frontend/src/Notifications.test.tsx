import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Notifications } from "./Notifications";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("reminders are switched on and a failed message can be retried", async () => {
  const settings = {
    membership_expiry: false,
    expiry_days: [7, 1],
    payment_due: false,
    payment_grace_days: 3,
    payment_repeat_days: 7,
    class_updates: false,
    email_configured: true,
    last_checked: {},
  };
  const failed = {
    id: "n1",
    member_name: "Asha Rao",
    subject: "A payment is due",
    status: "failed",
    attempts: 5,
    error_code: "SMTPServerDisconnected",
    created_at: "2026-12-14T10:00:00Z",
  };
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    if (path.includes("/retry")) return new Response(null, { status: 204 });
    if (path.includes("/notifications?"))
      return new Response(JSON.stringify({ data: [failed], meta: { total: 1 } }));
    return new Response(JSON.stringify({ data: settings }));
  });
  vi.stubGlobal("fetch", fetch);
  const sent = (method: string) => fetch.mock.calls.filter(([, i]) => i?.method === method);
  render(<Notifications gymId="g1" />);

  fireEvent.click(await screen.findByLabelText("Membership ending"));
  fireEvent.click(screen.getByRole("button", { name: "Save reminders" }));
  await waitFor(() => expect(sent("PUT")).toHaveLength(1));
  expect(JSON.parse(String(sent("PUT")[0][1]!.body))).toMatchObject({
    membership_expiry: true,
    expiry_days: [7, 1],
    payment_due: false,
  });
  fireEvent.click(screen.getByRole("tab", { name: "Messages" }));
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));

  await waitFor(() => expect(sent("POST")).toHaveLength(1));
  expect(sent("POST")[0][0]).toBe("/api/v1/tenants/g1/notifications/n1/retry");
});
