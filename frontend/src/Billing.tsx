import { useEffect, useState } from "react";
import { send } from "./api";
import { Donut } from "./charts";
import { Months } from "./Dashboard";
import { Section, submit, useAction, useResource, type Can } from "./ui";

interface Invoice {
  id: string;
  code: string;
  subscription_id: string | null;
  issued_on: string;
  currency: string;
  billed_to: string;
  seller_name: string;
  seller_tax_id: string | null;
  subtotal: string;
  discount_total: string;
  tax_label: string;
  tax_rate: string;
  tax_inclusive: boolean;
  tax_amount: string;
  total: string;
  status: "due" | "partially_paid" | "paid" | "credited" | "void";
  paid: string;
  credited: string;
  due: string;
  void_reason: string | null;
  lines: {
    description: string;
    quantity: number;
    unit_price: string;
    discount: string;
    amount: string;
  }[];
  credit_notes: { code: string; issued_on: string; amount: string; reason: string }[];
}
interface Payment {
  id: string;
  code: string;
  received_on: string;
  amount: string;
  currency: string;
  method_label: string;
  reference: string | null;
  unused: string;
  refunded: string;
  refunds: { refunded_on: string; amount: string; method_label: string; reason: string }[];
}
interface Account {
  currency: string;
  outstanding: string;
  credit: string;
  invoices: Invoice[];
  payments: Payment[];
}
interface Method {
  id: string;
  label: string;
  is_active: boolean;
}

const words = (value: string) => value.replaceAll("_", " ");
/** Only offered where the browser can make one (https or this computer). */
const newKey = () => globalThis.crypto?.randomUUID?.();

export function MemberBilling(props: {
  base: string;
  path: string;
  can: Can;
  /** Changes when something else on the page may have raised an invoice. */
  version: number;
  onChange: () => void;
}) {
  const account = useResource<Account>(`${props.path}/billing`);
  const methods = useResource<Method[]>(`${props.base}/lookups?category=payment_method`);
  const memberships = useResource<{
    subscriptions: { id: string; plan_name: string; start_date: string; status: string }[];
  }>(`${props.path}/subscriptions`);
  const { run, note } = useAction();
  const [requestKey, setRequestKey] = useState(newKey);
  const record = props.can.has("billing:record");
  const senior = props.can.has("billing:admin");
  const data = account.data;
  const active = methods.data?.filter((m) => m.is_active) ?? [];

  const reloadAccount = account.reload;
  const reloadMemberships = memberships.reload;
  useEffect(() => {
    if (props.version) {
      void reloadAccount();
      void reloadMemberships();
    }
  }, [props.version, reloadAccount, reloadMemberships]);

  const post = (path: string, body?: unknown, done?: () => void) =>
    void run(async () => {
      await send("POST", `${props.path}${path}`, body);
      done?.();
      await account.reload();
      props.onChange();
    });

  const pay = submit((form, element) =>
    post(
      "/payments",
      {
        amount: form.get("amount"),
        method_id: form.get("method_id"),
        reference: form.get("reference") || null,
        received_on: form.get("received_on") || null,
        invoice_id: form.get("invoice_id") || null,
        request_key: requestKey ?? null,
      },
      () => {
        element.reset();
        setRequestKey(newKey());
      },
    ),
  );

  const charge = submit((form, element) =>
    post(
      "/invoices",
      {
        lines: [
          {
            description: form.get("description"),
            quantity: Number(form.get("quantity")),
            unit_price: form.get("unit_price"),
            discount: form.get("discount") || "0",
          },
        ],
      },
      () => element.reset(),
    ),
  );

  const unbilled =
    memberships.data?.subscriptions.filter(
      (s) =>
        s.status !== "cancelled" &&
        !data?.invoices.some((i) => i.subscription_id === s.id && i.status !== "void"),
    ) ?? [];

  return (
    <div>
      <h3>Billing</h3>
      {account.error && <p role="alert">{account.error}</p>}
      {data && (
        <p>
          <strong>
            Due: {data.outstanding} {data.currency}
          </strong>
          . Credit held: {data.credit} {data.currency}.
        </p>
      )}
      <ul>
        {data?.invoices.map((invoice) => (
          <InvoiceRow
            key={invoice.id}
            invoice={invoice}
            senior={senior}
            post={(action, body) => post(`/invoices/${invoice.id}/${action}`, body)}
          />
        ))}
      </ul>
      {record &&
        data &&
        unbilled.map((s) => (
          <p key={s.id}>
            {s.plan_name} from {s.start_date} has no invoice.{" "}
            <button onClick={() => post(`/subscriptions/${s.id}/invoice`)}>Create invoice</button>
          </p>
        ))}

      {record && (
        <form onSubmit={pay}>
          <h4>Record a payment</h4>
          <label>
            Amount <input name="amount" type="number" min="0.01" step="0.01" required />
          </label>
          <label>
            Method{" "}
            <select name="method_id" required>
              {active.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Reference <input name="reference" maxLength={100} />
          </label>
          <label>
            Received on (empty: today) <input name="received_on" type="date" />
          </label>
          <label>
            For{" "}
            <select name="invoice_id">
              <option value="">oldest dues first</option>
              {data?.invoices
                .filter((i) => Number(i.due) > 0)
                .map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.code} ({i.due} due)
                  </option>
                ))}
            </select>
          </label>
          <button disabled={active.length === 0}>Record payment</button>
        </form>
      )}

      <ul>
        {data?.payments.map((payment) => (
          <PaymentRow
            key={payment.id}
            payment={payment}
            methods={active}
            senior={senior}
            refund={(body) => post(`/payments/${payment.id}/refund`, body)}
          />
        ))}
      </ul>

      {record && (
        <details>
          <summary>Add another charge</summary>
          <form onSubmit={charge}>
            <label>
              Description <input name="description" required maxLength={200} />
            </label>
            <label>
              Quantity <input name="quantity" type="number" min="1" defaultValue={1} required />
            </label>
            <label>
              Unit price <input name="unit_price" type="number" min="0" step="0.01" required />
            </label>
            {senior && (
              <label>
                Discount <input name="discount" type="number" min="0" step="0.01" />
              </label>
            )}
            <button>Raise invoice</button>
          </form>
        </details>
      )}
      {note}
    </div>
  );
}

