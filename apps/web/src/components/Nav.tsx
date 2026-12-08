import type { Role } from "../lib/auth-callbacks";
import styles from "./Nav.module.css";
import { NavLinks } from "./NavLinks";
import { ThemeTogglePanel } from "./ThemeTogglePanel";
import { Tooltip } from "./Tooltip";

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
 * The top bar. Links depend on the role, but hiding a link is only a convenience: the API
 * enforces the role on every request.
 */
export function Nav({ name, roles, signOutAction }: NavProps) {
  const isManager = roles.includes("Manager");
  const badge = isManager
    ? "Manager"
    : roles.includes("Consultant")
      ? "Consultant"
      : null;
  const links = [
    { href: "/positions", label: "Positions" },
    ...(isManager
      ? [
          { href: "/templates", label: "Templates" },
          { href: "/accounts", label: "Accounts" },
        ]
      : []),
  ];
  return (
    <header className={styles.bar}>
      <div className={styles.left}>
        <span className={styles.product}>CVForge</span>
        <nav className={styles.links} aria-label="Main">
          <NavLinks links={links} />
        </nav>
      </div>
      <div className={styles.user}>
        <span className={`truncate ${styles.name}`} title={name}>
          {name}
        </span>
        {badge && (
          <Tooltip text={ROLE_HELP[badge]}>
            <span className={styles.badge}>{badge}</span>
          </Tooltip>
        )}
        <ThemeTogglePanel />
        <form action={signOutAction}>
          <button type="submit">Sign out</button>
        </form>
      </div>
    </header>
  );
}
