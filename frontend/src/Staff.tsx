import { useState } from "react";
import { send } from "./api";
import { Pages } from "./Billing";
import { BranchPicker, Section, submit, useAction, useResource, type Can, Tabs, Chip } from "./ui";
import { initials } from "./icons";

interface Branch {
  id: string;
  name: string;
  status: string;
}
interface RoleRow {
  role: string;
  branch_id: string | null;
}
interface Shift {
  staff_id: string;
  full_name: string;
  branch_id: string;
  branch_name: string;
  weekday: number;
  starts: string;
  ends: string;
  warnings: string[];
}
interface Person {
  id: string;
  full_name: string;
  status: string;
  roles: RoleRow[];
  job_title: string | null;
  engagement_status: string;
  bio: string | null;
  skills: string[];
  specializations: string[];
  members: number;
  manageable: boolean;
}
interface Detail extends Person {
  ai_access: boolean;
  phone: string | null;
  engagement: string | null;
  started_on: string | null;
  ended_on: string | null;
  notes: string | null;
  specialization_ids: string[];
  shifts: Shift[];
}
interface Lookup {
  id: string;
  label: string;
  is_active: boolean;
}
/** Who is looking: `gymWide` may invite people and change roles. */
export interface Viewer {
  can: Can;
  gymWide: boolean;
  isOwner: boolean;
  isTrainer: boolean;
}

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TIME = "([01][0-9]|2[0-3]):[0-5][0-9]|24:00";
const words = (value: string) => value.replaceAll("_", " ");

export function Staff({ gymId, viewer }: { gymId: string; viewer: Viewer }) {
  const base = `/tenants/${gymId}`;
  const branches = useResource<Branch[]>(`${base}/branches`);
  const [selected, setSelected] = useState("");

  if (selected) {
    return (
      <StaffDetail
        base={base}
        id={selected}
        branches={branches.data ?? []}
        viewer={viewer}
        onBack={() => setSelected("")}
      />
    );
  }
  return (
    <Tabs
      label="Staff"
      tabs={[
        ...(viewer.isTrainer
          ? [{ id: "members", label: "My members", content: () => <MyMembers base={base} /> }]
          : []),
        ...(viewer.can.has("staff:read")
          ? [
              {
                id: "staff",
                label: "Staff",
                content: () => (
                  <StaffList base={base} branches={branches.data ?? []} viewer={viewer} open={setSelected} />
                ),
              },
              { id: "rota", label: "Weekly rota", content: () => <Rota base={base} branches={branches.data ?? []} /> },
            ]
          : []),
        { id: "hours", label: "My working hours", content: () => <MyShifts base={base} /> },
      ]}
    />
  );
}

function roleNames(roles: RoleRow[], branches: Branch[]) {
  return roles
    .map((r) => {
      const branch = branches.find((b) => b.id === r.branch_id)?.name;
      return words(r.role) + (branch ? ` (${branch})` : "");
    })
    .join(", ");
}

function StaffList(props: {
  base: string;
  branches: Branch[];
  viewer: Viewer;
  open: (id: string) => void;
}) {
  const [page, setPage] = useState(1);
  const list = useResource<{ items: Person[]; total: number }>(`${props.base}/staff?page=${page}`);
  const manage = props.viewer.can.has("staff:manage");

  return (
    <Section title="Staff">
      {list.error && <p role="alert">{list.error}</p>}
      <ul className="rows">
        {list.data?.items.map((p) => (
          <li key={p.id}>
            <span className="avatar" aria-hidden="true">
              {initials(p.full_name)}
            </span>
            <span className="grow">
              <strong>{p.full_name}</strong>
              <small>
                {roleNames(p.roles, props.branches)}
                {p.job_title && `, ${p.job_title}`}
                {p.specializations.length > 0 && `; ${p.specializations.join(", ")}`}
                {p.members > 0 && `; trains ${p.members}`}
              </small>
            </span>
            {p.status !== "active" && <Chip tone="warn">account {p.status}</Chip>}
            {p.engagement_status !== "active" && <Chip tone="warn">{words(p.engagement_status)}</Chip>}
            {manage && p.manageable && <button onClick={() => props.open(p.id)}>Manage</button>}
          </li>
        ))}
      </ul>
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
      {props.viewer.gymWide && (
        <Invite
          base={props.base}
          branches={props.branches}
          isOwner={props.viewer.isOwner}
          onDone={() => void list.reload()}
        />
      )}
    </Section>
  );
}

