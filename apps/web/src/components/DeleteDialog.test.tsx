import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DeleteDialog } from "./DeleteDialog";

const view = (overrides: Partial<Parameters<typeof DeleteDialog>[0]> = {}) =>
  renderToStaticMarkup(
    <DeleteDialog
      title="Delete Data Engineer?"
      details="All 3 candidates, their CVs and reports will be permanently deleted."
      busy={false}
      error={undefined}
      onConfirm={() => {}}
      onCancel={() => {}}
      {...overrides}
    />,
  );

describe("DeleteDialog", () => {
  it("names what will be removed and says it cannot be undone", () => {
    const html = view();

    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Delete Data Engineer?");
    expect(html).toContain("All 3 candidates");
    expect(html).toContain("cannot be undone");
    expect(html).toContain("Yes, delete");
    expect(html).toContain("Go back");
  });

  it("shows a failure as text, and never the raw code", () => {
    const html = view({ error: "FORBIDDEN" });

    expect(html).toContain('role="alert"');
    expect(html).toContain("Only Managers can delete");
    expect(html).not.toContain("FORBIDDEN");
  });

  it("disables both buttons while the deletion runs", () => {
    expect(view({ busy: true }).match(/disabled=""/g)).toHaveLength(2);
  });
});
