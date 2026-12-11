// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CreateFailure } from "../lib/position-errors";
import { NewPositionForm } from "./NewPositionForm";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const input = (name: string) =>
  container.querySelector<HTMLInputElement>(`input[name="${name}"]`)!;

/** The room the message has: the last box with a height, under the fields. */
const room = () =>
  [...container.querySelectorAll<HTMLElement>('div[style*="min-height"]')].at(
    -1,
  )!.style.minHeight;

function type(name: string, value: string) {
  input(name).value = value;
}

async function submit() {
  await act(async () => {
    container.querySelector("form")!.requestSubmit();
  });
}

const fails =
  (code: string) =>
  async (
    _: CreateFailure | null,
    formData: FormData,
  ): Promise<CreateFailure> => ({
    code,
    jobTitle: String(formData.get("jobTitle")),
    hiringCompany: String(formData.get("hiringCompany")),
  });

describe("NewPositionForm", () => {
  it("keeps what was typed when the create fails, and says why", async () => {
    act(() => root.render(<NewPositionForm action={fails("INVALID_INPUT")} />));
    type("jobTitle", "Data Engineer");
    type("hiringCompany", "Acme");

    await submit();

    expect(input("jobTitle").value).toBe("Data Engineer");
    expect(input("hiringCompany").value).toBe("Acme");
    expect(container.querySelector('[role="alert"]')?.textContent).toMatch(
      /job title.*hiring company/i,
    );
  });

  it("keeps the values again after a second failure with other values", async () => {
    act(() => root.render(<NewPositionForm action={fails("UNKNOWN")} />));
    type("jobTitle", "First");
    type("hiringCompany", "One");
    await submit();

    type("jobTitle", "Second");
    type("hiringCompany", "Two");
    await submit();

    expect(input("jobTitle").value).toBe("Second");
    expect(input("hiringCompany").value).toBe("Two");
  });

  it("shows only the text for a code, never the code", async () => {
    act(() => root.render(<NewPositionForm action={fails("<b>NOPE</b>")} />));
    type("jobTitle", "x");
    type("hiringCompany", "y");

    await submit();

    const alert = container.querySelector('[role="alert"]')!;
    expect(alert.textContent).toBe("Something went wrong. Please try again.");
    expect(container.innerHTML).not.toContain("NOPE");
  });

  it("has the same room for the message before and after an error", async () => {
    act(() => root.render(<NewPositionForm action={fails("INVALID_INPUT")} />));
    const before = room();
    expect(container.querySelector('[role="alert"]')).toBeNull();

    type("jobTitle", "x");
    type("hiringCompany", "y");
    await submit();

    expect(container.querySelector('[role="alert"]')).not.toBeNull();
    expect(room()).toBe(before);
  });

  it("sends what was typed to the action", async () => {
    const action = vi.fn(fails("UNKNOWN"));
    act(() => root.render(<NewPositionForm action={action} />));
    type("jobTitle", "Analyst");
    type("hiringCompany", "Contoso");

    await submit();

    const sent = action.mock.calls[0][1];
    expect(sent.get("jobTitle")).toBe("Analyst");
    expect(sent.get("hiringCompany")).toBe("Contoso");
  });
});
