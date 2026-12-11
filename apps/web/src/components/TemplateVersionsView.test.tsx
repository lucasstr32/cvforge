// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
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
      onDetails={() => {}}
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

  const rowOf = (html: string, id: string) => {
    const from = html.indexOf(`data-template-id="${id}"`);
    return html.slice(from, html.indexOf("</tr>", from));
  };
  const ONE = "33333333-3333-3333-3333-333333333333";
  const REF = "the template uploaded 2 Jan 2026, 10:00 UTC";

  it("lists each version with its dates and people", () => {
    const html = render();

    expect(html).toContain("Version 2");
    expect(html).toContain("Version 1");
    expect(html).toContain("4 Mar 2026");
    expect(html).toContain("by ana@example.test");
    expect(html).toContain("Confirmed 5 Mar 2026 by ben@example.test");
    expect(html).not.toContain("Positions using it"); // No pinned count
  });

  const headOf = (html: string, from = 0) => {
    const start = html.indexOf("<thead", from);
    const head = html.slice(start, html.indexOf("</thead>", start));
    return [...head.matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map((m) => m[1]);
  };
  const section = (html: string, title: string) => {
    const from = html.indexOf(`>${title}</h2>`);
    if (from === -1) return "";
    const end = html.indexOf("</section>", from);
    return html.slice(from, end);
  };
  const ALL = [
    V2,
    V1,
    unfinished("analyzing", "a1"),
    unfinished("pending_review", "r1"),
    unfinished("failed", "f1"),
    { ...unfinished("failed", "s1"), note: "STOPPED" },
  ];

  it("puts what cannot be reviewed in a second table, and nothing else there", () => {
    const html = render({ versions: ALL });

    expect(html.match(/<table/g)).toHaveLength(2);
    const main = section(html, "Templates");
    const second = section(html, "Not available");
    for (const id of [V2.id, V1.id, "a1", "r1"]) {
      expect(main).toContain(`data-template-id="${id}"`);
      expect(second).not.toContain(`data-template-id="${id}"`);
    }
    for (const id of ["f1", "s1"]) {
      expect(second).toContain(`data-template-id="${id}"`);
      expect(main).not.toContain(`data-template-id="${id}"`);
    }
    expect(second).toContain("Couldn&#x27;t be read");
    expect(second).toContain("Stopped");
    for (const text of ["Couldn&#x27;t be read", "Stopped"])
      expect(main).not.toContain(text);
    for (const text of [
      "In use",
      "Not in use",
      "Analysing…",
      "Ready to review",
    ])
      expect(main).toContain(text);
  });

  it("has the right columns in each table", () => {
    const html = render({ versions: ALL });

    expect(headOf(html)).toEqual([
      "Template",
      "State",
      "Uploaded",
      "Files",
      "Actions",
    ]);
    expect(headOf(html, html.indexOf("unanalysed-title"))).toEqual([
      "Template",
      "State",
      "Uploaded",
      "Reason",
      "Actions",
    ]);
    for (const old of ["Not in use yet", "Earlier versions", "<article"])
      expect(html).not.toContain(old);
  });

  it("hides the second section when every template can be reviewed", () => {
    const html = render({
      versions: [
        V2,
        V1,
        unfinished("analyzing"),
        unfinished("pending_review", "r1"),
      ],
    });

    expect(html.match(/<table/g)).toHaveLength(1);
    expect(html).not.toContain("analysed</h2>");
    expect(html).not.toContain("unanalysed-title");
  });

  it("shows only the second table when nothing else exists", () => {
    const html = render({ versions: [unfinished("failed", "f1")] });

    expect(html.match(/<table/g)).toHaveLength(1);
    expect(html).toContain("Not available</h2>");
    expect(html).not.toContain(">Templates</h2>");
  });

  it("gives a ready-to-review row one Review button and Delete, no Details and no Use", () => {
    const html = render({ versions: [V2, unfinished("pending_review", "r1")] });
    const row = rowOf(html, "r1");

    expect(row).toContain(`aria-label="Review ${REF}"`);
    expect(row).toMatch(/<button[^>]*useAction[^>]*aria-label="Review /);
    expect(row.match(/<button/g)).toHaveLength(2); // Review and Delete
    expect(row).toContain(`aria-label="Delete ${REF}"`);
    expect(row).not.toContain("Details");
    expect(row).not.toContain("Use this template");
    expect(row).not.toContain('aria-label="Use ');
  });

  it("calls onDetails with the id when Review is pressed", () => {
    const calls: string[] = [];
    const container = document.createElement("div");
    document.body.append(container);
    const root = createRoot(container);
    (
      globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
    ).IS_REACT_ACT_ENVIRONMENT = true;
    act(() =>
      root.render(
        <TemplateVersionsView
          versions={[V2, unfinished("pending_review", "r1")]}
          problem={undefined}
          asking={null}
          busy={false}
          error={undefined}
          done={undefined}
          failure={undefined}
          onAsk={() => {}}
          onDetails={(id) => calls.push(id)}
          onConfirm={() => {}}
          onStop={() => {}}
          onStartAgain={() => {}}
          onDismissDone={() => {}}
          onDismissFailure={() => {}}
        />,
      ),
    );
    act(() =>
      container
        .querySelector<HTMLButtonElement>(`button[aria-label="Review ${REF}"]`)!
        .click(),
    );
    act(() => root.unmount());
    container.remove();

    expect(calls).toEqual(["r1"]);
  });

  it("puts the version in use first, then the newest upload first", () => {
    const newer = {
      ...unfinished("pending_review", "r1"),
      uploaded_at: "2026-06-01T10:00:00Z",
    };
    const html = render({ versions: [V1, newer, V2] });

    const order = [...html.matchAll(/<tr data-template-id="([^"]+)"/g)].map(
      (m) => m[1],
    );
    expect(order).toEqual([V2.id, "r1", V1.id]);
  });

  it("marks the version in use, with a brand bar, and offers Use only on the others", () => {
    const html = render();

    expect(html.match(/>In use</g)).toHaveLength(1);
    expect(rowOf(html, V2.id)).not.toContain("Use this version");
    expect(rowOf(html, V1.id)).toContain("Use this version");
    expect(html.match(/<tr[^>]*inUse/g)).toHaveLength(1);
    expect(html).toMatch(
      new RegExp(`data-template-id="${V2.id}" class="[^"]*inUse`),
    );
  });

  it("gives the Use buttons the brand outline", () => {
    const html = render({
      versions: [V2, V1, unfinished("pending_review", "r1")],
    });

    expect(rowOf(html, V1.id)).toMatch(
      /<button[^>]*useAction[^>]*aria-label="Use /,
    );
    expect(rowOf(html, "r1")).toMatch(
      /<button[^>]*useAction[^>]*aria-label="Review /,
    );
    expect(rowOf(html, V2.id)).not.toContain("useAction");
  });

  it("gives every version that can be reviewed or used a Details button, and no eye link to its page", () => {
    const html = render();

    for (const n of [1, 2])
      expect(html).toContain(
        `<button type="button" aria-label="Details of version ${n}">Details</button>`,
      );
    expect(html).not.toContain('aria-label="View');
    expect(html).not.toContain('href="/templates/'); // it navigates by script
  });

  it("shows delete as an icon with its name in a tooltip, and the other actions in words", () => {
    const html = render();
    const row = rowOf(html, V1.id);

    const control = row.slice(row.indexOf('aria-label="Delete version 1"'));
    // Only the drawing inside the control, then the tooltip with the word.
    expect(control).toMatch(
      /^[^>]*><svg.*?<\/svg><\/button><span[^>]*>Delete<\/span>/,
    );
    expect(html).not.toContain("Edit details");
    expect(row).toContain(">Use this version</button>"); // no obvious icon: in words
  });

  it("keeps Delete apart from the other actions, in every row that has it", () => {
    const html = render({
      versions: [
        V2,
        V1,
        unfinished("failed", ONE),
        unfinished("pending_review", "r1"),
      ],
    });

    for (const id of [V1.id, ONE, "r1"])
      expect(rowOf(html, id)).toMatch(
        /<span class="[^"]*apart[^"]*"><span[^>]*>\s*<button[^>]*aria-label="Delete /,
      );
    expect(html.match(/apart/g)).toHaveLength(4); // the one in use has a disabled one
  });

  it("shows one table when only one version exists", () => {
    const html = render({ versions: [V2] });

    expect(html).toContain("Version 2");
    expect(html.match(/<table/g)).toHaveLength(1);
  });

  it("offers both downloads for a confirmed version, and only the template for the others", () => {
    const html = render({
      versions: [V2, V1, unfinished("pending_review", ONE)],
    });

    for (const v of [V1, V2]) {
      expect(html).toContain(`href="/api/templates/${v.id}/file"`);
      expect(html).toContain(`href="/api/templates/${v.id}/sample"`);
    }
    expect(html).toContain(`href="/api/templates/${ONE}/file"`);
    expect(html).not.toContain(`href="/api/templates/${ONE}/sample"`);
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
    const html = render({ versions: [V2] });
    expect(html).toContain('role="tooltip"');
    expect(html).toContain("New reports are made with this template.");
    expect(html).toContain("Confirmed 5 Mar 2026 by ben@example.test");
  });

  it("says so when the account of a person no longer exists", () => {
    const html = render({ versions: [{ ...V2, uploaded_by: null }] });

    expect(html).toContain("by a deleted account");
  });

  it.each([
    ["analyzing", "Analysing…"],
    ["pending_review", "Ready to review"],
    ["failed", "Couldn&#x27;t be read"],
  ])("lists a template that is %s, with its buttons", (status, text) => {
    const html = render({ versions: [unfinished(status, ONE), V2] });

    const row = rowOf(html, ONE);
    expect(row).toContain(text);
    expect(row).toContain("2 Jan 2026");
    expect(row).toContain("by ana@example.test");
    expect(row).toContain(`aria-label="Delete ${REF}"`);
    if (status === "analyzing")
      expect(row).toContain(`aria-label="Details of ${REF}"`);
    else expect(row).not.toContain("Details of");
  });

  it("says why a template couldn't be read, and explains the table", () => {
    const failed = {
      ...unfinished("failed", ONE),
      note: "TEMPLATE_NOT_UNDERSTOOD",
    };
    const html = render({ versions: [failed, V2] });

    expect(rowOf(html, ONE)).toContain(
      "We couldn&#x27;t identify where the data goes in this template.",
    );
    expect(section(html, "Not available")).toContain(
      "they can&#x27;t be reviewed or used",
    );
  });

  it("says a stopped template was stopped, not that it failed", () => {
    const html = render({
      versions: [{ ...unfinished("failed", ONE), note: "STOPPED" }, V2],
    });

    const row = rowOf(html, ONE);
    expect(row).toContain("The analysis was stopped before it finished.");
    expect(row).not.toContain("Something went wrong");
  });

  it("puts the reason in its own column, after the upload day", () => {
    const failed = {
      ...unfinished("failed", ONE),
      note: "TEMPLATE_NOT_UNDERSTOOD",
    };
    const row = rowOf(render({ versions: [failed, V2] }), ONE);

    const cells = row.split("<td").slice(1);
    expect(cells[0]).toContain("Couldn&#x27;t be read");
    expect(cells[0]).not.toContain("We couldn&#x27;t identify");
    expect(cells[1]).toContain("2 Jan 2026");
    expect(cells[2]).toContain("We couldn&#x27;t identify where the data goes");
  });

  it("shows a first template being analysed and that none is confirmed yet", () => {
    const html = render({ versions: [unfinished("analyzing")] });

    expect(html).toContain("Analysing…");
    expect(html).toContain("No template has been confirmed");
  });

  it("disables Delete on the version in use, and says why", () => {
    const html = render();

    expect(rowOf(html, V1.id)).toMatch(
      /aria-label="Delete version 1"(?![^>]*disabled)/,
    );
    expect(rowOf(html, V2.id)).toMatch(
      /aria-label="Delete version 2"[^>]*disabled=""|disabled=""[^>]*aria-label="Delete version 2"/,
    );
    expect(rowOf(html, V2.id)).toContain(
      "To delete it, put another version in use first.",
    );
    expect(rowOf(html, V1.id)).not.toContain("To delete it");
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

  describe("stop and analyse again", () => {
    it("offers Stop while a template is analysed and Analyse again once it failed", () => {
      const html = render({
        versions: [
          unfinished("analyzing", "a1"),
          unfinished("failed", "f1"),
          V2,
        ],
      });
      expect(html.match(/>Stop</g)).toHaveLength(1);
      expect(html.match(/Analyse again</g)).toHaveLength(1);
      expect(html).not.toContain("Start again");
      expect(html).toContain("Stop the analysis of the template uploaded");
      expect(rowOf(html, "f1")).toContain(`aria-label="Analyse ${REF} again"`);
      expect(rowOf(html, "f1")).toMatch(/retryAction/);
      expect(rowOf(html, "a1")).not.toContain("Analyse again");
    });

    it("shows a stopped template as Stopped in a neutral badge, not as a failure", () => {
      const html = render({
        versions: [{ ...unfinished("failed"), note: "STOPPED" }, V2],
      });
      expect(html).toContain(">Stopped<");
      expect(html).not.toContain("Couldn&#x27;t be read");
      expect(html).not.toContain("badgeFailed");
      expect(html).toContain("Analyse again");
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

    it("words a refused analyse again with the general messages", () => {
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

    it("shows them in the row in use, with the version number under the name", () => {
      const html = render({ versions: [named, V1] });
      expect(html).toContain("Sales &lt;b&gt;team&lt;/b&gt;"); // escaped, not markup
      expect(html).not.toContain("<b>team");
      expect(html).toContain("For roles in sales &amp; support");
      expect(html).toContain("Version 2");
    });

    it("shows them for every kind of row", () => {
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
