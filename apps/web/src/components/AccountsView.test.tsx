import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Account } from "../lib/accounts-client";
import { AccountsView } from "./AccountsView";

const accounts: Account[] = [
  {
    id: "u-1",
    email: "me@example.test",
    role: "Manager",
    status: "active",
    created_at: "2026-11-01T10:00:00Z",
  },
  {
    id: "u-2",
    email: "ana@example.test",
    role: "Consultant",
    status: "active",
    created_at: "2026-11-02T10:00:00Z",
  },
  {
    id: "u-3",
    email: "bo@example.test",
    role: "Consultant",
    status: "blocked",
    created_at: null,
  },
  {
    id: "u-4",
    email: "cy@example.test",
    role: "Consultant",
    status: "invited",
    created_at: "2026-11-03T10:00:00Z",
  },
];

function render(props: Partial<Parameters<typeof AccountsView>[0]> = {}) {
  return renderToStaticMarkup(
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
  );
}

describe("AccountsView", () => {
  it("lists each account with its email, role, status and creation date", () => {
    const html = render();
    for (const text of [
      "ana@example.test",
      "Consultant",
      "Active",
      "Blocked",
      "Invited",
      "2 Nov 2026",
    ])
      expect(html).toContain(text);
  });

  it("shows a dash when there is no creation date", () => {
    expect(render()).toContain("—");
  });

  it("offers Block on a usable account and Unblock on a blocked one", () => {
    const html = render();
    expect(html.match(/>Block</g)).toHaveLength(2); // ana and cy
    expect(html.match(/>Unblock</g)).toHaveLength(1);
  });

  it("has no action buttons on your own row, whatever the case of your email", () => {
    // 3 other rows, 3 buttons each: block or unblock, change role, delete
    for (const ownEmail of ["me@example.test", "ME@Example.test"])
      expect(
        render({ ownEmail }).match(/<button[^>]*>(?!Send)[^<]*</g),
      ).toHaveLength(9);
  });

  it("gives the row buttons spoken names that are sentences", () => {
    const html = render();
    expect(html).toContain('aria-label="Block ana@example.test"');
    expect(html).toContain('aria-label="Make ana@example.test a Manager"');
    expect(html).toMatch(/aria-label="Unblock [^"]+"/);
  });

  it("offers Make Manager on a Consultant and Make Consultant on a Manager", () => {
    const html = render({ ownEmail: "someone@example.test" });
    expect(html.match(/>Make Manager</g)).toHaveLength(3);
    expect(html.match(/>Make Consultant</g)).toHaveLength(1); // me
    for (const name of ["me", "ana", "bo", "cy"])
      expect(html).toContain(`aria-label="Delete ${name}@example.test"`);
    expect(html).toContain(">Actions<");
  });

  it("keeps Delete apart from the other actions of each row", () => {
    const html = render({ ownEmail: "someone@example.test" });

    for (const name of ["me", "ana", "bo", "cy"])
      expect(html).toMatch(
        new RegExp(
          `<span class="[^"]*apart[^"]*"><span[^>]*>\\s*<button[^>]*aria-label="Delete ${name}@example.test"`,
        ),
      );
  });

  it("has an invite form with an email and a role choice", () => {
    const html = render();
    expect(html).toContain('name="email"');
    expect(html).toContain('name="role"');
    expect(html).toContain('value="Consultant"');
    expect(html).toContain('value="Manager"');
  });

  it("shows invite errors and notices", () => {
    expect(render({ inviteError: "INVALID_EMAIL" })).toContain(
      "Enter a valid email address.",
    );
    expect(render({ notice: "Invitation sent." })).toContain(
      "Invitation sent.",
    );
  });

  it("asks for confirmation before blocking", () => {
    const html = render({ asking: { id: "u-2", action: "block" } });
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Block ana@example.test?");
    expect(html).toContain("Go back");
  });

  it("asks for confirmation before unblocking", () => {
    const html = render({ asking: { id: "u-3", action: "unblock" } });
    expect(html).toContain("Unblock bo@example.test?");
  });

  it("tells a Manager that the positions of a deleted account come to them", () => {
    const html = render({ asking: { id: "u-2", action: "delete" } });
    expect(html).toContain("Delete ana@example.test?");
    expect(html).toContain(
      "Their positions will be reassigned to you. This cannot be undone.",
    );
    expect(html).toContain("Yes, delete");
    expect(html).toContain("Go back");
  });

  it("asks before changing a role", () => {
    expect(render({ asking: { id: "u-2", action: "promote" } })).toContain(
      "Make ana@example.test a Manager?",
    );
    const html = render({
      asking: { id: "u-1", action: "demote" },
      ownEmail: "x@example.test",
    });
    expect(html).toContain("Make me@example.test a Consultant?");
    expect(html).toContain("Yes, change role");
  });

  it("shows the message of a failed action inside the dialog", () => {
    const html = render({
      asking: { id: "u-1", action: "demote" },
      error: "LAST_MANAGER",
    });
    expect(html).toContain('role="alert"');
    expect(html).toContain(
      "There must always be one active Manager. Make someone else a Manager first.",
    );
  });

  it("shows the code's message when the list cannot be loaded", () => {
    const html = render({ accounts: null, problem: "FORBIDDEN" });
    expect(html).toContain('role="alert"');
    expect(html).toContain("Your role doesn&#x27;t allow this action.");
  });

  it("shows a loading line before the list arrives", () => {
    expect(render({ accounts: null })).toContain("Loading");
  });
});
