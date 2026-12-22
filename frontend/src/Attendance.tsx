import { useRef, useState } from "react";
import { send } from "./api";
import { Pages } from "./Billing";
import { day } from "./branch";
import { Bars } from "./charts";
import { initials } from "./icons";
import { BranchPicker, Chip, Section, submit, Tabs, useResource, type Can } from "./ui";

interface Branch {
  id: string;
  name: string;
  status: string;
}
interface Visit {
  id: string;
  member_code: string;
  full_name: string;
  branch_name: string;
  visit_date: string;
  in_time: string;
  out_time: string | null;
  duration_minutes: number | null;
  source?: string;
  override_reason: string | null;
  cancel_reason: string | null;
}
interface Candidate {
  member_id: string;
  member_code: string;
  full_name: string;
  status: string;
  home_branch: string;
  allowed: boolean;
  reason: string;
  may_override: boolean;
}
interface Summary {
  date: string;
  visits: number;
  members: number;
  not_checked_out: number;
  by_branch: { branch: string; visits: number }[];
  by_hour: { hour: number; visits: number }[];
  last_7_days: { date: string; visits: number }[];
}
type Act = (visit: Visit, action: "check-out" | "cancel", reason?: string) => void;
type VisitPage = { items: Visit[]; total: number };

export function Attendance({ gymId, can }: { gymId: string; can: Can }) {
  const base = `/tenants/${gymId}`;
  const branches = useResource<Branch[]>(`${base}/branches`);
  const [chosen, setChosen] = useState("");
  const open = branches.data?.filter((b) => b.status === "active") ?? [];
  const branchId = chosen || (open[0]?.id ?? "");

  return (
    <div>
      {branches.error && <p role="alert">{branches.error}</p>}
      <div className="toolbar">
        <BranchPicker branches={branches.data ? open : undefined} value={branchId} onChange={setChosen} />
      </div>
      {branches.data && !open.length && <p className="empty">Add a branch under Settings first.</p>}
      {branchId && <Floor key={branchId} base={base} branchId={branchId} can={can} />}
    </div>
  );
}

/** One branch: the desk, how the day is going, and who came. */
function Floor({ base, branchId, can }: { base: string; branchId: string; can: Can }) {
  const summary = useResource<Summary>(`${base}/attendance/summary?branch_id=${branchId}`);
  const [version, setVersion] = useState(0);
  const data = summary.data;
  const record = can.has("attendance:record");
  const changed = () => {
    setVersion((v) => v + 1);
    void summary.reload();
  };

  return (
    <>
      {summary.error && <p role="alert">{summary.error}</p>}
      {data && (
        <dl className="heroes small">
          <Figure label="Visits today" value={data.visits} />
          <Figure label="Members today" value={data.members} tone="emerald" />
          <Figure label="Not checked out" value={data.not_checked_out} tone="amber" />
        </dl>
      )}
      {record && <Desk base={base} branchId={branchId} onChange={changed} />}
      {data && (
        <div className="columns">
          <Section title="Arrivals by hour today" icon="clock">
            {data.by_hour.length ? (
              <Bars
                caption="Check-ins by hour today"
                format={String}
                points={data.by_hour.map((h) => ({
                  key: String(h.hour),
                  label: `${String(h.hour).padStart(2, "0")}h`,
                  value: h.visits,
                }))}
              />
            ) : (
              <p className="empty">Nobody has checked in yet today.</p>
            )}
          </Section>
          <Section title="Last 7 days" icon="trend" tone="emerald">
            {data.last_7_days.length ? (
              <Bars
                caption="Visits per day, last 7 days"
                format={String}
                points={data.last_7_days.map((d) => ({
                  key: d.date,
                  label: day(d.date, { weekday: "short" }),
                  value: d.visits,
                }))}
              />
            ) : (
              <p className="empty">No visits this week.</p>
            )}
          </Section>
        </div>
      )}
      <Tabs
        label="Visits"
        tabs={[
          {
            id: "today",
            label: "Today's visits",
            content: () =>
              data && (
                <TodayList
                  key={version}
                  base={base}
                  branchId={branchId}
                  date={data.date}
                  editable={record}
                  onChange={summary.reload}
                />
              ),
          },
          {
            id: "history",
            label: "Attendance history",
            content: () => <History base={base} branchId={branchId} />,
          },
        ]}
      />
    </>
  );
}

