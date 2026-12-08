import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ThemeToggleView } from "./ThemeToggleView";

describe("ThemeToggleView", () => {
  const html = renderToStaticMarkup(<ThemeToggleView onToggle={() => {}} />);

  it("is a labelled button that does not submit a form", () => {
    expect(html).toContain('type="button"');
    expect(html).toContain('aria-label="Switch between light and dark theme"');
  });

  it("holds both icons, so CSS picks the one for the current theme", () => {
    expect(html).toContain('data-icon="sun"');
    expect(html).toContain('data-icon="moon"');
  });
});
