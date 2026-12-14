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
