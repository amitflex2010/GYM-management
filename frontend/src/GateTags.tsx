import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { send } from "./api";
import { BranchPicker, Chip, Section, submit, useAction, useResource } from "./ui";

interface Tag {
  id: string;
  name: string;
  created_by_name: string;
  created_at: string;
  last_used_at: string | null;
  retired_at: string | null;
}

/** The tag link as a QR picture, to print and stick up next to the tag. */
function LinkQr({ link }: { link: string }) {
  const [picture, setPicture] = useState("");
  useEffect(() => {
    let current = true;
    QRCode.toDataURL(link, { margin: 2, width: 280 }).then((url) => current && setPicture(url));
    return () => {
      current = false;
    };
  }, [link]);
  return picture ? <img src={picture} width={280} height={280} alt="QR code for this gate tag" /> : null;
}

const when = (value: string) => new Date(value).toLocaleString();

/** NFC tags at the door. A member taps one with the GymFlow app to check in. */
export function GateTags({ base, branches }: { base: string; branches: { id: string; name: string }[] }) {
  const [chosen, setChosen] = useState("");
  const branchId = chosen || branches[0]?.id || "";
  const path = `${base}/branches/${branchId}/gate-tags`;
  const tags = useResource<Tag[]>(branchId ? path : "");
  const { run, note } = useAction();
  const [link, setLink] = useState("");

  const create = submit((form, element) => {
    setLink("");
    void run(async () => {
      const made = await send<{ link: string }>("POST", path, { name: String(form.get("name")).trim() });
      setLink(made.link);
      element.reset();
      await tags.reload();
    }, "Tag created.");
  });
  const retire = (id: string) =>
    void run(async () => {
      setLink("");
      await send("POST", `${path}/${id}/retire`, {});
      await tags.reload();
    }, "Tag retired.");

  return (
    <Section title="Gate tags">
      <p>
        Put an NFC tag at the entrance. A member opens the GymFlow app and taps their phone on it, and
        the visit is recorded with the same rules as a check-in at the desk.
      </p>
      <BranchPicker branches={branches} value={branchId} onChange={setChosen} />
      {tags.error && <p role="alert">{tags.error}</p>}
      {tags.data?.length === 0 && <p>No tags for this branch yet.</p>}
      <ul className="rows">
        {tags.data?.map((t) => (
          <li key={t.id}>
            <span className="grow">
              <strong>{t.name}</strong>
              <small>
                Added by {t.created_by_name}, {when(t.created_at)}
                {t.last_used_at && `, last tapped ${when(t.last_used_at)}`}
              </small>
            </span>
            <Chip tone={t.retired_at ? undefined : "good"}>{t.retired_at ? "retired" : "active"}</Chip>
            {!t.retired_at && <button onClick={() => retire(t.id)}>Retire</button>}
          </li>
        ))}
      </ul>
      <form className="card form-grid" onSubmit={create}>
        <label>
          Name <input name="name" required maxLength={100} placeholder="Front door" />
        </label>
        <button disabled={!branchId}>Create tag</button>
      </form>
      {note}
      {link && (
        <div>
          <p>
            <strong>Write this link to the tag as a URL record. It is not shown again.</strong>
          </p>
          <p>
            <code>{link}</code>
          </p>
          <p>Or print this QR code. Members can scan it in the app instead of tapping the tag.</p>
          <LinkQr link={link} />
          <p>
            Anyone who copies the link can check in from anywhere, so keep the tag out of sight and
            retire it if you think it was copied.
          </p>
        </div>
      )}
    </Section>
  );
}
