import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemberBilling } from "./Billing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const invoice = {
  id: "i1",
  code: "INV-000001",
  subscription_id: "s1",
  issued_on: "2027-01-01",
  currency: "INR",
  billed_to: "Asha",
  seller_name: "Iron House",
  seller_tax_id: null,
  subtotal: "100.00",
  discount_total: "0.00",
  tax_label: "GST",
  tax_rate: "18.00",
  tax_inclusive: true,
  tax_amount: "15.25",
  total: "100.00",
  status: "partially_paid",
  paid: "40.00",
  credited: "0.00",
  due: "60.00",
  void_reason: null,
  lines: [],
  credit_notes: [],
};
const permissions = (...granted: string[]) => ({ has: (p: string) => granted.includes(p) });
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

function show(...granted: string[]) {
  const account = {
    currency: "INR",
    outstanding: "60.00",
    credit: "0.00",
    invoices: [invoice],
    payments: [],
  };
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return json({ data: account });
    if (path.endsWith("/billing")) return json({ data: account });
    if (path.endsWith("/lookups?category=payment_method"))
      return json({ data: [{ id: "c", label: "Cash", is_active: true }] });
    const subscriptions = [
      { id: "s1", plan_name: "Monthly", start_date: "2027-01-01", status: "active" },
      { id: "s2", plan_name: "Old", start_date: "2026-01-01", status: "expired" },
    ];
    return json({ data: { subscriptions } });
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <MemberBilling base="/t" path="/t/members/m1" can={permissions(...granted)} version={0}
      onChange={() => {}} />,
  );
  return () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
}

test("shows what is due, offers to bill an uninvoiced membership and takes a payment", async () => {
  const posts = show("billing:read", "billing:record");

  const due = (await screen.findByText("Amount due")).parentElement!;
  expect(due.textContent).toContain("60.00 INR");
  expect(screen.getByText(/Old from 2026-01-01 has no invoice/)).toBeTruthy();
  expect(screen.queryByText(/Monthly from .* has no invoice/)).toBeNull();
  // Corrections are for owners and admins.
  expect(screen.queryByRole("button", { name: "Void invoice" })).toBeNull();

  await screen.findByRole("option", { name: "Cash" });
  fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "60" } });
  fireEvent.click(screen.getByRole("button", { name: "Record payment" }));

  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0][0]).toBe("/api/v1/t/members/m1/payments");
  const body = JSON.parse(String(posts()[0][1]!.body));
  expect(body).toMatchObject({ amount: "60", method_id: "c", invoice_id: null, reference: null });
});

test("an owner can void an invoice only after giving a reason", async () => {
  const posts = show("billing:read", "billing:record", "billing:admin");
  const button = await screen.findByRole("button", { name: "Void invoice" });

  expect((button as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Why"), { target: { value: "Mistake" } });
  fireEvent.click(button);

  await vi.waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0][0]).toBe("/api/v1/t/members/m1/invoices/i1/void");
});
