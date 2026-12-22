import { useState } from "react";
import { send } from "./api";
import { Pages } from "./Billing";
import { BranchPicker, Chip, Section, submit, useAction, useResource, type Can, Tabs } from "./ui";

interface Branch {
  id: string;
  name: string;
  status: string;
}
interface ClassType {
  id: string;
  name: string;
  category_id: string | null;
  description: string | null;
  duration_minutes: number;
  capacity: number;
  is_active: boolean;
}
export interface ClassSession {
  id: string;
  name: string;
  branch_name: string;
  trainer_id: string;
  trainer_name: string;
  room: string | null;
  date: string;
  starts: string;
  ends: string;
  capacity: number;
  booked: number;
  waiting: number;
  status: "scheduled" | "cancelled";
  cancel_reason: string | null;
  repeats: boolean;
  warnings: string[];
}
interface Booking {
  id: string;
  member_id: string;
  member_code: string;
  full_name: string;
  phone: string;
  status: "booked" | "waitlisted" | "attended" | "no_show" | "cancelled";
  late_cancel: boolean;
  promoted: boolean;
  problem: string | null;
}
interface Roster {
  session: ClassSession;
  bookings: Booking[];
}
interface Trainer {
  id: string;
  full_name: string;
}
interface Rules {
  booking_days_ahead: number;
  cancel_cutoff_minutes: number;
  max_upcoming: number;
  max_per_day: number;
  waitlist_size: number;
}
/** Who is looking: `gymWide` may edit class types and booking rules. */
export interface ClassViewer {
  can: Can;
  gymWide: boolean;
  isTrainer: boolean;
}

const RULES: [keyof Rules, string][] = [
  ["booking_days_ahead", "Booking opens this many days before"],
  ["cancel_cutoff_minutes", "A cancellation is late within (minutes of the start)"],
  ["max_upcoming", "Upcoming bookings per member"],
  ["max_per_day", "Classes per member per day"],
  ["waitlist_size", "Waitlist places per class"],
];
const words = (value: string) => value.replaceAll("_", " ");
const isoDay = (date: Date) => date.toLocaleDateString("en-CA");

function addDays(day: string, days: number) {
  const date = new Date(`${day}T12:00:00`);
  date.setDate(date.getDate() + days);
  return isoDay(date);
}

function dayName(day: string) {
  return `${new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: "short" })} ${day}`;
}

export function Classes({ gymId, viewer }: { gymId: string; viewer: ClassViewer }) {
  const base = `/tenants/${gymId}`;
  const [selected, setSelected] = useState("");

  if (selected) {
    return (
      <SessionView base={base} id={selected} can={viewer.can} onBack={() => setSelected("")} />
    );
  }
  return (
    <Tabs
      label="Classes"
      tabs={[
        ...(viewer.isTrainer
          ? [{ id: "mine", label: "My classes", content: () => <MyClasses base={base} open={setSelected} /> }]
          : []),
        ...(viewer.can.has("class:read")
          ? [{ id: "timetable", label: "Timetable", content: () => <Timetable base={base} viewer={viewer} open={setSelected} /> }]
          : []),
        ...(viewer.can.has("class:manage") && viewer.gymWide
          ? [{ id: "setup", label: "Class types and rules", content: () => <Setup base={base} /> }]
          : []),
      ]}
    />
  );
}

function SessionLine({ session: s, open }: { session: ClassSession; open: (id: string) => void }) {
  const share = s.capacity ? Math.min(s.booked / s.capacity, 1) : 0;
  return (
    <li className="card session">
      <button onClick={() => open(s.id)}>
        {s.starts}–{s.ends} {s.name}
      </button>
      <small>
        {s.trainer_name}
        {s.room && `, ${s.room}`}
      </small>
      {s.status === "cancelled" ? (
        <p>
          <Chip tone="bad">Cancelled</Chip> {s.cancel_reason}
        </p>
      ) : (
        <>
          <div
            className="meter"
            role="img"
            aria-label={`${s.booked} of ${s.capacity} places booked`}
          >
            <span style={{ width: `${share * 100}%` }} />
          </div>
          <small>
            {s.booked}/{s.capacity} booked{s.waiting ? `, ${s.waiting} waiting` : ""}
          </small>
        </>
      )}
      {s.warnings.length > 0 && <Chip tone="warn">{s.warnings.join(", ")}</Chip>}
    </li>
  );
}

