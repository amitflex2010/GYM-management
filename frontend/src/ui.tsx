import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { send } from "./api";
import { Icon, type IconName } from "./icons";

export interface Can {
  has: (permission: string) => boolean;
}

/** Loads a resource; `reload` fetches it again after a change. */
export function useResource<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");

  const latest = useRef(path);
  latest.current = path;

  const reload = useCallback(async () => {
    if (!path) return; // nothing to ask for
    try {
      const result = await send<T>("GET", path);
      if (latest.current !== path) return; // a newer search or selection has taken over
      setData(result);
      setError("");
    } catch (caught) {
      if (latest.current === path) setError((caught as Error).message);
    }
  }, [path]);

  useEffect(() => {
    setData(null);
    void reload();
  }, [reload]);

  return { data, error, reload };
}

/** Runs a change and reports how it went. */
export function useAction() {
  const [message, setMessage] = useState("");

  async function run(change: () => Promise<unknown>, done = "Saved.") {
    setMessage("");
    try {
      await change();
      setMessage(done);
    } catch (caught) {
      setMessage((caught as Error).message);
    }
  }

  const note = message && <p role="alert">{message}</p>;
  return { run, note };
}

export function submit(handler: (data: FormData, form: HTMLFormElement) => void) {
  return (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    handler(new FormData(event.currentTarget), event.currentTarget);
  };
}

/** The gym being looked at, for places that would otherwise offer a choice of one. */
export const GymName = createContext("");

/** A branch dropdown only when there is something to choose; otherwise the gym's name. */
export function BranchPicker(props: {
  branches?: { id: string; name: string }[]; // absent while loading
  value: string;
  onChange: (id: string) => void;
  label?: string;
}) {
  const gym = useContext(GymName);
  const { branches, label = "Branch" } = props;
  if (branches && branches.length > 1) {
    return (
      <label>
        {label}
        <select value={props.value} onChange={(e) => props.onChange(e.target.value)}>
          {branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <span className="field">
      <span>{label}</span>
      <strong>{gym || branches?.[0]?.name}</strong>
    </span>
  );
}

/** The heading of the page, so that a panel does not repeat it on screen. */
export const PageTitle = createContext("");

export function Section(props: {
  title: string;
  icon?: IconName;
  tone?: "emerald" | "amber";
  children: ReactNode;
}) {
  const { title, icon, tone, children } = props;
  const id = useId();
  const repeated = useContext(PageTitle) === title;
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id} className={repeated ? "sr-only" : undefined}>
        {icon && (
          <span className={tone ? `tile ${tone}` : "tile"}>
            <Icon name={icon} />
          </span>
        )}
        {title}
      </h2>
      {children}
    </section>
  );
}

/** A state as a colour and a word, never the colour alone. */
export function Chip({ tone, children }: { tone?: "good" | "warn" | "bad"; children: ReactNode }) {
  return <span className={tone ? `chip ${tone}` : "chip"}>{children}</span>;
}

export function Loading({ label }: { label: string }) {
  return (
    <div className="loading" role="status">
      <span className="sr-only">{label}</span>
    </div>
  );
}

export interface Tab {
  id: string;
  label: string;
  content: () => ReactNode;
}

/** One part of a long screen at a time. Only the open part is built, so the rest asks for nothing.
 *  Give `value` and `onChange` to keep the open tab somewhere else, such as the address. */
export function Tabs(props: {
  label: string;
  tabs: Tab[];
  value?: string;
  onChange?: (id: string) => void;
}) {
  const [own, setOwn] = useState("");
  const base = useId();
  const open = props.tabs.find((t) => t.id === (props.value || own)) ?? props.tabs[0];
  if (!open) return null;
  const choose = (id: string) => (props.onChange ? props.onChange(id) : setOwn(id));

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = (props.tabs.indexOf(open) + step + props.tabs.length) % props.tabs.length;
    choose(props.tabs[next].id);
    (event.currentTarget.children[next] as HTMLElement).focus();
  };

  return (
    <>
      <div className="tabs" role="tablist" aria-label={props.label} onKeyDown={move}>
        {props.tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${base}-${t.id}`}
            aria-selected={t === open}
            aria-controls={`${base}-panel`}
            tabIndex={t === open ? 0 : -1}
            onClick={() => choose(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-${open.id}`} key={open.id}>
        {open.content()}
      </div>
    </>
  );
}
