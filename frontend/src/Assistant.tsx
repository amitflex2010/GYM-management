import { useState } from "react";
import { send } from "./api";
import { Section, submit, useResource } from "./ui";

interface Conversation {
  id: string;
  title: string;
  messages: { role: "user" | "assistant"; text: string }[];
  pending: { action_id: string; summary: string } | null;
}

/** Questions and simple bookings in plain words. */
export function Assistant({ gymId }: { gymId: string }) {
  const base = `/tenants/${gymId}/assistant`;
  const about = useResource<{ available: boolean; examples: string[] }>(base);
  const list = useResource<{ id: string; title: string }[]>(`${base}/conversations`);
  const [current, setCurrent] = useState<Conversation | null>(null);
  const [asking, setAsking] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function exchange(work: () => Promise<Conversation>) {
    setError("");
    setBusy(true);
    try {
      setCurrent(await work());
      await list.reload();
      return true;
    } catch (caught) {
      setError((caught as Error).message);
      return false;
    } finally {
      setBusy(false);
      setAsking("");
    }
  }

  const ask = submit(() => {
    const message = text.trim();
    if (!message || busy) return;
    setAsking(message);
    setText("");
    void exchange(() =>
      send("POST", `${base}/messages`, { message, conversation_id: current?.id ?? null }),
    ).then((answered) => {
      if (!answered) setText(message); // keep what was typed
    });
  });
  const decide = (approve: boolean) =>
    void exchange(() =>
      send("POST", `${base}/conversations/${current!.id}/decision`, {
        action_id: current!.pending!.action_id,
        approve,
      }),
    );
  const open = (id: string) => void exchange(() => send("GET", `${base}/conversations/${id}`));
  async function remove(id: string) {
    setError("");
    try {
      await send("DELETE", `${base}/conversations/${id}`);
      setCurrent(null);
      await list.reload();
    } catch (caught) {
      setError((caught as Error).message);
    }
  }

  if (about.data && !about.data.available) {
    return <p>The assistant is not set up on this server.</p>;
  }

  return (
    <div>
      <Section title="Assistant">
        <p>
          Your questions, and the gym records needed to answer them, are sent to OpenAI. Check
          answers that matter against the records.
        </p>
        {!current && !asking && (
          <ul>
            {about.data?.examples.map((example) => (
              <li key={example}>
                <button onClick={() => setText(example)}>{example}</button>
              </li>
            ))}
          </ul>
        )}
        <div aria-live="polite">
          {current?.messages.map((m, i) => (
            <p key={i} style={{ whiteSpace: "pre-wrap" }}>
              <strong>{m.role === "user" ? "You" : "Assistant"}:</strong> {m.text}
            </p>
          ))}
          {asking && (
            <>
              <p>
                <strong>You:</strong> {asking}
              </p>
              <p>Thinking…</p>
            </>
          )}
        </div>
        {current?.pending && (
          <p>
            <strong>{current.pending.summary}</strong>{" "}
            <button disabled={busy} onClick={() => decide(true)}>
              Confirm
            </button>
            <button disabled={busy} onClick={() => decide(false)}>
              Cancel
            </button>
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <form onSubmit={ask}>
          <label>
            Message{" "}
            <input value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} />
          </label>
          <button disabled={busy || !text.trim()}>Send</button>
        </form>
        {current && (
          <p>
            <button disabled={busy} onClick={() => setCurrent(null)}>
              New conversation
            </button>
            <button disabled={busy} onClick={() => void remove(current.id)}>
              Delete this conversation
            </button>
          </p>
        )}
      </Section>
      {!!list.data?.length && (
        <Section title="Your conversations">
          <ul>
            {list.data.map((c) => (
              <li key={c.id}>
                <button disabled={busy} onClick={() => open(c.id)}>
                  {c.title}
                </button>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
