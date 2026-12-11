// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Drawing } from "../lib/document-preview";

const drawDocument = vi.hoisted(() => vi.fn());
vi.mock("../lib/document-preview", async (original) => ({
  ...(await original<typeof import("../lib/document-preview")>()),
  drawDocument,
}));

import { DocumentViewer } from "./DocumentViewer";

let container: HTMLDivElement;
let root: Root;
/** Answers to the requests, in the order they were made. */
let answers: ((drawing: Drawing) => void)[];

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  answers = [];
  drawDocument.mockReset();
  drawDocument.mockImplementation(
    () => new Promise((resolve) => answers.push(resolve)),
  );
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const show = (props: Partial<Parameters<typeof DocumentViewer>[0]> = {}) =>
  act(() => root.render(<DocumentViewer url="/doc" label="Doc" {...props} />));

const drawn = (text: string): Drawing => {
  const p = document.createElement("p");
  p.innerHTML = `<span id="el.name.1"></span><b>${text}</b>`;
  return { ok: true, nodes: [p] };
};
const answer = (index: number, drawing: Drawing) =>
  act(async () => answers[index](drawing));

const region = () => container.querySelector('[role="region"]')!;
const page = () =>
  [...container.querySelectorAll("*")].find((e) => e.shadowRoot)?.shadowRoot;

describe("DocumentViewer", () => {
  it("is busy until the document is drawn, and then shows it", async () => {
    show();
    expect(region().getAttribute("aria-busy")).toBe("true");
    await answer(0, drawn("hello"));
    expect(region().getAttribute("aria-busy")).toBe("false");
    expect(page()?.textContent).toContain("hello");
  });

  it("keeps the old drawing while the next one loads", async () => {
    show({ body: "1" });
    await answer(0, drawn("first"));
    show({ body: "2" });
    expect(region().getAttribute("aria-busy")).toBe("true");
    expect(page()?.textContent).toContain("first");
  });

  it("drops an answer that comes after a newer request", async () => {
    show({ body: "1" });
    show({ body: "2" });
    await answer(1, drawn("second"));
    await answer(0, drawn("first"));
    expect(page()?.textContent).toContain("second");
    expect(page()?.textContent).not.toContain("first");
  });

  it("highlights the selected element, also in a new drawing", async () => {
    show({ body: "1", selected: "name" });
    await answer(0, drawn("first"));
    expect(page()?.querySelectorAll("p[data-selected]")).toHaveLength(1);
    show({ body: "2", selected: "name" });
    await answer(1, drawn("second"));
    expect(page()?.querySelector("p[data-selected]")?.textContent).toBe(
      "second",
    );
    show({ body: "2", selected: null });
    expect(page()?.querySelector("[data-selected]")).toBeNull();
  });

  it("says which element was clicked", async () => {
    const onSelect = vi.fn();
    show({ onSelect });
    await answer(0, drawn("hello"));
    act(() => {
      page()!
        .querySelector("b")!
        .dispatchEvent(
          new MouseEvent("click", { bubbles: true, composed: true }),
        );
    });
    expect(onSelect).toHaveBeenCalledWith("name");
  });

  it("says so when the document cannot be shown, and recovers with the next one", async () => {
    show({ body: "1" });
    await answer(0, { ok: false, code: "NOT_FOUND" });
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "could not be shown",
    );
    show({ body: "2" });
    await answer(1, drawn("back"));
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(page()?.textContent).toContain("back");
  });
});
