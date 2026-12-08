import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SetPasswordPanel } from "./SetPasswordPanel";

describe("SetPasswordPanel", () => {
  it("shows the form and nothing about a signed-in account", () => {
    const html = renderToStaticMarkup(
      <SetPasswordPanel signOutAction={async () => {}} />,
    );
    expect(html).toContain('name="password"');
    expect(html).not.toContain('role="note"');
    expect(html).not.toContain("signed in");
  });
});
