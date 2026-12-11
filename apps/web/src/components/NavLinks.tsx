"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon, type IconName } from "./ui/Icon";

export type NavLink = { href: string; label: string; icon: IconName };

/** The main links. The one for the section being viewed is marked, to the eye and to screen readers. */
export function NavLinks({ links }: { links: NavLink[] }) {
  const pathname = usePathname();
  return (
    <>
      {links.map(({ href, label, icon }) => {
        const current = pathname === href || pathname?.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            aria-current={current ? "page" : undefined}
          >
            <Icon name={icon} />
            {label}
          </Link>
        );
      })}
    </>
  );
}
