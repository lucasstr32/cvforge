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

describe("SignInView product name", () => {
  it("shows CVForge in both modes", () => {
    expect(render("dev")).toContain("CVForge");
    expect(render("password")).toContain("CVForge");
  });
});
