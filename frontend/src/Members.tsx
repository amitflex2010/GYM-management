import { useState, type ReactNode } from "react";
import { ApiError, send, upload } from "./api";
import { MemberVisits } from "./Attendance";
import { initials } from "./icons";
import { Dues, MemberBilling, Reports } from "./Billing";
import { MemberBookings } from "./Classes";
import { MemberWorkouts } from "./Workouts";
import { Memberships, Renewals } from "./Memberships";
import { href } from "./route";
import { MemberTrainer } from "./Staff";
import { BranchPicker, Chip, Loading, Section, submit, Tabs, useAction, useResource, type Can, type Tab } from "./ui";

interface Branch {
  id: string;
  name: string;
  status: string;
}
type Status = "prospect" | "active" | "inactive" | "suspended" | "archived";
interface Member {
  id: string;
  code: string;
  full_name: string;
  phone: string;
  email: string | null;
  status: Status;
  home_branch_id: string;
  joined_on: string;
  [field: string]: string | null;
}
interface Event {
  event: string;
  occurred_at: string;
  actor_name: string;
  from_status: string | null;
  to_status: string | null;
  reason: string | null;
  detail?: string | null;
  changed_fields: string[];
}
interface Document {
  id: string;
  name: string;
  size_bytes: number;
}

const TONE: Record<Status, "good" | "warn" | "bad" | undefined> = {
  prospect: undefined,
  active: "good",
  inactive: "warn",
  suspended: "bad",
  archived: undefined,
};
const STATUSES: Status[] = ["prospect", "active", "inactive", "suspended", "archived"];
// Mirrors the server's rules, only to offer sensible buttons; the server decides.
const NEXT: Record<Status, Status[]> = {
  prospect: ["active", "inactive", "archived"],
  active: ["inactive", "suspended"],
  inactive: ["active", "archived"],
  suspended: ["active", "inactive"],
  archived: ["inactive"],
};
const FIELDS: [string, string, string?][] = [
  ["full_name", "Full name"],
  ["phone", "Phone", "tel"],
  ["email", "Email", "email"],
  ["date_of_birth", "Date of birth", "date"],
  ["address_line1", "Address"],
  ["city", "City"],
  ["state", "State"],
  ["postal_code", "Postal code"],
  ["emergency_contact_name", "Emergency contact name"],
  ["emergency_contact_phone", "Emergency contact phone", "tel"],
  ["emergency_contact_relation", "Emergency contact relation"],
  ["notes", "Notes"],
];
const REQUIRED = ["full_name", "phone"];
const PAGE_SIZE = 20;

export function Members(props: {
  gymId: string;
  can: Can;
  initial?: "renewals" | "dues" | "reports";
  open?: string; // a member to show straight away
}) {
  const { gymId, can, initial } = props;
  /** Leaves a list: to the Members screen's own address if it was reached directly. */
  const leave = (close: () => void) => () =>
    initial ? (window.location.hash = href(gymId, "members")) : close();
  const base = `/tenants/${gymId}`;
  const branches = useResource<Branch[]>(`${base}/branches`);
  const [selected, setSelected] = useState(props.open ?? "");
  const [adding, setAdding] = useState(false);
  const [renewals, setRenewals] = useState(initial === "renewals");
  const [money, setMoney] = useState<"dues" | "reports" | undefined>(
    initial === "renewals" ? undefined : initial,
  );

  if (selected) {
    return (
      <Profile
        base={base}
        id={selected}
        branches={branches.data ?? []}
        can={can}
        onBack={() => setSelected("")}
      />
    );
  }
  if (adding) {
    return (
      <Register
        base={base}
        branches={(branches.data ?? []).filter((b) => b.status === "active")}
        onDone={(id) => {
          setAdding(false);
          setSelected(id);
        }}
      />
    );
  }
  if (money === "dues") {
    return <Dues base={base} onOpen={setSelected} onBack={leave(() => setMoney(undefined))} />;
  }
  if (money === "reports") {
    return <Reports base={base} onBack={leave(() => setMoney(undefined))} />;
  }
  if (renewals) {
    return <Renewals base={base} onOpen={setSelected} onBack={leave(() => setRenewals(false))} />;
  }
  return (
    <List
      onRenewals={() => setRenewals(true)}
      onDues={can.has("billing:read") ? () => setMoney("dues") : undefined}
      onReports={can.has("billing:admin") ? () => setMoney("reports") : undefined}
      base={base}
      branches={branches.data ?? []}
      onOpen={setSelected}
      onAdd={can.has("member:manage") ? () => setAdding(true) : undefined}
    />
  );
}

