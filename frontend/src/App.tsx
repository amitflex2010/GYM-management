import { useEffect, useState } from "react";
import { fetchServiceStatus, type ServiceStatus } from "./api";

const MESSAGES: Record<ServiceStatus, string> = {
  ready: "API and database are ready.",
  "database-unavailable": "API is running, but the database is unavailable.",
  unreachable: "API is unreachable.",
};

export function App() {
  const [status, setStatus] = useState<ServiceStatus | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchServiceStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) setStatus(result);
    });
    return () => controller.abort();
  }, []);

  return (
    <main>
      <h1>GymFlow</h1>
      <p role="status">{status ? MESSAGES[status] : "Checking system status…"}</p>
    </main>
  );
}
