import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TemplatesView } from "./TemplatesView";

describe("TemplatesView", () => {
  const html = renderToStaticMarkup(
    <TemplatesView
      upload={<p>UPLOAD-SLOT</p>}
      versions={<p>VERSIONS-SLOT</p>}
    />,
  );

  it("has the title and both slots", () => {
    expect(html).toContain("<h1>Templates</h1>");
    expect(html).toContain("UPLOAD-SLOT");
    expect(html).toContain("VERSIONS-SLOT");
  });

  it("puts the upload first, so it is on the left, and on top when narrow", () => {
    expect(html.indexOf("UPLOAD-SLOT")).toBeLessThan(
      html.indexOf("VERSIONS-SLOT"),
    );
    expect(html).toContain('class="_columns_');
  });
});
