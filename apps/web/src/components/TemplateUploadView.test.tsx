import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TemplateUploadView } from "./TemplateUploadView";

function render(
  options: { busy?: boolean; error?: string; fileName?: string } = {},
) {
  return renderToStaticMarkup(
    <TemplateUploadView
      busy={options.busy ?? false}
      fileName={options.fileName}
      error={options.error}
      onFiles={() => {}}
      onSubmit={() => {}}
    />,
  );
}

describe("TemplateUploadView", () => {
  it("asks for one Word file and states the limit in plain words", () => {
    const html = render();
    expect(html).toContain('type="file"');
    expect(html).toContain('accept=".docx"');
    expect(html).toContain("required");
    expect(html).not.toContain("multiple");
    expect(html).toContain("5 MB");
    expect(html).toContain("Nothing changes until you confirm");
    expect(html).toContain("Upload and analyse");
  });

  it("shows no error before anything went wrong", () => {
    expect(render()).not.toContain('role="alert"');
  });

  it("shows the message for an error code, never the code", () => {
    const html = render({ error: "TEMPLATE_REJECTED" });
    expect(html).toContain('role="alert"');
    expect(html).toContain("macros");
    expect(html).not.toContain("TEMPLATE_REJECTED");
  });

  it("shows a generic message for text that is not a known code", () => {
    const html = render({ error: "<img src=x>" });
    expect(html).toContain("Something went wrong");
    expect(html).not.toContain("<img");
  });

  it("names the input and shows the chosen file in its own line", () => {
    expect(render()).toContain('aria-label="Template file"');
    expect(render()).toContain("No file chosen yet.");
    const html = render({ fileName: "base.docx" });
    expect(html).toContain("base.docx");
    expect(html).not.toContain("No file chosen yet.");
  });

  it("is no longer required once a file is chosen, as a dropped file is not in the input", () => {
    expect(render()).toContain("required");
    expect(render({ fileName: "base.docx" })).not.toContain("required");
  });

  it("keeps the same room for the message with and without an error", () => {
    const room = (html: string) => /style="min-height:[^"]*"/.exec(html)?.[0];
    expect(room(render())).toBeDefined();
    expect(room(render({ error: "TEMPLATE_REJECTED" }))).toBe(room(render()));
  });

  it("turns the form off and says so while uploading", () => {
    const busy = render({ busy: true });
    expect(busy).toContain("disabled");
    expect(busy).toContain("Uploading…");
    expect(busy).toContain('aria-busy="true"');
    expect(render()).not.toContain("disabled");
    expect(render()).not.toContain("Uploading…");
  });
});
