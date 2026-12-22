import { StatusBar } from "expo-status-bar";
import * as Device from "expo-device";
import * as Linking from "expo-linking";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createApi, type Via } from "./src/api";
import { API_URL } from "./src/config";
import { checkIn, type Outcome } from "./src/flow";
import { parseTapLink } from "./src/links";
import { nfcAvailable, scanGateTag } from "./src/nfc";
import { QrScanner } from "./src/QrScanner";
import { CheckInScreen, HomeScreen, SignInScreen, Starting } from "./src/screens";
import { clearSession, loadSession, saveSession } from "./src/storage";

type Session = { token: string; name: string } | null;

export default function App() {
  const [session, setSession] = useState<Session>(null);
  const [ready, setReady] = useState(false);
  // The tag code stays in memory only. It is what the member just tapped.
  const [code, setCode] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [busy, setBusy] = useState(false);
  const [canScan, setCanScan] = useState(false);
  const [scanning, setScanning] = useState(false);
  const via = useRef<Via>("nfc");
  const [notice, setNotice] = useState("");
  const token = useRef<string | null>(null);
  token.current = session?.token ?? null;

  const api = useMemo(() => createApi(API_URL, () => token.current), []);

  const arrive = useCallback((url: string | null, how: Via = "nfc") => {
    const found = parseTapLink(url);
    if (!found) return;
    via.current = how;
    setCode(found);
    setOutcome(null);
    setNotice("");
  }, []);

  useEffect(() => {
    void (async () => {
      setSession(await loadSession());
      arrive(await Linking.getInitialURL());
      setCanScan(await nfcAvailable());
      setReady(true);
    })();
    const subscription = Linking.addEventListener("url", ({ url }) => arrive(url));
    return () => subscription.remove();
  }, [arrive]);

  async function signIn(email: string, password: string): Promise<string | null> {
    try {
      const done = await api.signIn(email, password, Device.deviceName ?? Device.modelName ?? "Phone");
      await saveSession(done.token, done.full_name);
      setSession({ token: done.token, name: done.full_name });
      setOutcome(null);
      return null;
    } catch (caught) {
      return (caught as Error).message;
    }
  }

  async function signOut() {
    try {
      await api.signOut();
    } catch {
      // The phone forgets the sign-in either way; the server drops it when it expires.
    }
    await clearSession();
    setSession(null);
    setCode(null);
    setOutcome(null);
  }

  async function press() {
    if (!code) return;
    setBusy(true);
    const answer = await checkIn(api, code, via.current);
    setBusy(false);
    if (answer.kind === "sign_in_again") await clearSession();
    setOutcome(answer);
  }

  async function scan() {
    setNotice("");
    const found = await scanGateTag();
    if (found) arrive(`gymflow://tap?c=${encodeURIComponent(found)}`);
    else setNotice("That was not a GymFlow gate tag. Try again, or ask the front desk.");
  }

  function finish() {
    setCode(null);
    setOutcome(null);
  }

  function scanned(found: string) {
    setScanning(false);
    arrive(`gymflow://tap?c=${encodeURIComponent(found)}`, "qr");
  }

  let screen;
  if (!ready) screen = <Starting />;
  else if (scanning && session) screen = <QrScanner onCode={scanned} onCancel={() => setScanning(false)} />;
  else if (!session) screen = <SignInScreen waitingForTag={code !== null} onSignIn={signIn} />;
  else if (code) {
    screen = (
      <CheckInScreen
        name={session.name}
        outcome={outcome}
        busy={busy}
        onCheckIn={press}
        onDone={finish}
        onSignInAgain={() => setSession(null)}
      />
    );
  } else {
    screen = <HomeScreen name={session.name} canScan={canScan} notice={notice} onScan={scan} onScanQr={() => setScanning(true)} onSignOut={signOut} />;
  }

  return (
    <>
      <StatusBar style="light" />
      {screen}
    </>
  );
}
