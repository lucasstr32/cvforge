import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PositionHeader } from "./PositionHeader";

const html = renderToStaticMarkup(
  <PositionHeader
    company="Contoso Ltd"
    title="Senior Analyst"
    createdAt="2026-11-16T10:00:00Z"
    actions={<button type="button">An action</button>}
  />,
);

describe("PositionHeader", () => {
  it("has the job title as the page title and the company and day under it", () => {
    expect(/<h1[^>]*>(.*)<\/h1>/.exec(html)?.[1]).toBe("Senior Analyst");
    const text = html.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");
    expect(text).toContain("Contoso Ltd · 16 Nov 2026");
  });

  it("links back to the list and shows the actions it is given", () => {
    expect(html).toContain('href="/positions"');
    expect(html).toContain("An action");
  });

  it("shows a day only, never a time of day or a time zone", () => {
    const visible = html.replace(/<[^>]*>/g, ""); // the dateTime attribute is not shown
    expect(visible).not.toMatch(/\d:\d\d/);
    expect(visible).not.toContain("UTC");
  });

  it("escapes what the user typed", () => {
    const bad = renderToStaticMarkup(
      <PositionHeader
        company="<b>x</b>"
        title="<i>t</i>"
        createdAt="2026-11-16T10:00:00Z"
      />,
    );
    expect(bad).not.toContain("<b>");
    expect(bad).not.toContain("<i>");
  });
});
