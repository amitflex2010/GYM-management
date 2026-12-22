import { useEffect, useState } from "react";
import type { Me } from "./api";
import { send } from "./api";
import { Assistant } from "./Assistant";
import { day } from "./branch";
import { Brand, Icon, initials, type IconName } from "./icons";
import { href, useRoute } from "./route";
import { Chip, Loading, PageTitle, Section, useAction, useResource } from "./ui";

type Gym = Me["gyms"][number];

interface Subscription {
  id: string;
  plan_name: string;
  status: string;
  start_date: string;
  end_date: string;
  days_remaining: number;
  benefits: string[];
}
interface Booking {
  id: string;
  session_id: string;
  name: string;
  branch_name: string;
  date: string;
  starts: string;
  ends: string;
  status: string;
  late_cancel: boolean;
}
interface Home {
  today: string;
  member: { full_name: string; code: string; status: string; home_branch_name: string };
  membership: {
    entitled: boolean;
    reason: string;
    current_id: string | null;
    subscriptions: Subscription[];
  };
  currency: string;
  outstanding: string;
  credit: string;
  upcoming: Booking[];
  visits_last_30_days: number;
  last_visit: string | null;
}
interface Invoice {
  id: string;
  code: string;
  issued_on: string;
  total: string;
  due: string;
  status: string;
  currency: string;
  lines: { description: string; amount: string }[];
}
interface Payment {
  id: string;
  code: string;
  received_on: string;
  amount: string;
  currency: string;
  method_label: string;
}
interface Account {
  currency: string;
  outstanding: string;
  credit: string;
  invoices: Invoice[];
  payments: Payment[];
}
interface PortalClass {
  id: string;
  name: string;
  branch_name: string;
  trainer_name: string;
  room: string | null;
  date: string;
  starts: string;
  ends: string;
  capacity: number;
  booked: number;
  waiting: number;
  mine: { id: string; status: string } | null;
  problem: string | null;
  full: boolean;
}
interface Timetable {
  branch_name: string;
  booking_days_ahead: number;
  cancel_cutoff_minutes: number;
  classes: PortalClass[];
}
interface Visit {
  id: string;
  branch_name: string;
  visit_date: string;
  in_time: string;
  out_time: string | null;
  duration_minutes: number | null;
}
interface Item {
  name?: string;
  sets: number | null;
  reps: string | null;
  duration_seconds: number | null;
  weight_kg: number | null;
  rest_seconds: number | null;
  notes: string | null;
}
interface Workouts {
  current: {
    plan_name: string;
    goal: string | null;
    started_on: string;
    days: { name: string; items: Item[] }[];
  } | null;
  weeks: { week_start: string; workouts: number; exercises_done: number; exercises_total: number }[];
  measurements: { id: string; measured_on: string; weight_kg: number | null; waist_cm: number | null }[];
}
interface Message {
  id: string;
  kind: string;
  subject: string;
  sent_at: string | null;
}
interface Paged<T> {
  items: T[];
  total: number;
}

const PAGES: { page: string; label: string; icon: IconName; about: string }[] = [
  { page: "home", label: "Home", icon: "dashboard", about: "Your membership at a glance." },
  { page: "classes", label: "Classes", icon: "classes", about: "Book a place, or give it up." },
  { page: "payments", label: "Payments", icon: "dues", about: "What you owe, and what you have paid." },
  { page: "visits", label: "Visits", icon: "checkin", about: "Every time you came in." },
  { page: "workouts", label: "Workouts", icon: "workouts", about: "Your plan and how you are getting on." },
  { page: "messages", label: "Messages", icon: "reminders", about: "What the gym has emailed you." },
  { page: "assistant", label: "Assistant", icon: "assistant", about: "Ask about your own membership, visits and classes." },
];

const when = (date: string, long = false) =>
  day(date, { weekday: long ? "long" : "short", day: "numeric", month: "short" });
const words = (value: string) => value.replaceAll("_", " ");
const time = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function useMoney(currency: string) {
  return (value: string | number, other?: string) =>
    new Intl.NumberFormat(undefined, { style: "currency", currency: other ?? currency }).format(
      Number(value),
    );
}

