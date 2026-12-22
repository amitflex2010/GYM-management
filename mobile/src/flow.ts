import { ApiError, type Api, type Tap, type Via } from "./api";

/** What the check-in screen shows after the button is pressed. */
export type Outcome =
  | { kind: "done"; tap: Tap }
  | { kind: "refused"; tap: Tap }
  | { kind: "sign_in_again" }
  | { kind: "bad_tag"; message: string }
  | { kind: "error"; message: string };

/**
 * Sends one check-in and turns every possible answer into something a person can act on.
 * A refusal (membership ended, branch closed) is an answer, not an error, and is never retried.
 */
export async function checkIn(api: Api, code: string, via: Via = "nfc"): Promise<Outcome> {
  try {
    const tap = await api.checkIn(code, via);
    return tap.result === "refused" ? { kind: "refused", tap } : { kind: "done", tap };
  } catch (caught) {
    if (!(caught instanceof ApiError)) return { kind: "error", message: "Something went wrong. Try again." };
    if (caught.status === 401) return { kind: "sign_in_again" };
    if (caught.code === "unknown_tag") return { kind: "bad_tag", message: caught.message };
    return { kind: "error", message: caught.message };
  }
}
