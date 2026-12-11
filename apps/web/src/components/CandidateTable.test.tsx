import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CandidateRow } from "../lib/candidates";
import { CandidateTable, type CandidateActions } from "./CandidateTable";

const noActions: CandidateActions = {
  busyId: null,
  error: null,
  onDismissError: () => {},
  onRegenerate: () => {},
  onRegenerateOutdated: () => {},
  onStop: () => {},
  onUploadCv: () => {},
};

const row = (overrides: Partial<CandidateRow>): CandidateRow => ({
  id: "c1",
  display_name: null,
  file_name: "ana.pdf",
  report_id: "r1",
  report_status: "queued",
  error_code: null,
  is_outdated: false,
  download_report_id: null,
  ...overrides,
});

describe("CandidateTable", () => {
  it("says there are no candidates yet", () => {
    expect(
      renderToStaticMarkup(
        <CandidateTable positionId="p1" actions={noActions} candidates={[]} />,
      ),
    ).toContain("No candidates yet");
  });

  it("shows the file name until the name is extracted, then the name", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[
          row({ id: "a" }),
          row({ id: "b", display_name: "Bob Example", file_name: "b.pdf" }),
        ]}
      />,
    );
    expect(html).toContain("ana.pdf");
    expect(html).toContain("Bob Example");
    expect(html).not.toContain("b.pdf");
  });

  it("shows the status as text", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[
          row({ id: "a", report_status: "ready" }),
          row({ id: "b", report_status: "failed" }),
        ]}
      />,
    );
    expect(html).toContain("Ready");
    expect(html).toContain("Failed");
  });

  it("has column headers for screen readers", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[row({})]}
      />,
    );
    expect(html.match(/<th scope="col"/g)).toHaveLength(5);
    expect(html).toMatch(/<th scope="col"[^>]*>Upload updated CV<\/th>/);
  });

  it("escapes a name that holds markup", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[row({ display_name: "<script>alert(1)</script>" })]}
      />,
    );
    expect(html).not.toContain("alert(1)</script>");
    expect(html).toContain("&lt;script&gt;");
  });

  it("shows the catalog message under a failed report", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[
          row({ id: "a", report_status: "failed", error_code: "AI_BUSY" }),
        ]}
      />,
    );
    expect(html).toContain("Failed");
    expect(html).toContain("The AI service is busy");
  });

  it("shows an outdated report as Outdated", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[
          row({ id: "a", report_status: "ready", is_outdated: true }),
        ]}
      />,
    );
    expect(html).toContain("Outdated");
    expect(html).not.toContain("Ready");
  });

  it("links the download to the newest ready report that is not superseded", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[
          row({ id: "a", report_id: "r-new", download_report_id: "r-old" }),
          row({ id: "b", report_id: "r-queued", download_report_id: null }),
          row({ id: "c", report_status: "failed", report_id: "r-failed" }),
        ]}
        positionId="p1"
        actions={noActions}
      />,
    );
    // While a new report is made, the link still points at the previous one.
    expect(html).toContain('href="/api/reports/r-old/file"');
    expect(html).not.toContain("r-new");
    expect(html).not.toContain("r-queued");
    expect(html).not.toContain("r-failed");
  });

  it("offers Download all only when a report is ready", () => {
    const none = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({})]}
        positionId="p1"
        actions={noActions}
      />,
    );
    const some = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ report_status: "ready", download_report_id: "r1" })]}
        positionId="p1"
        actions={noActions}
      />,
    );
    expect(none).not.toContain("Download all");
    expect(some).toContain("Download all");
    expect(some).toContain('href="/api/positions/p1/download"');
  });

  it("names whose report each Download link is for", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[
          row({
            display_name: "Bob Example",
            report_status: "ready",
            download_report_id: "r1",
          }),
        ]}
        positionId="p1"
        actions={noActions}
      />,
    );
    expect(html).toContain('aria-label="Download report for Bob Example"');
  });

  it("shows the report link as an icon, not as text", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ report_status: "ready", download_report_id: "r1" })]}
        positionId="p1"
        actions={noActions}
      />,
    );
    const link = html.slice(html.indexOf('href="/api/reports/r1/file"'));
    expect(link.slice(0, link.indexOf("</a>"))).toContain("<svg");
    expect(link.slice(0, link.indexOf("</a>"))).not.toContain(">Download<");
  });

  it("offers both actions once the latest report is final, and not while it is in progress", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[
          row({ id: "a", display_name: "Ana Example", report_status: "ready" }),
          row({
            id: "b",
            display_name: "Bob Example",
            report_status: "failed",
          }),
          row({
            id: "c",
            display_name: "Cy Example",
            report_status: "extracting",
          }),
        ]}
        positionId="p1"
        actions={noActions}
      />,
    );
    expect(html).toContain('aria-label="Generate again for Ana Example"');
    expect(html).toContain('aria-label="Upload updated CV for Ana Example"');
    expect(html).toContain('aria-label="Generate again for Bob Example"');
    expect(html).not.toContain('Generate again for Cy Example"');
    expect(html).not.toContain('Upload updated CV for Cy Example"');
    expect(html).toContain('aria-label="Stop the report for Cy Example"');
  });

  it("disables the actions while one is running", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ report_status: "ready" })]}
        positionId="p1"
        actions={{ ...noActions, busyId: "c1" }}
      />,
    );
    expect(html.match(/disabled=""/g)).toHaveLength(2);
  });

  it("tells a failed action in a toast that names the candidate, not in a row", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[
          row({ id: "a", display_name: "Ana Example", report_status: "ready" }),
          row({ id: "b", display_name: "Bob Example", report_status: "ready" }),
        ]}
        positionId="p1"
        actions={{
          ...noActions,
          error: { id: "a", code: "INVALID_STATE" },
        }}
      />,
    );
    expect(html.match(/role="alert"/g)).toHaveLength(1);
    expect(html).toContain(
      "Ana Example: A report is being made for this candidate",
    );
    expect(html).not.toContain("Bob Example: ");
    // Not inside the table: a row never grows because of a message.
    const table = html.slice(html.indexOf("<table"), html.indexOf("</table>"));
    expect(table).not.toContain('role="alert"');
  });

  it("shows no toast text while no action has failed", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ report_status: "ready" })]}
        positionId="p1"
        actions={noActions}
      />,
    );
    expect(html).not.toContain('role="alert"');
    expect(html).toContain('aria-live="polite"'); // the region is there for the next one
  });

  it("gives the reason of a failed report on one cut line with the full text in a tooltip, and says it once to a screen reader", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ report_status: "failed", error_code: "AI_BUSY" })]}
        positionId="p1"
        actions={noActions}
      />,
    );
    const message = "The AI service is busy right now.";
    // On the line and in its tooltip, and nowhere else (the badge has no tooltip of its own).
    expect(html.split(message)).toHaveLength(3);
    expect(html).toMatch(/class="truncate[^"]*"[^>]*>The AI service is busy/);
    expect(html).toMatch(/role="tooltip"[^>]*>The AI service is busy/);
  });

  it("offers Delete only when the caller allows it, in any status", () => {
    const candidates = [
      row({ id: "a", display_name: "Ana Example", report_status: "queued" }),
    ];
    const without = renderToStaticMarkup(
      <CandidateTable
        candidates={candidates}
        positionId="p1"
        actions={noActions}
      />,
    );
    const withDelete = renderToStaticMarkup(
      <CandidateTable
        candidates={candidates}
        positionId="p1"
        actions={{ ...noActions, onDelete: () => {} }}
      />,
    );

    expect(without).not.toContain("Delete");
    expect(withDelete).toContain('aria-label="Delete Ana Example"');
    // An icon, not the word: the label names it.
    const button = withDelete.slice(
      withDelete.indexOf('aria-label="Delete Ana Example"'),
    );
    expect(button.slice(0, button.indexOf("</button>"))).toContain("<svg");
    expect(button.slice(0, button.indexOf("</button>"))).not.toContain(
      ">Delete<",
    );
  });

  it("announces a status change, so polling is heard by screen readers", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[row({ id: "a", report_status: "ready" })]}
      />,
    );

    expect(html).toMatch(/<span[^>]*role="status"[^>]*>Ready</);
  });

  it("keeps a long name on one line and gives the full name on hover", () => {
    const name = "A very long candidate name ".repeat(5).trim();
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[row({ display_name: name })]}
      />,
    );
    expect(html).toContain(`class="truncate" title="${name}"`);
  });

  it("explains each status in a tooltip", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[
          row({ id: "a", report_status: "ready", download_report_id: "r1" }),
          row({ id: "b", report_status: "extracting" }),
          row({ id: "c", report_status: "failed", error_code: "NOT_A_CV" }),
          row({ id: "d", report_status: "ready", is_outdated: true }),
        ]}
      />,
    );
    expect(html).toContain("usually 1–2 minutes");
    expect(html).toContain("made with an earlier template version");
    expect(html.match(/role="tooltip"/g)!.length).toBeGreaterThanOrEqual(4);
  });

  it("styles the Download all link as a button link", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        positionId="p1"
        actions={noActions}
        candidates={[row({ report_status: "ready", download_report_id: "r1" })]}
      />,
    );
    expect(html).toMatch(
      /<a class="buttonLink[^"]*"[^>]*>(<svg[^>]*>.*?<\/svg>)?Download all/,
    );
  });

  it("offers Stop, not Generate again, while the latest report is in progress", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[
          row({
            id: "c",
            display_name: "Cy Example",
            report_status: "extracting",
          }),
          row({ id: "a", display_name: "Ana Example", report_status: "ready" }),
        ]}
        positionId="p1"
        actions={noActions}
      />,
    );
    expect(html).toContain('aria-label="Stop the report for Cy Example"');
    expect(html).not.toContain('aria-label="Stop the report for Ana Example"');
    expect(html).not.toContain('aria-label="Generate again for Cy Example"');
    expect(html).toContain('aria-label="Generate again for Ana Example"');
  });

  it("shows a stopped report as Stopped in a neutral badge, with how to go on", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ report_status: "failed", error_code: "STOPPED" })]}
        positionId="p1"
        actions={noActions}
      />,
    );
    expect(html).toContain(">Stopped<");
    expect(html).not.toContain(">Failed<");
    expect(html).not.toContain("badgeFailed");
    expect(html).toContain("You can generate it again.");
    expect(html).toContain('aria-label="Generate again for ana.pdf"');
  });

  it("tells a refused stop in its own words, naming the candidate", () => {
    const html = renderToStaticMarkup(
      <CandidateTable
        candidates={[row({ id: "a", display_name: "Ana Example" })]}
        positionId="p1"
        actions={{
          ...noActions,
          error: { id: "a", code: "INVALID_STATE", stop: true },
        }}
      />,
    );
    expect(html).toContain(
      "Ana Example: This report has already finished. Refresh the page.",
    );
    expect(html).not.toContain("being made");
  });
});
