// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CandidateRow } from "../lib/candidates";
import { CandidateTable, type CandidateActions } from "./CandidateTable";

const row = (id: string, rest: Partial<CandidateRow> = {}): CandidateRow => ({
  id,
  display_name: `Candidate ${id}`,
  file_name: null,
  report_id: `r-${id}`,
  report_status: "ready",
  error_code: null,
  is_outdated: false,
  download_report_id: `d-${id}`,
  ...rest,
});

let onRegenerate: ReturnType<typeof vi.fn<(id: string) => void>>;
let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  // jsdom has no dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  onRegenerate = vi.fn<(id: string) => void>();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const show = (candidates: CandidateRow[], onDelete?: () => void) => {
  const actions: CandidateActions = {
    busyId: null,
    error: null,
    onDismissError: () => {},
    onRegenerate,
    onRegenerateOutdated: () => {},
    onStop: () => {},
    onUploadCv: () => {},
    onDelete,
  };
  act(() =>
    root.render(
      <CandidateTable
        positionId="p1"
        candidates={candidates}
        actions={actions}
      />,
    ),
  );
};

/** Clicks and returns whether the click went on to its default action (a download). */
const click = (element: Element) => {
  const event = new MouseEvent("click", { bubbles: true, cancelable: true });
  act(() => {
    element.dispatchEvent(event);
  });
  return !event.defaultPrevented;
};
const byLabel = (label: string) =>
  container.querySelector(`[aria-label="${label}"]`)!;
/** A button or link of the open dialog (the table has a "Generate again" too). */
const byText = (text: string) =>
  [...container.querySelectorAll("dialog button, dialog a")].find(
    (e) => e.textContent === text,
  )!;
const DOWNLOAD = "Download report for Candidate a";

describe("CandidateTable download", () => {
  it("downloads an up-to-date report at once, with no question", () => {
    show([row("a")]);

    expect(click(byLabel(DOWNLOAD))).toBe(true);

    expect(container.querySelector("dialog")).toBeNull();
  });

  it("asks before an outdated report is downloaded, and does not download yet", () => {
    show([row("a", { is_outdated: true })]);

    expect(click(byLabel(DOWNLOAD))).toBe(false);

    const dialog = container.querySelector("dialog")!;
    expect(dialog.textContent).toContain("Download an outdated report?");
    expect(dialog.textContent).toContain(
      "This report was made with an older CV or template version. Download it anyway, or generate it again with the current ones.",
    );
  });

  it("downloads the same report when 'Download anyway' is chosen, and closes", () => {
    show([row("a", { is_outdated: true })]);
    click(byLabel(DOWNLOAD));

    const anyway = byText("Download anyway");
    expect(anyway.getAttribute("href")).toBe("/api/reports/d-a/file");
    click(anyway);

    expect(container.querySelector("dialog")).toBeNull();
    expect(onRegenerate).not.toHaveBeenCalled();
  });

  it("generates the report again when asked, and closes", () => {
    show([row("a", { is_outdated: true }), row("b", { is_outdated: true })]);
    click(byLabel(DOWNLOAD));

    click(byText("Generate again"));

    expect(onRegenerate).toHaveBeenCalledExactlyOnceWith("a");
    expect(container.querySelector("dialog")).toBeNull();
  });

  it("closes with Go back and does nothing else", () => {
    show([row("a", { is_outdated: true })]);
    click(byLabel(DOWNLOAD));

    click(byText("Go back"));

    expect(container.querySelector("dialog")).toBeNull();
    expect(onRegenerate).not.toHaveBeenCalled();
  });
});

describe("CandidateTable Delete", () => {
  it("is kept apart from the other actions of its row", () => {
    show([row("a")], () => {});

    const apart = byLabel("Delete Candidate a").closest('[class*="apart"]');
    expect(apart).not.toBeNull();
    expect(apart!.parentElement!.textContent).toContain("Generate again");
  });
});
