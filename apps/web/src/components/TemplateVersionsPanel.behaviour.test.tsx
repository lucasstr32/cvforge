// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POLL_INTERVAL_MS } from "../lib/template-review-client";
import type { TemplateVersion } from "../lib/templates";
import { TemplateVersionsPanel } from "./TemplateVersionsPanel";

const version = (id: string, rest: Partial<TemplateVersion>) => ({
  id,
  number: null,
  status: "confirmed",
  note: null,
  uploaded_by: "ana@example.test",
  uploaded_at: "2026-01-02T10:00:00Z",
  confirmed_by: null,
  confirmed_at: null,
  in_use: false,
  ...rest,
});
const IN_USE = version("v2", { number: 2, in_use: true });
const EARLIER = version("v1", { number: 1 });

/** What the server has. The page reaches it only through fetch. */
let server: TemplateVersion[];
let refusal: string | undefined;
let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  vi.useFakeTimers();
  // jsdom has no dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  refusal = undefined;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (init.method !== "DELETE") return Response.json(server);
    if (refusal) return Response.json({ code: refusal }, { status: 409 });
    server = server.filter((v) => url !== `/api/templates/${v.id}`);
    return new Response(null, { status: 204 });
  });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const settle = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const show = async () => {
  act(() => root.render(<TemplateVersionsPanel />));
  await settle();
};
const press = async (name: string) => {
  const button = [...container.querySelectorAll("button")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent) === name,
  )!;
  act(() => button.click());
  await settle();
};

describe("TemplateVersionsPanel", () => {
  it("shows by itself that the analysis of a template has ended", async () => {
    server = [version("new", { status: "analyzing" }), IN_USE];
    await show();
    expect(container.textContent).toContain("Analysing…");

    server = [version("new", { status: "pending_review" }), IN_USE];
    await settle(POLL_INTERVAL_MS);

    expect(container.textContent).not.toContain("Analysing…");
    expect(container.textContent).toContain("Ready to review");
  });

  it("deletes a version after asking, and says so", async () => {
    server = [IN_USE, EARLIER];
    await show();

    await press("Delete version 1");
    expect(server).toHaveLength(2); // nothing yet
    await press("Yes, delete");

    expect(server).toEqual([IN_USE]);
    expect(container.textContent).toContain("Version 1 was deleted.");
    expect(container.textContent).not.toContain("Earlier versions");
    expect(container.querySelector('[role="alertdialog"]')).toBeNull();
  });

  it("keeps the version and the dialog when the deletion is refused", async () => {
    server = [IN_USE, EARLIER];
    refusal = "INVALID_STATE";
    await show();

    await press("Delete version 1");
    await press("Yes, delete");

    expect(
      container.querySelector('[role="alertdialog"]')?.textContent,
    ).toContain("This is in use, so it can't be deleted.");
    expect(container.textContent).toContain("Earlier versions");
  });
});
