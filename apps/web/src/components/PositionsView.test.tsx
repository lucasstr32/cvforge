import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Position } from "../lib/positions";
import { PositionsView } from "./PositionsView";

const noop = async () => {};

const position: Position = {
  id: "11111111-1111-1111-1111-111111111111",
  job_title: "Data Engineer",
  hiring_company: "Acme",
  created_at: "2026-11-15T10:00:00Z",
};

function render(positions: Position[], error?: string) {
  return renderToStaticMarkup(
    <PositionsView positions={positions} error={error} createAction={noop} />,
  );
}

describe("PositionsView", () => {
  it("shows an empty state and still offers the form", () => {
    const html = render([]);
    expect(html).toContain("No positions yet");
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

  it("shows no error unless there is one", () => {
    expect(render([])).not.toContain('role="alert"');
  });

  it("shows the message for the error code, not the code", () => {
    const html = render([], "INVALID_INPUT");
    expect(html).toContain('role="alert"');
    expect(html).toMatch(/job title.*hiring company/i);
    expect(html).not.toContain("INVALID_INPUT");
  });

  it("shows the generic message for a code it does not know", () => {
    const html = render([], "<script>alert(1)</script>");
    expect(html).toContain("Something went wrong. Please try again.");
    // React adds its own script for forms, so look for the text that was passed in.
    expect(html).not.toContain("alert(1)");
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

  it("reads Company — Position — Date, in that order", () => {
    const html = render([position]);
    const company = html.indexOf("Acme");
    const title = html.indexOf("Data Engineer");
    const date = html.indexOf("15 Nov 2026");
    expect(company).toBeGreaterThan(-1);
    expect(company).toBeLessThan(title);
    expect(title).toBeLessThan(date);
    expect(html.match(/>—</g)).toHaveLength(2);
  });

  it("shows a day only, never a time of day or a time zone", () => {
    const html = render([position]);
    expect(html).not.toMatch(/\d:\d\d/);
    expect(html).not.toContain("UTC");
  });
});
