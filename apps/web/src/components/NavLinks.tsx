"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

type NavLinksProps = { links: { href: string; label: string }[] };

/** The bar's links. The one for the section being viewed is marked, to the eye and to screen readers. */
export function NavLinks({ links }: NavLinksProps) {
  const pathname = usePathname();
  return (
    <>
      {links.map(({ href, label }) => {
        const current = pathname === href || pathname?.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            aria-current={current ? "page" : undefined}
          >
            {label}
          </Link>
        );
      })}
    </>
  );
}
