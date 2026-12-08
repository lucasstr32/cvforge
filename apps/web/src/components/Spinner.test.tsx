import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Spinner } from "./Spinner";

describe("Spinner", () => {
  const html = renderToStaticMarkup(<Spinner label="Uploading…" />);

  it("shows the label as text, so the wait is never only an animation", () => {
    expect(html).toContain("Uploading…");
  });

  it("hides the moving part from screen readers", () => {
    expect(html).toMatch(/<span[^>]*aria-hidden="true"/);
  });
});
