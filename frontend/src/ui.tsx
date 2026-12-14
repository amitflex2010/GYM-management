import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { send } from "./api";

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

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset>
      <legend>{title}</legend>
      {children}
    </fieldset>
  );
}