function Figure(props: { label: string; value: number; tone?: "emerald" | "amber" }) {
  return (
    <div className={props.tone ? `stat ${props.tone}` : "stat"}>
      <dt>{props.label}</dt>
      <dd>{props.value}</dd>
    </div>
  );
}

function Desk(props: { base: string; branchId: string; onChange: () => void }) {
  const [search, setSearch] = useState({ q: "", round: 0 });
  const [message, setMessage] = useState("");
  const input = useRef<HTMLInputElement>(null);

  const find = submit((form) => {
    setMessage("");
    setSearch({ q: String(form.get("q")).trim(), round: search.round + 1 });
  });

  const checkIn = async (member: Candidate, reason?: string) => {
    setMessage("");
    try {
      const result = await send<{ visit: Visit; duplicate: boolean }>(
        "POST",
        `${props.base}/branches/${props.branchId}/check-ins`,
        { member_id: member.member_id, override_reason: reason ?? null },
      );
      const { visit, duplicate } = result;
      setMessage(
        duplicate
          ? `${visit.full_name} was already checked in at ${visit.in_time}.`
          : `${visit.full_name} checked in at ${visit.in_time}.`,
      );
      setSearch({ q: "", round: search.round });
      // Ready for the next person at the desk.
      if (input.current) {
        input.current.value = "";
        input.current.focus();
      }
      props.onChange();
    } catch (caught) {
      setMessage((caught as Error).message);
    }
  };

  return (
    <Section title="Check in" icon="checkin">
      <form className="toolbar search" onSubmit={find}>
        <label>
          Name, phone or member number <input ref={input} name="q" minLength={2} maxLength={100} required />
        </label>
        <button>Find</button>
      </form>
      <p>Members of other branches: enter the full member number or phone number.</p>
      {message && <p role="alert">{message}</p>}
      {search.q && (
        <Candidates
          key={`${search.round} ${search.q}`}
          path={`${props.base}/branches/${props.branchId}/check-in-candidates`}
          q={search.q}
          onCheckIn={(member, reason) => void checkIn(member, reason)}
        />
      )}
    </Section>
  );
}

function Candidates(props: {
  path: string;
  q: string;
  onCheckIn: (member: Candidate, reason?: string) => void;
}) {
  const found = useResource<Candidate[]>(`${props.path}?${new URLSearchParams({ q: props.q })}`);

  return (
    <>
      {found.error && <p role="alert">{found.error}</p>}
      {found.data?.length === 0 && <p>Nobody found.</p>}
      <ul className="rows">
        {found.data?.map((m) => (
          <Found key={m.member_id} member={m} onCheckIn={props.onCheckIn} />
        ))}
      </ul>
    </>
  );
}

function Found(props: {
  member: Candidate;
  onCheckIn: (member: Candidate, reason?: string) => void;
}) {
  const m = props.member;
  const [reason, setReason] = useState("");

  return (
    <li>
      <span className="avatar" aria-hidden="true">
        {initials(m.full_name)}
      </span>
      <span className="grow">
        <strong>{m.full_name}</strong>
        <small>
          {m.member_code}, {m.home_branch}, {m.status}. {m.reason}
        </small>
      </span>
      <Chip tone={m.allowed ? "good" : "bad"}>{m.allowed ? "Allowed" : "Not allowed"}</Chip>
      {m.allowed && (
        <button className="button primary" onClick={() => props.onCheckIn(m)}>
          Check in
        </button>
      )}
      {m.may_override && (
        <span className="wide actions">
          <label>
            Reason to admit anyway{" "}
            <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button disabled={!reason.trim()} onClick={() => props.onCheckIn(m, reason)}>
            Admit anyway
          </button>
        </span>
      )}
    </li>
  );
}

