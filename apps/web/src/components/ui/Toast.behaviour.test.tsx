// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Toast } from "./Toast";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  vi.useFakeTimers();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.useRealTimers();
});

const show = (element: React.ReactNode) => act(() => root.render(element));

describe("Toast", () => {
  it("keeps its live region in the page when there is nothing to say", () => {
    show(<Toast message={undefined} onDismiss={() => {}} />);
    expect(container.querySelector('[aria-live="polite"]')).not.toBeNull();
    expect(container.textContent).toBe("");
  });

  it("puts a success away by itself", () => {
    const onDismiss = vi.fn();
    show(<Toast message="Role changed." onDismiss={onDismiss} />);
    expect(container.querySelector('[role="status"]')?.textContent).toBe(
      "Role changed.",
    );
    act(() => vi.advanceTimersByTime(60_000));
    expect(onDismiss).toHaveBeenCalledOnce();
  });

  it("keeps an error until it is dismissed", () => {
    const onDismiss = vi.fn();
    show(<Toast message="It failed." tone="error" onDismiss={onDismiss} />);
    act(() => vi.advanceTimersByTime(60_000));
    expect(onDismiss).not.toHaveBeenCalled();
    act(() => container.querySelector("button")?.click());
    expect(onDismiss).toHaveBeenCalledOnce();
  });
});
