import { parseTapLink } from "./links";

type Nfc = typeof import("react-native-nfc-manager");

/**
 * The NFC module only exists in a development build. In Expo Go it is missing, so it is loaded
 * on demand and the app simply behaves as a phone without NFC (no Scan button).
 */
function load(): Nfc | null {
  try {
    return require("react-native-nfc-manager") as Nfc;
  } catch {
    return null;
  }
}

/** Whether this phone has NFC at all (the Scan button is hidden when it does not). */
export async function nfcAvailable(): Promise<boolean> {
  try {
    const nfc = load();
    if (!nfc || !(await nfc.default.isSupported())) return false;
    await nfc.default.start();
    return true;
  } catch {
    return false;
  }
}

/**
 * Waits for the member to hold the phone to a gate tag and returns its code, or null if the tag
 * is not a GymFlow tag or the scan was cancelled. This is the way in on iPhones, and the
 * fallback on Android if tapping did not open the app.
 */
export async function scanGateTag(): Promise<string | null> {
  const nfc = load();
  if (!nfc) return null;
  const { default: NfcManager, Ndef, NfcTech } = nfc;
  try {
    await NfcManager.requestTechnology(NfcTech.Ndef);
    const tag = await NfcManager.getTag();
    for (const record of tag?.ndefMessage ?? []) {
      const link = Ndef.uri.decodePayload(Uint8Array.from(record.payload));
      const code = parseTapLink(typeof link === "string" ? link : null);
      if (code) return code;
    }
    return null;
  } catch {
    return null;
  } finally {
    await NfcManager.cancelTechnologyRequest().catch(() => undefined);
  }
}
