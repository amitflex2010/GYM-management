export type ServiceStatus = "ready" | "database-unavailable" | "unreachable";

export async function fetchServiceStatus(signal?: AbortSignal): Promise<ServiceStatus> {
  try {
    const response = await fetch("/health/ready", { signal });
    if (response.ok) return "ready";
    // Only the API's own 503 means "database down"; other failures come from the proxy.
    const body = await response.json().catch(() => null);
    return body?.error?.code === "not_ready" ? "database-unavailable" : "unreachable";
  } catch {
    return "unreachable";
  }
}

export interface Me {
  email: string;
  full_name: string;
  is_platform_admin: boolean;
  gyms: {
    tenant: { id: string; name: string };
    roles: { role: string; branch_id: string | null; permissions: string[] }[];
    ai_access?: boolean;
  }[];
}

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

function contentType(body: unknown) {
  if (body instanceof Blob) return body.type || "application/octet-stream";
  return "application/json";
}

export const SIGNED_OUT = "gymflow:signed-out";

/** Calls /api/v1. The session cookie is HttpOnly and sent by the browser. */
export async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": contentType(body) },
    body: body === undefined || body instanceof Blob ? body : JSON.stringify(body),
  });
  if (response.status === 204 || response.status === 202) return undefined as T;
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    // The session ran out or was ended elsewhere: the app goes back to the sign-in screen.
    if (response.status === 401 && payload?.error?.code === "not_authenticated") {
      window.dispatchEvent(new Event(SIGNED_OUT));
    }
    throw new ApiError(
      payload?.error?.code ?? "unreachable",
      payload?.error?.details?.[0]?.message ?? payload?.error?.message ?? "The API is unreachable.",
    );
  }
  // Paged lists carry their total alongside the items.
  return (payload.meta ? { items: payload.data, total: payload.meta.total } : payload.data) as T;
}

/** Sends a file as the raw request body. */
export const upload = <T>(method: string, path: string, file: Blob) =>
  send<T>(method, path, file);

const request = <T>(path: string, body?: unknown) =>
  send<T>(body === undefined ? "GET" : "POST", path, body);

export const api = {
  me: () => request<Me>("/auth/me"),
  login: (email: string, password: string) => request<Me>("/auth/login", { email, password }),
  logout: () => request<void>("/auth/logout", {}),
  requestReset: (email: string) => request<void>("/auth/password-reset/request", { email }),
  confirmReset: (token: string, password: string) =>
    request<void>("/auth/password-reset/confirm", { token, new_password: password }),
  acceptInvitation: (token: string, password: string | null) =>
    request<void>("/auth/invitations/accept", { token, password }),
};
