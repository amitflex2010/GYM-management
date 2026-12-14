import { useEffect, useState, type FormEvent } from "react";
import { AiAccess } from "./AiAccess";
import { Assistant } from "./Assistant";
import { Notifications } from "./Notifications";
import { api, fetchServiceStatus, type Me, type ServiceStatus } from "./api";
import { Attendance } from "./Attendance";
import { Classes } from "./Classes";
import { GymSettings } from "./GymSettings";
import { Members } from "./Members";
import { Staff } from "./Staff";
import { PlatformAdmin } from "./PlatformAdmin";
import { Workouts } from "./Workouts";

const MESSAGES: Record<ServiceStatus, string> = {
  ready: "API and database are ready.",
  "database-unavailable": "API is running, but the database is unavailable.",
  unreachable: "API is unreachable.",
};

/** Account links look like /#/accept-invite?token=... so the token never reaches a server log. */
function readLink() {
  const [route, query] = window.location.hash.replace(/^#\/?/, "").split("?");
  const token = new URLSearchParams(query).get("token");
  if (token && (route === "accept-invite" || route === "reset-password")) return { route, token };
  return null;
}

export function App() {
  const [link, setLink] = useState(readLink);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const update = () => setLink(readLink());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  function finishLink(message: string) {
    window.history.replaceState(null, "", window.location.pathname); // drop the used token
    setNotice(message);
    setLink(null);
  }

  return (
    <main>
      <h1>GymFlow</h1>
      {notice && <p role="alert">{notice}</p>}
      {link ? <SetPassword {...link} onDone={finishLink} /> : <Account />}
      <Status />
    </main>
  );
}

function Status() {
  const [status, setStatus] = useState<ServiceStatus | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchServiceStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) setStatus(result);
    });
    return () => controller.abort();
  }, []);

  return <p role="status">{status ? MESSAGES[status] : "Checking system status…"}</p>;
}

/** Runs a form action and keeps its error and busy state. */
function useSubmit(action: (form: FormData) => Promise<void>) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await action(new FormData(event.currentTarget));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return { error, busy, onSubmit };
}

