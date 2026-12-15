/** Line icons drawn on a 24 by 24 grid. They decorate a word and never replace it. */
const PATHS = {
  dashboard: "M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z",
  today: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8M12 2v2M12 20v2M4.900 4.900l1.400 1.400M17.700 17.700l1.400 1.400M2 12h2M20 12h2M4.900 19.100l1.400-1.400M17.700 6.300l1.400-1.400",
  checkin: "M10 4h9v16h-9M3 12h11M11 8l4 4-4 4",
  classes: "M4 6h16v14H4zM4 10h16M8 3v5M16 3v5",
  members: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M3 20c0-3.5 2.7-6 6-6s6 2.500 6 6M16 4.5a3.5 3.5 0 0 1 0 6.500M17.500 14.500c2 .8 3.500 2.800 3.500 5.500",
  renewals: "M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5",
  workouts: "M3 9v6M6 6v12M18 6v12M21 9v6M6 12h12",
  dues: "M4 6h16v12H4zM4 10h16M7 15h4",
  reports: "M4 20h16M7 17v-6M12 17V5M17 17v-9",
  staff: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8M4 20c0-4 3.500-6 8-6s8 2 8 6",
  reminders: "M6 10a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6M10 20h4",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  assistant: "M4 5h16v11H10l-5 4v-4H4zM9 10.500h.01M12 10.500h.01M15 10.500h.01",
  "ai-access": "M14 10a4 4 0 1 0-3.500 4L12 14v2h2v2h2v2h4v-4l-6.200-6M8 8h.01",
  gyms: "M4 20V5h10v15M14 10h6v10M2 20h20M7 9h4M7 13h4",
  money: "M12 3v18M16.500 7c-.800-1.300-2.400-2-4.500-2-2.600 0-4.500 1.300-4.500 3.300 0 4.700 9.500 2.400 9.500 7.200 0 2.100-2 3.500-5 3.500-2.300 0-4.100-.900-4.900-2.400",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18M12 7v5l3.500 2",
  trend: "M3 17l6-6 4 4 8-8M15 7h6v6",
};

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

export function Brand() {
  return (
    <span className="brand">
      <span className="mark" aria-hidden="true">
        <Icon name="workouts" />
      </span>
      GymFlow
    </span>
  );
}

export const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join("");
