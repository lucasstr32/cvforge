import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TemplateUploadView } from "./TemplateUploadView";

function render(options: { busy?: boolean; error?: string } = {}) {
  return renderToStaticMarkup(
    <TemplateUploadView
      busy={options.busy ?? false}
      error={options.error}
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
    expect(html).toContain("Upload and analyze");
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

  it("turns the form off and says so while uploading", () => {
    const busy = render({ busy: true });
    expect(busy).toContain("disabled");
    expect(busy).toContain("Uploading…");
    expect(busy).toContain('aria-busy="true"');
    expect(render()).not.toContain("disabled");
    expect(render()).not.toContain("Uploading…");
  });
});
