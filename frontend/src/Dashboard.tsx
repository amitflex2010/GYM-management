import { useEffect, useState } from "react";
import { send } from "./api";
import { back, BranchPage, counted, day, Stat, type Here, type Paged } from "./branch";
import { AreaChart, Bars, Donut } from "./charts";
import { initials } from "./icons";
import type { Access } from "./Portal";
import { href } from "./route";
import { Chip, Loading, Section, useResource } from "./ui";

interface Visits {
  visits: number;
  members: number;
  not_checked_out: number;
  last_7_days: { date: string; visits: number }[];
}
interface ClassSession {
  capacity: number;
  booked: number;
  date: string;
  status: string;
}
interface Visit {
  id: string;
  member_id: string;
  member_code: string;
  full_name: string;
  visit_date: string;
  in_time: string;
  out_time: string | null;
}
interface Money {
  currency: string;
  net_collected: string;
  outstanding: string;
  by_method: { method: string; amount: string }[];
}

/** How the business is doing. The work of the day is on the Today screen. */
export function Dashboard({ gymId, access }: { gymId: string; access: Access }) {
  return (
    <BranchPage
      gymId={gymId}
      name="Dashboard"
      settings={href(gymId, "settings")}
      canAddBranch={access.has("branch:manage")}
      title={() => "Dashboard"}
      subtitle={({ branchName, now }) =>
        `${branchName}, ${day(now.date, { weekday: "long", day: "numeric", month: "long" })}`
      }
    >
      {(here) => <Figures gymId={gymId} access={access} here={here} />}
    </BranchPage>
  );
}

