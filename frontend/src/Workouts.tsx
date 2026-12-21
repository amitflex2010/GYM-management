import { useState } from "react";
import { send } from "./api";
import { Section, submit, useAction, useResource, Tabs } from "./ui";

interface Exercise {
  id: string;
  name: string;
  category_id: string | null;
  instructions: string | null;
  media_url: string | null;
  is_active: boolean;
  editable: boolean;
}
interface Item {
  exercise_id: string;
  name?: string;
  sets: number | null;
  reps: string | null;
  duration_seconds: number | null;
  weight_kg: number | null;
  rest_seconds: number | null;
  notes: string | null;
}
interface Day {
  name: string;
  items: Item[];
}
interface Plan {
  id: string;
  name: string;
  goal: string | null;
  is_active: boolean;
  editable: boolean;
  version: number;
  days: Day[];
}
interface Assignment {
  id: string;
  plan_id: string;
  plan_name: string;
  version: number;
  started_on: string;
  ended_on: string | null;
  assigned_by_name: string;
  end_reason: string | null;
}
interface MemberData {
  member_code: string;
  full_name: string;
  today: string;
  current: (Assignment & { goal: string | null; newer_version: boolean; days: Day[] }) | null;
  history: Assignment[];
  logs: {
    id: string;
    performed_on: string;
    day_name: string;
    exercises_done: number;
    exercises_total: number;
    skipped: string[];
    effort: number | null;
    feedback: string | null;
    recorded_by_name: string;
  }[];
  weeks: { week_start: string; workouts: number; exercises_done: number; exercises_total: number }[];
  measurements: (Record<Measure, number | null> & {
    id: string;
    measured_on: string;
    notes: string | null;
  })[];
}

const MEASURES = [
  ["weight_kg", "Weight (kg)"],
  ["body_fat_percent", "Body fat (%)"],
  ["waist_cm", "Waist (cm)"],
  ["chest_cm", "Chest (cm)"],
  ["hips_cm", "Hips (cm)"],
  ["arm_cm", "Arm (cm)"],
  ["thigh_cm", "Thigh (cm)"],
] as const;
type Measure = (typeof MEASURES)[number][0];

const NUMBERS = [
  ["sets", "Sets"],
  ["duration_seconds", "Seconds"],
  ["weight_kg", "Kg"],
  ["rest_seconds", "Rest (s)"],
] as const;

function prescription(item: Item) {
  return [
    item.sets && `${item.sets} sets`,
    item.reps && `${item.reps} reps`,
    item.duration_seconds && `${item.duration_seconds} s`,
    item.weight_kg !== null && `${item.weight_kg} kg`,
    item.rest_seconds !== null && `rest ${item.rest_seconds} s`,
    item.notes,
  ]
    .filter(Boolean)
    .join(", ");
}

export function Workouts({ gymId, isTrainer }: { gymId: string; isTrainer: boolean }) {
  const base = `/tenants/${gymId}`;
  const [member, setMember] = useState("");

  if (member) {
    return (
      <div>
        <button onClick={() => setMember("")}>Back to workouts</button>
        <MemberWorkouts base={base} memberId={member} />
      </div>
    );
  }
  return (
    <Tabs
      label="Workouts"
      tabs={[
        ...(isTrainer
          ? [{ id: "members", label: "My members", content: () => <MyMembers base={base} open={setMember} /> }]
          : []),
        { id: "plans", label: "Plans", content: () => <Plans base={base} /> },
        { id: "exercises", label: "Exercise library", content: () => <Exercises base={base} /> },
      ]}
    />
  );
}

