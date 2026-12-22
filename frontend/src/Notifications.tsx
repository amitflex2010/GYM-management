import { useState } from "react";
import { send } from "./api";
import { Section, submit, useAction, useResource, Tabs, Chip } from "./ui";

interface Settings {
  membership_expiry: boolean;
  expiry_days: number[];
  payment_due: boolean;
  payment_grace_days: number;
  payment_repeat_days: number;
  class_updates: boolean;
  email_configured: boolean;
  last_checked: Record<string, string>;
}
interface Notification {
  id: string;
  member_name: string;
  subject: string;
  status: string;
  attempts: number;
  error_code: string | null;
  created_at: string;
}

const KINDS: [string, string][] = [
  ["membership_expiry", "Membership expiry"],
  ["payment_due", "Payments due"],
  ["class", "Classes"],
];
const when = (value: string) => new Date(value).toLocaleString();

/** Email reminders to members: what is switched on and what was sent. */
export function Notifications({ gymId }: { gymId: string }) {
  const base = `/tenants/${gymId}`;
  const settings = useResource<Settings>(`${base}/notification-settings`);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const list = useResource<{ items: Notification[]; total: number }>(
    `${base}/notifications?page=${page}${status && `&status=${status}`}`,
  );
  const { run, note } = useAction();
  const current = settings.data;

  const save = submit((form) => {
    const days = String(form.get("expiry_days")).split(",").filter((d) => d.trim()).map(Number);
    void run(async () => {
      await send("PUT", `${base}/notification-settings`, {
        membership_expiry: form.has("membership_expiry"),
        expiry_days: days,
        payment_due: form.has("payment_due"),
        payment_grace_days: Number(form.get("payment_grace_days")),
        payment_repeat_days: Number(form.get("payment_repeat_days")),
        class_updates: form.has("class_updates"),
      });
      await settings.reload();
    });
  });
  const retry = (id: string) =>
    void run(async () => {
      await send("POST", `${base}/notifications/${id}/retry`);
      await list.reload();
    }, "Will be tried again at the next run.");

  return (
    <>
      {settings.error && <p role="alert">{settings.error}</p>}
      <Tabs
        label="Reminders"
        tabs={[
          {
            id: "settings",
            label: "What is sent",
            content: () =>
              current && (
        <Section title="Email reminders">
          {!current.email_configured && (
            <p role="status">Email is not set up on this server, so nothing is sent.</p>
          )}
          <p>Sent between 09:00 and 20:00, only to members with an email address.</p>
          <form onSubmit={save}>
            <div className="cards">
              <div className="card">
                <header>
                  <label>
                    <input
                      type="checkbox"
                      name="membership_expiry"
                      defaultChecked={current.membership_expiry}
                    />{" "}
                    Membership ending
                  </label>
                </header>
                <p>Remind members before their membership runs out.</p>
                <label>
                  days before (e.g. 7, 1){" "}
                  <input
                    name="expiry_days"
                    defaultValue={current.expiry_days.join(", ")}
                    pattern="\s*\d{1,2}(\s*,\s*\d{1,2}){0,3}\s*"
                    required
                  />
                </label>
              </div>
              <div className="card">
                <header>
                  <label>
                    <input type="checkbox" name="payment_due" defaultChecked={current.payment_due} />{" "}
                    Payment due
                  </label>
                </header>
                <p>Remind members who have not paid an invoice.</p>
                <div className="form-grid">
                  <label>
                    after days unpaid{" "}
                    <input
                      type="number"
                      name="payment_grace_days"
                      min={0}
                      max={90}
                      defaultValue={current.payment_grace_days}
                      required
                    />
                  </label>
                  <label>
                    then every (days){" "}
                    <input
                      type="number"
                      name="payment_repeat_days"
                      min={1}
                      max={90}
                      defaultValue={current.payment_repeat_days}
                      required
                    />
                  </label>
                </div>
              </div>
              <div className="card">
                <header>
                  <label>
                    <input
                      type="checkbox"
                      name="class_updates"
                      defaultChecked={current.class_updates}
                    />{" "}
                    Class updates
                  </label>
                </header>
                <p>The day before, a place from the waitlist, and cancellations.</p>
              </div>
            </div>
            <button className="button primary">Save reminders</button>
          </form>
          <ul className="rows">
            {KINDS.map(([kind, label]) => (
              <li key={kind}>
                {label}: scheduler{" "}
                {current.last_checked[kind]
                  ? `last ran ${when(current.last_checked[kind])}`
                  : "has not run yet"}
              </li>
            ))}
          </ul>
          {note}
        </Section>
              ),
          },
          {
            id: "messages",
            label: "Messages",
            content: () => (
      <Section title="Messages">
        {note}
        <label>
          Status{" "}
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All</option>
            {["pending", "sent", "failed", "cancelled"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        {list.error && <p role="alert">{list.error}</p>}
        {list.data && !list.data.items.length && <p>No messages.</p>}
        <ul className="rows">
          {list.data?.items.map((n) => (
            <li key={n.id}>
              <span className="grow">
                <strong>{n.member_name}</strong>
                <small>
                  {when(n.created_at)}. {n.subject}
                  {n.error_code && ` (${n.error_code}, ${n.attempts} tries)`}
                </small>
              </span>
              <Chip tone={n.status === "sent" ? "good" : n.status === "failed" ? "bad" : undefined}>
                {n.status}
              </Chip>
              {n.status === "failed" && <button onClick={() => retry(n.id)}>Retry</button>}
            </li>
          ))}
        </ul>
        {!!list.data && list.data.total > 20 && (
          <p>
            <button disabled={page === 1} onClick={() => setPage(page - 1)}>
              Newer
            </button>
            <button disabled={page * 20 >= list.data.total} onClick={() => setPage(page + 1)}>
              Older
            </button>
          </p>
        )}
      </Section>
            ),
          },
        ]}
      />
    </>
  );
}