function RoleFields(props: {
  value: RoleRow;
  branches: Branch[];
  isOwner: boolean;
  onChange: (value: RoleRow) => void;
}) {
  const roles = props.isOwner
    ? ["gym_owner", "gym_admin", "receptionist", "trainer"]
    : ["receptionist", "trainer"];
  return (
    <>
      <label>
        Role{" "}
        <select
          value={props.value.role}
          onChange={(e) => {
            const role = e.target.value;
            const branch_id = role === "gym_owner" ? null : props.value.branch_id;
            props.onChange({ role, branch_id });
          }}
        >
          {[...new Set([...roles, props.value.role])].map((r) => (
            <option key={r} value={r}>
              {words(r)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Where{" "}
        <select
          value={props.value.branch_id ?? ""}
          disabled={props.value.role === "gym_owner"}
          onChange={(e) =>
            props.onChange({ role: props.value.role, branch_id: e.target.value || null })
          }
        >
          <option value="">every branch</option>
          {props.branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
    </>
  );
}

function Invite(props: {
  base: string;
  branches: Branch[];
  isOwner: boolean;
  onDone: () => void;
}) {
  const [role, setRole] = useState<RoleRow>({ role: "trainer", branch_id: null });
  const { run, note } = useAction();
  const invite = submit((form, element) => {
    void run(async () => {
      await send("POST", `${props.base}/users`, {
        email: form.get("email"),
        full_name: form.get("full_name"),
        roles: [role],
      });
      element.reset();
      props.onDone();
    }, "Invitation sent.");
  });

  return (
    <details>
      <summary>Invite a staff member</summary>
      <form onSubmit={invite}>
        <label>
          Full name <input name="full_name" required maxLength={200} />
        </label>
        <label>
          Email <input name="email" type="email" required />
        </label>
        <RoleFields
          value={role}
          branches={props.branches}
          isOwner={props.isOwner}
          onChange={setRole}
        />
        <button>Send invitation</button>
      </form>
      {note}
    </details>
  );
}

function StaffDetail(props: {
  base: string;
  id: string;
  branches: Branch[];
  viewer: Viewer;
  onBack: () => void;
}) {
  const path = `${props.base}/staff/${props.id}`;
  const detail = useResource<Detail>(path);
  const person = detail.data;

  return (
    <div>
      <button onClick={props.onBack}>Back to staff</button>
      {detail.error && <p role="alert">{detail.error}</p>}
      {person && (
        <>
          <h3>{person.full_name}</h3>
          <Profile
            base={props.base}
            path={path}
            person={person}
            onSaved={detail.reload}
          />
          {/* Ending an engagement removes the hours on the server, so the editor starts again. */}
          <Shifts
            key={person.engagement_status}
            path={path}
            person={person}
            branches={props.branches}
            onSaved={detail.reload}
          />
          {props.viewer.isOwner && (
            <AiAccessSwitch path={path} person={person} onSaved={detail.reload} />
          )}
          {props.viewer.gymWide && (
            <Account
              base={props.base}
              person={person}
              branches={props.branches}
              isOwner={props.viewer.isOwner}
              onSaved={detail.reload}
            />
          )}
        </>
      )}
    </div>
  );
}

/** Owners decide who may connect outside AI apps. It is off for everyone else by default. */
function AiAccessSwitch(props: { path: string; person: Detail; onSaved: () => Promise<void> }) {
  const { run, note } = useAction();
  const owner = props.person.roles.some((r) => r.role === "gym_owner");
  return (
    <Section title="AI access">
      <p>
        Lets this person connect outside AI apps, such as Claude, to the gym's data with a token.
        Off unless you turn it on. Turning it off ends their tokens straight away.
      </p>
      {owner ? (
        <p>Always on for owners.</p>
      ) : (
        <label>
          <input
            type="checkbox"
            checked={props.person.ai_access}
            onChange={(e) =>
              void run(async () => {
                await send("PUT", `${props.path}/ai-access`, { enabled: e.target.checked });
                await props.onSaved();
              }, e.target.checked ? "AI access turned on." : "AI access turned off.")
            }
          />{" "}
          Allow AI access
        </label>
      )}
      {note}
    </Section>
  );
}

function Profile(props: {
  base: string;
  path: string;
  person: Detail;
  onSaved: () => Promise<void>;
}) {
  const p = props.person;
  const lookups = useResource<Lookup[]>(
    `${props.base}/lookups?category=trainer_specialization&include_inactive=true`,
  );
  const [chosen, setChosen] = useState(p.specialization_ids);
  const { run, note } = useAction();
  const save = submit((form) => {
    const text = (name: string) => String(form.get(name)).trim() || null;
    void run(async () => {
      await send("PUT", props.path, {
        job_title: text("job_title"),
        phone: text("phone"),
        engagement: text("engagement"),
        engagement_status: form.get("engagement_status"),
        started_on: text("started_on"),
        ended_on: p.ended_on,
        notes: text("notes"),
        bio: text("bio"),
        skills: String(form.get("skills"))
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        specialization_ids: chosen,
      });
      await props.onSaved();
    });
  });

  return (
    <Section title="Details">
      <form onSubmit={save}>
        <label>
          Job title <input name="job_title" defaultValue={p.job_title ?? ""} maxLength={100} />
        </label>
        <label>
          Phone <input name="phone" type="tel" defaultValue={p.phone ?? ""} />
        </label>
        <label>
          Engagement{" "}
          <select name="engagement" defaultValue={p.engagement ?? ""}>
            <option value="">not set</option>
            <option value="employee">employee</option>
            <option value="contractor">contractor</option>
            <option value="volunteer">volunteer</option>
          </select>
        </label>
        <label>
          Status{" "}
          <select name="engagement_status" defaultValue={p.engagement_status}>
            <option value="active">active</option>
            <option value="on_leave">on leave</option>
            <option value="ended">ended</option>
          </select>
        </label>
        <label>
          Started on <input name="started_on" type="date" defaultValue={p.started_on ?? ""} />
        </label>
        <label>
          Notes (managers only){" "}
          <textarea name="notes" defaultValue={p.notes ?? ""} maxLength={2000} />
        </label>
        <label>
          About (shown to colleagues){" "}
          <textarea name="bio" defaultValue={p.bio ?? ""} maxLength={2000} />
        </label>
        <label>
          Skills, separated by commas <input name="skills" defaultValue={p.skills.join(", ")} />
        </label>
        <fieldset>
          <legend>Trainer specializations</legend>
          {lookups.data
            ?.filter((l) => l.is_active || chosen.includes(l.id))
            .map((l) => (
              <label key={l.id}>
                <input
                  type="checkbox"
                  checked={chosen.includes(l.id)}
                  onChange={(e) =>
                    setChosen(
                      e.target.checked ? [...chosen, l.id] : chosen.filter((i) => i !== l.id),
                    )
                  }
                />
                {l.label}
              </label>
            ))}
        </fieldset>
        <p>
          “Ended” removes their working hours and member assignments. It does not stop them signing
          in: deactivate the account for that.
        </p>
        <button>Save details</button>
      </form>
      {note}
    </Section>
  );
}

type Row = { branch_id: string; weekday: number; starts: string; ends: string };

function Shifts(props: {
  path: string;
  person: Detail;
  branches: Branch[];
  onSaved: () => Promise<void>;
}) {
  const [rows, setRows] = useState<Row[]>(
    props.person.shifts.map(({ branch_id, weekday, starts, ends }) => ({
      branch_id,
      weekday,
      starts,
      ends,
    })),
  );
  const { run, note } = useAction();
  const edit = (index: number, change: Partial<Row>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));
  const save = submit(() => {
    void run(async () => {
      await send("PUT", `${props.path}/shifts`, { shifts: rows });
      await props.onSaved();
    });
  });
  const flagged = props.person.shifts.filter((s) => s.warnings.length > 0);

  return (
    <Section title="Weekly working hours">
      <form onSubmit={save}>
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
              aria-label="From"
              value={row.starts}
              pattern={TIME}
              required
              size={5}
              onChange={(e) => edit(i, { starts: e.target.value })}
            />
            <input
              aria-label="To"
              value={row.ends}
              pattern={TIME}
              required
              size={5}
              onChange={(e) => edit(i, { ends: e.target.value })}
            />
            <BranchPicker
              branches={props.branches}
              value={row.branch_id}
              onChange={(id) => edit(i, { branch_id: id })}
            />
            <button type="button" onClick={() => setRows(rows.filter((_, n) => n !== i))}>
              Remove
            </button>
          </div>
        ))}
        <button
          type="button"
          disabled={props.branches.length === 0}
          onClick={() =>
            setRows([
              ...rows,
              { branch_id: props.branches[0].id, weekday: 0, starts: "09:00", ends: "17:00" },
            ])
          }
        >
          Add shift
        </button>
        <button>Save hours</button>
      </form>
      {note}
      {flagged.map((s) => (
        <p key={`${s.weekday} ${s.starts}`}>
          Check {DAYS[s.weekday]} {s.starts}–{s.ends} at {s.branch_name}: {s.warnings.join(", ")}.
        </p>
      ))}
    </Section>
  );
}

function Account(props: {
  base: string;
  person: Detail;
  branches: Branch[];
  isOwner: boolean;
  onSaved: () => Promise<void>;
}) {
  const [roles, setRoles] = useState<RoleRow[]>(
    props.person.roles.map(({ role, branch_id }) => ({ role, branch_id })),
  );
  const { run, note } = useAction();
  const user = `${props.base}/users/${props.person.id}`;
  const act = (action: string, done: string) =>
    void run(async () => {
      await send("POST", `${user}/${action}`);
      await props.onSaved();
    }, done);

  return (
    <Section title="Roles and sign-in">
      {roles.map((role, i) => (
        <div key={i}>
          <RoleFields
            value={role}
            branches={props.branches}
            isOwner={props.isOwner}
            onChange={(next) => setRoles(roles.map((r, n) => (n === i ? next : r)))}
          />
          {roles.length > 1 && (
            <button onClick={() => setRoles(roles.filter((_, n) => n !== i))}>Remove</button>
          )}
        </div>
      ))}
      <button onClick={() => setRoles([...roles, { role: "trainer", branch_id: null }])}>
        Add role
      </button>
      <button
        onClick={() =>
          void run(async () => {
            await send("PUT", `${user}/roles`, { roles });
            await props.onSaved();
          })
        }
      >
        Save roles
      </button>
      <p>Account: {props.person.status}.</p>
      {props.person.status === "invited" && (
        <button onClick={() => act("resend-invitation", "Invitation sent.")}>
          Resend invitation
        </button>
      )}
      {props.person.status === "inactive" ? (
        <button onClick={() => act("activate", "Account reactivated.")}>Reactivate account</button>
      ) : (
        <button onClick={() => act("deactivate", "Account deactivated.")}>
          Deactivate account
        </button>
      )}
      {note}
    </Section>
  );
}

function shiftText(s: Shift) {
  return `${DAYS[s.weekday]} ${s.starts}–${s.ends}`;
}

function Rota({ base, branches }: { base: string; branches: Branch[] }) {
  const [chosen, setChosen] = useState("");
  const branchId = chosen || (branches[0]?.id ?? "");

  return (
    <Section title="Weekly rota">
      <BranchPicker branches={branches} value={branchId} onChange={setChosen} />
      {branchId && <RotaList key={branchId} path={`${base}/branches/${branchId}/schedule`} />}
    </Section>
  );
}

function RotaList({ path }: { path: string }) {
  const rota = useResource<Shift[]>(path);
  return (
    <>
      {rota.error && <p role="alert">{rota.error}</p>}
      {rota.data?.length === 0 && <p>No working hours entered.</p>}
      <ul>
        {rota.data?.map((s) => (
          <li key={`${s.staff_id} ${s.weekday} ${s.starts}`}>
            {shiftText(s)} — {s.full_name}
            {s.warnings.length > 0 && <strong> ({s.warnings.join(", ")})</strong>}
          </li>
        ))}
      </ul>
    </>
  );
}

function MyShifts({ base }: { base: string }) {
  const shifts = useResource<Shift[]>(`${base}/my/shifts`);
  if (!shifts.data?.length) return null;
  return (
    <Section title="My working hours">
      <ul>
        {shifts.data.map((s) => (
          <li key={`${s.weekday} ${s.starts}`}>
            {shiftText(s)} at {s.branch_name}
          </li>
        ))}
      </ul>
    </Section>
  );
}

interface MyMember {
  id: string;
  member_code: string;
  full_name: string;
  phone: string;
  status: string;
}
interface MyMemberDetail extends MyMember {
  emergency_contact_name: string | null;
  emergency_contact_phone: string | null;
  may_train: boolean;
  membership: string;
  visits: { visit_date: string; in_time: string; branch_name: string }[];
}

function MyMembers({ base }: { base: string }) {
  const list = useResource<MyMember[]>(`${base}/my/members`);
  const [selected, setSelected] = useState("");

  return (
    <Section title="My members">
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.length === 0 && <p>No members are assigned to you.</p>}
      <ul>
        {list.data?.map((m) => (
          <li key={m.id}>
            <button onClick={() => setSelected(selected === m.id ? "" : m.id)}>
              {m.member_code}
            </button>{" "}
            {m.full_name} — {m.phone}
            {selected === m.id && <MyMemberInfo path={`${base}/my/members/${m.id}`} />}
          </li>
        ))}
      </ul>
    </Section>
  );
}