function MyMembers({ base, open }: { base: string; open: (id: string) => void }) {
  const list = useResource<{ id: string; member_code: string; full_name: string }[]>(
    `${base}/my/members`,
  );
  return (
    <Section title="My members' workouts">
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.length === 0 && <p>No members are assigned to you.</p>}
      <ul>
        {list.data?.map((m) => (
          <li key={m.id}>
            <button onClick={() => open(m.id)}>
              {m.member_code} {m.full_name}
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Exercises({ base }: { base: string }) {
  const list = useResource<Exercise[]>(`${base}/exercises`);
  const categories = useResource<{ id: string; label: string }[]>(
    `${base}/lookups?category=exercise_category`,
  );
  const { run, note } = useAction();
  const [editing, setEditing] = useState<Exercise | "new" | null>(null);
  const current = editing === "new" ? null : editing;
  const label = (id: string | null) => categories.data?.find((c) => c.id === id)?.label;

  const save = submit((form) => {
    const text = (name: string) => String(form.get(name)).trim() || null;
    void run(async () => {
      const body = {
        name: text("name"),
        category_id: text("category_id"),
        instructions: text("instructions"),
        media_url: text("media_url"),
      };
      if (current) await send("PATCH", `${base}/exercises/${current.id}`, body);
      else await send("POST", `${base}/exercises`, body);
      setEditing(null);
      await list.reload();
    });
  });
  const setActive = (exercise: Exercise) =>
    void run(async () => {
      await send("PATCH", `${base}/exercises/${exercise.id}`, { is_active: !exercise.is_active });
      await list.reload();
    });

  return (
    <Section title="Exercise library">
      {list.error && <p role="alert">{list.error}</p>}
      <ul>
        {list.data?.map((e) => (
          <li key={e.id}>
            {e.name}
            {label(e.category_id) && ` (${label(e.category_id)})`}
            {!e.is_active && " — retired"}
            {e.instructions && <div>{e.instructions}</div>}{" "}
            {e.media_url && (
              <a href={e.media_url} target="_blank" rel="noreferrer noopener">
                Demonstration
              </a>
            )}{" "}
            {e.editable && (
              <>
                <button onClick={() => setEditing(e)}>Edit</button>
                <button onClick={() => setActive(e)}>{e.is_active ? "Retire" : "Restore"}</button>
              </>
            )}
          </li>
        ))}
      </ul>
      {!editing && <button onClick={() => setEditing("new")}>Add exercise</button>}
      {editing && (
        <form key={current?.id ?? "new"} onSubmit={save}>
          <label>
            Name <input name="name" required maxLength={100} defaultValue={current?.name} />
          </label>
          <label>
            Category{" "}
            <select
              key={categories.data?.length}
              name="category_id"
              defaultValue={current?.category_id ?? ""}
            >
              <option value="">none</option>
              {categories.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Instructions{" "}
            <textarea
              name="instructions"
              maxLength={4000}
              defaultValue={current?.instructions ?? ""}
            />
          </label>
          <label>
            Video or picture link{" "}
            <input
              name="media_url"
              type="url"
              maxLength={200}
              defaultValue={current?.media_url ?? ""}
            />
          </label>
          <button>Save exercise</button>
          <button type="button" onClick={() => setEditing(null)}>
            Cancel
          </button>
        </form>
      )}
      {note}
    </Section>
  );
}

function Plans({ base }: { base: string }) {
  const list = useResource<Plan[]>(`${base}/workout-plans`);
  const { run, note } = useAction();
  const [editing, setEditing] = useState<Plan | "new" | null>(null);

  const setActive = (plan: Plan) =>
    void run(async () => {
      await send("PATCH", `${base}/workout-plans/${plan.id}`, { is_active: !plan.is_active });
      await list.reload();
    });

  return (
    <Section title="Workout plans">
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.length === 0 && <p>No plans yet.</p>}
      <ul>
        {list.data?.map((p) => (
          <li key={p.id}>
            {p.name} — {p.days.length} day(s), version {p.version}
            {!p.is_active && " (retired)"}{" "}
            {p.editable && (
              <>
                <button onClick={() => setEditing(p)}>Edit plan</button>
                <button onClick={() => setActive(p)}>{p.is_active ? "Retire" : "Restore"}</button>
              </>
            )}
          </li>
        ))}
      </ul>
      {!editing && <button onClick={() => setEditing("new")}>New plan</button>}
      {editing && (
        <PlanEditor
          key={editing === "new" ? "new" : editing.id}
          base={base}
          plan={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void list.reload();
          }}
        />
      )}
      {note}
    </Section>
  );
}

function PlanEditor(props: {
  base: string;
  plan: Plan | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const exercises = useResource<Exercise[]>(`${props.base}/exercises`);
  const { run, note } = useAction();
  const [name, setName] = useState(props.plan?.name ?? "");
  const [goal, setGoal] = useState(props.plan?.goal ?? "");
  const [days, setDays] = useState<Day[]>(props.plan?.days ?? [{ name: "Day 1", items: [] }]);

  const setDay = (at: number, day: Day) => setDays(days.map((d, i) => (i === at ? day : d)));
  const complete = name.trim() && days.every((d) => d.name.trim() && d.items.length > 0);

  const save = submit(() => {
    void run(async () => {
      const body = {
        name: name.trim(),
        goal: goal.trim() || null,
        days: days.map((d) => ({
          name: d.name.trim(),
          items: d.items.map(({ name: _, ...item }) => item),
        })),
      };
      if (props.plan) await send("PUT", `${props.base}/workout-plans/${props.plan.id}`, body);
      else await send("POST", `${props.base}/workout-plans`, body);
      props.onSaved();
    });
  });

  return (
    <form onSubmit={save}>
      <label>
        Plan name <input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Goal <input value={goal} maxLength={1000} onChange={(e) => setGoal(e.target.value)} />
      </label>
      {days.map((day, at) => (
        <fieldset key={at}>
          <legend>Day {at + 1}</legend>
          <label>
            Day name{" "}
            <input
              value={day.name}
              maxLength={100}
              onChange={(e) => setDay(at, { ...day, name: e.target.value })}
            />
          </label>
          {days.length > 1 && (
            <button type="button" onClick={() => setDays(days.filter((_, i) => i !== at))}>
              Remove day
            </button>
          )}
          <ol>
            {day.items.map((item, position) => {
              const change = (values: Partial<Item>) =>
                setDay(at, {
                  ...day,
                  items: day.items.map((x, i) => (i === position ? { ...x, ...values } : x)),
                });
              return (
                <li key={position}>
                  {item.name}{" "}
                  <label>
                    Reps{" "}
                    <input
                      value={item.reps ?? ""}
                      maxLength={20}
                      size={6}
                      onChange={(e) => change({ reps: e.target.value || null })}
                    />
                  </label>
                  {NUMBERS.map(([field, text]) => (
                    <label key={field}>
                      {text}{" "}
                      <input
                        type="number"
                        min="0"
                        step={field === "weight_kg" ? "0.5" : "1"}
                        value={item[field] ?? ""}
                        onChange={(e) =>
                          change({ [field]: e.target.value ? Number(e.target.value) : null })
                        }
                      />
                    </label>
                  ))}
                  <label>
                    Note{" "}
                    <input
                      value={item.notes ?? ""}
                      maxLength={300}
                      onChange={(e) => change({ notes: e.target.value || null })}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() =>
                      setDay(at, { ...day, items: day.items.filter((_, i) => i !== position) })
                    }
                  >
                    Remove
                  </button>
                </li>
              );
            })}
          </ol>
          <label>
            Add exercise{" "}
            <select
              value=""
              onChange={(e) => {
                const found = exercises.data?.find((x) => x.id === e.target.value);
                if (!found) return;
                const item: Item = {
                  exercise_id: found.id,
                  name: found.name,
                  sets: 3,
                  reps: "10",
                  duration_seconds: null,
                  weight_kg: null,
                  rest_seconds: null,
                  notes: null,
                };
                setDay(at, { ...day, items: [...day.items, item] });
              }}
            >
              <option value="">choose…</option>
              {exercises.data
                ?.filter((x) => x.is_active)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
            </select>
          </label>
        </fieldset>
      ))}
      {days.length < 14 && (
        <button
          type="button"
          onClick={() => setDays([...days, { name: `Day ${days.length + 1}`, items: [] }])}
        >
          Add day
        </button>
      )}
      <button disabled={!complete}>Save plan</button>
      <button type="button" onClick={props.onClose}>
        Cancel
      </button>
      {props.plan && <p>Members keep the version they were given until you update them.</p>}
      {note}
    </form>
  );
}

/** One member's plan, workouts, weekly trend and measurements. */
export function MemberWorkouts({ base, memberId }: { base: string; memberId: string }) {
  const path = `${base}/members/${memberId}`;
  const view = useResource<MemberData>(`${path}/workouts`);
  const plans = useResource<Plan[]>(`${base}/workout-plans`);
  const { run, note } = useAction();
  const [chosen, setChosen] = useState("");
  const [reason, setReason] = useState("");
  const data = view.data;

  const change = (method: string, url: string, body: unknown, done?: () => void) =>
    void run(async () => {
      await send(method, url, body);
      done?.();
      await view.reload();
    });
  const remove = (url: string) => change("POST", url, { reason }, () => setReason(""));

  if (!data) return <p>{view.error || "Loading workouts…"}</p>;
  const current = data.current;
  const offered = plans.data?.filter((p) => p.is_active) ?? [];
  const planId = chosen || (offered[0]?.id ?? "");

  return (
    <Section title={`Workouts: ${data.member_code} ${data.full_name}`}>
      {current ? (
        <>
          <p>
            <strong>{current.plan_name}</strong> (version {current.version}) since{" "}
            {current.started_on}, given by {current.assigned_by_name}.
            {current.goal && ` Goal: ${current.goal}`}
          </p>
          {current.newer_version && (
            <p>
              The plan has changed since.{" "}
              <button
                onClick={() =>
                  change("PUT", `${path}/workouts/plan`, { workout_plan_id: current.plan_id })
                }
              >
                Give the new version
              </button>
            </p>
          )}
          {current.days.map((day, at) => (
            <div key={at}>
              <h4>{day.name}</h4>
              <ol>
                {day.items.map((item, i) => (
                  <li key={i}>
                    {item.name}: {prescription(item)}
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </>
      ) : (
        <p>No current plan.</p>
      )}
      <label>
        Plan{" "}
        <select value={planId} onChange={(e) => setChosen(e.target.value)}>
          {offered.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      <button
        disabled={!planId || planId === current?.plan_id}
        onClick={() => change("PUT", `${path}/workouts/plan`, { workout_plan_id: planId })}
      >
        {current ? "Replace plan" : "Assign plan"}
      </button>

      {current && (
        <Record key={current.id} today={data.today} path={path} current={current} change={change} />
      )}

      <p>
        <label>
          Reason (to end a plan or remove a record){" "}
          <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
        </label>
        {current && (
          <button
            disabled={!reason.trim()}
            onClick={() => remove(`${path}/workouts/plan/end`)}
          >
            End plan
          </button>
        )}
      </p>
      {note}

      <h4>Last 12 weeks</h4>
      <table>
        <thead>
          <tr>
            <th>Week from</th>
            <th>Workouts</th>
            <th>Exercises done</th>
          </tr>
        </thead>
        <tbody>
          {data.weeks.map((w) => (
            <tr key={w.week_start}>
              <td>{w.week_start}</td>
              <td>{w.workouts}</td>
              <td>
                {w.exercises_total > 0 && (
                  <>
                    <progress value={w.exercises_done} max={w.exercises_total} />{" "}
                    {w.exercises_done} of {w.exercises_total}
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h4>Recent workouts</h4>
      {data.logs.length === 0 && <p>None recorded.</p>}
      <ul>
        {data.logs.map((log) => (
          <li key={log.id}>
            {log.performed_on} {log.day_name}: {log.exercises_done} of {log.exercises_total}
            {log.skipped.length > 0 && `, skipped ${log.skipped.join(", ")}`}
            {log.effort && `, effort ${log.effort}/5`}
            {log.feedback && ` — “${log.feedback}”`} (by {log.recorded_by_name}){" "}
            <button
              disabled={!reason.trim()}
              onClick={() => remove(`${path}/workouts/logs/${log.id}/cancel`)}
            >
              Remove
            </button>
          </li>
        ))}
      </ul>

      <Measurements
        today={data.today}
        rows={data.measurements}
        path={path}
        change={change}
        remove={reason.trim() ? remove : null}
      />

      {data.history.length > 0 && (
        <>
          <h4>Earlier plans</h4>
          <ul>
            {data.history.map((h) => (
              <li key={h.id}>
                {h.plan_name} (version {h.version}), {h.started_on} to {h.ended_on}:{" "}
                {h.end_reason}
              </li>
            ))}
          </ul>
        </>
      )}
    </Section>
  );
}

type Change = (method: string, url: string, body: unknown, done?: () => void) => void;

function Record(props: {
  today: string;
  path: string;
  current: NonNullable<MemberData["current"]>;
  change: Change;
}) {
  const [day, setDay] = useState(1);
  const items = props.current.days[day - 1]?.items ?? [];

  const save = submit((form, element) => {
    const done = new Set(form.getAll("done").map(Number));
    props.change(
      "POST",
      `${props.path}/workouts/logs`,
      {
        assignment_id: props.current.id,
        day_number: day,
        performed_on: form.get("performed_on"),
        skipped: items.map((_, i) => i + 1).filter((n) => !done.has(n)),
        effort: Number(form.get("effort")) || null,
        feedback: String(form.get("feedback")).trim() || null,
      },
      () => element.reset(),
    );
  });

  return (
    <form onSubmit={save}>
      <h4>Record a workout</h4>
      <label>
        Day{" "}
        <select value={day} onChange={(e) => setDay(Number(e.target.value))}>
          {props.current.days.map((d, i) => (
            <option key={i} value={i + 1}>
              {d.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Date <input name="performed_on" type="date" defaultValue={props.today} max={props.today} required />
      </label>
      {items.map((item, i) => (
        <label key={`${day} ${i}`}>
          <input type="checkbox" name="done" value={i + 1} defaultChecked /> {item.name}
        </label>
      ))}
      <label>
        How hard it felt (1–5){" "}
        <input name="effort" type="number" min="1" max="5" />
      </label>
      <label>
        Member's feedback <input name="feedback" maxLength={1000} />
      </label>
      <button>Record workout</button>
    </form>
  );
}

function Measurements(props: {
  today: string;
  rows: MemberData["measurements"];
  path: string;
  change: Change;
  remove: ((url: string) => void) | null;
}) {
  const used = MEASURES.filter(([field]) => props.rows.some((r) => r[field] !== null));
  const difference = (field: Measure) => {
    const values = props.rows.map((r) => r[field]).filter((v): v is number => v !== null);
    if (values.length < 2) return "";
    const by = Math.round((values[values.length - 1] - values[0]) * 10) / 10;
    return by > 0 ? `+${by}` : String(by);
  };
  const add = submit((form, element) => {
    const values = Object.fromEntries(
      MEASURES.map(([field]) => [field, form.get(field) ? Number(form.get(field)) : null]),
    );
    props.change(
      "POST",
      `${props.path}/measurements`,
      { measured_on: form.get("measured_on"), ...values },
      () => element.reset(),
    );
  });

  return (
    <>
      <h4>Measurements</h4>
      {props.rows.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Date</th>
              {used.map(([field, text]) => (
                <th key={field}>{text}</th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            {props.rows.map((r) => (
              <tr key={r.id}>
                <td>{r.measured_on}</td>
                {used.map(([field]) => (
                  <td key={field}>{r[field]}</td>
                ))}
                <td>
                  <button
                    disabled={!props.remove}
                    onClick={() => props.remove?.(`${props.path}/measurements/${r.id}/cancel`)}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
            {props.rows.length > 1 && (
              <tr>
                <th>Change</th>
                {used.map(([field]) => (
                  <td key={field}>{difference(field)}</td>
                ))}
                <td />
              </tr>
            )}
          </tbody>
        </table>
      )}
      <form onSubmit={add}>
        <label>
          Measured on <input name="measured_on" type="date" defaultValue={props.today} max={props.today} required />
        </label>
        {MEASURES.map(([field, text]) => (
          <label key={field}>
            {text} <input name={field} type="number" min="0.1" step="0.1" />
          </label>
        ))}
        <button>Add measurement</button>
      </form>
    </>
  );
}
