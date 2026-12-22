export interface Gym {
  gym: string;
  name: string;
}

export interface SignedIn {
  token: string;
  full_name: string;
  gyms: Gym[];
}

export interface Tap {
  result: "checked_in" | "already_checked_in" | "refused";
  gym: string;
  branch: string;
  first_name: string;
  time: string | null;
  reason: string | null;
  code: string | null;
}

/** How the member read the gate code: holding the phone to the tag, or scanning its QR code. */
export type Via = "nfc" | "qr";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
  }
}

type Fetch = typeof fetch;

/** The few server routes the phone may use. The token is read for each call, never kept here. */
export function createApi(baseUrl: string, getToken: () => string | null, fetcher: Fetch = fetch) {
  async function call<T>(method: string, path: string, body?: unknown, signedIn = true): Promise<T> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const token = getToken();
    if (signedIn && token) headers.Authorization = `Bearer ${token}`;
    let response: Response;
    try {
      response = await fetcher(`${baseUrl}/api/v1${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError("Could not reach the gym. Check your connection and try again.", "network", 0);
    }
    if (response.status === 204) return undefined as T;
    let payload: { data?: T; error?: { code?: string; message?: string } } = {};
    try {
      payload = await response.json();
    } catch {
      // not JSON: fall through to the generic message
    }
    if (!response.ok) {
      throw new ApiError(
        payload.error?.message ?? "Something went wrong. Try again.",
        payload.error?.code ?? "error",
        response.status,
      );
    }
    return payload.data as T;
  }

  return {
    signIn: (email: string, password: string, deviceName: string) =>
      call<SignedIn>("POST", "/auth/app-sign-in", { email, password, device_name: deviceName }, false),
    checkIn: (code: string, via: Via = "nfc") => call<Tap>("POST", "/app/check-in", { code, via }),
    me: () => call<{ full_name: string; gyms: Gym[] }>("GET", "/app/me"),
    signOut: () => call<void>("POST", "/app/sign-out", {}),
  };
}

export type Api = ReturnType<typeof createApi>;
