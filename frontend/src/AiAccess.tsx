import { useState } from "react";
import { send } from "./api";
import { Pages } from "./Billing";
import { Chip, Section, submit, useAction, useResource, Tabs } from "./ui";

interface Token {
  id: string;
  name: string;
  owner_name: string;
  allow_writes: boolean;
  expires_at: string;
  last_used_at: string | null;
  state: "active" | "expired" | "revoked";
}
interface Call {
  occurred_at: string;
  actor_name: string;
  assistant: boolean;
  tool: string;
  outcome: string;
  error_code: string | null;
}

const when = (value: string) => new Date(value).toLocaleString();

/** Access tokens that let an AI assistant act as you, and what was done with them. */
export function AiAccess({ gymId }: { gymId: string }) {
  const base = `/tenants/${gymId}`;
  const tokens = useResource<Token[]>(`${base}/agent-tokens`);
  const { run, note } = useAction();
  const [secret, setSecret] = useState("");
  const [round, setRound] = useState(0);
  const address = `${window.location.origin}/mcp`;

  const create = submit((form, element) => {
    setSecret("");
    void run(async () => {
      const created = await send<{ token: string }>("POST", `${base}/agent-tokens`, {
        name: String(form.get("name")).trim(),
        days: Number(form.get("days")),
        allow_writes: form.get("allow_writes") === "on",
      });
      setSecret(created.token);
      element.reset();
      await tokens.reload();
    }, "Token created.");
  });
  const revoke = (id: string) =>
    void run(async () => {
      setSecret("");
      await send("POST", `${base}/agent-tokens/${id}/revoke`, {});
      await tokens.reload();
    }, "Revoked.");

  return (
    <Tabs
      label="AI access"
      tabs={[
        {
          id: "tokens",
          label: "Access tokens",
          content: () => (
      <Section title="Access tokens">
        <p>
          A token lets an AI assistant look things up as you, in this gym only, at{" "}
          <code>{address}</code>. What it reads is sent to that assistant's provider.
        </p>
        {tokens.error && <p role="alert">{tokens.error}</p>}
        {tokens.data?.length === 0 && <p>No tokens yet.</p>}
        <ul className="rows">
          {tokens.data?.map((t) => (
            <li key={t.id}>
              <span className="grow">
                <strong>{t.name}</strong>
                <small>
                  {t.owner_name}
                  {t.state === "active" && `, expires ${when(t.expires_at)}`}
                  {t.last_used_at && `, last used ${when(t.last_used_at)}`}
                </small>
              </span>
              <Chip>{t.allow_writes ? "may make changes" : "read only"}</Chip>
              <Chip tone={t.state === "active" ? "good" : undefined}>{t.state}</Chip>
              {t.state === "active" && <button onClick={() => revoke(t.id)}>Revoke</button>}
            </li>
          ))}
        </ul>
        <form className="card form-grid" onSubmit={create}>
          <label>
            Name <input name="name" required maxLength={100} placeholder="Front desk assistant" />
          </label>
          <label>
            Valid for (days){" "}
            <input name="days" type="number" min="1" max="90" defaultValue={30} required />
          </label>
          <label>
            <input name="allow_writes" type="checkbox" /> Allow booking and cancelling classes
          </label>
          <button>Create token</button>
        </form>
        {note}
        {secret && (
          <div>
            <p>
              <strong>Copy this now. It is not shown again.</strong>
            </p>
            <p>
              <code>{secret}</code>
            </p>
            <p>For Claude Code:</p>
            <pre>
              claude mcp add --transport http gymflow {address} --header "Authorization: Bearer{" "}
              {secret}"
            </pre>
          </div>
        )}
      </Section>
          ),
        },
        {
          id: "activity",
          label: "Recent activity",
          content: () => (
      <Section title="Recent activity">
        <button onClick={() => setRound(round + 1)}>Refresh</button>
        <Activity key={round} base={base} />
      </Section>
          ),
        },
      ]}
    />
  );
}

function Activity({ base }: { base: string }) {
  const [page, setPage] = useState(1);
  const calls = useResource<{ items: Call[]; total: number }>(
    `${base}/agent-tool-calls?page=${page}`,
  );
  return (
    <>
      {calls.error && <p role="alert">{calls.error}</p>}
      {calls.data?.total === 0 && <p>Nothing yet.</p>}
      <ul>
        {calls.data?.items.map((c, i) => (
          <li key={i}>
            {when(c.occurred_at)} {c.actor_name}
            {c.assistant && " (assistant)"}: {c.tool} — {c.outcome}
            {c.error_code && ` (${c.error_code})`}
          </li>
        ))}
      </ul>
      <Pages page={page} total={calls.data?.total ?? 0} set={setPage} />
    </>
  );
}