function List(props: {
  base: string;
  branches: Branch[];
  onOpen: (id: string) => void;
  onAdd?: () => void;
  onRenewals: () => void;
  onDues?: () => void;
  onReports?: () => void;
}) {
  const [filters, setFilters] = useState({ q: "", status: "", branch_id: "", sort: "name" });
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
  const { data, error } = useResource<{ items: Member[]; total: number }>(
    `${props.base}/members?${query}`,
  );

  const change = (key: keyof typeof filters, value: string) => {
    setFilters({ ...filters, [key]: value });
    setPage(1);
  };
  const search = submit((form) => change("q", String(form.get("q"))));
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));

  return (
    <Section title="Members">
      <div className="actions">
        {props.onAdd && (
          <button className="button primary" onClick={props.onAdd}>
            Register member
          </button>
        )}
        <button onClick={props.onRenewals}>Renewals</button>
        {props.onDues && <button onClick={props.onDues}>Dues</button>}
        {props.onReports && <button onClick={props.onReports}>Financial report</button>}
      </div>
      <div className="toolbar">
      <form onSubmit={search}>
        <label>
          Name, phone, email or number <input name="q" maxLength={100} />
        </label>
        <button>Search</button>
      </form>
      <label>
        Status{" "}
        <select value={filters.status} onChange={(e) => change("status", e.target.value)}>
          <option value="">all except archived</option>
          {STATUSES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      {props.branches.length > 1 ? (
        <label>
          Home branch{" "}
          <select value={filters.branch_id} onChange={(e) => change("branch_id", e.target.value)}>
            <option value="">all</option>
            {props.branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <BranchPicker label="Home branch" branches={props.branches} value="" onChange={() => {}} />
      )}
      <label>
        Sort by{" "}
        <select value={filters.sort} onChange={(e) => change("sort", e.target.value)}>
          <option value="name">name</option>
          <option value="number">number</option>
          <option value="joined">joining date</option>
        </select>
      </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {data && <p>{data.total} members</p>}
      {!data && !error && <Loading label="Loading members" />}
      {!!data?.items.length && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Number</th>
                <th>Name</th>
                <th>Phone</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((m) => (
                <tr key={m.id}>
                  <td>
                    <button className="link" onClick={() => props.onOpen(m.id)}>
                      {m.code}
                    </button>
                  </td>
                  <td>{m.full_name}</td>
                  <td>{m.phone}</td>
                  <td>
                    <Chip tone={TONE[m.status]}>{m.status}</Chip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data?.total === 0 && <p className="empty">No member matches. Change the search or filters.</p>}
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

/** Empty fields are sent as null, which clears optional values. */
function profileValues(form: FormData) {
  return Object.fromEntries(
    FIELDS.map(([name]) => [name, String(form.get(name)).trim() || null]),
  ) as Record<string, unknown>;
}

function Fields({ values, disabled }: { values?: Member; disabled?: boolean }) {
  return (
    <>
      {FIELDS.map(([name, label, type]) => (
        <label key={name}>
          {label}{" "}
          <input
            name={name}
            type={type ?? "text"}
            defaultValue={values?.[name] ?? ""}
            required={REQUIRED.includes(name)}
            disabled={disabled}
          />
        </label>
      ))}
    </>
  );
}

function Register(props: {
  base: string;
  branches: Branch[];
  onDone: (id: string) => void;
}) {
  const [error, setError] = useState("");
  const [duplicate, setDuplicate] = useState<Record<string, unknown> | null>(null);

  async function create(body: Record<string, unknown>) {
    setError("");
    setDuplicate(null);
    try {
      const member = await send<Member>("POST", `${props.base}/members`, body);
      props.onDone(member.id);
    } catch (caught) {
      setError((caught as Error).message);
      // A likely duplicate can be overridden; a repeated phone or email cannot.
      if (caught instanceof ApiError && caught.code === "possible_duplicate") setDuplicate(body);
    }
  }

  const save = submit((form) => {
    void create({
      ...profileValues(form),
      home_branch_id: form.get("home_branch_id"),
      status: form.get("status"),
    });
  });

  return (
    <Section title="Register member">
      <button onClick={() => props.onDone("")}>Cancel</button>
      {props.branches.length === 0 && <p>Add an active branch in Settings first.</p>}
      <form className="form-grid" onSubmit={save}>
        <HomeBranch branches={props.branches} />
        <label>
          Start as{" "}
          <select name="status" defaultValue="active">
            <option>active</option>
            <option>prospect</option>
          </select>
        </label>
        <Fields />
        <button disabled={!props.branches.length}>Register</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {duplicate && (
        <button onClick={() => void create({ ...duplicate, confirm_possible_duplicate: true })}>
          Register anyway
        </button>
      )}
    </Section>
  );
}

/** A member's branch: chosen when there is more than one, otherwise simply shown and sent. */
function HomeBranch(props: { branches: Branch[]; value?: string; disabled?: boolean }) {
  if (props.branches.length > 1) {
    return (
      <label>
        Home branch{" "}
        <select
          key={props.branches.length}
          name="home_branch_id"
          defaultValue={props.value}
          disabled={props.disabled}
          required
        >
          {props.branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <>
      <input
        type="hidden"
        name="home_branch_id"
        value={props.value ?? props.branches[0]?.id ?? ""}
        disabled={props.disabled}
      />
      <BranchPicker label="Home branch" branches={props.branches} value="" onChange={() => {}} />
    </>
  );
}

function Profile(props: {
  base: string;
  id: string;
  branches: Branch[];
  can: Can;
  onBack: () => void;
}) {
  const path = `${props.base}/members/${props.id}`;
  const member = useResource<Member>(path);
  // Bumped after every change, so the history reloads too.
  const [version, setVersion] = useState(0);
  const [reason, setReason] = useState("");
  const { run, note } = useAction();
  const manage = props.can.has("member:manage");
  const senior = props.can.has("member:admin");
  const data = member.data;

  if (!data) return <p>{member.error || "Loading member…"}</p>;

  const changed = async () => {
    await member.reload();
    setVersion((v) => v + 1);
  };

  const save = submit((form) => {
    const body = { ...profileValues(form), home_branch_id: form.get("home_branch_id") };
    void run(async () => {
      await send("PATCH", path, body);
      await changed();
    });
  });

  const offered = NEXT[data.status].filter(
    (to) => senior || !["suspended", "archived"].some((s) => s === to || s === data.status),
  );
  const editable = manage && data.status !== "archived";
  const can = props.can;
  const touched = () => setVersion((v) => v + 1);

  const tabs: Tab[] = [
    {
      id: "overview",
      label: "Overview",
      content: () => (
        <>
          {statusActions()}
          <Panel>
            <MemberTrainer
              base={props.base}
              path={path}
              branchId={data.home_branch_id}
              can={can}
              onChange={() => void changed()}
            />
          </Panel>
          <Panel>
            <PortalAccess path={path} email={data.email} editable={editable} onChange={touched} />
            <ReminderChoice path={path} editable={editable} />
          </Panel>
        </>
      ),
    },
    {
      id: "membership",
      label: "Membership",
      content: () => (
        <>
          <Panel>
            <Memberships
              base={props.base}
              path={path}
              branches={props.branches}
              can={can}
              onChange={() => void changed()}
            />
          </Panel>
        </>
      ),
    },
    ...(can.has("billing:read")
      ? [
          {
            id: "billing",
            label: "Billing",
            content: () => (
              <Panel>
                <MemberBilling
                  base={props.base}
                  path={path}
                  can={can}
                  version={version}
                  onChange={() => void changed()}
                />
              </Panel>
            ),
          },
        ]
      : []),
    ...(can.has("attendance:read") || can.has("class:read") || can.has("workout:manage")
      ? [
          {
            id: "activity",
            label: "Visits and classes",
            content: () => (
              <>
                {can.has("attendance:read") && (
                  <Panel>
                    <MemberVisits path={path} />
                  </Panel>
                )}
                {can.has("class:read") && (
                  <Panel>
                    <MemberBookings path={path} />
                  </Panel>
                )}
                {can.has("workout:manage") && (
                  <Panel>
                    <WorkoutsToggle base={props.base} memberId={props.id} />
                  </Panel>
                )}
              </>
            ),
          },
        ]
      : []),
    {
      id: "profile",
      label: "Profile and documents",
      content: () => (
        <>
          <Section title="Profile">
            <form className="form-grid" onSubmit={save}>
              <HomeBranch
                branches={props.branches}
                value={data.home_branch_id}
                disabled={!editable}
              />
              <Fields values={data} disabled={!editable} />
              {editable && <button>Save member</button>}
            </form>
          </Section>
          <div className="columns">
            <Panel>
              <Photo path={path} editable={editable} onChange={touched} />
            </Panel>
            {manage && (
              <Panel>
                <Documents
                  base={props.base}
                  path={path}
                  editable={editable}
                  senior={senior}
                  onChange={touched}
                />
              </Panel>
            )}
          </div>
        </>
      ),
    },
    {
      id: "history",
      label: "History",
      content: () => (
        <Panel>
          <History key={version} path={path} />
        </Panel>
      ),
    },
  ];

  return (
    <>
      <button onClick={props.onBack}>Back to list</button>
      <Section title={`${data.code} ${data.full_name}`}>
        <div className="hero">
          <span className="avatar" aria-hidden="true">
            {initials(data.full_name)}
          </span>
          <dl>
            <div>
              <dt>Status</dt>
              <dd>
                <Chip tone={TONE[data.status]}>{data.status}</Chip>
              </dd>
            </div>
            <div>
              <dt>Phone</dt>
              <dd>{data.phone}</dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd>{data.email ?? "Not given"}</dd>
            </div>
            <div>
              <dt>Home branch</dt>
              <dd>{props.branches.find((b) => b.id === data.home_branch_id)?.name ?? "-"}</dd>
            </div>
            <div>
              <dt>Joined</dt>
              <dd>{data.joined_on}</dd>
            </div>
          </dl>
        </div>
        {note}
      </Section>
      <Tabs label="Member" tabs={tabs} />
    </>
  );

  function statusActions() {
    return (
      manage && offered.length > 0 && (
        <Section title="Status">
          <div className="toolbar">
          <label>
            Reason (required to suspend){" "}
            <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          {offered.map((to) => (
            <button
              key={to}
              onClick={() =>
                void run(async () => {
                  await send("POST", `${path}/status`, { status: to, reason: reason || null });
                  setReason("");
                  await changed();
                })
              }
            >
              Set {to}
            </button>
          ))}
          </div>
        </Section>
      )
    );
  }
}

function Panel({ children }: { children: ReactNode }) {
  return <div className="panel">{children}</div>;
}

const PORTAL_STATE: Record<string, string> = {
  none: "Not invited to the member portal.",
  invited: "Invited. Waiting for them to choose a password.",
  active: "Can sign in to the member portal.",
  inactive: "Portal access has been removed.",
};

/** Lets a member sign in to see their own membership, payments, visits and classes. */
function PortalAccess(props: { path: string; email: string | null; editable: boolean; onChange: () => void }) {
  const access = useResource<{ status: string }>(`${props.path}/portal`);
  const { run, note } = useAction();
  const status = access.data?.status;
  if (!status) return null;
  const act = (what: "invite" | "revoke", done: string) =>
    void run(async () => {
      await send("POST", `${props.path}/portal/${what}`);
      await access.reload();
      props.onChange();
    }, done);

  return (
    <div>
      <h3>Member portal</h3>
      <p>{PORTAL_STATE[status]}</p>
      {props.editable && status !== "active" && (
        <button
          type="button"
          disabled={!props.email}
          onClick={() => act("invite", "Invitation sent.")}
        >
          {status === "invited" ? "Send the invitation again" : "Invite to the portal"}
        </button>
      )}
      {props.editable && status !== "none" && status !== "inactive" && (
        <button type="button" onClick={() => act("revoke", "Portal access removed.")}>
          Remove access
        </button>
      )}
      {props.editable && !props.email && status !== "active" && (
        <p>Add an email address to the profile first.</p>
      )}
      {note}
    </div>
  );
}

function Photo(props: { path: string; editable: boolean; onChange: () => void }) {
  const [stamp, setStamp] = useState(0);
  const [missing, setMissing] = useState(false);
  const { run, note } = useAction();

  const after = async (change: Promise<unknown>) => {
    await change;
    setStamp((s) => s + 1);
    setMissing(false);
    props.onChange();
  };

  return (
    <div>
      <h3>Photo</h3>
      {missing ? (
        <p>No photo.</p>
      ) : (
        <img
          alt="Member"
          width={120}
          src={`/api/v1${props.path}/photo?v=${stamp}`}
          onError={() => setMissing(true)}
        />
      )}
      {props.editable && (
        <>
          <label>
            Upload photo (PNG, JPEG or WebP, up to 1 MB){" "}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void run(() => after(upload("PUT", `${props.path}/photo`, file)));
              }}
            />
          </label>
          {!missing && (
            <button onClick={() => void run(() => after(send("DELETE", `${props.path}/photo`)))}>
              Remove photo
            </button>
          )}
        </>
      )}
      {note}
    </div>
  );
}

function Documents(props: {
  base: string;
  path: string;
  editable: boolean;
  senior: boolean;
  onChange: () => void;
}) {
  const documents = useResource<Document[]>(`${props.path}/documents`);
  const types = useResource<{ id: string; label: string }[]>(
    `${props.base}/lookups?category=document_type`,
  );
  const { run, note } = useAction();

  const after = async (change: Promise<unknown>) => {
    await change;
    await documents.reload();
    props.onChange();
  };

  const add = submit((form, element) => {
    const file = form.get("file") as File;
    const query = new URLSearchParams({
      document_type_id: String(form.get("type")),
      name: file.name.slice(-200),
    });
    void run(async () => {
      await after(upload("POST", `${props.path}/documents?${query}`, file));
      element.reset();
    });
  });

  return (
    <div>
      <h3>Documents</h3>
      <ul>
        {documents.data?.map((d) => (
          <li key={d.id}>
            <a href={`/api/v1${props.path}/documents/${d.id}`}>{d.name}</a> (
            {Math.ceil(d.size_bytes / 1024)} KB){" "}
            {props.senior && props.editable && (
              <button
                onClick={() =>
                  void run(() => after(send("DELETE", `${props.path}/documents/${d.id}`)))
                }
              >
                Delete
              </button>
            )}
          </li>
        ))}
      </ul>
      {props.editable && (
        <form onSubmit={add}>
          <label>
            Type{" "}
            <select name="type" required>
              {types.data?.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            File (PDF or image, up to 5 MB){" "}
            <input name="file" type="file" required accept="application/pdf,image/*" />
          </label>
          <button>Add document</button>
        </form>
      )}
      {note}
    </div>
  );
}

function History({ path }: { path: string }) {
  const { data } = useResource<{ items: Event[]; total: number }>(`${path}/history`);
  return (
    <div>
      <h3>History</h3>
      <ul>
        {data?.items.map((e, i) => (
          <li key={i}>
            {new Date(e.occurred_at).toLocaleString()} — {e.event.replaceAll("_", " ")}
            {e.to_status && `: ${e.from_status ? `${e.from_status} → ` : ""}${e.to_status}`}
            {e.changed_fields.length > 0 &&
              ` (${e.changed_fields.join(", ").replaceAll("_", " ")})`}
            {e.detail && ` (${e.detail})`}
            {e.reason && ` — “${e.reason}”`} by {e.actor_name}
          </li>
        ))}
      </ul>
      {data && data.total > data.items.length && <p>Showing the latest {data.items.length}.</p>}
    </div>
  );
}

/** A member may ask for no reminder emails. */
function ReminderChoice({ path, editable }: { path: string; editable: boolean }) {
  const { data, reload } = useResource<{ enabled: boolean; has_email: boolean }>(
    `${path}/reminders`,
  );
  const { run, note } = useAction();
  if (!data) return null;
  return (
    <div>
      <label>
        <input
          type="checkbox"
          checked={data.enabled}
          disabled={!editable}
          onChange={(e) => {
            const enabled = e.target.checked;
            void run(async () => {
              await send("PUT", `${path}/reminders`, { enabled });
              await reload();
            });
          }}
        />{" "}
        Email reminders{!data.has_email && " (no email address on file)"}
      </label>
      {note}
    </div>
  );
}

/** Workouts and measurements are long and personal, so they open on request. */
function WorkoutsToggle({ base, memberId }: { base: string; memberId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <h3>Workouts</h3>
      <button onClick={() => setOpen(!open)}>
        {open ? "Hide workouts" : "Show workouts and measurements"}
      </button>
      {open && <MemberWorkouts base={base} memberId={memberId} />}
    </div>
  );
}
