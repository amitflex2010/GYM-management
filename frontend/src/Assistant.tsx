import { useEffect, useRef, useState } from "react";
import { send } from "./api";
import { Icon } from "./icons";
import { submit, useResource } from "./ui";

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

  const log = useRef<HTMLDivElement>(null);
  // The newest message is the one being read.
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [current, asking, error]);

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
    <div className="chat">
      <aside className="panel chat-list" aria-label="Your conversations">
        <button type="button" className="button primary" disabled={busy} onClick={() => setCurrent(null)}>
          New conversation
        </button>
        {list.data && !list.data.length && <p className="empty">Past conversations appear here.</p>}
        <ul>
          {list.data?.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                disabled={busy}
                aria-current={c.id === current?.id ? "true" : undefined}
                title={c.title}
                onClick={() => open(c.id)}
              >
                {c.title}
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <section className="panel chat-main" aria-label="Assistant">
        <div className="chat-head">
          <span className="tile">
            <Icon name="assistant" />
          </span>
          <div>
            <strong>GymFlow assistant</strong>
            <small>
              Your questions, and the gym records needed to answer them, are sent to OpenAI. Check
              answers that matter against the records.
            </small>
          </div>
          {current && (
            <button type="button" disabled={busy} onClick={() => void remove(current.id)}>
              Delete chat
            </button>
          )}
        </div>
        <div className="chat-log" ref={log} aria-live="polite">
          {!current && !asking && (
            <div className="suggestions">
              <p>Ask about your gym in plain words, for example:</p>
              {about.data?.examples.map((example) => (
                <button type="button" key={example} onClick={() => setText(example)}>
                  {example}
                </button>
              ))}
            </div>
          )}
          {current?.messages.map((m, i) => (
            <p key={i} className={m.role === "user" ? "bubble user" : "bubble bot"}>
              <span className="sr-only">{m.role === "user" ? "You: " : "Assistant: "}</span>
              {m.text}
            </p>
          ))}
          {asking && (
            <>
              <p className="bubble user">{asking}</p>
              <p className="bubble bot typing" role="status">
                <span className="sr-only">Thinking</span>
                <i />
                <i />
                <i />
              </p>
            </>
          )}
          {current?.pending && (
            <div className="confirm">
              <p>
                <strong>{current.pending.summary}</strong>
              </p>
              <button type="button" className="button primary" disabled={busy} onClick={() => decide(true)}>
                Confirm
              </button>
              <button type="button" disabled={busy} onClick={() => decide(false)}>
                Cancel
              </button>
            </div>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
        <form className="composer" onSubmit={ask}>
          <textarea
            aria-label="Message"
            placeholder="Type a message. Enter sends, Shift+Enter starts a new line."
            rows={2}
            value={text}
            maxLength={2000}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <button disabled={busy || !text.trim()}>Send</button>
        </form>
      </section>
    </div>
  );
}