function ByDay({ sessions, open }: { sessions: ClassSession[]; open: (id: string) => void }) {
  const days = [...new Set(sessions.map((s) => s.date))];
  return (
    <>
      {days.map((day) => (
        <div key={day}>
          <h4>{dayName(day)}</h4>
          <ul className="sessions">
            {sessions
              .filter((s) => s.date === day)
              .map((s) => (
                <SessionLine key={s.id} session={s} open={open} />
              ))}
          </ul>
        </div>
      ))}
    </>
  );
}

function MyClasses({ base, open }: { base: string; open: (id: string) => void }) {
  const list = useResource<ClassSession[]>(`${base}/my/classes`);
  return (
    <Section title="My classes">
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.length === 0 && <p>No classes in the past week or the next two.</p>}
      <ByDay sessions={list.data ?? []} open={open} />
    </Section>
  );
}

function Timetable(props: { base: string; viewer: ClassViewer; open: (id: string) => void }) {
  const branches = useResource<Branch[]>(`${props.base}/branches`);
  const [chosen, setChosen] = useState("");
  const [first, setFirst] = useState(() => isoDay(new Date()));
  const [version, setVersion] = useState(0);
  const open = branches.data?.filter((b) => b.status === "active") ?? [];
  const branchId = chosen || (open[0]?.id ?? "");
  const manage = props.viewer.can.has("class:manage");

  return (
    <>
      <Section title="Timetable">
        {branches.error && <p role="alert">{branches.error}</p>}
        <BranchPicker branches={branches.data ? open : undefined} value={branchId} onChange={setChosen} />
        {branches.data && !open.length && <p className="empty">Add a branch under Settings first.</p>}
        <button onClick={() => setFirst(addDays(first, -7))}>Earlier week</button>
        <label>
          Week from{" "}
          <input type="date" value={first} onChange={(e) => e.target.value && setFirst(e.target.value)} />
        </label>
        <button onClick={() => setFirst(addDays(first, 7))}>Later week</button>
        {branchId && (
          <Week
            key={`${branchId} ${version}`}
            path={`${props.base}/branches/${branchId}/class-sessions?first=${first}`}
            open={props.open}
          />
        )}
        {manage && branchId && (
          <Schedule
            key={branchId}
            base={props.base}
            branchId={branchId}
            onDone={() => setVersion((v) => v + 1)}
          />
        )}
      </Section>
    </>
  );
}

function Week({ path, open }: { path: string; open: (id: string) => void }) {
  const list = useResource<ClassSession[]>(path);
  return (
    <>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.length === 0 && <p>No classes this week.</p>}
      <ByDay sessions={list.data ?? []} open={open} />
    </>
  );
}

