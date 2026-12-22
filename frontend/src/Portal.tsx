import { useEffect, useState, type ReactNode } from "react";
import { AiAccess } from "./AiAccess";
import type { Me } from "./api";
import { Assistant } from "./Assistant";
import { Attendance } from "./Attendance";
import { Classes } from "./Classes";
import { Dashboard } from "./Dashboard";
import { GymSettings } from "./GymSettings";
import { Brand, Icon, initials, type IconName } from "./icons";
import { Members } from "./Members";
import { Notifications } from "./Notifications";
import { PlatformAdmin } from "./PlatformAdmin";
import { href, useRoute } from "./route";
import { MemberPortal } from "./MemberPortal";
import { Staff } from "./Staff";
import { Today } from "./Today";
import { GymName, PageTitle } from "./ui";
import { Workouts } from "./Workouts";

type Gym = Me["gyms"][number];

export interface Access {
  has: (permission: string) => boolean;
  isStaff: boolean;
  isTrainer: boolean;
  aiAccess: boolean;
}

function accessTo(gym: Gym): Access {
  const granted = new Set(gym.roles.flatMap((r) => r.permissions));
  return {
    has: (permission) => granted.has(permission),
    isStaff: gym.roles.some((r) => r.role !== "member"),
    isTrainer: gym.roles.some((r) => r.role === "trainer"),
    aiAccess: gym.ai_access === true,
  };
}

interface Entry {
  group: string;
  page: string;
  label: string;
  title?: string;
  show: (access: Access) => boolean;
}

const staff = (a: Access) => a.isStaff;
const may = (permission: string) => (a: Access) => a.has(permission);

/** Offering a screen is a convenience only: the server checks every request again. */
const ENTRIES: Entry[] = [
  { group: "Overview", page: "dashboard", label: "Dashboard", show: may("member:read") },
  { group: "Front desk", page: "today", label: "Today", show: staff },
  { group: "Front desk", page: "checkin", label: "Check-in", title: "Check-in and visits", show: may("attendance:read") },
  { group: "Front desk", page: "classes", label: "Classes", show: (a) => a.has("class:read") || a.isTrainer },
  { group: "Members", page: "members", label: "Members", show: may("member:read") },
  { group: "Members", page: "renewals", label: "Renewals", show: may("member:read") },
  { group: "Members", page: "workouts", label: "Workouts", show: (a) => a.has("workout:coach") || a.has("workout:manage") },
  { group: "Money", page: "dues", label: "Dues", show: may("billing:read") },
  { group: "Money", page: "reports", label: "Reports", title: "Financial reports", show: may("billing:admin") },
  { group: "Gym", page: "staff", label: "Staff", show: (a) => a.has("staff:read") || a.isTrainer },
  { group: "Gym", page: "reminders", label: "Reminders", show: may("config:manage") },
  { group: "Gym", page: "settings", label: "Settings", title: "Gym settings", show: may("branch:configure") },
  { group: "Tools", page: "assistant", label: "Assistant", show: staff },
  { group: "Tools", page: "ai-access", label: "AI access", show: (a) => a.aiAccess },
];

/** One line under each title, saying what the screen is for. */
const ABOUT: Record<string, string> = {
  checkin: "Let members in and see who is on the floor.",
  classes: "The timetable, bookings and waiting lists.",
  members: "Everyone on the books, their memberships and payments.",
  renewals: "Memberships about to end, or ended and not renewed.",
  workouts: "Exercises, plans and what trainers have assigned.",
  dues: "Members with money still to pay.",
  reports: "What was billed, collected and refunded.",
  staff: "Colleagues, trainers and the weekly rota.",
  reminders: "Emails about expiry, dues and classes.",
  settings: "Your gym's profile, branches, hours, plans and rules.",
  assistant: "Ask questions about your gym in plain words.",
  "ai-access": "Tokens that let AI assistants work with your data.",
};

/** Members get their own portal; everyone else the staff one. */
export function Portal(props: { me: Me; onSignOut: () => void; onChange: () => void }) {
  const route = useRoute();
  const gym = props.me.gyms.find((g) => g.tenant.id === route.gym) ?? props.me.gyms[0];
  const access = gym && accessTo(gym);
  if (gym && access && !access.isStaff && access.has("portal:self") && !props.me.is_platform_admin) {
    return <MemberPortal me={props.me} gym={gym} onSignOut={props.onSignOut} />;
  }
  return <StaffPortal {...props} />;
}