export function MemberPortal(props: { me: Me; gym: Gym; onSignOut: () => void }) {
  const { me, gym } = props;
  const route = useRoute();
  const [menu, setMenu] = useState(false);
  const current = PAGES.find((p) => p.page === route.page) ?? PAGES[0];
  const base = `/tenants/${gym.tenant.id}/portal`;
  const title = current.page === "home" ? `Hello, ${me.full_name.split(" ")[0]}` : current.label;

  useEffect(() => {
    setMenu(false);
    document.title = `${current.label} - ${gym.tenant.name}`;
  }, [current.label, gym.tenant.name]);

  return (
    <div className={menu ? "shell menu-open" : "shell"}>
      <header className="topbar">
        <Brand />
        <button type="button" aria-expanded={menu} onClick={() => setMenu(!menu)}>
          {menu ? "Close" : "Menu"}
        </button>
      </header>
      {menu && <div className="scrim" aria-hidden="true" onClick={() => setMenu(false)} />}
      <aside className="side" onKeyDown={(e) => e.key === "Escape" && setMenu(false)}>
        <Brand />
        <span className="gym-name">{gym.tenant.name}</span>
        <nav aria-label="Member" onClick={() => setMenu(false)}>
          <div>
            {PAGES.map((p) => (
              <a
                key={p.page}
                href={href(gym.tenant.id, p.page)}
                aria-current={p === current ? "page" : undefined}
              >
                <Icon name={p.icon} />
                {p.label}
              </a>
            ))}
          </div>
        </nav>
        <div className="who">
          <button type="button" onClick={props.onSignOut}>
            Sign out
          </button>
        </div>
      </aside>
      <main className="work">
        <div className="page">
          <p className="account" title={me.email}>
            <span className="avatar" aria-hidden="true">
              {initials(me.full_name)}
            </span>
            <span>Signed in as {me.full_name}</span>
          </p>
          <div className="page-head">
            <div>
              <h1>{title}</h1>
              <p>{current.about}</p>
            </div>
          </div>
          <PageTitle.Provider value={current.label}>
          {/* A new key per page: nothing from one screen lingers on the next. */}
          {current.page === "home" && <HomePage key="home" base={base} gymId={gym.tenant.id} />}
          {current.page === "classes" && <ClassesPage key="classes" base={base} />}
          {current.page === "payments" && <PaymentsPage key="payments" base={base} />}
          {current.page === "visits" && <VisitsPage key="visits" base={base} />}
          {current.page === "workouts" && <WorkoutsPage key="workouts" base={base} />}
          {current.page === "messages" && <MessagesPage key="messages" base={base} />}
          {current.page === "assistant" && <Assistant key="assistant" gymId={gym.tenant.id} />}
          </PageTitle.Provider>
        </div>
      </main>
    </div>
  );
}

function Waiting(props: { error: string; label: string }) {
  return props.error ? <p role="alert">{props.error}</p> : <Loading label={props.label} />;
}

function HomePage({ base, gymId }: { base: string; gymId: string }) {
  const home = useResource<Home>(base);
  const money = useMoney(home.data?.currency ?? "USD");
  const data = home.data;
  if (!data) return <Waiting error={home.error} label="Loading your account" />;
  const plan = data.membership.subscriptions.find((s) => s.id === data.membership.current_id);
  const owing = Number(data.outstanding) > 0;

  return (
    <>
      <dl className="heroes">
        <div className={data.membership.entitled ? "stat emerald" : "stat amber"}>
          <dt>Membership</dt>
          <dd>
            {plan ? plan.plan_name : "None"}
            <Chip tone={data.membership.entitled ? "good" : "warn"}>
              {data.membership.entitled ? "In order" : "Needs attention"}
            </Chip>
            <small>
              {plan
                ? `${plan.days_remaining} days left, until ${when(plan.end_date)}`
                : data.membership.reason}
            </small>
          </dd>
        </div>
        <div className={owing ? "stat amber" : "stat"}>
          <dt>To pay</dt>
          <dd>
            {money(data.outstanding)}
            <small>
              {owing
                ? "Pay at the front desk."
                : Number(data.credit) > 0
                  ? `${money(data.credit)} credit with the gym.`
                  : "You owe nothing."}
            </small>
          </dd>
        </div>
      </dl>
      {!data.membership.entitled && plan === undefined && (
        <p role="alert">{data.membership.reason}</p>
      )}
      <div className="columns">
        <Section title="Your next classes" icon="classes">
          {data.upcoming.length ? (
            <ul>
              {data.upcoming.map((b) => (
                <li key={b.id} className="row">
                  <span>
                    <strong>{b.name}</strong>
                    <small>
                      {when(b.date, true)}, {b.starts}. {b.branch_name}
                    </small>
                  </span>
                  <Chip tone={b.status === "booked" ? "good" : "warn"}>{b.status}</Chip>
                </li>
              ))}
            </ul>
          ) : (
            <p>
              Nothing booked. <a href={href(gymId, "classes")}>See the timetable</a>.
            </p>
          )}
        </Section>
        <Section title="Your training" icon="checkin">
          <p>
            <strong>{data.visits_last_30_days}</strong>{" "}
            {data.visits_last_30_days === 1 ? "visit" : "visits"} in the last 30 days.
          </p>
          <p>
            {data.last_visit ? `Last visit ${time(data.last_visit)}.` : "No visits yet."} Home gym:{" "}
            {data.member.home_branch_name}.
          </p>
        </Section>
      </div>
    </>
  );
}

