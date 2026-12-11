import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ThemeToggleView } from "./ThemeToggleView";

describe("ThemeToggleView", () => {
  const html = renderToStaticMarkup(<ThemeToggleView onToggle={() => {}} />);

  it("is a labelled button that does not submit a form", () => {
    expect(html).toContain('type="button"');
    expect(html).toContain('aria-label="Switch between light and dark theme"');
  });

  it("explains itself with the app tooltip, not a native title", () => {
    expect(html).toContain('role="tooltip"');
    expect(html).toContain("Switch between light and dark theme");
    expect(html).not.toContain("title=");
  });

  it("holds both icons, so CSS picks the one for the current theme", () => {
    expect(html).toContain('data-icon="sun"');
    expect(html).toContain('data-icon="moon"');
  });
});
