import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Position } from "../lib/positions";
import { PositionsView } from "./PositionsView";

const noop = async () => null;

const position: Position = {
  id: "11111111-1111-1111-1111-111111111111",
  job_title: "Data Engineer",
  hiring_company: "Acme",
  created_at: "2026-11-15T10:00:00Z",
};

function render(positions: Position[]) {
  return renderToStaticMarkup(
    <PositionsView positions={positions} createAction={noop} />,
  );
}

describe("PositionsView", () => {
  it("shows an empty state and still offers the form", () => {
    const html = render([]);
    expect(html).toContain("No positions yet");
    expect(html).toContain("create the first one");
    expect(html).toContain('name="jobTitle"');
    expect(html).toContain('name="hiringCompany"');
  });

  it("limits and requires both fields in the form", () => {
    const html = render([]);
    expect(html.match(/maxLength="200"/gi)).toHaveLength(2);
    expect(html.match(/required=""/gi)).toHaveLength(2);
  });

  it("lists each position as a link to its page", () => {
    const html = render([position]);
    expect(html).not.toContain("No positions yet");
    expect(html).toContain(`href="/positions/${position.id}"`);
    expect(html).toContain("Data Engineer");
    expect(html).toContain("Acme");
    expect(html).toContain("15 Nov 2026");
  });

  it("escapes what the user typed", () => {
    const html = render([
      { ...position, job_title: "<img src=x onerror=alert(1)>" },
    ]);
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
  });

  it("gives the full title and company on hover, so long ones can be cut short", () => {
    const html = render([
      {
        ...position,
        job_title: "T".repeat(150),
        hiring_company: "C".repeat(150),
      },
    ]);
    expect(html).toContain(`title="${"T".repeat(150)}"`);
    expect(html).toContain(`title="${"C".repeat(150)}"`);
  });

  it("reads Position, Company, Date, in that order, with no dashes between", () => {
    const html = render([position]);
    const title = html.indexOf("Data Engineer");
    const company = html.indexOf("Acme");
    const date = html.indexOf("15 Nov 2026");
    expect(title).toBeGreaterThan(-1);
    expect(title).toBeLessThan(company);
    expect(company).toBeLessThan(date);
    expect(html).not.toContain(">—<");
  });

  it("shows a day only, never a time of day or a time zone", () => {
    const html = render([position]);
    expect(html).not.toMatch(/\d:\d\d/);
    expect(html).not.toContain("UTC");
  });
});
