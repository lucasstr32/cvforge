import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { UploadItem } from "../lib/upload-client";
import { UploadView } from "./UploadView";

function render(items: UploadItem[], busy = false) {
  return renderToStaticMarkup(
    <UploadView items={items} busy={busy} onFiles={() => {}} />,
  );
}

describe("UploadView", () => {
  it("offers a multi-file PDF input and states the limits", () => {
    const html = render([]);
    expect(html).toContain('type="file"');
    expect(html).toContain("multiple");
    expect(html).toContain('accept="application/pdf,.pdf"');
    expect(html).toContain("10 PDF CVs");
    expect(html).toContain("2 MB");
  });

  it("shows no result list before any file is chosen, only a hint", () => {
    const html = render([]);
    expect(html).not.toContain("<ul");
    expect(html).toContain("listed here");
  });

  it("has the results area, of the same class, with or without files", () => {
    // The area is always there, so the table below it never moves.
    const area = (html: string) =>
      /<div class="([^"]*)"[^>]*aria-live/.exec(html)?.[1];
    expect(area(render([]))).toBeDefined();
    expect(area(render([{ name: "a.pdf", state: "accepted" }]))).toBe(
      area(render([])),
    );
  });

  it("shows each file with its state and the reason for a rejection", () => {
    const html = render([
      { name: "a.pdf", state: "accepted" },
      { name: "b.docx", state: "rejected", code: "UNSUPPORTED_FILE" },
      { name: "c.pdf", state: "uploading" },
    ]);
    expect(html).toContain("a.pdf");
    expect(html).toContain("Uploaded");
    expect(html).toContain("This file is not a PDF.");
    expect(html).toContain("Uploading…");
    expect(html).not.toContain("UNSUPPORTED_FILE");
  });

  it("announces changes to screen readers", () => {
    expect(render([{ name: "a.pdf", state: "queued" }])).toContain(
      'aria-live="polite"',
    );
  });

  it("turns the input off while uploading", () => {
    expect(render([], true)).toContain("disabled");
    expect(render([], false)).not.toContain("disabled");
  });

  it("escapes file names", () => {
    const html = render([{ name: "<img src=x>.pdf", state: "queued" }]);
    expect(html).not.toContain("<img");
  });
});
