import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, fetchServiceStatus, SIGNED_OUT, type Me, type ServiceStatus } from "./api";
import { Portal } from "./Portal";
import { Loading } from "./ui";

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

  if (link) {
    return (
      <Door notice={notice}>
        <SetPassword {...link} onDone={finishLink} />
      </Door>
    );
  }
  return <Account notice={notice} setNotice={setNotice} />;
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

  return <p role="status" className="door-status">{status ? MESSAGES[status] : "Checking system status…"}</p>;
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

function Account({ notice, setNotice }: { notice: string; setNotice: (text: string) => void }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [sent, setSent] = useState(false);
  const [forgot, setForgot] = useState(false);

  useEffect(() => {
    api
      .me()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setLoading(false));
  }, []);

  const signedIn = me !== null;
  useEffect(() => {
    if (!signedIn) return;
    const ended = () => {
      setMe(null);
      setNotice("Your session ended. Sign in again to continue.");
    };
    window.addEventListener(SIGNED_OUT, ended);
    return () => window.removeEventListener(SIGNED_OUT, ended);
  }, [signedIn, setNotice]);

  const signIn = useSubmit(async (form) => {
    const account = await api.login(String(form.get("email")), String(form.get("password")));
    setNotice("");
    setMe(account);
  });
  const reset = useSubmit(async (form) => {
    await api.requestReset(String(form.get("email")));
    setSent(true);
  });

  if (loading) {
    return (
      <Door notice={notice}>
        <Loading label="Loading" />
      </Door>
    );
  }

  if (me) {
    const signOut = () =>
      void api.logout().finally(() => {
        window.history.replaceState(null, "", window.location.pathname);
        setNotice("");
        setMe(null);
      });
    return <Portal me={me} onSignOut={signOut} onChange={() => void api.me().then(setMe)} />;
  }

  if (forgot) {
    return (
      <Door notice={notice}>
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
      </Door>
    );
  }

  return (
    <Door notice={notice}>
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
    </Door>
  );
}

const PLATES = ["bar", "p10", "p15", "p20", "p25", "collar", "bar", "collar", "p25", "p20", "p15", "p10", "bar"];

/** The screen before you are in. */
function Door({ notice, children }: { notice: string; children: ReactNode }) {
  return (
    <div className="door">
      <header className="door-side">
        <h1>GymFlow</h1>
        <p>Members, money and the day's classes, on one desk.</p>
        <div className="barbell" aria-hidden="true">
          {PLATES.map((part, i) => (
            <span key={i} className={part} />
          ))}
        </div>
      </header>
      <main className="door-main">
        <div className="door-box">
          {notice && <p role="alert">{notice}</p>}
          {children}
          <Status />
        </div>
      </main>
    </div>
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
