// @vitest-environment jsdom
import { act, Activity } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

import { POLL_INTERVAL_MS } from "../lib/template-review-client";
import type { TemplateVersion } from "../lib/templates";
import { TemplateVersionsPanel } from "./TemplateVersionsPanel";

const version = (id: string, rest: Partial<TemplateVersion>) => ({
  id,
  number: null,
  status: "confirmed",
  note: null,
  name: null,
  description: null,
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
/** Every call that is not a read: "METHOD url" and its body. */
let sent: string[];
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
  sent = [];
  push.mockReset();
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (init.method === undefined || init.method === "GET")
      return Response.json(server);
    sent.push(`${init.method} ${url} ${init.body ?? ""}`.trim());
    if (refusal) return Response.json({ code: refusal }, { status: 409 });
    const id = url.split("/")[3];
    if (init.method === "PATCH") {
      const details = JSON.parse(init.body as string);
      const trim = (text: string) => text.trim() || null;
      server = server.map((v) =>
        v.id === id
          ? {
              ...v,
              name: trim(details.name),
              description: trim(details.description),
            }
          : v,
      );
      const saved = server.find((v) => v.id === id)!;
      return Response.json({
        id,
        name: saved.name,
        description: saved.description,
      });
    }
    if (url.endsWith("/stop")) {
      server = server.map((v) =>
        v.id === id ? { ...v, status: "failed", note: "STOPPED" } : v,
      );
      return Response.json({ id, status: "failed", number: null });
    }
    if (url.endsWith("/retry")) {
      server = server.map((v) =>
        v.id === id ? { ...v, status: "analyzing", note: null } : v,
      );
      return Response.json({ id, status: "analyzing" });
    }
    if (url.endsWith("/confirm")) {
      server = server.map((v) =>
        v.id === id ? { ...v, status: "confirmed", number: 3 } : v,
      );
      return Response.json({ id, number: 3 });
    }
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

  it("opens the page of a template with its Details button", async () => {
    server = [IN_USE, EARLIER, version("new", { status: "pending_review" })];
    await show();

    await press("Details of version 1");

    expect(push).toHaveBeenCalledExactlyOnceWith("/templates/v1");
    expect(container.querySelector('a[aria-label^="View"]')).toBeNull();
  });

  it("opens the page of a template that is ready to review with its Review button", async () => {
    server = [IN_USE, version("new", { status: "pending_review" })];
    await show();

    await press("Review the template uploaded 2 Jan 2026, 10:00 UTC");

    expect(push).toHaveBeenCalledExactlyOnceWith("/templates/new");
    expect(sent).toEqual([]); // nothing is confirmed from the list
    expect(container.querySelector("dialog")).toBeNull();
  });

  it("deletes a version after asking, and says so", async () => {
    server = [IN_USE, EARLIER];
    await show();

    await press("Delete version 1");
    expect(server).toHaveLength(2); // nothing yet
    await press("Yes, delete");

    expect(server).toEqual([IN_USE]);
    expect(container.textContent).toContain("Version 1 was deleted.");
    expect(container.querySelector('tr[data-template-id="v1"]')).toBeNull();
    expect(container.querySelector('[role="alertdialog"]')).toBeNull();
  });

  it("activates an earlier version after asking", async () => {
    server = [IN_USE, EARLIER];
    await show();

    await press("Use version 1");
    expect(container.querySelector("dialog")?.textContent).toContain(
      "Use version 1?",
    );
    expect(sent).toEqual([]);
    await press("Yes, use version 1");

    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatch(/^POST \/api\/templates\/v1\/\w+/);
    expect(container.querySelector("dialog")).toBeNull();
  });

  it("cannot delete the version in use", async () => {
    server = [IN_USE, EARLIER];
    await show();

    const button = container.querySelector<HTMLButtonElement>(
      'button[aria-label="Delete version 2"]',
    );
    expect(button?.disabled).toBe(true);
    await press("Delete version 2");
    expect(container.querySelector("dialog")).toBeNull();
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
    expect(container.querySelector('tr[data-template-id="v1"]')).not.toBeNull();
  });

  describe("stop and start again", () => {
    const WORKING = version("new", { status: "analyzing" });

    it("stops an analysis, says so, and shows it as Stopped, without any failure style", async () => {
      server = [WORKING, IN_USE];
      await show();

      await press(
        "Stop the analysis of the template uploaded 2 Jan 2026, 10:00 UTC",
      );

      expect(sent).toEqual(["POST /api/templates/new/stop"]);
      expect(container.textContent).toContain("was stopped");
      const badge = [...container.querySelectorAll(".badge")].find(
        (b) => b.textContent === "Stopped",
      );
      expect(badge).toBeDefined();
      expect(badge!.className).not.toContain("badgeFailed");
      expect(container.textContent).not.toContain("Couldn't be read");
    });

    it("analyses a stopped template again, and keeps watching it", async () => {
      server = [version("new", { status: "failed", note: "STOPPED" }), IN_USE];
      await show();

      await press("Analyse the template uploaded 2 Jan 2026, 10:00 UTC again");
      expect(sent).toEqual(["POST /api/templates/new/retry"]);
      expect(container.textContent).toContain("Analysing…");

      // It is being polled again: the end of the analysis shows by itself.
      server = [version("new", { status: "pending_review" }), IN_USE];
      await settle(POLL_INTERVAL_MS);
      expect(container.textContent).toContain("Ready to review");
    });

    it("keeps a failed template in its own table, with Analyse again and Delete", async () => {
      server = [version("new", { status: "failed", note: "AI_BUSY" }), IN_USE];
      await show();

      const second = container.querySelectorAll("table")[1];
      expect(second.querySelector('tr[data-template-id="new"]')).not.toBeNull();
      expect(
        container
          .querySelectorAll("table")[0]
          .querySelector('tr[data-template-id="new"]'),
      ).toBeNull();
      await press("Analyse the template uploaded 2 Jan 2026, 10:00 UTC again");
      expect(sent).toEqual(["POST /api/templates/new/retry"]);
    });

    it("offers Analyse again for a template that failed for another reason, too", async () => {
      server = [version("new", { status: "failed", note: "AI_BUSY" }), IN_USE];
      await show();

      expect(container.textContent).toContain("Couldn't be read");
      expect(
        container.querySelector('button[aria-label$="again"]')?.textContent,
      ).toBe("Analyse again");
    });

    it("tells a refused stop in an error toast, not in a dialog", async () => {
      server = [WORKING, IN_USE];
      refusal = "INVALID_STATE";
      await show();

      await press(
        "Stop the analysis of the template uploaded 2 Jan 2026, 10:00 UTC",
      );

      expect(container.querySelector('[role="alertdialog"]')).toBeNull();
      expect(container.querySelector('[role="alert"]')?.textContent).toContain(
        "This analysis has already finished. Refresh the page.",
      );
    });
  });

  it("shows nothing of a closed dialog when the page is shown again", async () => {
    // Next keeps a page the user left, hidden and with its state.
    const page = (mode: "visible" | "hidden") => (
      <Activity mode={mode}>
        <TemplateVersionsPanel />
      </Activity>
    );
    server = [IN_USE, EARLIER];
    act(() => root.render(page("visible")));
    await settle();
    await press("Delete version 1");
    expect(container.querySelector("dialog")).not.toBeNull();

    act(() => root.render(page("hidden")));
    await settle();
    act(() => root.render(page("visible")));
    await settle();

    expect(container.querySelector("dialog")).toBeNull();
  });
});
