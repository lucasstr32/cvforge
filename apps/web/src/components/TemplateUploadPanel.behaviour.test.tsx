// @vitest-environment jsdom
import { Activity } from "react";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const uploadTemplate = vi.fn();
vi.mock("../lib/template-upload", () => ({
  uploadTemplate: (file: File) => uploadTemplate(file),
}));

import { TemplateUploadPanel } from "./TemplateUploadPanel";

const FILE = new File(["x"], "base.docx");

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  push.mockReset();
  uploadTemplate.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const submitButton = () =>
  container.querySelector<HTMLButtonElement>('button[type="submit"]')!;

/** Drops a file on the drop area, as a user does. jsdom cannot fill a file input itself. */
function drop(file: File) {
  const area = container
    .querySelector("input")!
    .closest("label")!.parentElement!;
  const event = new Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files: [file] } });
  act(() => {
    area.dispatchEvent(event);
  });
}

/** An upload that ends well when the returned function is called. */
function slowUpload(): () => void {
  let finish = () => {};
  uploadTemplate.mockReturnValue(
    new Promise((resolve) => {
      finish = () => resolve({ ok: true, id: "abc" });
    }),
  );
  return () => finish();
}

async function submit() {
  await act(async () => {
    container
      .querySelector("form")!
      .dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
}

const page = (mode: "visible" | "hidden") => (
  <Activity mode={mode}>
    <TemplateUploadPanel />
  </Activity>
);

describe("TemplateUploadPanel", () => {
  it("is locked while the file is being sent, and sends it once", async () => {
    uploadTemplate.mockReturnValue(new Promise(() => {}));
    act(() => root.render(page("visible")));
    drop(FILE);

    await submit();
    await submit();

    expect(submitButton().disabled).toBe(true);
    expect(uploadTemplate).toHaveBeenCalledTimes(1);
  });

  it("stays locked after a good upload, until the page is left", async () => {
    uploadTemplate.mockResolvedValue({ ok: true, id: "abc" });
    act(() => root.render(page("visible")));
    drop(FILE);

    await submit();

    expect(push).toHaveBeenCalledWith("/templates/abc");
    expect(submitButton().disabled).toBe(true);
    await submit();
    expect(uploadTemplate).toHaveBeenCalledTimes(1);
  });

  it("is ready again when the user comes back to the page", async () => {
    // Next keeps a page that was left, hidden, with its state. That is what locked it.
    uploadTemplate.mockResolvedValue({ ok: true, id: "abc" });
    act(() => root.render(page("visible")));
    drop(FILE);
    await submit();

    act(() => root.render(page("hidden")));
    act(() => root.render(page("visible")));

    expect(submitButton().disabled).toBe(false);
  });

  it("goes on with the upload when the page is left, and does not pull the user back", async () => {
    const finish = slowUpload();
    act(() => root.render(page("visible")));
    drop(FILE);
    await submit();

    act(() => root.render(page("hidden")));
    await act(async () => finish());
    expect(push).not.toHaveBeenCalled();

    act(() => root.render(page("visible")));
    expect(submitButton().disabled).toBe(false);
    expect(container.textContent).toContain("No file chosen yet.");
  });

  it("is still locked for a user who comes back before the upload ends", async () => {
    const finish = slowUpload();
    act(() => root.render(page("visible")));
    drop(FILE);
    await submit();

    act(() => root.render(page("hidden")));
    act(() => root.render(page("visible")));
    expect(submitButton().disabled).toBe(true);
    await submit();
    expect(uploadTemplate).toHaveBeenCalledTimes(1);

    await act(async () => finish());
    expect(push).toHaveBeenCalledWith("/templates/abc");
  });

  it("is ready again, with the message, after a refused file", async () => {
    uploadTemplate.mockResolvedValue({ ok: false, code: "FILE_TOO_LARGE" });
    act(() => root.render(page("visible")));
    drop(FILE);

    await submit();

    expect(submitButton().disabled).toBe(false);
    expect(container.querySelector('[role="alert"]')).not.toBeNull();
    expect(push).not.toHaveBeenCalled();
  });

  it("takes a dropped file, shows its name and sends that file", async () => {
    uploadTemplate.mockResolvedValue({ ok: true, id: "abc" });
    act(() => root.render(page("visible")));
    expect(container.textContent).toContain("No file chosen yet.");

    drop(FILE);

    expect(container.textContent).toContain("base.docx");
    await submit();
    expect(uploadTemplate).toHaveBeenCalledWith(FILE);
  });

  it("keeps the last file when two are dropped", async () => {
    uploadTemplate.mockReturnValue(new Promise(() => {}));
    act(() => root.render(page("visible")));
    const other = new File(["y"], "other.docx");

    drop(FILE);
    drop(other);

    expect(container.textContent).toContain("other.docx");
    await submit();
    expect(uploadTemplate).toHaveBeenCalledWith(other);
  });

  it("sends nothing when no file is chosen", async () => {
    act(() => root.render(page("visible")));

    await submit();

    expect(uploadTemplate).not.toHaveBeenCalled();
    expect(submitButton().disabled).toBe(false);
  });

  it("does not take a file while the upload runs", async () => {
    uploadTemplate.mockReturnValue(new Promise(() => {}));
    act(() => root.render(page("visible")));
    drop(FILE);
    await submit();

    drop(new File(["y"], "late.docx"));

    expect(container.textContent).not.toContain("late.docx");
  });

  it("keeps the same room for the message before and after a refusal", async () => {
    uploadTemplate.mockResolvedValue({ ok: false, code: "TEMPLATE_REJECTED" });
    act(() => root.render(page("visible")));
    const room = () =>
      container.querySelector<HTMLElement>('div[style*="min-height"]')!.style
        .minHeight;
    const before = room();

    drop(FILE);
    await submit();

    expect(container.querySelector('[role="alert"]')).not.toBeNull();
    expect(room()).toBe(before);
  });
});
