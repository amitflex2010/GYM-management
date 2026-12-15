import { useEffect, useRef } from "react";
import { BranchPage, counted, day, Stat, type Here, type Paged } from "./branch";
import type { Access } from "./Portal";
import { href } from "./route";
import { Chip, Loading, Section, useResource } from "./ui";

interface Hours {
  source: string;
  is_closed: boolean;
  holiday_name: string | null;
  intervals: { opens: string; closes: string }[];
}
interface Visits {
  visits: number;
  members: number;
  not_checked_out: number;
  by_hour: { hour: number; visits: number }[];
}
interface ClassSession {
  id: string;
  name: string;
  branch_id: string;
  trainer_name: string;
  date: string;
  starts: string;
  ends: string;
  capacity: number;
  booked: number;
  status: string;
}
interface Renewal {
  member_id: string;
  full_name: string;
  plan_name: string;
  end_date: string;
}
interface Due {
  member_id: string;
  full_name: string;
  due: string;
  since: string;
}

const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
const clock = (value: number) =>
  `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`;
const daysFrom = (from: string, to: string) =>
  Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);

/** The work of the day: what is on, who is in, and who to speak to. */
export function Today({ gymId, access }: { gymId: string; access: Access }) {
  return (
    <BranchPage
      gymId={gymId}
      name="Today"
      settings={href(gymId, "settings")}
      canAddBranch={access.has("branch:manage")}
      title={({ now }) => day(now.date, { weekday: "long", day: "numeric", month: "long" })}
      subtitle={({ branchName, now }) => `${branchName}, ${now.time}`}
      actions={
        <>
          {access.has("attendance:record") && (
            <a className="button primary" href={href(gymId, "checkin")}>
              Check someone in
            </a>
          )}
          {access.has("member:manage") && (
            <a className="button" href={href(gymId, "members")}>
              Find or register a member
            </a>
          )}
        </>
      }
    >
      {(here) => <Board gymId={gymId} access={access} here={here} />}
    </BranchPage>
  );
}