/** Only what the person may read is ever asked for: an empty path asks for nothing. */
function Figures({ gymId, access, here }: { gymId: string; access: Access; here: Here }) {
  const base = `/tenants/${gymId}`;
  const { branchId, now, amount, whole } = here;
  const may = access.has;
  const at = `branch_id=${branchId}`;
  const monthAgo = back(now.date, 29);
  const summary = (first: string, last: string) =>
    may("billing:admin") ? `${base}/billing/summary?first=${first}&last=${last}&${at}` : "";

  const money = useResource<Money>(summary(monthAgo, now.date));
  const earlier = useResource<Money>(summary(back(now.date, 59), back(now.date, 30)));
  const visits = useResource<Visits>(
    may("attendance:read") ? `${base}/attendance/summary?${at}` : "",
  );
  const active = useResource<Paged<unknown>>(`${base}/members?status=active&${at}&page_size=1`);
  const newest = useResource<Paged<{ joined_on: string }>>(
    `${base}/members?${at}&sort=joined&order=desc&page_size=100`,
  );
  const renewals = useResource<Paged<unknown>>(`${base}/renewals?${at}&page_size=1`);
  const timetable = useResource<ClassSession[]>(
    may("class:read") ? `${base}/branches/${branchId}/class-sessions?days=1` : "",
  );
  const dues = useResource<Paged<unknown>>(
    may("billing:read") && !may("billing:admin") ? `${base}/billing/dues?${at}&page_size=1` : "",
  );
  const recent = useResource<Paged<Visit>>(
    may("attendance:read") ? `${base}/visits?${at}&page_size=6` : "",
  );
  const failed = [money, visits, active, newest, renewals, timetable, dues, recent].find(
    (r) => r.error,
  );

  const joined = newest.data?.items.filter((m) => m.joined_on >= monthAgo).length;
  const newcomers = joined === 100 ? "100+" : joined;
  const classes = timetable.data?.filter((c) => c.date === now.date && c.status === "scheduled");
  const booked = classes?.reduce((sum, c) => sum + c.booked, 0) ?? 0;
  const places = classes?.reduce((sum, c) => sum + c.capacity, 0) ?? 0;
  const before = Number(earlier.data?.net_collected ?? 0);
  const change =
    money.data && before > 0 ? (Number(money.data.net_collected) / before - 1) * 100 : null;

  return (
    <>
      {failed && <p role="alert">{failed.error}</p>}

      <dl className="heroes">
        {money.data ? (
          <Stat
            name="Collected, last 30 days"
            icon="money"
            value={amount(money.data.net_collected, money.data.currency)}
            pill={
              change !== null && (
                <span className={change < 0 ? "pill down" : "pill"}>
                  {change < 0 ? "" : "+"}
                  {change.toFixed(1)}%
                </span>
              )
            }
          >
            {change === null
              ? "Nothing was collected in the 30 days before"
              : `against ${amount(before, money.data.currency)} in the 30 days before`}
          </Stat>
        ) : (
          visits.data && (
            <Stat name="Visits today" icon="checkin" value={visits.data.visits}>
              {counted(visits.data.members, "member")}, {visits.data.not_checked_out} not checked out
            </Stat>
          )
        )}
        {active.data && (
          <Stat name="Active members" icon="members" tone="emerald" value={active.data.total}>
            with an active record at this branch
          </Stat>
        )}
      </dl>

      <div className="split">
        {visits.data && (
          <Section title="Check-ins, last 7 days" icon="trend">
            <AreaChart
              caption="Visits per day"
              points={visits.data.last_7_days.map((d) => ({
                key: d.date,
                label: day(d.date, { weekday: "short" }),
                value: d.visits,
              }))}
            />
          </Section>
        )}
        <dl className="minis">
          {newest.data && (
            <Stat name="New signups" icon="members" value={newcomers ?? 0}>
              in the last 30 days
            </Stat>
          )}
          {classes && (
            <Stat
              name="Class places filled"
              icon="classes"
              value={places ? `${Math.round((booked / places) * 100)}%` : "0%"}
            >
              {places ? `${booked} of ${places} today` : "No classes today"}
            </Stat>
          )}
          {renewals.data && (
            <Stat name="Renewals due" icon="renewals" value={renewals.data.total}>
              <a href={href(gymId, "renewals")}>Open renewals</a>
            </Stat>
          )}
          {money.data ? (
            <Stat name="Unpaid" icon="dues" tone="amber" value={whole(money.data.outstanding)}>
              <a href={href(gymId, "dues")}>See who owes</a>
            </Stat>
          ) : (
            dues.data && (
              <Stat name="Members who owe" icon="dues" tone="amber" value={dues.data.total}>
                <a href={href(gymId, "dues")}>Open dues</a>
              </Stat>
            )
          )}
        </dl>
      </div>

      {may("attendance:read") && (
        <Section title="Recent member activity" icon="checkin" tone="emerald">
          {!recent.data ? (
            !recent.error && <Loading label="Loading activity" />
          ) : !recent.data.items.length ? (
            <p className="empty">Nobody has checked in yet.</p>
          ) : (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Status</th>
                    <th>Date</th>
                    <th>In</th>
                    <th>Out</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.data.items.map((v) => (
                    <tr key={v.id}>
                      <td>
                        <span className="person">
                          <span className="avatar" aria-hidden="true">
                            {initials(v.full_name)}
                          </span>
                          <span>
                            <a href={href(gymId, "members", v.member_id)}>{v.full_name}</a>
                            <small>{v.member_code}</small>
                          </span>
                        </span>
                      </td>
                      <td>
                        {v.out_time ? <Chip>Left</Chip> : <Chip tone="good">Checked in</Chip>}
                      </td>
                      <td>{day(v.visit_date, { day: "numeric", month: "short" })}</td>
                      <td>{v.in_time}</td>
                      <td>{v.out_time ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      )}

      {money.data && (
        <div className="columns">
          <Section title="Collected by month" icon="reports">
            <Months summary={summary} today={now.date} format={whole} />
          </Section>
          <Section title="How people paid, last 30 days" icon="dues" tone="emerald">
            {money.data.by_method.some((m) => Number(m.amount) > 0) ? (
              <Donut
                format={whole}
                parts={money.data.by_method.map((m) => ({
                  key: m.method,
                  label: m.method,
                  value: Number(m.amount),
                }))}
              />
            ) : (
              <p className="empty">No payments in this period.</p>
            )}
          </Section>
        </div>
      )}
    </>
  );
}

/** What was collected in each of the last six months. Only rendered for those who may see it. */
export function Months(props: {
  summary: (first: string, last: string) => string;
  today: string;
  format: (value: number) => string;
}) {
  const [year, month] = props.today.split("-").map(Number);
  const months = Array.from({ length: 6 }, (_, i) => {
    const first = new Date(Date.UTC(year, month - 6 + i, 1)).toISOString().slice(0, 10);
    const end = new Date(Date.UTC(year, month - 5 + i, 0)).toISOString().slice(0, 10);
    return { first, path: props.summary(first, end < props.today ? end : props.today) };
  });
  const paths = months.map((m) => m.path).join(" ");
  const [values, setValues] = useState<number[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    Promise.all(paths.split(" ").map((path) => send<Money>("GET", path)))
      .then((all) => current && setValues(all.map((m) => Number(m.net_collected))))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [paths]);

  if (error) return <p role="alert">{error}</p>;
  if (!values) return <Loading label="Loading collections" />;
  return (
    <Bars
      caption="Collected per month, after refunds"
      format={props.format}
      points={months.map((m, i) => ({
        key: m.first,
        label: day(m.first, { month: "short" }),
        value: values[i],
      }))}
    />
  );
}
