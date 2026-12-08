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
  // jsdom cannot fill a file input from a test, so the form data answers with the file.
  vi.stubGlobal(
    "FormData",
    class {
      get() {
        return FILE;
      }
    },
  );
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

    await submit();
    await submit();

    expect(submitButton().disabled).toBe(true);
    expect(uploadTemplate).toHaveBeenCalledTimes(1);
  });

  it("stays locked after a good upload, until the page is left", async () => {
    uploadTemplate.mockResolvedValue({ ok: true, id: "abc" });
    act(() => root.render(page("visible")));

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
    await submit();

    act(() => root.render(page("hidden")));
    act(() => root.render(page("visible")));

    expect(submitButton().disabled).toBe(false);
  });

  it("is ready again, with the message, after a refused file", async () => {
    uploadTemplate.mockResolvedValue({ ok: false, code: "FILE_TOO_LARGE" });
    act(() => root.render(page("visible")));

    await submit();

    expect(submitButton().disabled).toBe(false);
    expect(container.querySelector('[role="alert"]')).not.toBeNull();
    expect(push).not.toHaveBeenCalled();
  });
});
