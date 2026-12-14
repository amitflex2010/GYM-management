import { useRef, useState } from "react";
import { send } from "./api";
import { Pages } from "./Billing";
import { Section, submit, useResource, type Can } from "./ui";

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
  const [version, setVersion] = useState(0);
  const open = branches.data?.filter((b) => b.status === "active") ?? [];
  const branchId = chosen || (open[0]?.id ?? "");

  return (
    <div>
      {branches.error && <p role="alert">{branches.error}</p>}
      <label>
        Branch{" "}
        <select value={branchId} onChange={(e) => setChosen(e.target.value)}>
          {open.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
      {branchId && (
        <>
          {can.has("attendance:record") && (
            <Desk
              key={branchId}
              base={base}
              branchId={branchId}
              onChange={() => setVersion((v) => v + 1)}
            />
          )}
          <Day key={`day ${branchId} ${version}`} base={base} branchId={branchId} can={can} />
          <History key={`all ${branchId} ${version}`} base={base} branchId={branchId} />
        </>
      )}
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
    <Section title="Check in">
      <form onSubmit={find}>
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
      <ul>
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
      {m.member_code} {m.full_name} ({m.status}, {m.home_branch}) —{" "}
      {m.allowed ? m.reason : <strong>Not allowed: {m.reason}</strong>}{" "}
      {m.allowed && <button onClick={() => props.onCheckIn(m)}>Check in</button>}
      {m.may_override && (
        <>
          <label>
            Reason to admit anyway{" "}
            <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button disabled={!reason.trim()} onClick={() => props.onCheckIn(m, reason)}>
            Admit anyway
          </button>
        </>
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
    <ul>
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
      {v.visit_date} {v.in_time}
      {v.out_time && `–${v.out_time} (${v.duration_minutes} min)`} — {v.member_code} {v.full_name},{" "}
      {v.branch_name}
      {v.override_reason && ` — admitted: “${v.override_reason}”`}
      {v.cancel_reason && ` — cancelled: “${v.cancel_reason}”`}
      {act && !v.cancel_reason && (
        <>
          {" "}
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

function Day(props: { base: string; branchId: string; can: Can }) {
  const summary = useResource<Summary>(
    `${props.base}/attendance/summary?branch_id=${props.branchId}`,
  );
  const data = summary.data;

  return (
    <Section title="Today">
      {summary.error && <p role="alert">{summary.error}</p>}
      {data && (
        <>
          <p>
            <strong>Visits on {data.date}: {data.visits}</strong>. Members: {data.members}. Without a
            check-out: {data.not_checked_out}.
          </p>
          {data.by_hour.length > 0 && (
            <p>
              By hour:{" "}
              {data.by_hour
                .map((h) => `${String(h.hour).padStart(2, "0")}:00 (${h.visits})`)
                .join(", ")}
            </p>
          )}
          <p>Last 7 days: {data.last_7_days.map((d) => d.visits).join(", ")}</p>
          <TodayList
            base={props.base}
            branchId={props.branchId}
            date={data.date}
            editable={props.can.has("attendance:record")}
            onChange={summary.reload}
          />
        </>
      )}
    </Section>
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
    <details>
      <summary>Attendance history</summary>
      <label>
        From{" "}
        <input type="date" value={period.first} onChange={(e) => change("first", e.target.value)} />
      </label>
      <label>
        To <input type="date" value={period.last} onChange={(e) => change("last", e.target.value)} />
      </label>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data && <p>{list.data.total} check-ins</p>}
      <VisitList visits={list.data?.items ?? []} />
      <Pages page={page} total={list.data?.total ?? 0} set={setPage} />
    </details>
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