function useActions(base: string, reload: () => Promise<void>) {
  const [message, setMessage] = useState("");
  const act: Act = (visit, action, reason) => {
    setMessage("");
    void send("POST", `${base}/visits/${visit.id}/${action}`, reason ? { reason } : undefined)
      .then(reload)
      .catch((caught: Error) => setMessage(caught.message));
  };
  return { act, note: message && <p role="alert">{message}</p> };
}

export function VisitList(props: { visits: Visit[]; act?: Act }) {
  return (
    <ul className="rows">
      {props.visits.map((v) => (
        <VisitRow key={v.id} visit={v} act={props.act} />
      ))}
    </ul>
  );
}

function VisitRow({ visit: v, act }: { visit: Visit; act?: Act }) {
  const [reason, setReason] = useState("");

  return (
    <li>
      <span className="avatar" aria-hidden="true">
        {initials(v.full_name)}
      </span>
      <span className="grow">
        <strong>{v.full_name}</strong>
        <small>
          {v.member_code}, {v.branch_name}. {day(v.visit_date, { day: "numeric", month: "short" })},{" "}
          {v.in_time}
          {v.out_time && ` to ${v.out_time} (${v.duration_minutes} min)`}
          {v.source === "nfc" && ". Tapped in with their phone"}
          {v.source === "qr" && ". Scanned the QR code with their phone"}
          {v.override_reason && `. Admitted: ${v.override_reason}`}
          {v.cancel_reason && `. Cancelled: ${v.cancel_reason}`}
        </small>
      </span>
      {v.cancel_reason ? (
        <Chip tone="bad">Cancelled</Chip>
      ) : v.out_time ? (
        <Chip>Left</Chip>
      ) : (
        <Chip tone="good">Checked in</Chip>
      )}
      {act && !v.cancel_reason && (
        <>
          {!v.out_time && <button onClick={() => act(v, "check-out")}>Check out</button>}
          <details>
            <summary>Mistake?</summary>
            <label>
              What went wrong{" "}
              <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
            </label>
            <button disabled={!reason.trim()} onClick={() => act(v, "cancel", reason)}>
              Cancel check-in
            </button>
          </details>
        </>
      )}
    </li>
  );
}

function TodayList(props: {
  base: string;
  branchId: string;
  date: string;
  editable: boolean;
  onChange: () => Promise<void>;
}) {
  const [page, setPage] = useState(1);
  const query = `branch_id=${props.branchId}&first=${props.date}&last=${props.date}&page=${page}`;
  const list = useResource<VisitPage>(`${props.base}/visits?${query}`);
  const { act, note } = useActions(props.base, async () => {
    await list.reload();
    await props.onChange();
  });

  return (
    <>
      {note}
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.total === 0 && <p className="empty">No visits yet today.</p>}
      <VisitList visits={list.data?.items ?? []} act={props.editable ? act : undefined} />
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
    </>
  );
}

function History(props: { base: string; branchId: string }) {
  const [period, setPeriod] = useState({ first: "", last: "" });
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ branch_id: props.branchId, page: String(page) });
  for (const [key, value] of Object.entries(period)) if (value) query.set(key, value);
  const list = useResource<VisitPage>(`${props.base}/visits?${query}`);
  const change = (key: "first" | "last", value: string) => {
    setPeriod({ ...period, [key]: value });
    setPage(1);
  };

  return (
    <Section title="Attendance history" icon="clock">
      <div className="toolbar">
        <label>
          From{" "}
          <input type="date" value={period.first} onChange={(e) => change("first", e.target.value)} />
        </label>
        <label>
          To <input type="date" value={period.last} onChange={(e) => change("last", e.target.value)} />
        </label>
      </div>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data && <p>{list.data.total} check-ins</p>}
      <VisitList visits={list.data?.items ?? []} />
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
    </Section>
  );
}

export function MemberVisits({ path }: { path: string }) {
  const [page, setPage] = useState(1);
  const list = useResource<VisitPage>(`${path}/visits?page=${page}`);

  return (
    <div>
      <h3>Visits</h3>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data?.total === 0 && <p>No visits yet.</p>}
      <VisitList visits={list.data?.items ?? []} />
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
    </div>
  );
}