function InvoiceRow(props: {
  invoice: Invoice;
  senior: boolean;
  post: (action: string, body: unknown) => void;
}) {
  const i = props.invoice;
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");

  return (
    <li>
      <details>
        <summary>
          {i.code} {i.issued_on}: {i.total} {i.currency} ({words(i.status)}
          {Number(i.due) > 0 && `, ${i.due} due`})
        </summary>
        <p>
          {i.seller_name}
          {i.seller_tax_id && ` (tax ID ${i.seller_tax_id})`}. Billed to {i.billed_to}.
        </p>
        <ul>
          {i.lines.map((line, n) => (
            <li key={n}>
              {line.description}: {line.quantity} × {line.unit_price}
              {Number(line.discount) > 0 && ` less ${line.discount}`} = {line.amount}
            </li>
          ))}
        </ul>
        <p>
          Subtotal {i.subtotal}. Discount {i.discount_total}.
          {Number(i.tax_rate) > 0 &&
            ` ${i.tax_label} ${i.tax_rate}%${i.tax_inclusive ? " (included)" : ""} ${i.tax_amount}.`}{" "}
          Total {i.total}. Paid {i.paid}.{Number(i.credited) > 0 && ` Credited ${i.credited}.`}
        </p>
        {i.credit_notes.map((c) => (
          <p key={c.code}>
            {c.code} {c.issued_on}: {c.amount} — “{c.reason}”
          </p>
        ))}
        {i.void_reason && <p>Void: “{i.void_reason}”</p>}
        {props.senior && i.status !== "void" && i.status !== "credited" && (
          <p>
            <label>
              Credit amount{" "}
              <input
                type="number"
                min="0.01"
                step="0.01"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </label>
            <label>
              Why{" "}
              <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
            </label>
            <button
              disabled={!amount || !reason}
              onClick={() => props.post("credit", { amount, reason })}
            >
              Issue credit note
            </button>
            {i.credit_notes.length === 0 && (
              <button disabled={!reason} onClick={() => props.post("void", { reason })}>
                Void invoice
              </button>
            )}
          </p>
        )}
      </details>
    </li>
  );
}

