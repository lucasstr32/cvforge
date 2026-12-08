import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AnalysingNotice } from "./AnalysingNotice";

describe("AnalysingNotice", () => {
  const html = renderToStaticMarkup(<AnalysingNotice />);

  it("says what is happening and that it can take several minutes", () => {
    expect(html).toContain("Analysing the template…");
    expect(html).toContain("this can take several minutes");
  });

  it("is a polite, busy live region", () => {
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain('aria-busy="true"');
  });

  it("starts the elapsed time at zero, without announcing every tick", () => {
    expect(html).toMatch(/<[^>]*aria-hidden="true"[^>]*>[^<]*0 s/);
  });
});
