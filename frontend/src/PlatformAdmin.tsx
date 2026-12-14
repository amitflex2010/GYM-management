import { useState } from "react";
import { send } from "./api";
import { Section, submit, useAction, useResource } from "./ui";

interface Gym {
  id: string;
  name: string;
  slug: string;
  status: "pending" | "active" | "suspended" | "deactivated";
}

const PAGE_SIZE = 20;

export function slugFor(name: string) {
  return name
    .normalize("NFKD")
    .replace(/\p{M}/gu, "") // "é" becomes "e"
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+/, "")
    .slice(0, 63)
    .replace(/-+$/, "");
}

/** For platform administrators. It manages gyms, never the business data inside them. */
export function PlatformAdmin(props: {
  me: { email: string; full_name: string };
  onChange: () => void;
}) {
  const [page, setPage] = useState(1);
  const gyms = useResource<{ items: Gym[]; total: number }>(
    `/platform/tenants?page=${page}&page_size=${PAGE_SIZE}`,
  );
  const pages = Math.max(1, Math.ceil((gyms.data?.total ?? 0) / PAGE_SIZE));
  const activation = useAction();

  const changed = async () => {
    await gyms.reload();
    props.onChange();
  };

  return (
    <>
      <CreateGym me={props.me} onCreated={changed} />
      <Section title="Gyms">
        {gyms.error && <p role="alert">{gyms.error}</p>}
        {gyms.data?.total === 0 && <p>No gyms yet.</p>}
        <ul>
          {gyms.data?.items.map((gym) => (
            <li key={gym.id}>
              {gym.name} ({gym.slug}) — {gym.status}{" "}
              {(gym.status === "pending" || gym.status === "suspended") && (
                <button
                  onClick={() =>
                    void activation.run(async () => {
                      await send("POST", `/platform/tenants/${gym.id}/activate`);
                      await changed();
                    }, `${gym.name} is active.`)
                  }
                >
                  Activate
                </button>
              )}
            </li>
          ))}
        </ul>
        {pages > 1 && (
          <p>
            <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            Page {page} of {pages}
            <button disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </p>
        )}
        {activation.note}
      </Section>
    </>
  );
}

function CreateGym(props: {
  me: { email: string; full_name: string };
  onCreated: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  // Follows the name until someone types their own.
  const [ownSlug, setOwnSlug] = useState<string | null>(null);
  const { run, note } = useAction();

  const create = submit((form, element) => {
    const body = {
      name,
      slug: String(form.get("slug")),
      owner: { email: form.get("email"), full_name: form.get("full_name") },
    };
    void run(async () => {
      await send("POST", "/platform/tenants", body);
      element.reset();
      setName("");
      setOwnSlug(null);
      await props.onCreated();
    }, "Gym created and owner invited.");
  });

  return (
    <Section title="Create a gym">
      <form onSubmit={create}>
        <label>
          Gym name{" "}
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} />
        </label>
        <label>
          Short name (lowercase letters, digits and hyphens){" "}
          <input
            name="slug"
            value={ownSlug ?? slugFor(name)}
            onChange={(e) => setOwnSlug(e.target.value)}
            required
            maxLength={63}
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
          />
        </label>
        <label>
          Owner email{" "}
          <input name="email" type="email" defaultValue={props.me.email} required />
        </label>
        <label>
          Owner name{" "}
          <input name="full_name" defaultValue={props.me.full_name} required maxLength={200} />
        </label>
        <button>Create gym</button>
      </form>
      {note}
      <p>
        No email is sent yet. On a local installation the owner's invitation link is in the backend
        log, on the line starting “LOCAL ONLY”. If you are the owner, open it and leave the password
        empty to keep your current one.
      </p>
    </Section>
  );
}