function StaffPortal(props: { me: Me; onSignOut: () => void; onChange: () => void }) {
  const { me } = props;
  const route = useRoute();
  const [menu, setMenu] = useState(false);
  const gym = me.gyms.find((g) => g.tenant.id === route.gym) ?? me.gyms[0];
  const access = gym && accessTo(gym);
  const offered = access ? ENTRIES.filter((e) => e.show(access)) : [];
  const administering = me.is_platform_admin && (route.platform || !offered.length);
  const entry = administering
    ? undefined
    : (offered.find((e) => e.page === route.page) ?? offered[0]);
  const title = administering ? "Manage gyms" : (entry?.title ?? entry?.label ?? "GymFlow");

  useEffect(() => {
    setMenu(false);
    document.title = `${title} - GymFlow`;
  }, [title, gym?.tenant.id]);

  const roles = gym?.roles.map((r) => r.role.replace("_", " "));

  return (
    <div className={menu ? "shell menu-open" : "shell"}>
      <header className="topbar">
        <Brand />
        <button type="button" aria-expanded={menu} onClick={() => setMenu(!menu)}>
          {menu ? "Close" : "Menu"}
        </button>
      </header>
      {menu && <div className="scrim" aria-hidden="true" onClick={() => setMenu(false)} />}
      <aside className="side" onKeyDown={(e) => e.key === "Escape" && setMenu(false)}>
        <Brand />
        {me.gyms.length > 1 ? (
          <select
            aria-label="Gym"
            value={gym.tenant.id}
            onChange={(e) => (window.location.hash = href(e.target.value, "dashboard"))}
          >
            {me.gyms.map((g) => (
              <option key={g.tenant.id} value={g.tenant.id}>
                {g.tenant.name}
              </option>
            ))}
          </select>
        ) : (
          gym && <span className="gym-name">{gym.tenant.name}</span>
        )}
        <nav aria-label="Main" onClick={() => setMenu(false)}>
          {[...new Set(offered.map((e) => e.group))].map((group) => (
            <div key={group}>
              <h2>{group}</h2>
              {offered
                .filter((e) => e.group === group)
                .map((e) => (
                  <a
                    key={e.page}
                    href={href(gym.tenant.id, e.page)}
                    aria-current={e === entry ? "page" : undefined}
                  >
                    <Icon name={e.page as IconName} />
                    {e.label}
                  </a>
                ))}
            </div>
          ))}
          {me.is_platform_admin && (
            <div>
              <h2>Platform</h2>
              <a href="#/gyms" aria-current={administering ? "page" : undefined}>
                <Icon name="gyms" />
                Manage gyms
              </a>
            </div>
          )}
        </nav>
        <div className="who">
          <button type="button" onClick={props.onSignOut}>
            Sign out
          </button>
        </div>
      </aside>
      <main className="work">
        <div className="page">
          <p className="account" title={me.email}>
            <span className="avatar" aria-hidden="true">
              {initials(me.full_name)}
            </span>
            <span>
              Signed in as {me.full_name}
              {roles && `, ${roles.join(" and ")}`}
            </span>
          </p>
          {entry?.page !== "today" && entry?.page !== "dashboard" && (
            <div className="page-head">
              <div>
                <h1>{title}</h1>
                {entry && <p>{ABOUT[entry.page]}</p>}
              </div>
            </div>
          )}
          <GymName.Provider value={gym?.tenant.name ?? ""}>
          <PageTitle.Provider value={title}>
          {administering ? (
            <PlatformAdmin me={me} onChange={props.onChange} />
          ) : entry && access ? (
            // A new key per gym and page: nothing from one gym can linger on another's screen.
            <Screen
              // Settings keeps its tabs in the address; a change of tab must not rebuild the page.
              key={`${gym.tenant.id}/${entry.page}/${entry.page === "settings" ? "" : route.item}`}
              gym={gym}
              page={entry.page}
              item={route.item}
              access={access}
            />
          ) : (
            <p>Your account has no access to a gym yet.</p>
          )}
          </PageTitle.Provider>
          </GymName.Provider>
        </div>
      </main>
    </div>
  );
}

function Screen(props: { gym: Gym; page: string; item: string; access: Access }) {
  const { gym, access } = props;
  const id = gym.tenant.id;
  const can = { has: access.has };
  const gymWide = (permission: string) =>
    gym.roles.some((r) => !r.branch_id && r.permissions.includes(permission));
  const screens: Record<string, () => ReactNode> = {
    dashboard: () => <Dashboard gymId={id} access={access} />,
    today: () => <Today gymId={id} access={access} />,
    checkin: () => <Attendance gymId={id} can={can} />,
    classes: () => (
      <Classes
        gymId={id}
        viewer={{ can, gymWide: gymWide("class:manage"), isTrainer: access.isTrainer }}
      />
    ),
    members: () => <Members gymId={id} can={can} open={props.item} />,
    renewals: () => <Members gymId={id} can={can} initial="renewals" />,
    dues: () => <Members gymId={id} can={can} initial="dues" />,
    reports: () => <Members gymId={id} can={can} initial="reports" />,
    workouts: () => <Workouts gymId={id} isTrainer={access.isTrainer} />,
    staff: () => (
      <Staff
        gymId={id}
        viewer={{
          can,
          gymWide: gymWide("user:manage"),
          isOwner: gym.roles.some((r) => r.role === "gym_owner"),
          isTrainer: access.isTrainer,
        }}
      />
    ),
    reminders: () => <Notifications gymId={id} />,
    settings: () => (
      <GymSettings
        gymId={id}
        can={can}
        tab={props.item}
        onTab={(tab) => (window.location.hash = href(id, "settings", tab))}
      />
    ),
    assistant: () => <Assistant gymId={id} />,
    "ai-access": () => <AiAccess gymId={id} />,
  };
  return <>{screens[props.page]()}</>;
}
