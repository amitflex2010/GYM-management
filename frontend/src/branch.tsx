/** What the Dashboard and Today share: the branch being looked at, its clock and its money. */
import { useState, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";
import { BranchPicker, Loading, Section, useResource } from "./ui";

interface Branch {
  id: string;
  name: string;
  status: string;
  timezone: string | null;
}
interface Regional {
  timezone: string;
  currency: string;
  locale: string;
}
export type Paged<T> = { items: T[]; total: number };

export interface Here {
  branchId: string;
  branchName: string;
  now: { date: string; time: string };
  /** An amount with its paise, in the given or the gym's currency. */
  amount: (value: string | number, currency?: string) => string;
  /** An amount rounded to whole units, for small cards and charts. */
  whole: (value: string | number) => string;
}

/** The date and time at the branch, which may differ from this computer's. */
function localNow(timeZone: string) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date());
  const part = (type: string) => parts.find((p) => p.type === type)!.value;
  return {
    date: `${part("year")}-${part("month")}-${part("day")}`,
    time: `${part("hour")}:${part("minute")}`,
  };
}

export const day = (date: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });

export const back = (date: string, days: number) =>
  new Date(Date.parse(date) - days * 86_400_000).toISOString().slice(0, 10);

export const counted = (count: number, one: string) => `${count} ${count === 1 ? one : `${one}s`}`;

/** A page about one branch: its heading, the branch picker, and whatever the page shows. */
export function BranchPage(props: {
  gymId: string;
  name: string; // the screen's name, for when there is no branch to show
  settings: string; // where to send someone who has no branch yet
  canAddBranch: boolean;
  title: (here: Here) => string;
  subtitle: (here: Here) => string;
  actions?: ReactNode;
  children: (here: Here) => ReactNode;
}) {
  const base = `/tenants/${props.gymId}`;
  const branches = useResource<Branch[]>(`${base}/branches`);
  const regional = useResource<Regional>(`${base}/regional`);
  const [chosen, setChosen] = useState("");
  const error = branches.error || regional.error;

  if (error) return <p role="alert">{error}</p>;
  if (!branches.data || !regional.data) return <Loading label="Loading" />;

  const open = branches.data.filter((b) => b.status === "active");
  const branch = open.find((b) => b.id === chosen) ?? open[0];
  if (!branch) {
    return (
      <>
        <div className="page-head">
          <h1>{props.name}</h1>
        </div>
        <Section title="Add a branch to see your figures" icon="settings">
          <p>
            Members, check-ins, classes and payments all belong to a branch, so there is nothing to
            show until your gym has an open one.
          </p>
          {props.canAddBranch ? (
            <>
              <p>
                In Settings, add your branch. Then create a membership plan there and register your
                first member.
              </p>
              <a className="button primary" href={props.settings}>
                Add a branch
              </a>
            </>
          ) : (
            <p>Ask your gym's owner or admin to add one.</p>
          )}
        </Section>
      </>
    );
  }
  const { locale, currency } = regional.data;
  const money = (value: string | number, options: Intl.NumberFormatOptions) =>
    new Intl.NumberFormat(locale, { style: "currency", currency, ...options }).format(
      Number(value),
    );
  const here: Here = {
    branchId: branch.id,
    branchName: branch.name,
    now: localNow(branch.timezone ?? regional.data.timezone),
    amount: (value, other) => money(value, { currency: other ?? currency }),
    whole: (value) => money(value, { maximumFractionDigits: 0 }),
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{props.title(here)}</h1>
          <p>{props.subtitle(here)}</p>
        </div>
        <div>
          <BranchPicker branches={open} value={branch.id} onChange={setChosen} />
          {props.actions}
        </div>
      </div>
      {/* A new key per branch, so that one branch's figures never show under another's name. */}
      <div key={branch.id}>{props.children(here)}</div>
    </>
  );
}

export function Stat(props: {
  name: string;
  icon: IconName;
  value: number | string;
  tone?: "emerald" | "amber";
  pill?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={props.tone ? `stat ${props.tone}` : "stat"}>
      <dt>
        <span className={props.tone ? `tile ${props.tone}` : "tile"}>
          <Icon name={props.icon} />
        </span>
        {props.name}
      </dt>
      <dd>
        {props.value}
        {props.pill}
        <small>{props.children}</small>
      </dd>
    </div>
  );
}
