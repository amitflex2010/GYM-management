import { useState } from "react";
import { send } from "./api";
import { lasts, type Plan } from "./Plans";
import { Chip, Section, submit, useAction, useResource, type Can } from "./ui";

interface Subscription {
  id: string;
  plan_id: string;
  plan_name: string;
  status:
    | "scheduled"
    | "active"
    | "frozen"
    | "suspended"
    | "expired"
    | "cancelled"
    | "changed";
  start_date: string;
  end_date: string;
  days_remaining: number;
  price: string;
  currency: string;
  benefits: string[];
  branch_ids: string[];
  freeze_days_allowed: number;
  freezes: { start_date: string; end_date: string }[];
}
interface View {
  entitled: boolean;
  reason: string;
  subscriptions: Subscription[];
}

const OPEN = ["scheduled", "active", "frozen", "suspended"];

/** A member's current and previous memberships, and what can be done with them. */
export function Memberships(props: {
  base: string;
  path: string;
  branches: { id: string; name: string }[];
  can: Can;
  onChange: () => void;
}) {
  const view = useResource<View>(`${props.path}/subscriptions`);
  const plans = useResource<Plan[]>(`${props.base}/membership-plans`);
  const { run, note } = useAction();
  const sell = props.can.has("subscription:manage");
  const senior = props.can.has("subscription:admin");

  const act = (path: string, body?: unknown) =>
    void run(async () => {
      await send("POST", `${props.path}/subscriptions${path}`, body);
      await view.reload();
      props.onChange();
    });

  const add = submit((form) =>
    act("", {
      plan_id: form.get("plan_id"),
      start_date: form.get("start_date") || null,
      price: form.get("price") || null,
    }),
  );

  const branchNames = (ids: string[]) =>
    ids.length === 0
      ? "every branch"
      : ids.map((id) => props.branches.find((b) => b.id === id)?.name ?? "another").join(", ");

  const today = new Date().toLocaleDateString("en-CA");

  return (
    <div>
      <h3>Memberships</h3>
      {view.error && <p role="alert">{view.error}</p>}
      {view.data && (
        <div className={view.data.entitled ? "notice good" : "notice bad"}>
          <strong>{view.data.entitled ? "May train today." : "May not train today."}</strong>{" "}
          <span>{view.data.reason}</span>
        </div>
      )}
      <div className="cards">
        {view.data?.subscriptions.map((s) => (
          <article className="card" key={s.id}>
            <header>
              <strong>{s.plan_name}</strong>
              <Chip tone={STATE[s.status]}>{s.status}</Chip>
            </header>
            <p className="range">
              {s.start_date} <span aria-hidden="true">→</span> {s.end_date}
            </p>
            <Meter from={s.start_date} to={s.end_date} today={today} />
            <dl className="facts">
              <div>
                <dt>Price</dt>
                <dd>
                  {s.price} {s.currency}
                </dd>
              </div>
              {s.days_remaining > 0 && (
                <div>
                  <dt>Left</dt>
                  <dd>{s.days_remaining} days left</dd>
                </div>
              )}
              <div>
                <dt>Valid at</dt>
                <dd>{branchNames(s.branch_ids)}</dd>
              </div>
            </dl>
            {s.benefits.length > 0 && (
              <p className="chips">
                <span className="sr-only">Includes {s.benefits.join(", ")}</span>
                {s.benefits.map((b) => (
                  <Chip key={b}>{b}</Chip>
                ))}
              </p>
            )}
            {s.freezes.map((f) => (
              <p key={f.start_date}>
                <Chip tone="warn">Frozen</Chip> {f.start_date} to {f.end_date}
              </p>
            ))}
            {OPEN.includes(s.status) && (
              <Actions
                subscription={s}
                plans={plans.data ?? []}
                sell={sell}
                senior={senior}
                act={(action, body) => act(`/${s.id}/${action}`, body)}
              />
            )}
            {s.status === "expired" && senior && (
              <Actions
                subscription={s}
                plans={[]}
                sell={false}
                senior
                extendOnly
                act={(action, body) => act(`/${s.id}/${action}`, body)}
              />
            )}
          </article>
        ))}
      </div>
      {view.data?.subscriptions.length === 0 && <p className="empty">No memberships yet.</p>}
      {sell && (
        <div className="card">
          <header>
            <strong>{view.data?.subscriptions.length ? "Renew or add" : "Add membership"}</strong>
          </header>
          <form className="form-grid" onSubmit={add}>
            <label>
              Plan{" "}
              <select name="plan_id" required>
                {plans.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({lasts(p)}, {p.price})
                  </option>
                ))}
              </select>
            </label>
            <label>
              Starts (empty: today, or after the current one){" "}
              <input name="start_date" type="date" />
            </label>
            {senior && (
              <label>
                Agreed price (empty: plan price){" "}
                <input name="price" type="number" min="0" step="0.01" />
              </label>
            )}
            <button className="button primary" disabled={!plans.data?.length}>
              {view.data?.subscriptions.length ? "Renew or add" : "Add membership"}
            </button>
          </form>
          {plans.data?.length === 0 && <p className="empty">Create a plan in Settings first.</p>}
        </div>
      )}
      {note}
    </div>
  );
}

