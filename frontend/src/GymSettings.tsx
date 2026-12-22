import { useState } from "react";
import { send } from "./api";
import { TaxSettings } from "./Billing";
import { GateTags } from "./GateTags";
import { Plans } from "./Plans";
import { Section, submit, Tabs, useAction, useResource, type Can, type Tab } from "./ui";

interface Branch {
  id: string;
  code: string;
  name: string;
  status: "active" | "inactive";
}
interface Interval {
  weekday: number;
  opens: string;
  closes: string;
}
interface Holiday {
  id: string;
  date: string;
  name: string;
  branch_id: string | null;
  opens: string | null;
  closes: string | null;
}
interface Lookup {
  id: string;
  code: string;
  label: string;
  is_active: boolean;
}
type Values = Record<string, string | number | boolean | null>;

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const PROFILE_FIELDS: [string, string][] = [
  ["name", "Gym name"],
  ["legal_name", "Legal name"],
  ["contact_email", "Email"],
  ["contact_phone", "Phone"],
  ["website", "Website"],
  ["address_line1", "Address"],
  ["city", "City"],
  ["state", "State"],
  ["postal_code", "Postal code"],
  ["country_code", "Country code (e.g. IN)"],
  ["tax_id", "Tax ID"],
  ["timezone", "Time zone (e.g. Asia/Kolkata)"],
  ["currency", "Currency (e.g. INR)"],
  ["locale", "Locale (e.g. en-IN)"],
];
const REQUIRED = ["name", "timezone", "currency", "locale"];
const CATEGORIES = [
  "payment_method",
  "class_category",
  "trainer_specialization",
  "exercise_category",
  "document_type",
];
const TIME = "([01][0-9]|2[0-3]):[0-5][0-9]|24:00";

