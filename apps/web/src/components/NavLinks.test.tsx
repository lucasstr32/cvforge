import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const pathname = vi.hoisted(() => ({ current: "/positions/abc" }));
vi.mock("next/navigation", () => ({ usePathname: () => pathname.current }));

import { NavLinks } from "./NavLinks";

const LINKS = [
  { href: "/positions", label: "Positions" },
  { href: "/templates", label: "Templates" },
];

describe("NavLinks", () => {
  it("marks the link of the current section with aria-current", () => {
    pathname.current = "/positions/abc";
    const html = renderToStaticMarkup(<NavLinks links={LINKS} />);
    expect(html.match(/aria-current="page"/g)).toHaveLength(1);
    const current = /<a [^>]*aria-current="page"[^>]*>([^<]*)</.exec(html);
    expect(current?.[1]).toBe("Positions");
  });

  it("marks nothing on a page outside the links", () => {
    pathname.current = "/accounts";
    expect(renderToStaticMarkup(<NavLinks links={LINKS} />)).not.toContain(
      "aria-current",
    );
  });
});
