// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { accountMessage } from "../lib/account-client";
import { SetPasswordPanel } from "./SetPasswordPanel";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  window.history.replaceState(null, "", "/set-password#token=synthetic-link");
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

function answer(status: number, body?: object) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      body ? Response.json(body, { status }) : new Response(null, { status }),
    ),
  );
}

async function submitPassword(signOutAction = vi.fn(async () => {})) {
  act(() => root.render(<SetPasswordPanel signOutAction={signOutAction} />));
  const input = container.querySelector("input")!;
  input.value = "a long synthetic phrase";
  await act(async () => {
    container.querySelector("form")!.requestSubmit();
  });
  return signOutAction;
}

describe("SetPasswordPanel behaviour", () => {
  it("asks to choose a password", () => {
    act(() => root.render(<SetPasswordPanel signOutAction={vi.fn()} />));
    expect(container.querySelector("h1")?.textContent).toBe(
      "Choose a password",
    );
  });

  it("shows the password rules when the password breaks them", async () => {
    answer(400, { code: "WEAK_PASSWORD" });
    await submitPassword();
    expect(container.querySelector('[role="alert"]')?.textContent).toBe(
      accountMessage("WEAK_PASSWORD"),
    );
  });

  it("signs out any session in this browser when the user goes to sign in", async () => {
    answer(204);
    const signOutAction = await submitPassword();
    const button = [...container.querySelectorAll("button")].find(
      (b) => b.textContent === "Go to sign in",
    )!;
    await act(async () => button.click());
    expect(signOutAction).toHaveBeenCalledTimes(1);
  });
});
