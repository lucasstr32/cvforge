// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TemplateReview } from "../lib/templates";

const fetchReview = vi.fn();
const retryAnalysis = vi.fn();
vi.mock("../lib/template-review-client", () => ({
  fetchReview: (id: string) => fetchReview(id),
  retryAnalysis: (id: string) => retryAnalysis(id),
  cancelTemplate: vi.fn(),
  confirmTemplate: vi.fn(),
  // One request, like the real watcher's first tick.
  watchReview: (
    fetchOne: () => Promise<
      { ok: true; review: TemplateReview } | { ok: false; code?: string }
    >,
    onUpdate: (review: TemplateReview) => void,
  ) => {
    void fetchOne().then((result) => result.ok && onUpdate(result.review));
    return () => {};
  },
}));

import { TemplateReviewPanel } from "./TemplateReviewPanel";

const ID = "11111111-1111-1111-1111-111111111111";
const answer = (status: string, note: string | null = null) => ({
  ok: true,
  review: { id: ID, status, note, tree: null },
});

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  fetchReview.mockReset();
  retryAnalysis.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const retryButton = () =>
  [...container.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("Retry"),
  )!;

async function showFailed() {
  fetchReview.mockResolvedValue(answer("failed", "TEMPLATE_NOT_UNDERSTOOD"));
  await act(async () => root.render(<TemplateReviewPanel id={ID} />));
}

describe("TemplateReviewPanel retry", () => {
  it("goes back to analysing and asks for the review again", async () => {
    await showFailed();
    retryAnalysis.mockResolvedValue({ ok: true });
    fetchReview.mockResolvedValue(answer("analyzing"));

    await act(async () => retryButton().click());

    expect(retryAnalysis).toHaveBeenCalledWith(ID);
    expect(container.textContent).toContain("Analysing the template");
    expect(fetchReview).toHaveBeenCalledTimes(2);
  });

  it("shows the message and stays on the failed page when the retry is refused", async () => {
    await showFailed();
    retryAnalysis.mockResolvedValue({ ok: false, code: "INVALID_STATE" });

    await act(async () => retryButton().click());

    expect(container.textContent).toContain("already confirmed or cancelled");
    expect(retryButton().disabled).toBe(false);
    expect(fetchReview).toHaveBeenCalledTimes(1);
  });
});
