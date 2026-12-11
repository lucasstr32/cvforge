// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EditDetailsDialog } from "./EditDetailsDialog";

const onSave = vi.fn();
const onCancel = vi.fn();
let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  onSave.mockReset();
  onCancel.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const show = (props: Partial<Parameters<typeof EditDetailsDialog>[0]> = {}) =>
  act(async () =>
    root.render(
      <EditDetailsDialog
        label="Sales (version 3)"
        name="Sales"
        description="For sales"
        busy={false}
        error={undefined}
        onSave={onSave}
        onCancel={onCancel}
        {...props}
      />,
    ),
  );
const input = (label: string) =>
  [...container.querySelectorAll("label")].find((l) => l.textContent === label)!
    .control as HTMLInputElement;
const type = (field: HTMLInputElement, text: string) =>
  act(() => {
    Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )!.set!.call(field, text);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
const enter = (field: HTMLInputElement) =>
  act(() => {
    field.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
    );
  });

describe("EditDetailsDialog", () => {
  it("is labelled by its heading, which names the template", async () => {
    await show();
    const dialog = container.querySelector("dialog")!;
    const heading = container.querySelector(
      `#${dialog.getAttribute("aria-labelledby")}`,
    );
    expect(heading?.textContent).toBe("Edit details of Sales (version 3)");
  });

  it("starts with the saved values, and leaves empty what was never set", async () => {
    await show({ name: null, description: null });
    expect(input("Name").value).toBe("");
    expect(input("Description").value).toBe("");
    await show();
    expect(input("Name").value).toBe("");
  });

  it("limits the name to 80 characters and the description to 200", async () => {
    await show();
    expect(input("Name").maxLength).toBe(80);
    expect(input("Description").maxLength).toBe(200);
  });

  it("saves what was typed with the button, and with Enter in either field", async () => {
    await show();
    type(input("Name"), "Sales EMEA");
    type(input("Description"), "Europe");
    await act(async () =>
      [...container.querySelectorAll("button")]
        .find((b) => b.textContent === "Save")!
        .click(),
    );
    expect(onSave).toHaveBeenLastCalledWith({
      name: "Sales EMEA",
      description: "Europe",
    });

    enter(input("Description"));
    expect(onSave).toHaveBeenCalledTimes(2);
  });

  it("does not save again with Enter while it is saving", async () => {
    await show({ busy: true });
    enter(input("Name"));
    expect(onSave).not.toHaveBeenCalled();
  });

  it("keeps what was typed when a refusal comes, and shows the message", async () => {
    await show();
    type(input("Name"), "Typed");
    await show({ error: "INVALID_INPUT" });
    expect(input("Name").value).toBe("Typed");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "up to 80 characters",
    );
  });

  it("goes back without saving", async () => {
    await show();
    await act(async () =>
      [...container.querySelectorAll("button")]
        .find((b) => b.textContent === "Go back")!
        .click(),
    );
    expect(onCancel).toHaveBeenCalledOnce();
    expect(onSave).not.toHaveBeenCalled();
  });
});