function Schedule(props: { base: string; branchId: string; onDone: () => void }) {
  const types = useResource<ClassType[]>(`${props.base}/class-types`);
  const trainers = useResource<Trainer[]>(`${props.base}/branches/${props.branchId}/trainers`);
  const [message, setMessage] = useState("");
  const offered = types.data?.filter((t) => t.is_active) ?? [];

  const save = submit((form) => {
    setMessage("");
    const text = (name: string) => String(form.get(name)).trim() || null;
    void send<{ created: unknown[]; skipped: { date: string; reason: string }[] }>(
      "POST",
      `${props.base}/branches/${props.branchId}/class-sessions`,
      {
        class_type_id: form.get("class_type_id"),
        trainer_id: form.get("trainer_id"),
        date: form.get("date"),
        starts: form.get("starts"),
        capacity: text("capacity") && Number(text("capacity")),
        room: text("room"),
        repeat_until: text("repeat_until"),
      },
    )
      .then(({ created, skipped }) => {
        const missed = skipped.map((s) => `${s.date}: ${s.reason}`).join("; ");
        setMessage(`Scheduled ${created.length}.${missed && ` Skipped ${missed}`}`);
        props.onDone();
      })
      .catch((caught: Error) => setMessage(caught.message));
  });

  return (
    <details>
      <summary>Schedule a class</summary>
      <form onSubmit={save}>
        <label>
          Class{" "}
          <select name="class_type_id" required>
            {offered.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.duration_minutes} min, {t.capacity} places)
              </option>
            ))}
          </select>
        </label>
        <label>
          Trainer{" "}
          <select name="trainer_id" required>
            {trainers.data?.map((t) => (
              <option key={t.id} value={t.id}>
                {t.full_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Date <input name="date" type="date" required />
        </label>
        <label>
          Starts <input name="starts" type="time" required />
        </label>
        <label>
          Room <input name="room" maxLength={100} />
        </label>
        <label>
          Places (empty: usual) <input name="capacity" type="number" min="1" max="500" />
        </label>
        <label>
          Repeat weekly until (optional) <input name="repeat_until" type="date" />
        </label>
        <button disabled={offered.length === 0 || !trainers.data?.length}>Schedule</button>
      </form>
      {types.data?.length === 0 && <p>Add a class type first.</p>}
      {trainers.data?.length === 0 && <p>No active trainer works at this branch.</p>}
      {message && <p role="alert">{message}</p>}
    </details>
  );
}

function Setup({ base }: { base: string }) {
  const types = useResource<ClassType[]>(`${base}/class-types`);
  const categories = useResource<{ id: string; label: string }[]>(
    `${base}/lookups?category=class_category`,
  );
  const rules = useResource<Rules>(`${base}/classes/settings`);
  const { run, note } = useAction();
  const data = rules.data;

  const add = submit((form, element) => {
    void run(async () => {
      await send("POST", `${base}/class-types`, {
        name: form.get("name"),
        category_id: form.get("category_id") || null,
        description: String(form.get("description")).trim() || null,
        duration_minutes: Number(form.get("duration_minutes")),
        capacity: Number(form.get("capacity")),
      });
      element.reset();
      await types.reload();
    });
  });
  const save = submit((form) => {
    void run(async () => {
      const body = Object.fromEntries(RULES.map(([name]) => [name, Number(form.get(name))]));
      await send("PUT", `${base}/classes/settings`, body);
      await rules.reload();
    });
  });
  const setActive = (type: ClassType) =>
    void run(async () => {
      await send("PATCH", `${base}/class-types/${type.id}`, { is_active: !type.is_active });
      await types.reload();
    });

  return (
    <Section title="Class types and booking rules">
      <ul>
        {types.data?.map((t) => (
          <li key={t.id}>
            {t.name}: {t.duration_minutes} min, {t.capacity} places
            {!t.is_active && " (not offered)"}{" "}
            <button onClick={() => setActive(t)}>{t.is_active ? "Retire" : "Offer again"}</button>
          </li>
        ))}
      </ul>
      <form onSubmit={add}>
        <label>
          Name <input name="name" required maxLength={100} />
        </label>
        <label>
          Category{" "}
          <select name="category_id">
            <option value="">none</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Description <input name="description" maxLength={1000} />
        </label>
        <label>
          Minutes{" "}
          <input name="duration_minutes" type="number" min="5" max="480" defaultValue={60} required />
        </label>
        <label>
          Usual places{" "}
          <input name="capacity" type="number" min="1" max="500" defaultValue={20} required />
        </label>
        <button>Add class type</button>
      </form>
      {data && (
        <form onSubmit={save}>
          <h4>Booking rules</h4>
          {RULES.map(([name, label]) => (
            <label key={name}>
              {label} <input name={name} type="number" min="0" defaultValue={data[name]} required />
            </label>
          ))}
          <button>Save rules</button>
        </form>
      )}
      {note}
    </Section>
  );
}

function SessionView(props: { base: string; id: string; can: Can; onBack: () => void }) {
  const path = `${props.base}/class-sessions/${props.id}`;
  const roster = useResource<Roster>(path);
  const { run, note } = useAction();
  const [reason, setReason] = useState("");
  const [later, setLater] = useState(false);
  const book = props.can.has("class:book");
  const manage = props.can.has("class:manage");
  const data = roster.data;

  const post = (url: string, body: unknown) =>
    void run(async () => {
      await send("POST", url, body);
      await roster.reload();
    });

  if (!data) {
    return (
      <div>
        <button onClick={props.onBack}>Back to classes</button>
        <p>{roster.error || "Loading class…"}</p>
      </div>
    );
  }
  const s = data.session;
  const open = s.status === "scheduled";

  return (
    <div>
      <button onClick={props.onBack}>Back to classes</button>
      <h3>
        {s.name} — {dayName(s.date)} {s.starts}–{s.ends}
      </h3>
      <p>
        {s.branch_name}
        {s.room && `, ${s.room}`}. Trainer: {s.trainer_name}. {s.booked}/{s.capacity} booked,{" "}
        {s.waiting} waiting.
      </p>
      {!open && <p>Cancelled: {s.cancel_reason}</p>}
      {s.warnings.length > 0 && <p role="alert">Check: {s.warnings.join(", ")}.</p>}
      <ul>
        {data.bookings.map((b) => (
          <li key={b.id}>
            {b.member_code} {b.full_name} — {words(b.status)}
            {b.promoted && b.status === "booked" && " (from the waitlist)"}
            {b.late_cancel && " (late)"}
            {b.problem && <strong> Not eligible now: {b.problem}</strong>}{" "}
            {["booked", "attended", "no_show"].includes(b.status) && (
              <>
                {(["attended", "no_show", "booked"] as const)
                  .filter((status) => status !== b.status)
                  .map((status) => (
                    <button
                      key={status}
                      onClick={() =>
                        post(`${props.base}/bookings/${b.id}/attendance`, { status })
                      }
                    >
                      {status === "booked" ? "Undo mark" : `Mark ${words(status)}`}
                    </button>
                  ))}
              </>
            )}
            {book && (b.status === "booked" || b.status === "waitlisted") && (
              <button onClick={() => post(`${props.base}/bookings/${b.id}/cancel`, {})}>
                Cancel booking
              </button>
            )}
          </li>
        ))}
      </ul>
      {book && open && (
        <BookMember path={path} onBook={(member_id) => post(`${path}/bookings`, { member_id })} />
      )}
      {note}
      {manage && open && (
        <details>
          <summary>Cancel this class</summary>
          <label>
            Why <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          {s.repeats && (
            <label>
              <input type="checkbox" checked={later} onChange={(e) => setLater(e.target.checked)} />
              and all later ones in this weekly series
            </label>
          )}
          <button
            disabled={!reason.trim()}
            onClick={() => post(`${path}/cancel`, { reason, later })}
          >
            Cancel class
          </button>
        </details>
      )}
    </div>
  );
}

function BookMember(props: { path: string; onBook: (memberId: string) => void }) {
  const [search, setSearch] = useState({ q: "", round: 0 });
  const find = submit((form) =>
    setSearch({ q: String(form.get("q")).trim(), round: search.round + 1 }),
  );

  return (
    <Section title="Book a member">
      <form onSubmit={find}>
        <label>
          Name, phone or member number <input name="q" minLength={2} maxLength={100} required />
        </label>
        <button>Find</button>
      </form>
      {search.q && (
        <Matches
          key={`${search.round} ${search.q}`}
          path={`${props.path}/candidates?${new URLSearchParams({ q: search.q })}`}
          onBook={props.onBook}
        />
      )}
    </Section>
  );
}

function Matches(props: { path: string; onBook: (memberId: string) => void }) {
  const found = useResource<
    { member_id: string; member_code: string; full_name: string; problem: string | null }[]
  >(props.path);

  return (
    <>
      {found.error && <p role="alert">{found.error}</p>}
      {found.data?.length === 0 && <p>Nobody found.</p>}
      <ul>
        {found.data?.map((m) => (
          <li key={m.member_id}>
            {m.member_code} {m.full_name}{" "}
            {m.problem ? (
              <strong>Cannot book: {m.problem}</strong>
            ) : (
              <button onClick={() => props.onBook(m.member_id)}>Book</button>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

/** The classes part of a member's page. */
export function MemberBookings({ path }: { path: string }) {
  const [page, setPage] = useState(1);
  const list = useResource<{
    items: {
      id: string;
      name: string;
      branch_name: string;
      date: string;
      starts: string;
      status: string;
      late_cancel: boolean;
    }[];
    total: number;
  }>(`${path}/bookings?page=${page}`);

  return (
    <div>
      <h3>Classes</h3>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.total === 0 && <p>No class bookings yet.</p>}
      <ul>
        {list.data?.items.map((b) => (
          <li key={b.id}>
            {b.date} {b.starts} {b.name}, {b.branch_name} — {words(b.status)}
            {b.late_cancel && " (late)"}
          </li>
        ))}
      </ul>
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
    </div>
  );
}
