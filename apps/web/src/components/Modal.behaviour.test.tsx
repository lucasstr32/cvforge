// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Modal } from "./Modal";

// jsdom has no showModal. The stub opens the dialog and moves focus into it,
// as a browser does; the focus trap itself is the browser's and is not tested.
const showModal = vi.fn(function (this: HTMLDialogElement) {
  this.setAttribute("open", "");
  this.querySelector("button")?.focus();
});

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  HTMLDialogElement.prototype.showModal = showModal;
  showModal.mockClear();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const popup = (onClose: () => void) => (
  <Modal labelledBy="t" onClose={onClose}>
    <h2 id="t">Delete it?</h2>
    <button type="button">Go back</button>
  </Modal>
);

describe("Modal behaviour", () => {
  it("opens as a modal and moves focus inside", () => {
    act(() => root.render(popup(() => {})));

    expect(showModal).toHaveBeenCalledTimes(1);
    expect(document.activeElement?.textContent).toBe("Go back");
  });

  it("asks to close on Escape and leaves the closing to the parent", () => {
    const onClose = vi.fn();
    act(() => root.render(popup(onClose)));

    const escape = new Event("cancel", { cancelable: true });
    act(() => {
      container.querySelector("dialog")?.dispatchEvent(escape);
    });

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(escape.defaultPrevented).toBe(true);
  });

  it("returns focus to the control that opened it", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    act(() => root.render(popup(() => {})));
    expect(document.activeElement).not.toBe(opener);

    act(() => root.render(null));

    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});
