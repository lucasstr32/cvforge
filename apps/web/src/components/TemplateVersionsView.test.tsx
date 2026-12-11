import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { TemplateVersion } from "../lib/templates";
import { TemplateVersionsView, type Asking } from "./TemplateVersionsView";

const V2: TemplateVersion = {
  id: "22222222-2222-2222-2222-222222222222",
  number: 2,
  status: "confirmed",
  note: null,
  uploaded_by: "ana@example.test",
  uploaded_at: "2026-03-04T10:00:00Z",
  confirmed_by: "ben@example.test",
  confirmed_at: "2026-03-05T10:00:00Z",
  in_use: true,
};
const V1: TemplateVersion = {
  ...V2,
  id: "11111111-1111-1111-1111-111111111111",
  number: 1,
  uploaded_at: "2026-01-02T10:00:00Z",
  confirmed_at: "2026-01-03T10:00:00Z",
  in_use: false,
};

const unfinished = (
  status: string,
  id = "33333333-3333-3333-3333-333333333333",
): TemplateVersion => ({
  ...V1,
  id,
  number: null,
  status,
  confirmed_by: null,
  confirmed_at: null,
});
const USE_V1: Asking = { action: "activate", id: V1.id };

type Options = {
  versions?: TemplateVersion[] | null;
  problem?: string;
  asking?: Asking | null;
  busy?: boolean;
  error?: string;
  done?: string;
};

function render(options: Options = {}) {
  return renderToStaticMarkup(
    <TemplateVersionsView
      versions={options.versions === undefined ? [V2, V1] : options.versions}
      problem={options.problem}
      asking={options.asking ?? null}
      busy={options.busy ?? false}
      error={options.error}
      done={options.done}
      onAsk={() => {}}
      onConfirm={() => {}}
      onDismissDone={() => {}}
    />,
  );
}