export function GymSettings(props: {
  gymId: string;
  can: Can;
  tab?: string;
  onTab?: (id: string) => void;
}) {
  const { gymId, can } = props;
  const base = `/tenants/${gymId}`;
  const branches = useResource<Branch[]>(`${base}/branches`);
  const [branchId, setBranchId] = useState("");
  const gymWide = can.has("config:manage");
  // Someone limited to one branch cannot change gym-wide settings, so start them on it.
  const selected = branchId || (gymWide ? "" : (branches.data?.[0]?.id ?? ""));
  const scope = selected ? `${base}/branches/${selected}` : base;

  const rules = () => (
    <Section title="Hours, holidays and rules">
      <label>
        Applies to{" "}
        <select value={selected} onChange={(e) => setBranchId(e.target.value)}>
          {gymWide && <option value="">Whole gym</option>}
          {branches.data?.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
      {(selected || gymWide) && (
        <div key={selected}>
          <Hours scope={scope} isBranch={!!selected} />
          <Holidays base={base} branchId={selected} />
          <Policies scope={scope} isBranch={!!selected} />
        </div>
      )}
    </Section>
  );

  const tabs: Tab[] = [
    ...(gymWide
      ? [{ id: "profile", label: "Gym profile", content: () => <Profile base={base} editable={can.has("tenant:update")} /> }]
      : []),
    { id: "hours", label: "Hours and rules", content: rules },
    {
      id: "branches",
      label: "Branches",
      content: () => (
        <Branches
          base={base}
          branches={branches.data ?? []}
          manage={can.has("branch:manage")}
          reload={branches.reload}
        />
      ),
    },
    ...(can.has("plan:manage") && gymWide
      ? [{ id: "plans", label: "Membership plans", content: () => <Plans base={base} branches={branches.data ?? []} /> }]
      : []),
    ...(can.has("billing:admin") && gymWide
      ? [{ id: "tax", label: "Tax", content: () => <TaxSettings base={base} /> }]
      : []),
    ...(can.has("branch:configure") && branches.data?.length
      ? [{ id: "tags", label: "Gate tags", content: () => <GateTags base={base} branches={branches.data ?? []} /> }]
      : []),
    ...(gymWide ? [{ id: "lists", label: "Lists", content: () => <Lookups base={base} /> }] : []),
  ];

  return <Tabs label="Settings" tabs={tabs} value={props.tab} onChange={props.onTab} />;
}

function Profile({ base, editable }: { base: string; editable: boolean }) {
  const { data, error } = useResource<Values>(`${base}/profile`);
  const { run, note } = useAction();
  if (!data) return <p>{error || "Loading profile…"}</p>;

  const save = submit((form) => {
    const body = Object.fromEntries(
      PROFILE_FIELDS.map(([name]) => [name, String(form.get(name)).trim() || null]),
    );
    void run(() => send("PATCH", `${base}/profile`, body));
  });

  return (
    <Section title="Gym profile">
      <form className="form-grid" onSubmit={save}>
        {PROFILE_FIELDS.map(([name, label]) => (
          <label key={name}>
            {label}{" "}
            <input
              name={name}
              defaultValue={String(data[name] ?? "")}
              required={REQUIRED.includes(name)}
              disabled={!editable}
            />
          </label>
        ))}
        {editable && <button>Save profile</button>}
        {note}
      </form>
    </Section>
  );
}

function Branches(props: {
  base: string;
  branches: Branch[];
  manage: boolean;
  reload: () => Promise<void>;
}) {
  const { run, note } = useAction();

  const change = (path: string, body: unknown, after?: () => void) =>
    run(async () => {
      await send("POST", `${props.base}/branches${path}`, body);
      after?.();
      await props.reload();
    });

  const add = submit((form, element) => {
    const body = { name: form.get("name"), code: form.get("code") };
    void change("", body, () => element.reset());
  });

  return (
    <Section title="Branches">
      <ul className="rows">
        {props.branches.map((b) => (
          <li key={b.id}>
            <span className="grow">
              <strong>{b.name}</strong>
              <small>{b.code}</small>
            </span>
            <span className={b.status === "active" ? "chip good" : "chip"}>{b.status}</span>
            {props.manage && (
              <button
                onClick={() =>
                  void change(`/${b.id}/${b.status === "active" ? "deactivate" : "activate"}`, {})
                }
              >
                {b.status === "active" ? "Deactivate" : "Activate"}
              </button>
            )}
          </li>
        ))}
      </ul>
      {props.manage && (
        <form onSubmit={add}>
          <label>
            Branch name <input name="name" required />
          </label>
          <label>
            Code <input name="code" required pattern="[A-Z0-9][A-Z0-9_\-]*" maxLength={20} />
          </label>
          <button>Add branch</button>
        </form>
      )}
      {note}
    </Section>
  );
}

function Hours({ scope, isBranch }: { scope: string; isBranch: boolean }) {
  const path = `${scope}/opening-hours`;
  const { data, error, reload } = useResource<{ follows_gym: boolean; intervals: Interval[] }>(path);
  // Edits belong to the loaded data they started from; a fresh load replaces them. (Copying the
  // data into state afterwards could wipe a row added in between.)
  const [draft, setDraft] = useState<{ from: unknown; rows: Interval[] }>();
  const rows = draft && draft.from === data ? draft.rows : (data?.intervals ?? []);
  const setRows = (next: Interval[]) => setDraft({ from: data, rows: next });
  const { run, note } = useAction();

  const edit = (index: number, change: Partial<Interval>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));

  const save = submit(() => {
    void run(async () => {
      await send("PUT", path, { intervals: rows });
      await reload();
    });
  });

  // Editing before the saved hours arrive would be overwritten when they do.
  if (!data) return <p>{error || "Loading hours…"}</p>;

  return (
    <form onSubmit={save}>
      <h3>Opening hours</h3>
      {error && <p>{error}</p>}
      {isBranch && data.follows_gym && <p>This branch follows the gym-wide hours.</p>}
      {rows.map((row, i) => (
        <div key={i}>
          <select
            aria-label="Day"
            value={row.weekday}
            onChange={(e) => edit(i, { weekday: Number(e.target.value) })}
          >
            {DAYS.map((day, n) => (
              <option key={day} value={n}>
                {day}
              </option>
            ))}
          </select>
          <input
            aria-label="Opens"
            value={row.opens}
            pattern={TIME}
            required
            size={5}
            onChange={(e) => edit(i, { opens: e.target.value })}
          />
          <input
            aria-label="Closes"
            value={row.closes}
            pattern={TIME}
            required
            size={5}
            onChange={(e) => edit(i, { closes: e.target.value })}
          />
          <button type="button" onClick={() => setRows(rows.filter((_, n) => n !== i))}>
            Remove
          </button>
        </div>
      ))}
      <button
        type="button"
        onClick={() => setRows([...rows, { weekday: 0, opens: "06:00", closes: "22:00" }])}
      >
        Add opening time
      </button>
      <button>Save hours</button>
      {isBranch && data && !data.follows_gym && (
        <button
          type="button"
          onClick={() =>
            void run(async () => {
              await send("DELETE", path);
              await reload();
            })
          }
        >
          Use gym hours
        </button>
      )}
      {note}
    </form>
  );
}