function PaymentRow(props: {
  payment: Payment;
  methods: Method[];
  senior: boolean;
  refund: (body: unknown) => void;
}) {
  const p = props.payment;
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [method, setMethod] = useState("");
  const refundable = Number(p.amount) - Number(p.refunded);

  return (
    <li>
      {p.code} {p.received_on}: {p.amount} {p.currency} by {p.method_label}
      {p.reference && ` (ref. ${p.reference})`}
      {Number(p.unused) > 0 && `, ${p.unused} unused`}
      {p.refunds.map((r, n) => (
        <div key={n}>
          Refunded {r.amount} on {r.refunded_on} by {r.method_label} — “{r.reason}”
        </div>
      ))}
      {props.senior && refundable > 0 && (
        <details>
          <summary>Refund</summary>
          <label>
            Refund amount{" "}
            <input
              type="number"
              min="0.01"
              max={refundable}
              step="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </label>
          <label>
            Paid back by{" "}
            <select value={method} onChange={(e) => setMethod(e.target.value)}>
              <option value="">choose</option>
              {props.methods.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Refund reason{" "}
            <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button
            disabled={!amount || !reason || !method}
            onClick={() => props.refund({ amount, method_id: method, reason })}
          >
            Record refund
          </button>
        </details>
      )}
    </li>
  );
}

export function Pages(props: { page: number; total: number; set: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(props.total / 20));
  if (pages === 1) return null;
  return (
    <p>
      <button disabled={props.page <= 1} onClick={() => props.set(props.page - 1)}>
        Previous
      </button>
      Page {props.page} of {pages}
      <button disabled={props.page >= pages} onClick={() => props.set(props.page + 1)}>
        Next
      </button>
    </p>
  );
}

/** Members who owe money, largest first. */
export function Dues(props: {
  base: string;
  onOpen: (memberId: string) => void;
  onBack: () => void;
}) {
  const [page, setPage] = useState(1);
  const list = useResource<{
    items: {
      member_id: string;
      member_code: string;
      full_name: string;
      phone: string;
      due: string;
      since: string;
    }[];
    total: number;
  }>(`${props.base}/billing/dues?page=${page}`);

  return (
    <Section title="Dues">
      <button onClick={props.onBack}>Back to list</button>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data && <p>{list.data.total} members owe money</p>}
      {!!list.data?.items.length && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Number</th>
                <th>Name</th>
                <th>Phone</th>
                <th>Unpaid since</th>
                <th className="amount">Due</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((d) => (
                <tr key={d.member_id}>
                  <td>
                    <button className="link" onClick={() => props.onOpen(d.member_id)}>
                      {d.member_code}
                    </button>
                  </td>
                  <td>{d.full_name}</td>
                  <td>{d.phone}</td>
                  <td>{d.since}</td>
                  <td className="amount">{d.due}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
    </Section>
  );
}

interface Summary {
  currency: string;
  collected: string;
  refunded: string;
  net_collected: string;
  invoiced: string;
  credited: string;
  outstanding: string;
  by_method: { method: string; amount: string }[];
}

export function Reports(props: { base: string; onBack: () => void }) {
  const [period, setPeriod] = useState({ first: "", last: "" });
  const [page, setPage] = useState(1);
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(period)) if (value) query.set(key, value);
  const summary = useResource<Summary>(`${props.base}/billing/summary?${query}`);
  const receipts = useResource<{
    items: {
      code: string;
      received_on: string;
      amount: string;
      method_label: string;
      full_name: string;
    }[];
    total: number;
  }>(`${props.base}/billing/payments?${query}&page=${page}`);
  const data = summary.data;

  const change = (key: "first" | "last", value: string) => {
    setPeriod({ ...period, [key]: value });
    setPage(1);
  };

  const currency = data?.currency ?? "";
  const money = (value: string | number) =>
    currency
      ? new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number(value))
      : String(value);
  const now = new Date();
  const today = [now.getFullYear(), now.getMonth() + 1, now.getDate()]
    .map((n) => String(n).padStart(2, "0"))
    .join("-");

  return (
    <>
      <div className="toolbar">
        <button onClick={props.onBack}>Back to list</button>
        <label>
          From <input type="date" value={period.first} onChange={(e) => change("first", e.target.value)} />
        </label>
        <label>
          To <input type="date" value={period.last} onChange={(e) => change("last", e.target.value)} />
        </label>
        <p className="empty">Without dates: this month so far.</p>
      </div>
      {summary.error && <p role="alert">{summary.error}</p>}
      {data && (
        <>
          <dl className="heroes small">
            {(
              [
                ["Net collected", data.net_collected, "emerald"],
                ["Collected", data.collected, ""],
                ["Refunded", data.refunded, "amber"],
                ["Invoiced", data.invoiced, ""],
                ["Credit notes", data.credited, ""],
                ["Outstanding now (all periods)", data.outstanding, "amber"],
              ] as const
            ).map(([label, value, tone]) => (
              <div key={label} className={tone ? `stat ${tone}` : "stat"}>
                <dt>{label}</dt>
                <dd>{money(value)}</dd>
              </div>
            ))}
          </dl>
          <div className="columns">
            <Section
              title={period.last ? `Six months to ${period.last}` : "Collected, last 6 months"}
              icon="reports"
            >
              <Months
                summary={(first, last) => `${props.base}/billing/summary?first=${first}&last=${last}`}
                today={period.last || today}
                format={money}
              />
            </Section>
            <Section title="How people paid" icon="dues" tone="emerald">
              {data.by_method.some((m) => Number(m.amount) > 0) ? (
                <Donut
                  format={money}
                  parts={data.by_method.map((m) => ({
                    key: m.method,
                    label: m.method,
                    value: Number(m.amount),
                  }))}
                />
              ) : (
                <p className="empty">No payments in this period.</p>
              )}
            </Section>
          </div>
        </>
      )}
      <Section title="Payments" icon="money">
        {receipts.data?.total === 0 && <p className="empty">No payments in this period.</p>}
        {!!receipts.data?.items.length && (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Receipt</th>
                  <th>Date</th>
                  <th>Member</th>
                  <th>Method</th>
                  <th className="amount">Amount</th>
                </tr>
              </thead>
              <tbody>
                {receipts.data.items.map((r) => (
                  <tr key={r.code}>
                    <td>{r.code}</td>
                    <td>{r.received_on}</td>
                    <td>{r.full_name}</td>
                    <td>{r.method_label}</td>
                    <td className="amount">{money(r.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pages page={page} total={receipts.data?.total ?? 0} set={setPage} />
      </Section>
    </>
  );
}

interface Settings {
  tax_label: string;
  tax_rate: string;
  prices_include_tax: boolean;
}

export function TaxSettings({ base }: { base: string }) {
  const settings = useResource<Settings>(`${base}/billing/settings`);
  const { run, note } = useAction();
  const data = settings.data;

  const save = submit((form) =>
    void run(async () => {
      await send("PUT", `${base}/billing/settings`, {
        tax_label: form.get("tax_label"),
        tax_rate: form.get("tax_rate"),
        prices_include_tax: form.get("prices_include_tax") === "yes",
      });
      await settings.reload();
    }),
  );

  return (
    <Section title="Tax on invoices">
      {settings.error && <p role="alert">{settings.error}</p>}
      {data && (
        <form onSubmit={save}>
          <label>
            Tax name (e.g. GST){" "}
            <input name="tax_label" defaultValue={data.tax_label} required maxLength={30} />
          </label>
          <label>
            Rate %{" "}
            <input
              name="tax_rate"
              type="number"
              min="0"
              max="100"
              step="0.01"
              defaultValue={data.tax_rate}
              required
            />
          </label>
          <label>
            Prices{" "}
            <select name="prices_include_tax" defaultValue={data.prices_include_tax ? "yes" : "no"}>
              <option value="yes">include tax</option>
              <option value="no">have tax added on top</option>
            </select>
          </label>
          <button>Save tax settings</button>
        </form>
      )}
      <p>Applies to invoices raised from now on.</p>
      {note}
    </Section>
  );
}
