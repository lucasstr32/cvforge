import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { TemplateVersion } from "../lib/templates";
import {
  TemplateVersionsView,
  type Asking,
  type Failure,
} from "./TemplateVersionsView";

const V2: TemplateVersion = {
  id: "22222222-2222-2222-2222-222222222222",
  number: 2,
  status: "confirmed",
  note: null,
  name: null,
  description: null,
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
  failure?: Failure;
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
      failure={options.failure}
      onAsk={() => {}}
      onConfirm={() => {}}
      onStop={() => {}}
      onStartAgain={() => {}}
      onDismissDone={() => {}}
      onDismissFailure={() => {}}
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
    expect(html).toContain("4 Mar 2026");
    expect(html).toContain("5 Mar 2026");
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
    for (const n of [1, 2])
      expect(html).toContain(`aria-label="View version ${n}"`);
  });

  it("shows view and delete as icons, with no edit (that is on the template page), each with its name in a tooltip", () => {
    const html = render();
    const row = html.slice(html.indexOf("<tbody"), html.indexOf("</tbody>"));

    for (const [label, tip] of [
      ["View version 1", "View"],
      ["Delete version 1", "Delete"],
    ]) {
      const control = row.slice(row.indexOf(`aria-label="${label}"`));
      // Only the drawing inside the control, then the tooltip with the word.
      expect(control).toMatch(
        new RegExp(`^[^>]*><svg.*?</svg></(a|button)><span[^>]*>${tip}</span>`),
      );
    }
    expect(html).not.toContain("Edit details");
    expect(row).toContain(">Use this version</button>"); // no obvious icon: in words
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
    ["analyzing", "Analysing…", "View"],
    ["pending_review", "Ready to review", "View"],
    ["failed", "Couldn&#x27;t be read", "View"],
  ])("lists a template that is %s, with its link", (status, text, link) => {
    const version = unfinished(status);

    const html = render({ versions: [version, V2] });

    const list = html.slice(html.indexOf("<ul"), html.indexOf("</ul>"));
    expect(html).toContain("Not in use yet");
    expect(list).toContain(text);
    expect(list).toContain(
      "Uploaded 2 Jan 2026, 10:00 UTC by ana@example.test",
    );
    expect(list).toContain(`href="/templates/${version.id}"`);
    const ref = "the template uploaded 2 Jan 2026, 10:00 UTC";
    for (const action of [link, "Delete"])
      expect(list).toContain(`aria-label="${action} ${ref}"`);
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

  describe("stop and start again", () => {
    it("offers Stop while a template is analysed and Start again once it failed", () => {
      const html = render({
        versions: [
          unfinished("analyzing", "a1"),
          unfinished("failed", "f1"),
          V2,
        ],
      });
      expect(html.match(/>Stop</g)).toHaveLength(1);
      expect(html.match(/>Start again</g)).toHaveLength(1);
      expect(html).toContain("Stop the analysis of the template uploaded");
    });

    it("shows a stopped template as Stopped in a neutral badge, not as a failure", () => {
      const html = render({
        versions: [{ ...unfinished("failed"), note: "STOPPED" }, V2],
      });
      expect(html).toContain(">Stopped<");
      expect(html).not.toContain("Couldn&#x27;t be read");
      expect(html).not.toContain("badgeFailed");
      expect(html).toContain(">Start again<");
    });

    it("tells a refused stop in an error toast that names the template", () => {
      const html = render({
        versions: [unfinished("analyzing", "a1"), V2],
        failure: { id: "a1", code: "INVALID_STATE", stop: true },
      });
      expect(html).toContain('role="alert"');
      expect(html).toContain(
        "The template uploaded 2 Jan 2026, 10:00 UTC: This analysis has already finished.",
      );
    });

    it("words a refused start again with the general messages", () => {
      const html = render({
        versions: [unfinished("failed", "f1"), V2],
        failure: { id: "f1", code: "FORBIDDEN", stop: false },
      });
      expect(html).toContain("Your role doesn&#x27;t allow this action.");
    });
  });

  describe("name and description", () => {
    const named: TemplateVersion = {
      ...V2,
      name: "Sales <b>team</b>",
      description: "For roles in sales & support",
    };

    it("shows them in the card in use, with the version number beside the name", () => {
      const html = render({ versions: [named, V1] });
      expect(html).toContain("Sales &lt;b&gt;team&lt;/b&gt;"); // escaped, not markup
      expect(html).not.toContain("<b>team");
      expect(html).toContain("For roles in sales &amp; support");
      expect(html).toContain("Version 2");
    });

    it("shows them in the earlier versions table and in the unfinished list", () => {
      const html = render({
        versions: [
          V2,
          { ...V1, name: "Old layout", description: "Before the rebrand" },
          {
            ...unfinished("analyzing"),
            name: "Draft",
            description: "Not yet",
          },
        ],
      });
      expect(html).toContain("Old layout");
      expect(html).toContain("Before the rebrand");
      expect(html).toContain("Draft");
      expect(html).toContain("Not yet");
    });

    it("falls back to Version N for a template without a name", () => {
      expect(render()).toContain("Version 1");
    });
  });
});