function ClassesPage({ base }: { base: string }) {
  const timetable = useResource<Timetable>(`${base}/classes?days=7`);
  const mine = useResource<Paged<Booking>>(`${base}/bookings?page_size=5`);
  const { run, note } = useAction();
  const data = timetable.data;
  if (!data) return <Waiting error={timetable.error} label="Loading the timetable" />;

  const change = (method: string, path: string, done: string) =>
    void run(async () => {
      try {
        await send(method, path);
      } finally {
        await Promise.all([timetable.reload(), mine.reload()]);
      }
    }, done);
  const dates = [...new Set(data.classes.map((c) => c.date))];

  return (
    <>
      <p>
        {data.branch_name}. You can book up to {data.booking_days_ahead} days ahead. After{" "}
        {data.cancel_cutoff_minutes} minutes before the start, a cancellation counts as late.
      </p>
      {note}
      {dates.length === 0 && <p>No classes in the next 7 days.</p>}
      {dates.map((date) => (
        <Section key={date} title={when(date, true)} icon="classes">
          <ul>
            {data.classes
              .filter((c) => c.date === date)
              .map((c) => (
                <li key={c.id} className="row">
                  <span>
                    <strong>{c.name}</strong>
                    <small>
                      {c.starts} to {c.ends}, with {c.trainer_name}
                      {c.room ? `, ${c.room}` : ""}. {Math.max(c.capacity - c.booked, 0)} of{" "}
                      {c.capacity} places left.
                    </small>
                    {c.problem && !c.mine && <small>{c.problem}</small>}
                  </span>
                  {c.mine ? (
                    <span>
                      <Chip tone={c.mine.status === "booked" ? "good" : "warn"}>
                        {c.mine.status === "booked" ? "Booked" : "On the waiting list"}
                      </Chip>
                      <button
                        type="button"
                        aria-label={`Cancel ${c.name} on ${when(c.date)}`}
                        onClick={() => change("POST", `${base}/bookings/${c.mine!.id}/cancel`, "Cancelled.")}
                      >
                        Cancel
                      </button>
                    </span>
                  ) : (
                    <button
                      type="button"
                      disabled={Boolean(c.problem)}
                      aria-label={`${c.full ? "Join the waiting list for" : "Book"} ${c.name} on ${when(c.date)}`}
                      onClick={() =>
                        change(
                          "POST",
                          `${base}/classes/${c.id}/bookings`,
                          c.full ? "You are on the waiting list." : "Booked.",
                        )
                      }
                    >
                      {c.full ? "Join waiting list" : "Book"}
                    </button>
                  )}
                </li>
              ))}
          </ul>
        </Section>
      ))}
      {mine.data && mine.data.items.length > 0 && (
        <Section title="Your recent bookings" icon="clock">
          <ul>
            {mine.data.items.map((b) => (
              <li key={b.id} className="row">
                <span>
                  {b.name}
                  <small>
                    {when(b.date)}, {b.starts}
                  </small>
                </span>
                <span>
                  {words(b.status)}
                  {b.late_cancel ? " (late)" : ""}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

function PaymentsPage({ base }: { base: string }) {
  const account = useResource<Account>(`${base}/billing`);
  const money = useMoney(account.data?.currency ?? "USD");
  const data = account.data;
  if (!data) return <Waiting error={account.error} label="Loading your payments" />;
  const invoices = data.invoices.filter((i) => i.status !== "void");

  return (
    <>
      <dl className="heroes small">
        <div className={Number(data.outstanding) > 0 ? "stat amber" : "stat"}>
          <dt>To pay</dt>
          <dd>{money(data.outstanding)}</dd>
        </div>
        <div className="stat">
          <dt>Credit</dt>
          <dd>{money(data.credit)}</dd>
        </div>
      </dl>
      <p>Payments are taken at the front desk. Online payment is not available yet.</p>
      <Section title="Invoices" icon="dues">
        {invoices.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Invoice</th>
                  <th>Date</th>
                  <th>For</th>
                  <th className="amount">Total</th>
                  <th className="amount">Still to pay</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {invoices.map((i) => (
                  <tr key={i.id}>
                    <td>{i.code}</td>
                    <td>{when(i.issued_on)}</td>
                    <td>{i.lines.map((l) => l.description).join(", ")}</td>
                    <td className="amount">{money(i.total, i.currency)}</td>
                    <td className="amount">{money(i.due, i.currency)}</td>
                    <td>
                      <Chip tone={i.status === "paid" ? "good" : i.status === "credited" ? undefined : "warn"}>
                        {words(i.status)}
                      </Chip>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p>No invoices yet.</p>
        )}
      </Section>
      <Section title="Payments received" icon="money">
        {data.payments.length ? (
          <ul>
            {data.payments.map((p) => (
              <li key={p.id} className="row">
                <span>
                  {p.code}
                  <small>
                    {when(p.received_on)}, {p.method_label}
                  </small>
                </span>
                <strong>{money(p.amount, p.currency)}</strong>
              </li>
            ))}
          </ul>
        ) : (
          <p>No payments yet.</p>
        )}
      </Section>
    </>
  );
}

function VisitsPage({ base }: { base: string }) {
  const [page, setPage] = useState(1);
  const visits = useResource<Paged<Visit>>(`${base}/visits?page=${page}&page_size=15`);
  const data = visits.data;
  if (!data) return <Waiting error={visits.error} label="Loading your visits" />;
  const pages = Math.max(1, Math.ceil(data.total / 15));

  return (
    <Section title="Visits" icon="checkin">
      <p>
        {data.total} {data.total === 1 ? "visit" : "visits"} in all.
      </p>
      {data.items.length ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Branch</th>
                <th>In</th>
                <th>Out</th>
                <th className="amount">Minutes</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((v) => (
                <tr key={v.id}>
                  <td>{when(v.visit_date)}</td>
                  <td>{v.branch_name}</td>
                  <td>{v.in_time}</td>
                  <td>{v.out_time ?? "-"}</td>
                  <td className="amount">{v.duration_minutes ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>No visits yet. They appear here once you check in at the front desk.</p>
      )}
      {pages > 1 && (
        <p>
          <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Newer
          </button>
          <button type="button" disabled={page >= pages} onClick={() => setPage(page + 1)}>
            Older
          </button>
          Page {page} of {pages}
        </p>
      )}
    </Section>
  );
}

function WorkoutsPage({ base }: { base: string }) {
  const workouts = useResource<Workouts>(`${base}/workouts`);
  const data = workouts.data;
  if (!data) return <Waiting error={workouts.error} label="Loading your workouts" />;
  const plan = data.current;
  const latest = data.measurements[0];

  return (
    <>
      <Section title="Your plan" icon="workouts">
        {plan ? (
          <>
            <p>
              <strong>{plan.plan_name}</strong>
              {plan.goal ? `: ${plan.goal}` : ""}. Since {when(plan.started_on)}.
            </p>
            {plan.days.map((d) => (
              <details key={d.name}>
                <summary>{d.name}</summary>
                <ul>
                  {d.items.map((item, index) => (
                    <li key={index}>
                      <strong>{item.name}</strong>
                      <small>
                        {[
                          item.sets && item.reps ? `${item.sets} x ${item.reps}` : item.sets && `${item.sets} sets`,
                          item.duration_seconds && `${item.duration_seconds} s`,
                          item.weight_kg && `${item.weight_kg} kg`,
                          item.rest_seconds && `rest ${item.rest_seconds} s`,
                          item.notes,
                        ]
                          .filter(Boolean)
                          .join(", ")}
                      </small>
                    </li>
                  ))}
                </ul>
              </details>
            ))}
          </>
        ) : (
          <p>No plan yet. Ask your trainer to set one up.</p>
        )}
      </Section>
      <div className="columns">
        <Section title="Workouts each week" icon="trend">
          {data.weeks.length ? (
            <ul>
              {data.weeks.slice(0, 6).map((w) => (
                <li key={w.week_start} className="row">
                  <span>Week of {when(w.week_start)}</span>
                  <span>
                    {w.workouts} {w.workouts === 1 ? "workout" : "workouts"}, {w.exercises_done} of{" "}
                    {w.exercises_total} exercises
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p>Nothing logged yet. Your trainer records your sessions.</p>
          )}
        </Section>
        <Section title="Measurements" icon="clock">
          {latest ? (
            <p>
              On {when(latest.measured_on)}:{" "}
              {[latest.weight_kg && `${latest.weight_kg} kg`, latest.waist_cm && `waist ${latest.waist_cm} cm`]
                .filter(Boolean)
                .join(", ") || "recorded"}
              .
            </p>
          ) : (
            <p>No measurements yet.</p>
          )}
        </Section>
      </div>
    </>
  );
}

function MessagesPage({ base }: { base: string }) {
  const messages = useResource<Paged<Message>>(`${base}/messages?page_size=30`);
  const data = messages.data;
  if (!data) return <Waiting error={messages.error} label="Loading your messages" />;
  return (
    <Section title="Messages" icon="reminders">
      {data.items.length ? (
        <ul>
          {data.items.map((m) => (
            <li key={m.id} className="row">
              <span>
                {m.subject}
                <small>{words(m.kind)}</small>
              </span>
              <small>{m.sent_at ? time(m.sent_at) : ""}</small>
            </li>
          ))}
        </ul>
      ) : (
        <p>No messages yet. Reminders about your membership and classes show up here.</p>
      )}
    </Section>
  );
}