function MyMemberInfo({ path }: { path: string }) {
  const { data, error } = useResource<MyMemberDetail>(path);
  if (!data) return <p>{error || "Loading…"}</p>;
  return (
    <div>
      <p>{data.may_train ? data.membership : <strong>{data.membership}</strong>}</p>
      <p>
        Emergency contact: {data.emergency_contact_name ?? "not given"}
        {data.emergency_contact_phone && `, ${data.emergency_contact_phone}`}
      </p>
      <p>
        Recent visits:{" "}
        {data.visits.map((v) => `${v.visit_date} ${v.in_time} ${v.branch_name}`).join("; ") ||
          "none"}
      </p>
    </div>
  );
}

interface Assignment {
  trainer_id: string;
  trainer_name: string;
  started_at: string;
  assigned_by_name: string;
  ended_at: string | null;
  end_reason: string | null;
}
interface MemberTrainerData {
  current: Assignment | null;
  current_available: boolean;
  history: Assignment[];
}
const day = (moment: string) => new Date(moment).toLocaleDateString("en-CA");

/** The trainer part of a member's page. */
export function MemberTrainer(props: {
  base: string;
  path: string;
  branchId: string;
  can: Can;
  onChange: () => void;
}) {
  const view = useResource<MemberTrainerData>(`${props.path}/trainer`);
  const assign = props.can.has("trainer:assign");
  const { run, note } = useAction();
  const [reason, setReason] = useState("");
  const data = view.data;

  const change = (method: string, path: string, body: unknown) =>
    void run(async () => {
      await send(method, path, body);
      setReason("");
      await view.reload();
      props.onChange();
    });

  return (
    <div>
      <h3>Trainer</h3>
      {view.error && <p role="alert">{view.error}</p>}
      {data && (
        <p>
          {data.current
            ? `${data.current.trainer_name}, since ${day(data.current.started_at)}`
            : "No trainer assigned."}
          {data.current && !data.current_available && (
            <strong> No longer available: assign someone else.</strong>
          )}
        </p>
      )}
      {assign && data && (
        <>
          <TrainerPicker
            key={props.branchId}
            path={`${props.base}/branches/${props.branchId}/trainers`}
            current={data.current?.trainer_id}
            pick={(trainer_id) =>
              change("PUT", `${props.path}/trainer`, { trainer_id, reason: reason || null })
            }
          />
          <label>
            Reason for the change{" "}
            <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          {data.current && (
            <button
              disabled={!reason.trim()}
              onClick={() => change("POST", `${props.path}/trainer/end`, { reason })}
            >
              Remove trainer
            </button>
          )}
        </>
      )}
      {note}
      <ul>
        {data?.history.map((a) => (
          <li key={`${a.trainer_id} ${a.started_at}`}>
            {a.trainer_name}: {day(a.started_at)} to {a.ended_at && day(a.ended_at)} — “
            {a.end_reason}”
          </li>
        ))}
      </ul>
    </div>
  );
}

function TrainerPicker(props: { path: string; current?: string; pick: (id: string) => void }) {
  const trainers = useResource<
    { id: string; full_name: string; specializations: string[]; members: number }[]
  >(props.path);
  const [chosen, setChosen] = useState("");
  const others = trainers.data?.filter((t) => t.id !== props.current) ?? [];

  return (
    <p>
      {trainers.error && <span role="alert">{trainers.error}</span>}
      <label>
        Assign{" "}
        <select value={chosen} onChange={(e) => setChosen(e.target.value)}>
          <option value="">choose a trainer</option>
          {others.map((t) => (
            <option key={t.id} value={t.id}>
              {t.full_name} ({t.members} members
              {t.specializations.length > 0 && `; ${t.specializations.join(", ")}`})
            </option>
          ))}
        </select>
      </label>
      <button disabled={!chosen} onClick={() => props.pick(chosen)}>
        Assign trainer
      </button>
    </p>
  );
}
