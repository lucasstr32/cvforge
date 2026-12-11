// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Account } from "../lib/accounts-client";
import { AccountsView } from "./AccountsView";

const accounts: Account[] = [
  {
    id: "u-2",
    email: "ana@example.test",
    role: "Consultant",
    status: "active",
    created_at: null,
  },
];

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

function show(props: Partial<Parameters<typeof AccountsView>[0]>) {
  act(() =>
    root.render(
      <AccountsView
        accounts={accounts}
        problem={undefined}
        ownEmail="me@example.test"
        asking={null}
        busy={false}
        error={undefined}
        notice={undefined}
        inviteBusy={false}
        inviteError={undefined}
        onInvite={() => {}}
        onAsk={() => {}}
        onConfirm={() => {}}
        onDismissNotice={() => {}}
        {...props}
      />,
    ),
  );
}

const button = (name: string) =>
  [...document.querySelectorAll("button")].find(
    (b) => (b.textContent || b.getAttribute("aria-label")) === name,
  );

describe("AccountsView behaviour", () => {
  it("asks about the chosen action when a row button is clicked", () => {
    const onAsk = vi.fn();
    show({ onAsk });
    act(() => button("Delete ana@example.test")?.click());
    expect(onAsk).toHaveBeenCalledWith({ id: "u-2", action: "delete" });
    act(() => button("Make Manager")?.click());
    expect(onAsk).toHaveBeenLastCalledWith({ id: "u-2", action: "promote" });
  });

  it("confirms with the confirm button and goes back with Go back", () => {
    const onConfirm = vi.fn();
    const onAsk = vi.fn();
    show({ asking: { id: "u-2", action: "delete" }, onConfirm, onAsk });
    act(() => button("Yes, delete")?.click());
    expect(onConfirm).toHaveBeenCalledOnce();
    act(() => button("Go back")?.click());
    expect(onAsk).toHaveBeenCalledWith(null);
  });
});
