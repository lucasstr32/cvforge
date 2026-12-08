import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CandidateRow } from "./candidates";
import {
  applyStatuses,
  isFinal,
  startPolling,
  type ReportStatusRow,
} from "./report-polling";

const status = (
  candidate_id: string,
  state: string,
  extra: Partial<ReportStatusRow> = {},
): ReportStatusRow => ({
  report_id: `r-${candidate_id}`,
  candidate_id,
  status: state,
  error_code: null,
  is_outdated: false,
  download_report_id: null,
  ...extra,
});

const row = (id: string, report_status: string | null): CandidateRow => ({
  id,
  display_name: null,
  file_name: `${id}.pdf`,
  report_id: null,
  report_status,
  error_code: null,
  is_outdated: false,
  download_report_id: null,
});

describe("isFinal", () => {
  it.each(["ready", "failed", null])("%j is final", (state) => {
    expect(isFinal(state)).toBe(true);
  });

  it.each(["queued", "reading_cv", "extracting", "rendering"])(
    "%s is not final",
    (state) => {
      expect(isFinal(state)).toBe(false);
    },
  );
});

describe("applyStatuses", () => {
  it("updates the status of the matching candidates and keeps the rest", () => {
    const rows = [row("a", "queued"), row("b", "ready")];

    const result = applyStatuses(rows, [
      status("a", "failed", { error_code: "NOT_A_CV" }),
    ]);

    expect(result[0]).toMatchObject({
      id: "a",
      file_name: "a.pdf",
      report_id: "r-a",
      report_status: "failed",
      error_code: "NOT_A_CV",
    });
    expect(result[1]).toBe(rows[1]);
  });
});

describe("startPolling", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("asks every 3 seconds and stops once every report is final", async () => {
    const answers = [
      [status("a", "queued")],
      [status("a", "extracting")],
      [status("a", "ready")],
    ];
    const fetchStatuses = vi.fn(async () => answers.shift() ?? []);
    const onUpdate = vi.fn();

    startPolling(fetchStatuses, onUpdate);
    await vi.advanceTimersByTimeAsync(2999);
    expect(fetchStatuses).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(fetchStatuses).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(6000);
    expect(fetchStatuses).toHaveBeenCalledTimes(3);

    await vi.advanceTimersByTimeAsync(30000);
    expect(fetchStatuses).toHaveBeenCalledTimes(3);
    expect(onUpdate).toHaveBeenCalledTimes(3);
  });

  it("keeps going while one report is still in progress", async () => {
    const fetchStatuses = vi.fn(async () => [
      status("a", "ready"),
      status("b", "reading_cv"),
    ]);

    startPolling(fetchStatuses, vi.fn());
    await vi.advanceTimersByTimeAsync(12000);

    expect(fetchStatuses).toHaveBeenCalledTimes(4);
  });

  it("survives a failed request and tries again", async () => {
    const fetchStatuses = vi
      .fn()
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValue([status("a", "ready")]);
    const onUpdate = vi.fn();

    startPolling(fetchStatuses, onUpdate);
    await vi.advanceTimersByTimeAsync(6000);

    expect(onUpdate).toHaveBeenCalledTimes(1);
  });

  it("does not start a request while the last one is still running", async () => {
    const fetchStatuses = vi.fn(() => new Promise<ReportStatusRow[]>(() => {}));

    startPolling(fetchStatuses, vi.fn());
    await vi.advanceTimersByTimeAsync(12000);

    expect(fetchStatuses).toHaveBeenCalledTimes(1);
  });

  it("stops when asked to, and ignores an answer that arrives after", async () => {
    let answer: (rows: ReportStatusRow[]) => void = () => {};
    const fetchStatuses = vi.fn(
      () => new Promise<ReportStatusRow[]>((resolve) => (answer = resolve)),
    );
    const onUpdate = vi.fn();

    const stop = startPolling(fetchStatuses, onUpdate);
    await vi.advanceTimersByTimeAsync(3000);
    stop();
    answer([status("a", "queued")]);
    await vi.advanceTimersByTimeAsync(12000);

    expect(onUpdate).not.toHaveBeenCalled();
    expect(fetchStatuses).toHaveBeenCalledTimes(1);
  });
});
