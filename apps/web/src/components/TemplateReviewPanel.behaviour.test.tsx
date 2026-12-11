// @vitest-environment jsdom
import { act, Activity } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TemplateReview } from "../lib/templates";

const fetchReview = vi.fn();
const retryAnalysis = vi.fn();
const confirmTemplate = vi.fn();
vi.mock("../lib/template-review-client", () => ({
  fetchReview: (id: string) => fetchReview(id),
  retryAnalysis: (id: string) => retryAnalysis(id),
  confirmTemplate: (id: string) => confirmTemplate(id),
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

const stopTemplate = vi.fn();
const editDetails = vi.fn();
vi.mock("../lib/template-versions-client", () => ({
  deleteTemplate: vi.fn(),
  stopTemplate: (id: string) => stopTemplate(id),
  editDetails: (id: string, details: unknown) => editDetails(id, details),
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
  review: {
    id: ID,
    status,
    note,
    name: null,
    description: null,
    number: null,
    tree: null,
  },
});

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
  fetchReview.mockReset();
  retryAnalysis.mockReset();
  stopTemplate.mockReset();
  editDetails.mockReset();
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
    b.textContent?.includes("Start again"),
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
    name: null,
    description: null,
    number: null,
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

  it("shows the template, not the old message, when opened again after confirming", async () => {
    // Next keeps a page the user left, hidden and with its state.
    const page = (mode: "visible" | "hidden") => (
      <Activity mode={mode}>
        <TemplateReviewPanel id={ID} />
      </Activity>
    );
    await act(async () => root.render(page("visible")));
    confirmTemplate.mockResolvedValue({ ok: true, number: 4 });
    await act(async () => button("Use this template").click());
    await act(async () => button("Yes, use this template").click());
    expect(container.textContent).toContain("version 4 is now in use");

    await act(async () => root.render(page("hidden")));
    fetchReview.mockResolvedValue({
      ok: true,
      review: { ...REVIEW, status: "confirmed" },
    });
    viewer.props = {};
    await act(async () => root.render(page("visible")));

    expect(container.textContent).not.toContain("is now in use");
    expect(container.textContent).toContain("Confirmed template");
    expect(asked()).toEqual({ missing: null }); // the sample is drawn
  });

  it("goes back to the suggestions on Reset", () => {
    choose("name", "keep_label_blank");
    expect(container.textContent).toContain("1 changed");
    act(() => button("Reset").click());
    expect(container.textContent).not.toContain("Changed");
    expect(asked()).toEqual({ fields: {}, sections: {}, missing: "name" });
  });
});

describe("TemplateReviewPanel stop", () => {
  const stopButton = () =>
    [...container.querySelectorAll("button")].find(
      (b) => b.textContent === "Stop analysis",
    )!;

  it("shows the stopped state at once, and asks for the review again to end the polling", async () => {
    fetchReview.mockResolvedValue(answer("analyzing"));
    await act(async () => root.render(<TemplateReviewPanel id={ID} />));
    stopTemplate.mockResolvedValue({ ok: true });
    fetchReview.mockResolvedValue(answer("failed", "STOPPED"));

    await act(async () => stopButton().click());

    expect(stopTemplate).toHaveBeenCalledWith(ID);
    expect(container.textContent).toContain("The analysis was stopped");
    expect(container.textContent).toContain("Start again");
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(fetchReview).toHaveBeenCalledTimes(2); // a new watcher replaced the old one
  });

  it("starts again from a stopped template", async () => {
    fetchReview.mockResolvedValue(answer("failed", "STOPPED"));
    await act(async () => root.render(<TemplateReviewPanel id={ID} />));
    retryAnalysis.mockResolvedValue({ ok: true });
    fetchReview.mockResolvedValue(answer("analyzing"));

    await act(async () =>
      [...container.querySelectorAll("button")]
        .find((b) => b.textContent === "Start again")!
        .click(),
    );

    expect(retryAnalysis).toHaveBeenCalledWith(ID);
    expect(container.textContent).toContain("Analysing the template");
  });

  it("keeps the analysing page and says why when the stop is refused", async () => {
    fetchReview.mockResolvedValue(answer("analyzing"));
    await act(async () => root.render(<TemplateReviewPanel id={ID} />));
    stopTemplate.mockResolvedValue({ ok: false, code: "INVALID_STATE" });

    await act(async () => stopButton().click());

    expect(container.textContent).toContain("Analysing the template");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "This analysis has already finished.",
    );
  });
});

describe("TemplateReviewPanel details", () => {
  const withName = (name: string | null) => ({
    ...answer("analyzing").review,
    name,
    description: null,
    number: null,
  });
  const press = (label: string) =>
    act(async () =>
      [...container.querySelectorAll("button")]
        .find((b) => b.textContent === label)!
        .click(),
    );
  const type = (label: string, text: string) => {
    const input = [...container.querySelectorAll("label")].find(
      (l) => l.textContent === label,
    )!.control as HTMLInputElement;
    const set = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )!.set!;
    act(() => {
      set.call(input, text);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  };

  it("saves, closes the dialog and shows the new name in the header at once", async () => {
    fetchReview.mockResolvedValue({ ok: true, review: withName("Old") });
    await act(async () => root.render(<TemplateReviewPanel id={ID} />));
    editDetails.mockResolvedValue({
      ok: true,
      name: "Sales",
      description: "For sales",
    });

    await press("Edit details");
    expect(
      container.querySelector<HTMLInputElement>("dialog input")!.value,
    ).toBe("Old");
    type("Name", "Sales");
    await press("Save");

    expect(editDetails).toHaveBeenCalledWith(ID, {
      name: "Sales",
      description: "",
    });
    expect(container.querySelector("dialog")).toBeNull();
    expect(container.querySelector("h1")!.parentElement!.textContent).toContain(
      "Sales",
    );
    expect(container.textContent).toContain("For sales");
  });

  it("keeps what was typed and says why when the text is refused", async () => {
    fetchReview.mockResolvedValue({ ok: true, review: withName(null) });
    await act(async () => root.render(<TemplateReviewPanel id={ID} />));
    editDetails.mockResolvedValue({ ok: false, code: "INVALID_INPUT" });

    await press("Edit details");
    type("Name", "Typed");
    await press("Save");

    const dialog = container.querySelector("dialog")!;
    expect(dialog.textContent).toContain("up to 80 characters");
    expect(dialog.querySelector<HTMLInputElement>("input")!.value).toBe(
      "Typed",
    );
  });

  it("does not bring back the dialog, the typed text or its message when the page is shown again", async () => {
    // Next keeps a page the user left, hidden and with its state.
    const page = (mode: "visible" | "hidden") => (
      <Activity mode={mode}>
        <TemplateReviewPanel id={ID} />
      </Activity>
    );
    fetchReview.mockResolvedValue({ ok: true, review: withName(null) });
    await act(async () => root.render(page("visible")));
    editDetails.mockResolvedValue({ ok: false, code: "INVALID_INPUT" });
    await press("Edit details");
    type("Name", "Half typed");
    await press("Save");
    expect(container.querySelector("dialog")).not.toBeNull();

    await act(async () => root.render(page("hidden")));
    await act(async () => root.render(page("visible")));

    expect(container.querySelector("dialog")).toBeNull();
    expect(container.textContent).not.toContain("up to 80 characters");
    await press("Edit details");
    expect(
      container.querySelector<HTMLInputElement>("dialog input")!.value,
    ).toBe("");
  });
});
