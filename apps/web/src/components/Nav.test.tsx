import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Role } from "../lib/auth-callbacks";
import { Nav } from "./Nav";

function render(roles: Role[], name = "Test Person") {
  return renderToStaticMarkup(
    <Nav name={name} roles={roles} signOutAction={async () => {}} />,
  );
}

describe("Nav", () => {
  it("shows Positions to a Consultant and hides Templates", () => {
    const html = render(["Consultant"]);
    expect(html).toContain('href="/positions"');
    expect(html).not.toContain('href="/templates"');
    expect(html).not.toContain('href="/accounts"');
  });

  it("shows Positions and Templates to a Manager", () => {
    const html = render(["Manager"]);
    expect(html).toContain('href="/positions"');
    expect(html).toContain('href="/templates"');
    expect(html).toContain('href="/accounts"');
  });

  it("shows the user's name, the role badge and a sign-out button", () => {
    const html = render(["Consultant"], "Test Person");
    expect(html).toContain("Test Person");
    expect(html).toContain(">Consultant</span>");
    expect(html).toContain("Sign out");
  });

  it("shows the Manager badge to a user who has both roles", () => {
    const html = render(["Consultant", "Manager"]);
    expect(html).toContain(">Manager</span>");
    expect(html).not.toContain(">Consultant</span>");
  });

  it("holds the theme toggle beside the product name, away from Sign out", () => {
    const html = render(["Consultant"]);
    const toggle = html.indexOf(
      'aria-label="Switch between light and dark theme"',
    );
    expect(toggle).toBeGreaterThan(html.indexOf("CVForge"));
    expect(toggle).toBeLessThan(html.indexOf("<nav"));
    expect(html.indexOf("Sign out")).toBeGreaterThan(html.indexOf("</nav>"));
  });

  it("shows the product name at the left of the bar", () => {
    expect(render(["Consultant"])).toContain("CVForge");
  });

  it("explains the role badge on hover and focus", () => {
    expect(render(["Manager"])).toContain('role="tooltip"');
  });

  it("hides Templates from a user without a known role", () => {
    const html = render([]);
    expect(html).toContain('href="/positions"');
    expect(html).not.toContain('href="/templates"');
  });
});