const STATE: Record<Subscription["status"], "good" | "warn" | "bad" | undefined> = {
  active: "good",
  scheduled: undefined,
  frozen: "warn",
  suspended: "bad",
  expired: undefined,
  cancelled: undefined,
  changed: undefined,
};

/** How far through the membership today is. */
function Meter(props: { from: string; to: string; today: string }) {
  const day = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
  const span = Math.max(day(props.to) - day(props.from), 1);
  const share = Math.min(Math.max((day(props.today) - day(props.from)) / span, 0), 1);
  return (
    <div className="meter" role="img" aria-label={`${Math.round(share * 100)} percent of the membership has passed`}>
      <span style={{ width: `${share * 100}%` }} />
    </div>
  );
}

function Actions(props: {
  subscription: Subscription;
  plans: Plan[];
  sell: boolean;
  senior: boolean;
  extendOnly?: boolean;
  act: (action: string, body?: unknown) => void;
}) {
  const s = props.subscription;
  const [reason, setReason] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [days, setDays] = useState("");
  const [planId, setPlanId] = useState("");
  const otherPlans = props.plans.filter((p) => p.id !== s.plan_id);
  // A freeze that has already finished cannot be ended.
  const pending = s.freezes.some((f) => f.end_date >= new Date().toLocaleDateString("en-CA"));

  return (
    <details>
      <summary>Manage</summary>
      {props.sell && !pending && s.freeze_days_allowed > 0 && s.status !== "suspended" && (
        <p>
          <label>
            Freeze from <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label>
            to <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
          <button
            disabled={!from || !to}
            onClick={() => props.act("freeze", { start_date: from, end_date: to })}
          >
            Freeze
          </button>
          (up to {s.freeze_days_allowed} days in total)
        </p>
      )}
      {props.sell && pending && <button onClick={() => props.act("unfreeze")}>End freeze</button>}
      {props.sell && (s.status === "active" || s.status === "frozen") && otherPlans.length > 0 && (
        <p>
          <label>
            Change to{" "}
            <select value={planId} onChange={(e) => setPlanId(e.target.value)}>
              <option value="">choose a plan</option>
              {otherPlans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.price})
                </option>
              ))}
            </select>
          </label>
          <button disabled={!planId} onClick={() => props.act("change", { plan_id: planId })}>
            Change from today
          </button>
        </p>
      )}
      {props.senior && (
        <>
          <label>
            Reason <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          <label>
            Days{" "}
            <input
              type="number"
              min="1"
              max="365"
              value={days}
              onChange={(e) => setDays(e.target.value)}
            />
          </label>
          <button
            disabled={!reason || !days}
            onClick={() => props.act("extend", { days: Number(days), reason })}
          >
            Extend
          </button>
          {!props.extendOnly && (
            <>
              {s.status === "suspended" ? (
                <button onClick={() => props.act("resume")}>Resume</button>
              ) : (
                <button disabled={!reason} onClick={() => props.act("suspend", { reason })}>
                  Suspend
                </button>
              )}
              <button disabled={!reason} onClick={() => props.act("cancel", { reason })}>
                Cancel membership
              </button>
            </>
          )}
        </>
      )}
    </details>
  );
}

interface Renewal {
  member_id: string;
  member_code: string;
  full_name: string;
  phone: string;
  plan_name: string;
  end_date: string;
}

/** Who is about to lapse, and who already has. */
export function Renewals(props: {
  base: string;
  onOpen: (memberId: string) => void;
  onBack: () => void;
}) {
  const [view, setView] = useState<"upcoming" | "overdue">("upcoming");
  const [days, setDays] = useState("");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ view, page: String(page) });
  if (days) query.set("days", days);
  const list = useResource<{ items: Renewal[]; total: number }>(`${props.base}/renewals?${query}`);
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / 20));

  return (
    <Section title="Renewals">
      <div className="toolbar">
      <button onClick={props.onBack}>Back to list</button>
      <label>
        Show{" "}
        <select
          value={view}
          onChange={(e) => {
            setView(e.target.value as typeof view);
            setPage(1);
          }}
        >
          <option value="upcoming">ending soon</option>
          <option value="overdue">ended, not renewed</option>
        </select>
      </label>
      <label>
        Within days (empty: the gym's reminder period, or 30 for ended){" "}
        <input
          type="number"
          min="0"
          max="366"
          value={days}
          onChange={(e) => {
            setDays(e.target.value);
            setPage(1);
          }}
        />
      </label>
      </div>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data && <p>{list.data.total} members</p>}
      {!!list.data?.items.length && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Number</th>
                <th>Name</th>
                <th>Phone</th>
                <th>Plan</th>
                <th>{view === "upcoming" ? "Ends" : "Ended"}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((r) => (
                <tr key={r.member_id}>
                  <td>
                    <button className="link" onClick={() => props.onOpen(r.member_id)}>
                      {r.member_code}
                    </button>
                  </td>
                  <td>{r.full_name}</td>
                  <td>{r.phone}</td>
                  <td>{r.plan_name}</td>
                  <td>
                    <Chip tone={view === "upcoming" ? "warn" : "bad"}>{r.end_date}</Chip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <p>
          <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          Page {page} of {pages}
          <button disabled={page >= pages} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </p>
      )}
    </Section>
  );
}