describe("TemplateVersionsView", () => {
  it("shows a loading line until the list arrives", () => {
    expect(render({ versions: null })).toContain("Loading");
  });

  it("shows a message when the list could not be loaded", () => {
    const html = render({ versions: null, problem: "FORBIDDEN" });

    expect(html).toContain('role="alert"');
    expect(html).toContain("Your role doesn&#x27;t allow this action.");
  });

  it("says so when no version is confirmed yet", () => {
    expect(render({ versions: [] })).toContain(
      "No template has been confirmed",
    );
  });

  it("lists each version with its dates and people", () => {
    const html = render();

    expect(html).toContain("Version 2");
    expect(html).toContain("Version 1");
    expect(html).toContain("2026-03-04");
    expect(html).toContain("2026-03-05");
    expect(html).toContain("by ana@example.test");
    expect(html).toContain("by ben@example.test");
    expect(html).not.toContain("Positions using it"); // No pinned count
  });

  it("marks the version in use and offers the button only on the others", () => {
    const html = render();

    expect(html.match(/In use/g)).toHaveLength(1);
    expect(html.match(/Use this version/g)).toHaveLength(1);
  });

  it("shows the version in use apart from the earlier ones", () => {
    const html = render();

    const current = html.slice(
      html.indexOf("<article"),
      html.indexOf("</article>"),
    );
    const earlier = html.slice(html.indexOf("Earlier versions"));
    // The one in use is in its own block, with "In use" and no switch button.
    expect(current).toContain("Version 2");
    expect(current).toContain("In use");
    expect(current).not.toContain("Use this version");
    // The others are listed under their own title, with the switch button, and not as in use.
    expect(earlier).toContain("Version 1");
    expect(earlier).not.toContain("Version 2");
    expect(earlier).not.toContain("In use");
    expect(earlier).toContain("Use this version");
  });

  it("gives every version a View link to its page", () => {
    const html = render();

    for (const v of [V1, V2])
      expect(html).toContain(`href="/templates/${v.id}"`);
    expect(html.match(/>View</g)).toHaveLength(2);
  });

  it("has no table of earlier versions when only one version exists", () => {
    const html = render({ versions: [V2] });

    expect(html).toContain("Version 2");
    expect(html).not.toContain("<table");
    expect(html).not.toContain("Earlier versions");
  });

  it("offers both downloads for every version", () => {
    const html = render();

    for (const v of [V1, V2]) {
      expect(html).toContain(`href="/api/templates/${v.id}/file"`);
      expect(html).toContain(`href="/api/templates/${v.id}/sample"`);
    }
  });

  it("asks before switching, and says older reports show as Outdated", () => {
    const html = render({ asking: USE_V1 });

    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Use version 1?");
    expect(html).toContain("show as Outdated");
    expect(html).toContain("Yes, use version 1");
  });

  it("shows no dialog until a version is chosen", () => {
    expect(render()).not.toContain("alertdialog");
  });

  it("disables the dialog buttons while saving", () => {
    const html = render({ asking: USE_V1, busy: true });

    expect(html.match(/disabled=""/g)?.length).toBeGreaterThanOrEqual(2);
  });

  it("shows an error inside the dialog as a plain message", () => {
    const html = render({ asking: USE_V1, error: "NOT_FOUND" });

    expect(html).toContain("We couldn&#x27;t find that template.");
  });

  it("keeps the room for the dialog's message the same with and without an error", () => {
    const room = (html: string) =>
      /<div[^>]*style="min-height:[^"]*"/.exec(html)?.[0];
    const without = render({ asking: USE_V1 });
    const withError = render({ asking: USE_V1, error: "NOT_FOUND" });
    expect(room(without)).toBeDefined();
    expect(room(withError)).toBe(room(without));
  });

  it("puts Go back before the action in the dialog", () => {
    const html = render({ asking: USE_V1 });
    expect(html.indexOf("Go back")).toBeLessThan(
      html.indexOf("Yes, use version 1"),
    );
  });

  it("confirms the switch once it is done", () => {
    expect(render({ done: "Version 1 is now in use." })).toContain(
      "Version 1 is now in use.",
    );
  });

  it("explains the In use badge in a tooltip", () => {
    expect(render()).toContain('role="tooltip"');
  });

  it("says so when the account of a person no longer exists", () => {
    const html = render({ versions: [{ ...V2, uploaded_by: null }] });

    expect(html).toContain("by a deleted account");
  });

  it.each([
    ["analyzing", "Analysing…", "Open"],
    ["pending_review", "Ready to review", "Review"],
    ["failed", "Couldn&#x27;t be read", "Open"],
  ])("lists a template that is %s, with its link", (status, text, link) => {
    const version = unfinished(status);

    const html = render({ versions: [version, V2] });

    const list = html.slice(html.indexOf("<ul"), html.indexOf("</ul>"));
    expect(html).toContain("Not in use yet");
    expect(list).toContain(text);
    expect(list).toContain("Uploaded 2026-01-02 10:00 UTC by ana@example.test");
    expect(list).toContain(`href="/templates/${version.id}"`);
    expect(list).toContain(`>${link}</a>`);
    expect(list).toContain(">Delete</button>");
  });

  it("has no such list when every template is confirmed", () => {
    expect(render()).not.toContain("Not in use yet");
  });

  it("shows a first template being analysed and that none is confirmed yet", () => {
    const html = render({ versions: [unfinished("analyzing")] });

    expect(html).toContain("Analysing…");
    expect(html).toContain("No template has been confirmed");
  });

  it("offers Delete on the earlier versions, not on the one in use", () => {
    const html = render();

    expect(html).toContain('aria-label="Delete version 1"');
    expect(html).not.toContain('aria-label="Delete version 2"');
    expect(html).toContain("To delete it, put another version in use first.");
  });

  it("asks before deleting a version, and says its reports stay", () => {
    const html = render({ asking: { action: "delete", id: V1.id } });

    expect(html).toContain("Delete version 1?");
    expect(html).toContain("Reports made with it stay");
    expect(html).toContain("This cannot be undone.");
    expect(html).not.toContain("Yes, use version 1");
  });

  it("asks before deleting an unfinished template, and shows a refusal", () => {
    const version = unfinished("failed");
    const html = render({
      versions: [version],
      asking: { action: "delete", id: version.id },
      error: "INVALID_STATE",
    });

    expect(html).toContain("Delete this template?");
    expect(html).toContain("in use, so it can&#x27;t be deleted");
  });
});
