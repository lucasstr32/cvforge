import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AnalysingNotice } from "./AnalysingNotice";

describe("AnalysingNotice", () => {
  const html = renderToStaticMarkup(
    <AnalysingNotice onStop={() => {}} stopping={false} />,
  );

  it("says what is happening and that it can take several minutes", () => {
    expect(html).toContain("Analysing the template…");
    expect(html).toContain("this can take several minutes");
  });

  it("is a polite, busy live region", () => {
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain('aria-busy="true"');
  });

  it("says that the page can be left, and where the template will be", () => {
    expect(html).toContain("You can leave this page");
    expect(html).toContain("under Templates");
  });

  it("offers to stop the analysis, and says so while it does", () => {
    expect(html).toContain(">Stop analysis<");
    const busy = renderToStaticMarkup(
      <AnalysingNotice onStop={() => {}} stopping />,
    );
    expect(busy).toContain("Stopping…");
    expect(busy).toContain("disabled");
  });

  it("tells a refused stop", () => {
    const refused = renderToStaticMarkup(
      <AnalysingNotice
        onStop={() => {}}
        stopping={false}
        error="This analysis has already finished. Refresh the page."
      />,
    );
    expect(refused).toContain('role="alert"');
    expect(refused).toContain("already finished");
  });
});