/** Everything about one branch. Only what the person may read is ever asked for. */
function Board({ gymId, access, here }: { gymId: string; access: Access; here: Here }) {
  const { branchId, now, amount } = here;
  const base = `/tenants/${gymId}`;
  const may = access.has;
  // An empty path asks for nothing, so nothing unauthorized is ever requested.
  const hours = useResource<Hours>(`${base}/branches/${branchId}/hours`);
  const visits = useResource<Visits>(
    may("attendance:read") ? `${base}/attendance/summary?branch_id=${branchId}` : "",
  );
  const timetable = useResource<ClassSession[]>(
    may("class:read")
      ? `${base}/branches/${branchId}/class-sessions?days=1`
      : access.isTrainer
        ? `${base}/my/classes`
        : "",
  );
  const classes = timetable.data?.filter(
    (c) => c.branch_id === branchId && c.date === now.date && c.status === "scheduled",
  );
  const readsMembers = may("member:read");
  const renewals = useResource<Paged<Renewal>>(
    readsMembers ? `${base}/renewals?branch_id=${branchId}&page_size=5` : "",
  );
  const lapsed = useResource<Paged<Renewal>>(
    readsMembers ? `${base}/renewals?view=overdue&branch_id=${branchId}&page_size=1` : "",
  );
  const dues = useResource<Paged<Due>>(
    may("billing:read") ? `${base}/billing/dues?branch_id=${branchId}&page_size=5` : "",
  );
  const failed = [hours, visits, timetable, renewals, lapsed, dues].find((r) => r.error);
  const booked = classes?.reduce((sum, c) => sum + c.booked, 0) ?? 0;

  return (
    <>
      {failed && <p role="alert">{failed.error}</p>}

      <dl className="heroes small">
        {visits.data && (
          <>
            <Stat name="Visits today" icon="checkin" value={visits.data.visits}>
              {counted(visits.data.members, "member")}
            </Stat>
            <Stat name="Not checked out" icon="clock" value={visits.data.not_checked_out}>
              of today's visits
            </Stat>
          </>
        )}
        {classes && (
          <Stat name="Classes today" icon="classes" value={classes.length}>
            {counted(booked, "place")} booked
          </Stat>
        )}
        {lapsed.data && (
          <Stat name="Lapsed, not renewed" icon="renewals" tone="amber" value={lapsed.data.total}>
            <a href={href(gymId, "renewals")}>Open renewals</a>
          </Stat>
        )}
      </dl>

      <Section title="Today's schedule" icon="clock">
        {hours.data ? (
          <DayRail
            gymId={gymId}
            hours={hours.data}
            classes={classes ?? []}
            byHour={may("attendance:read") ? (visits.data?.by_hour ?? []) : undefined}
            canSetHours={may("branch:configure")}
            time={now.time}
          />
        ) : (
          !hours.error && <Loading label="Loading opening hours" />
        )}
      </Section>

      <div className="columns">
        {readsMembers && (
          <Section title="Memberships ending soon" icon="renewals" tone="amber">
            {!renewals.data ? (
              !renewals.error && <Loading label="Loading renewals" />
            ) : !renewals.data.items.length ? (
              <p className="empty">No memberships are about to end.</p>
            ) : (
              <ul>
                {renewals.data.items.map((r) => {
                  const left = daysFrom(now.date, r.end_date);
                  return (
                    <li key={r.member_id} className="row">
                      <span>
                        <a href={href(gymId, "members", r.member_id)}>{r.full_name}</a>
                        <small>{r.plan_name}</small>
                      </span>
                      <Chip tone={left <= 1 ? "bad" : "warn"}>
                        {left <= 0 ? "Ends today" : left === 1 ? "Ends tomorrow" : `${left} days left`}
                      </Chip>
                    </li>
                  );
                })}
              </ul>
            )}
          </Section>
        )}
        {may("billing:read") && (
          <Section title="Largest unpaid balances" icon="dues" tone="amber">
            {!dues.data ? (
              !dues.error && <Loading label="Loading dues" />
            ) : !dues.data.items.length ? (
              <p className="empty">Nothing is unpaid. All accounts are settled.</p>
            ) : (
              <ul>
                {dues.data.items.map((d) => (
                  <li key={d.member_id} className="row">
                    <span>
                      <a href={href(gymId, "members", d.member_id)}>{d.full_name}</a>
                      <small>since {day(d.since, { day: "numeric", month: "short" })}</small>
                    </span>
                    <strong>{amount(d.due)}</strong>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        )}
      </div>
    </>
  );
}

/** The branch's day on one line: when it is open, what is on, when people came, and now. */
function DayRail(props: {
  gymId: string;
  hours: Hours;
  classes: ClassSession[];
  byHour?: { hour: number; visits: number }[]; // absent for those who may not see visits
  canSetHours: boolean;
  time: string;
}) {
  const byHour = props.byHour ?? [];
  const open = props.hours.intervals.map((i) => [minutes(i.opens), minutes(i.closes) || 1440]);
  const times = [
    ...open.flat(),
    ...props.classes.flatMap((c) => [minutes(c.starts), minutes(c.ends) || 1440]),
    ...byHour.flatMap((h) => [h.hour * 60, h.hour * 60 + 60]),
  ];
  const from = times.length ? Math.floor(Math.min(...times) / 60) * 60 : 6 * 60;
  const to = times.length ? Math.ceil(Math.max(...times) / 60) * 60 : 22 * 60;
  const span = to - from;
  const left = (value: number) => `${((value - from) / span) * 100}%`;
  const width = (length: number) => `${(length / span) * 100}%`;
  const step = span > 12 * 60 ? 120 : 60;
  const ticks = Array.from({ length: Math.floor(span / step) + 1 }, (_, i) => from + i * step);

  // Classes that overlap go on their own lines.
  const lanes: number[] = [];
  const placed = [...props.classes]
    .sort((a, b) => minutes(a.starts) - minutes(b.starts))
    .map((c) => {
      const starts = minutes(c.starts);
      const ends = minutes(c.ends) || 1440;
      let lane = lanes.findIndex((busyUntil) => busyUntil <= starts);
      if (lane < 0) lane = lanes.length;
      lanes[lane] = ends;
      return { ...c, lane, starts_at: starts, length: ends - starts };
    });

  const peak = Math.max(1, ...byHour.map((h) => h.visits));
  const now = minutes(props.time);
  // On a narrow screen the line scrolls, so it opens around the present time.
  const scroller = useRef<HTMLDivElement>(null);
  const passed = (now - from) / span;
  useEffect(() => {
    const box = scroller.current;
    if (box) box.scrollLeft = passed * box.scrollWidth - box.clientWidth / 2;
  }, [passed]);
  const { source, is_closed, holiday_name, intervals } = props.hours;
  const state =
    source === "not_configured"
      ? `Opening hours are not set.${props.canSetHours ? " Add them under Settings." : ""}`
      : is_closed
        ? `Closed today${holiday_name ? ` for ${holiday_name}` : ""}`
        : `Open ${intervals.map((i) => `${i.opens} to ${i.closes}`).join(" and ")}`;

  return (
    <>
      <div className="rail-scroll" ref={scroller}>
        <div className="rail">
          <div className="rail-hours" aria-hidden="true">
            {ticks.map((t) => (
              <span key={t} style={{ left: left(t) }}>
                {clock(t)}
              </span>
            ))}
          </div>
          <div className="rail-track">
            {open.map(([start, end]) => (
              <div
                key={start}
                className="rail-open"
                style={{ left: left(start), width: width(end - start) }}
              />
            ))}
            <div className="rail-classes" style={{ height: `${Math.max(1, lanes.length) * 3}rem` }}>
              {placed.map((c) => (
                <a
                  key={c.id}
                  href={href(props.gymId, "classes")}
                  className="rail-class"
                  title={`${c.name}, ${c.starts} to ${c.ends}, ${c.trainer_name}, ${c.booked} of ${c.capacity} booked`}
                  style={{
                    left: left(c.starts_at),
                    width: width(c.length),
                    top: `${c.lane * 3 + 0.15}rem`,
                  }}
                >
                  <strong>{c.name}</strong>
                  {c.booked}/{c.capacity}
                </a>
              ))}
            </div>
            <div className="rail-visits">
              {byHour.map((h) => (
                <div
                  key={h.hour}
                  className="rail-bar"
                  title={`${clock(h.hour * 60)}: ${counted(h.visits, "check-in")}`}
                  style={{ left: left(h.hour * 60), width: width(60) }}
                >
                  <i style={{ height: `${(h.visits / peak) * 75}%` }} />
                </div>
              ))}
            </div>
            {now >= from && now <= to && (
              <div className="rail-now" style={{ left: left(now) }} aria-hidden="true">
                <b>{props.time}</b>
              </div>
            )}
          </div>
        </div>
      </div>
      <div className="rail-caption">
        <span>{state}</span>
        <span>
          {props.classes.length ? "Blocks are classes. " : "No classes today. "}
          {props.byHour &&
            (byHour.length
              ? `Bars are check-ins by hour; the busiest had ${peak}.`
              : "No check-ins yet.")}
        </span>
      </div>
    </>
  );
}
