import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { UploadItem } from "../lib/upload-client";
import { UploadView } from "./UploadView";

function render(items: UploadItem[], busy = false) {
  return renderToStaticMarkup(
    <UploadView
      items={items}
      busy={busy}
      dragging={false}
      onFiles={() => {}}
      onDraggingChange={() => {}}
    />,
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

  it("shows no result list before any file is chosen", () => {
    expect(render([])).not.toContain("<ul");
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
