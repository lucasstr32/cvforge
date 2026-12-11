// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CandidateRow } from "../lib/candidates";

const { refresh } = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

import { CandidateList } from "./CandidateList";

const row = (id: string, rest: Partial<CandidateRow> = {}): CandidateRow => ({
  id,
  display_name: `Candidate ${id}`,
  file_name: null,
  report_id: `r-${id}`,
  report_status: "ready",
  error_code: null,
  is_outdated: false,
  download_report_id: null,
  ...rest,
});

let answer: () => Promise<Response>;
let calls: string[];
let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  calls = [];
  refresh.mockReset();
  answer = async () => Response.json({ queued: 2 }, { status: 202 });
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
    calls.push(`${init.method} ${url}`);
    return answer();
  });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const show = (candidates: CandidateRow[]) =>
  act(async () =>
    root.render(
      <CandidateList
        positionId="p1"
        candidates={candidates}
        canDelete={false}
      />,
    ),
  );
const updateButton = () =>
  [...container.querySelectorAll("button")].find((b) =>
    /^(Update outdated|Updating)/.test(b.textContent ?? ""),
  );

describe("CandidateList: update the outdated reports", () => {
  it("says how many are outdated, and asks once for the whole position", async () => {
    await show([
      row("a", { is_outdated: true }),
      row("b", { is_outdated: true }),
      row("c"),
    ]);
    expect(updateButton()?.textContent).toBe("Update outdated reports (2)");

    await act(async () => updateButton()!.click());

    expect(calls).toEqual(["POST /api/positions/p1/regenerate-outdated"]);
    expect(refresh).toHaveBeenCalledOnce();
  });

  it("is not there when no ready report is outdated", async () => {
    await show([
      row("a"),
      row("b", { is_outdated: true, report_status: "failed" }),
    ]);

    expect(updateButton()).toBeUndefined();
  });

  it("cannot be pressed again, nor can another action, while it runs", async () => {
    let finish: (response: Response) => void = () => {};
    answer = () => new Promise((resolve) => (finish = resolve));
    await show([row("a", { is_outdated: true })]);

    await act(async () => updateButton()!.click());

    expect(updateButton()!.disabled).toBe(true);
    const again = container.querySelector<HTMLButtonElement>(
      '[aria-label="Generate again for Candidate a"]',
    );
    expect(again!.disabled).toBe(true);

    await act(async () => finish(Response.json({ queued: 1 })));
    expect(updateButton()!.disabled).toBe(false);
  });

  it("tells a failure about the position, not about a candidate", async () => {
    answer = async () => Response.json({ code: "NOT_FOUND" }, { status: 404 });
    await show([row("a", { is_outdated: true })]);

    await act(async () => updateButton()!.click());

    expect(container.querySelector('[role="alert"]')?.textContent).toBe(
      "This position no longer exists. Refresh the page.",
    );
  });
});

describe("CandidateList: stop a report", () => {
  const stopButton = () =>
    container.querySelector<HTMLButtonElement>(
      '[aria-label="Stop the report for Candidate a"]',
    );

  it("stops the report by its own id, then asks the server for the truth", async () => {
    await show([
      row("a", { report_status: "extracting", report_id: "report-9" }),
    ]);

    await act(async () => stopButton()!.click());

    expect(calls).toEqual(["POST /api/reports/report-9/stop"]);
    expect(refresh).toHaveBeenCalledOnce();
  });

  it("cannot be pressed again, nor can another action, while it runs", async () => {
    let finish: (response: Response) => void = () => {};
    answer = () => new Promise((resolve) => (finish = resolve));
    await show([
      row("a", { report_status: "extracting" }),
      row("b", { report_status: "queued" }),
    ]);

    await act(async () => stopButton()!.click());

    expect(stopButton()!.disabled).toBe(true);
    expect(
      container.querySelector<HTMLButtonElement>(
        '[aria-label="Stop the report for Candidate b"]',
      )!.disabled,
    ).toBe(true);
    await act(async () => finish(Response.json({ status: "failed" })));
    expect(stopButton()!.disabled).toBe(false);
  });

  it("says in the toast that the report already finished, naming the candidate", async () => {
    answer = async () =>
      Response.json({ code: "INVALID_STATE" }, { status: 409 });
    await show([row("a", { report_status: "rendering" })]);

    await act(async () => stopButton()!.click());

    expect(container.querySelector('[role="alert"]')?.textContent).toBe(
      "Candidate a: This report has already finished. Refresh the page.",
    );
    expect(refresh).toHaveBeenCalledOnce();
  });
});