function Account() {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [sent, setSent] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [view, setView] = useState<{ gym: string; page: "attendance" | "classes" | "workouts" | "members" | "staff" | "settings" | "AI access" | "assistant" | "reminders" }>();
  const [administering, setAdministering] = useState(false);

  useEffect(() => {
    api
      .me()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setLoading(false));
  }, []);

  const signIn = useSubmit(async (form) => {
    setMe(await api.login(String(form.get("email")), String(form.get("password"))));
  });
  const reset = useSubmit(async (form) => {
    await api.requestReset(String(form.get("email")));
    setSent(true);
  });

  if (loading) return <p>Loading…</p>;

  if (me) {
    const open = me.gyms.find((g) => g.tenant.id === view?.gym);
    const granted = (gym: Me["gyms"][number]) => new Set(gym.roles.flatMap((r) => r.permissions));
    const isTrainer = (gym: Me["gyms"][number]) => gym.roles.some((r) => r.role === "trainer");
    const signOut = () =>
      api.logout().finally(() => {
        setView(undefined);
        setAdministering(false);
        setMe(null);
      });

    return (
      <section>
        <p>
          Signed in as {me.full_name} ({me.email}).
        </p>
        {me.is_platform_admin && (
          <p>
            Platform administrator.{" "}
            <button onClick={() => setAdministering(!administering)}>
              {administering ? "Close gym administration" : "Manage gyms"}
            </button>
          </p>
        )}
        {me.is_platform_admin && administering && (
          <PlatformAdmin me={me} onChange={() => void api.me().then(setMe)} />
        )}
        <ul>
          {me.gyms.map((gym) => (
            <li key={gym.tenant.id}>
              {gym.tenant.name}: {gym.roles.map((r) => r.role.replace("_", " ")).join(", ")}{" "}
              {granted(gym).has("attendance:read") && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "attendance" })}>
                  Attendance
                </button>
              )}
              {granted(gym).has("member:read") && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "members" })}>
                  Members
                </button>
              )}
              {(granted(gym).has("class:read") || isTrainer(gym)) && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "classes" })}>
                  Classes
                </button>
              )}
              {(granted(gym).has("workout:coach") || granted(gym).has("workout:manage")) && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "workouts" })}>
                  Workouts
                </button>
              )}
              {(granted(gym).has("staff:read") || isTrainer(gym)) && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "staff" })}>
                  Staff
                </button>
              )}
              {gym.roles.some((r) => r.role !== "member") && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "AI access" })}>
                  AI access
                </button>
              )}
              {gym.roles.some((r) => r.role !== "member") && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "assistant" })}>
                  Assistant
                </button>
              )}
              {granted(gym).has("config:manage") && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "reminders" })}>
                  Reminders
                </button>
              )}
              {granted(gym).has("branch:configure") && (
                <button onClick={() => setView({ gym: gym.tenant.id, page: "settings" })}>
                  Settings
                </button>
              )}
            </li>
          ))}
        </ul>
        <button onClick={() => void signOut()}>Sign out</button>
        {open && view && (
          <>
            <h2>
              {open.tenant.name} {view.page}
            </h2>
            {view.page === "attendance" ? (
              <Attendance
                key={open.tenant.id}
                gymId={open.tenant.id}
                can={{ has: (permission) => granted(open).has(permission) }}
              />
            ) : view.page === "classes" ? (
              <Classes
                key={open.tenant.id}
                gymId={open.tenant.id}
                viewer={{
                  can: { has: (permission) => granted(open).has(permission) },
                  gymWide: open.roles.some(
                    (r) => !r.branch_id && r.permissions.includes("class:manage"),
                  ),
                  isTrainer: isTrainer(open),
                }}
              />
            ) : view.page === "reminders" ? (
              <Notifications key={open.tenant.id} gymId={open.tenant.id} />
            ) : view.page === "assistant" ? (
              <Assistant key={open.tenant.id} gymId={open.tenant.id} />
            ) : view.page === "AI access" ? (
              <AiAccess key={open.tenant.id} gymId={open.tenant.id} />
            ) : view.page === "workouts" ? (
              <Workouts key={open.tenant.id} gymId={open.tenant.id} isTrainer={isTrainer(open)} />
            ) : view.page === "staff" ? (
              <Staff
                key={open.tenant.id}
                gymId={open.tenant.id}
                viewer={{
                  can: { has: (permission) => granted(open).has(permission) },
                  gymWide: open.roles.some(
                    (r) => !r.branch_id && r.permissions.includes("user:manage"),
                  ),
                  isOwner: open.roles.some((r) => r.role === "gym_owner"),
                  isTrainer: isTrainer(open),
                }}
              />
            ) : view.page === "members" ? (
              <Members
                key={open.tenant.id}
                gymId={open.tenant.id}
                can={{ has: (permission) => granted(open).has(permission) }}
              />
            ) : (
              <GymSettings
                key={open.tenant.id}
                gymId={open.tenant.id}
                can={{ has: (permission) => granted(open).has(permission) }}
              />
            )}
          </>
        )}
      </section>
    );
  }

  if (forgot) {
    return (
      <form onSubmit={reset.onSubmit}>
        <h2>Reset password</h2>
        {sent ? (
          <p>If that account exists, a reset link has been sent.</p>
        ) : (
          <>
            <label>
              Email <input name="email" type="email" autoComplete="username" required />
            </label>
            <button disabled={reset.busy}>Send reset link</button>
            {reset.error && <p role="alert">{reset.error}</p>}
          </>
        )}
        <button type="button" onClick={() => setForgot(false)}>
          Back to sign in
        </button>
      </form>
    );
  }

  return (
    <form onSubmit={signIn.onSubmit}>
      <h2>Sign in</h2>
      <label>
        Email <input name="email" type="email" autoComplete="username" required />
      </label>
      <label>
        Password <input name="password" type="password" autoComplete="current-password" required />
      </label>
      <button disabled={signIn.busy}>Sign in</button>
      <button type="button" onClick={() => setForgot(true)}>
        Forgot password?
      </button>
      {signIn.error && <p role="alert">{signIn.error}</p>}
    </form>
  );
}

function SetPassword(props: { route: string; token: string; onDone: (message: string) => void }) {
  const invite = props.route === "accept-invite";

  const form = useSubmit(async (data) => {
    const password = String(data.get("password"));
    if (invite) await api.acceptInvitation(props.token, password || null);
    else await api.confirmReset(props.token, password);
    props.onDone(invite ? "Invitation accepted." : "Password changed. Sign in below.");
  });

  return (
    <form onSubmit={form.onSubmit}>
      <h2>{invite ? "Accept invitation" : "Choose a new password"}</h2>
      {invite && <p>Already have a GymFlow password? Leave this empty; it will not change.</p>}
      <label>
        New password{" "}
        <input
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={12}
          maxLength={128}
          required={!invite}
        />
      </label>
      <button disabled={form.busy}>{invite ? "Accept" : "Save password"}</button>
      {form.error && <p role="alert">{form.error}</p>}
    </form>
  );
}
