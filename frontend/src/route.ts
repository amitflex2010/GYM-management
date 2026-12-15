import { useEffect, useState } from "react";

/** The address of a screen. Account links use other paths, so the two never clash. */
export const href = (gymId: string, page: string, item?: string) =>
  `#/g/${gymId}/${page}${item ? `/${item}` : ""}`;

/** Where we are, kept in the address so that reload, back and bookmarks work. */
function readRoute() {
  const [, gym = "", page = "", item = ""] =
    window.location.hash.match(/^#\/g\/([^/]+)\/([^/]+)(?:\/([^/]+))?$/) ?? [];
  return { gym, page, item, platform: window.location.hash === "#/gyms" };
}

export function useRoute() {
  const [route, setRoute] = useState(readRoute);
  useEffect(() => {
    const update = () => setRoute(readRoute());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}

