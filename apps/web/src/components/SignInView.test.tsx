import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SignInView } from "./SignInView";

const noop = async () => {};

function render(
  mode: "dev" | "password",
  failure: "failed" | "blocked" | null = null,
) {
  return renderToStaticMarkup(
    <SignInView
      mode={mode}
      failure={failure}
      signInAsDev={noop}
      signInWithPassword={noop}
    />,
  );
}

describe("SignInView in dev mode", () => {
  const html = render("dev");

  it("offers one button per role", () => {
    expect(html).toContain('value="Consultant"');
    expect(html).toContain('value="Manager"');
    expect(html).toContain('name="role"');
  });

  it("has no password field", () => {
    expect(html).not.toContain('type="password"');
  });
});

describe("SignInView in password mode", () => {
  const html = render("password");

  it("offers an email field and a hidden password field", () => {
    expect(html).toContain('name="email"');
    expect(html).toContain('type="email"');
    expect(html).toContain('type="password"');
    expect(html).toContain('name="password"');
    expect(html).toMatch(/autocomplete="current-password"/i);
  });

  it("links to the forgot-password page", () => {
    expect(html).toContain('href="/forgot-password"');
  });

  it("has no role buttons and no mention of Entra accounts", () => {
    expect(html).not.toContain('name="role"');
    expect(html).not.toMatch(/entra|microsoft/i);
  });
});

describe("the failed-attempt message", () => {
  it("is absent before an attempt", () => {
    expect(render("password")).not.toContain('role="alert"');
  });

  it("is one generic message after a refused attempt", () => {
    const failed = render("password", "failed");
    expect(failed).toContain('role="alert"');
    expect(failed).toContain("The email or password is not correct.");
    // It must not say which part was wrong.
    expect(failed).not.toMatch(
      /unknown|no such|not activated|blocked|too many/i,
    );
  });

  it("says the account is blocked after a blocked attempt", () => {
    const blocked = render("password", "blocked");
    expect(blocked).toContain('role="alert"');
    expect(blocked).toContain(
      "This account is blocked. Ask a Manager to unblock it.",
    );
  });
});

describe("the room for the message", () => {
  const room = (html: string) =>
    [...html.matchAll(/style="min-height:[^"]*"/g)].at(-1)?.[0];

  it("is the same before and after a refused attempt, so the button never moves", () => {
    expect(room(render("password"))).toBeDefined();
    expect(room(render("password", "failed"))).toBe(room(render("password")));
    expect(room(render("password", "blocked"))).toBe(room(render("password")));
  });

  it("is placed above the button", () => {
    const html = render("password", "failed");
    expect(html.indexOf('role="alert"')).toBeLessThan(
      html.indexOf('type="submit"'),
    );
  });
});

describe("the page frame", () => {
  it("has exactly one main", () => {
    for (const mode of ["dev", "password"] as const) {
      expect(render(mode).match(/<main/g)).toHaveLength(1);
    }
  });

  it("has a picture side that is hidden from assistive technology", () => {
    const html = render("password");
    expect(html).toContain('aria-hidden="true"');
    expect(html).toContain("CVs in, client-ready reports out");
  });
});

describe("SignInView product name", () => {
  it("shows CVForge in both modes", () => {
    expect(render("dev")).toContain("CVForge");
    expect(render("password")).toContain("CVForge");
  });
});
