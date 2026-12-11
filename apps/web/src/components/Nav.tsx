import type { Role } from "../lib/auth-callbacks";
import styles from "./Nav.module.css";
import { NavLinks, type NavLink } from "./NavLinks";
import { ThemeTogglePanel } from "./ThemeTogglePanel";
import { Tooltip } from "./Tooltip";
import { Icon } from "./ui/Icon";
import { Logo } from "./ui/Logo";

type NavProps = {
  name: string;
  roles: Role[];
  signOutAction: () => Promise<void>;
};

const ROLE_HELP = {
  Manager:
    "Managers upload and confirm templates, manage accounts and can delete positions and candidates.",
  Consultant:
    "Consultants create positions, upload CVs and download the reports.",
};

/**
 * The sidebar, or a bar at the top on a narrow screen. Links depend on the role, but hiding a
 * link is only a convenience: the API enforces the role on every request.
 */
export function Nav({ name, roles, signOutAction }: NavProps) {
  const isManager = roles.includes("Manager");
  const badge = isManager
    ? "Manager"
    : roles.includes("Consultant")
      ? "Consultant"
      : null;
  const links: NavLink[] = [
    { href: "/positions", label: "Positions", icon: "positions" },
    ...(isManager
      ? ([
          { href: "/templates", label: "Templates", icon: "templates" },
          { href: "/accounts", label: "Accounts", icon: "accounts" },
        ] satisfies NavLink[])
      : []),
  ];
  return (
    <header className={styles.bar}>
      <div className={styles.brand}>
        <Logo />
        <ThemeTogglePanel />
      </div>
      <nav className={styles.links} aria-label="Main">
        <NavLinks links={links} />
      </nav>
      <div className={styles.user}>
        <div className={styles.who}>
          <span className={`truncate ${styles.name}`} title={name}>
            {name}
          </span>
          {badge && (
            <Tooltip text={ROLE_HELP[badge]}>
              <span className="badge badgeBrand">{badge}</span>
            </Tooltip>
          )}
        </div>
        <form action={signOutAction}>
          <button type="submit">
            <Icon name="signOut" size={16} />
            Sign out
          </button>
        </form>
      </div>
    </header>
  );
}

/** Holds the sidebar's place while the session is read, so the page does not jump sideways. */
export function NavPlaceholder() {
  return <div className={styles.bar} aria-hidden="true" />;
}
