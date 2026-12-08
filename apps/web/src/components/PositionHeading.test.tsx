import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PositionHeading } from "./PositionHeading";

const html = renderToStaticMarkup(
  <PositionHeading
    company="Contoso Ltd"
    title="Senior Analyst"
    createdAt="2026-11-16T10:00:00Z"
  />,
);

describe("PositionHeading", () => {
  it("reads Company — Position — Date in one heading", () => {
    const heading = /<h1[^>]*>(.*)<\/h1>/.exec(html)?.[1] ?? "";
    const text = heading.replace(/<[^>]*>/g, "");
    expect(text).toBe("Contoso Ltd — Senior Analyst — 16 Nov 2026");
  });

  it("shows a day only, never a time of day or a time zone", () => {
    const visible = html.replace(/<[^>]*>/g, ""); // the dateTime attribute is not shown
    expect(visible).not.toMatch(/\d:\d\d/);
    expect(visible).not.toContain("UTC");
    expect(html).not.toContain("title=");
  });

  it("escapes what the user typed", () => {
    const bad = renderToStaticMarkup(
      <PositionHeading
        company="<b>x</b>"
        title="t"
        createdAt="2026-11-16T10:00:00Z"
      />,
    );
    expect(bad).not.toContain("<b>");
  });
});
