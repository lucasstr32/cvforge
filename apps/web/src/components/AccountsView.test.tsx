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
      "2026-11-02",
    ])
      expect(html).toContain(text);
  });

  it("shows a dash when there is no creation date", () => {
    expect(render()).toContain("—");
  });

  it("offers Block on a usable account, Unblock on a blocked one, and nothing on your own", () => {
    const html = render();
    expect(html.match(/>Block</g)).toHaveLength(2); // ana and cy
    expect(html.match(/>Unblock</g)).toHaveLength(1);
    // your own row has no button: 3 other rows, 3 buttons
    expect(html.match(/<button[^>]*>(Block|Unblock)</g)).toHaveLength(3);
  });

  it("compares your own email without regard to case", () => {
    const html = render({ ownEmail: "ME@Example.test" });
    expect(html.match(/<button[^>]*>(Block|Unblock)</g)).toHaveLength(3);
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
    const html = render({ asking: { id: "u-2", blocked: true } });
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Block ana@example.test?");
    expect(html).toContain("Go back");
  });

  it("asks for confirmation before unblocking", () => {
    const html = render({ asking: { id: "u-3", blocked: false } });
    expect(html).toContain("Unblock bo@example.test?");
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
