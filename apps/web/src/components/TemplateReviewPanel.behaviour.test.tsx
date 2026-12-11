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

// The document is drawn elsewhere; here it only records what it is asked to show.
const viewer = vi.hoisted(() => ({
  props: {} as {
    body?: string;
    selected?: string | null;
    onSelect?: (key: string) => void;
  },
}));
vi.mock("./DocumentViewer", () => ({
  DocumentViewer: (props: typeof viewer.props) => {
    viewer.props = props;
    return null;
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

    expect(container.textContent).toContain("is in use or has changed");
    expect(retryButton().disabled).toBe(false);
    expect(fetchReview).toHaveBeenCalledTimes(1);
  });
});

describe("TemplateReviewPanel review", () => {
  const field = (key: string, label: string, source = "cv") => ({
    key,
    label,
    source,
    when_missing: "remove_line" as const,
  });
  const REVIEW: TemplateReview = {
    id: ID,
    status: "pending_review",
    note: null,
    tree: {
      fields: [
        field("name", "Candidate name"),
        field("job", "Job title", "position.job_title"),
      ],
      sections: [
        {
          key: "languages",
          label: "Languages",
          when_empty: "remove_section",
          fields: [field("level", "Level")],
          sections: [],
        },
      ],
      field_count: 3,
      section_count: 1,
      warnings: [],
    },
  };
  const asked = () => JSON.parse(viewer.props.body ?? "null");
  const button = (name: string) =>
    [...container.querySelectorAll("button")].find(
      (b) => b.textContent === name,
    )!;
  const choose = (key: string, value: string) =>
    act(() =>
      container
        .querySelector<HTMLInputElement>(
          `input[name="choice-${key}"][value="${value}"]`,
        )!
        .click(),
    );

  beforeEach(async () => {
    fetchReview.mockResolvedValue({ ok: true, review: REVIEW });
    await act(async () => root.render(<TemplateReviewPanel id={ID} />));
  });

  it("starts with the full sample and nothing selected", () => {
    expect(asked()).toEqual({ missing: null });
    expect(viewer.props.selected).toBeNull();
  });

  it("finds an element in the document when its name is pressed, and does not redraw", () => {
    const before = viewer.props.body;
    act(() => button("Level").click());
    expect(viewer.props.selected).toBe("level");
    expect(viewer.props.body).toBe(before);
  });

  it("marks the row of an element clicked in the document", () => {
    act(() => viewer.props.onSelect?.("languages"));
    expect(button("Languages").getAttribute("aria-pressed")).toBe("true");
    expect(button("Level").getAttribute("aria-pressed")).toBe("false");
  });

  it("shows the effect of a choice at once, with every change so far", () => {
    choose("name", "keep_label_blank");
    expect(viewer.props.selected).toBe("name");
    expect(asked()).toEqual({
      fields: { name: "keep_label_blank" },
      sections: {},
      missing: "name",
    });

    choose("languages", "keep_heading_blank_row");
    expect(asked()).toEqual({
      fields: { name: "keep_label_blank" },
      sections: { languages: "keep_heading_blank_row" },
      missing: "languages",
    });
  });

  it("goes back to the full sample on With value", () => {
    choose("name", "keep_label_blank");
    act(() => button("With value").click());
    expect(asked()).toEqual({ missing: null });
  });

  it("never draws a report without a value that is always there", () => {
    choose("name", "keep_label_blank");
    act(() => viewer.props.onSelect?.("job"));
    expect(asked()).toEqual({ missing: null });
  });

  it("goes back to the suggestions on Reset", () => {
    choose("name", "keep_label_blank");
    expect(container.textContent).toContain("1 changed");
    act(() => button("Reset").click());
    expect(container.textContent).not.toContain("Changed");
    expect(asked()).toEqual({ fields: {}, sections: {}, missing: "name" });
  });
});
