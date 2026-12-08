import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { TemplateVersion } from "../lib/templates";
import { TemplateVersionsView } from "./TemplateVersionsView";

const V2: TemplateVersion = {
  id: "22222222-2222-2222-2222-222222222222",
  number: 2,
  status: "confirmed",
  note: null,
  uploaded_by: "00000000-0000-0000-0000-00000000a001",
  uploaded_at: "2026-03-04T10:00:00Z",
  confirmed_by: "00000000-0000-0000-0000-00000000b001",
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

type Options = {
  versions?: TemplateVersion[] | null;
  problem?: string;
  asking?: string | null;
  busy?: boolean;
  error?: string;
  activated?: number | null;
};

function render(options: Options = {}) {
  return renderToStaticMarkup(
    <TemplateVersionsView
      versions={options.versions === undefined ? [V2, V1] : options.versions}
      problem={options.problem}
      asking={options.asking ?? null}
      busy={options.busy ?? false}
      error={options.error}
      activated={options.activated ?? null}
      onAsk={() => {}}
      onActivate={() => {}}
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
    expect(html).toContain("0000a001");
    expect(html).toContain("0000b001");
    expect(html).not.toContain("0000-00000000a001"); // the full id is not shown
    expect(html).not.toContain("Positions using it"); // No pinned count
  });

  it("marks the version in use and offers the button only on the others", () => {
    const html = render();

    expect(html.match(/In use/g)).toHaveLength(1);
    expect(html.match(/Use this version/g)).toHaveLength(1);
  });

  it("puts the In use badge in the Action cell, not under the version name", () => {
    const html = render();

    const names = [...html.matchAll(/<th scope="row">(.*?)<\/th>/g)];
    expect(names).toHaveLength(2);
    for (const [, name] of names) expect(name).not.toContain("In use");
    const cells = [...html.matchAll(/<td>((?:(?!<\/td>).)*)<\/td>/g)].map(
      (m) => m[1],
    );
    expect(cells.filter((c) => c.includes("In use"))).toHaveLength(1);
    expect(cells.find((c) => c.includes("In use"))).not.toContain("<button");
  });

  it("offers both downloads for every version", () => {
    const html = render();

    for (const v of [V1, V2]) {
      expect(html).toContain(`href="/api/templates/${v.id}/file"`);
      expect(html).toContain(`href="/api/templates/${v.id}/sample"`);
    }
  });

  it("asks before switching, and says older reports show as Outdated", () => {
    const html = render({ asking: V1.id });

    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Use version 1?");
    expect(html).toContain("show as Outdated");
    expect(html).toContain("Yes, use version 1");
  });

  it("shows no dialog until a version is chosen", () => {
    expect(render()).not.toContain("alertdialog");
  });

  it("disables the dialog buttons while saving", () => {
    const html = render({ asking: V1.id, busy: true });

    expect(html.match(/disabled=""/g)?.length).toBeGreaterThanOrEqual(2);
  });

  it("shows an error inside the dialog as a plain message", () => {
    const html = render({ asking: V1.id, error: "NOT_FOUND" });

    expect(html).toContain("We couldn&#x27;t find that template.");
  });

  it("confirms the switch once it is done", () => {
    expect(render({ activated: 1 })).toContain("Version 1 is now in use.");
  });

  it("explains the In use badge in a tooltip", () => {
    expect(render()).toContain('role="tooltip"');
  });
});