function Holidays({ base, branchId }: { base: string; branchId: string }) {
  const query = branchId ? `?branch_id=${branchId}` : "";
  const { data, error, reload } = useResource<Holiday[]>(`${base}/holidays${query}`);
  const { run, note } = useAction();

  const add = submit((form, element) => {
    const body = {
      date: form.get("date"),
      name: form.get("name"),
      branch_id: branchId || null,
      opens: form.get("opens") || null,
      closes: form.get("closes") || null,
    };
    void run(async () => {
      await send("POST", `${base}/holidays`, body);
      element.reset();
      await reload();
    });
  });

  const remove = (id: string) =>
    run(async () => {
      await send("DELETE", `${base}/holidays/${id}`);
      await reload();
    }, "Removed.");

  return (
    <div>
      <h3>Holidays</h3>
      {error && <p>{error}</p>}
      <ul>
        {data?.map((h) => (
          <li key={h.id}>
            {h.date}: {h.name} — {h.opens ? `open ${h.opens}–${h.closes}` : "closed"}
            {branchId && !h.branch_id && " (whole gym)"}{" "}
            {(!branchId || h.branch_id) && (
              <button onClick={() => void remove(h.id)}>Remove</button>
            )}
          </li>
        ))}
      </ul>
      <form onSubmit={add}>
        <label>
          Date <input name="date" type="date" required />
        </label>
        <label>
          Holiday name <input name="name" required maxLength={100} />
        </label>
        <label>
          Special opening (empty = closed) <input name="opens" pattern={TIME} size={5} />
        </label>
        <label>
          Special closing <input name="closes" pattern={TIME} size={5} />
        </label>
        <button>Add holiday</button>
      </form>
      {note}
    </div>
  );
}

const RULES: [string, string, "flag" | "number"][] = [
  ["checkout_required", "Check-out required", "flag"],
  ["allow_checkin_outside_hours", "Allow check-in outside opening hours", "flag"],
  ["duplicate_checkin_window_minutes", "Ignore repeat check-ins within (minutes)", "number"],
  ["membership_grace_days", "Membership grace period (days)", "number"],
  ["expiry_reminder_days", "Remind before expiry (days)", "number"],
];
const GYM_ONLY = ["membership_grace_days", "expiry_reminder_days"];

function Policies({ scope, isBranch }: { scope: string; isBranch: boolean }) {
  const path = `${scope}/policies`;
  const { data, error } = useResource<Values | { overrides: Values }>(path);
  const { run, note } = useAction();
  if (!data) return <p>{error || "Loading rules…"}</p>;

  const values = (isBranch ? (data as { overrides: Values }).overrides : data) as Values;
  const rules = RULES.filter(([name]) => !isBranch || !GYM_ONLY.includes(name));

  const save = submit((form) => {
    const body = Object.fromEntries(
      rules.map(([name, , kind]) => {
        const raw = String(form.get(name));
        if (raw === "") return [name, null];
        return [name, kind === "flag" ? raw === "true" : Number(raw)];
      }),
    );
    void run(() => send("PUT", path, body));
  });

  return (
    <form onSubmit={save}>
      <h3>Check-in and membership rules</h3>
      {isBranch && <p>Leave a rule on “gym default” to inherit it.</p>}
      {rules.map(([name, label, kind]) => (
        <label key={name}>
          {label}{" "}
          {kind === "flag" ? (
            <select name={name} defaultValue={String(values[name] ?? "")}>
              {isBranch && <option value="">gym default</option>}
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          ) : (
            <input
              name={name}
              type="number"
              min={0}
              defaultValue={String(values[name] ?? "")}
              required={!isBranch}
              placeholder="gym default"
            />
          )}
        </label>
      ))}
      <button>Save rules</button>
      {note}
    </form>
  );
}

function Lookups({ base }: { base: string }) {
  const [category, setCategory] = useState(CATEGORIES[0]);
  const list = `${base}/lookups?category=${category}&include_inactive=true`;
  const { data, error, reload } = useResource<Lookup[]>(list);
  const { run, note } = useAction();
  const path = `${base}/lookups/${category}`;

  const add = submit((form, element) => {
    const label = String(form.get("label")).trim();
    const code = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    void run(async () => {
      await send("POST", path, { code, label });
      element.reset();
      await reload();
    });
  });

  return (
    <Section title="Lists">
      <label>
        List{" "}
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c.replaceAll("_", " ")}
            </option>
          ))}
        </select>
      </label>
      {error && <p>{error}</p>}
      <ul className="rows">
        {data?.map((v) => (
          <li key={v.id}>
            <span className="grow">{v.label}</span>
            {!v.is_active && <span className="chip">retired</span>}
            <button
              onClick={() =>
                void run(async () => {
                  await send("PATCH", `${path}/${v.id}`, { is_active: !v.is_active });
                  await reload();
                })
              }
            >
              {v.is_active ? "Retire" : "Restore"}
            </button>
          </li>
        ))}
      </ul>
      <form onSubmit={add}>
        <label>
          New entry <input name="label" required maxLength={40} pattern=".*[A-Za-z0-9].*" />
        </label>
        <button>Add to list</button>
      </form>
      {note}
    </Section>
  );
}
