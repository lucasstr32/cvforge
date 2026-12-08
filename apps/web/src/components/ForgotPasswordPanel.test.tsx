import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ForgotPasswordPanel } from "./ForgotPasswordPanel";

describe("ForgotPasswordPanel", () => {
  it("shows the form and nothing about a signed-in account", () => {
    const html = renderToStaticMarkup(<ForgotPasswordPanel />);
    expect(html).toContain('name="email"');
    expect(html).not.toContain('role="note"');
    expect(html).not.toContain("signed in");
  });
});
