import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Modal } from "./Modal";

describe("Modal", () => {
  it("is a native dialog labelled by its title, with its content inside", () => {
    const html = renderToStaticMarkup(
      <Modal labelledBy="t" onClose={() => {}}>
        <h2 id="t">Delete it?</h2>
      </Modal>,
    );

    expect(html).toMatch(/^<dialog/);
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain('aria-labelledby="t"');
    expect(html).toContain('<h2 id="t">Delete it?</h2>');
  });
});
