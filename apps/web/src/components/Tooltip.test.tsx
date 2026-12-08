import { readFileSync } from "node:fs";
import { join } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Tooltip } from "./Tooltip";

describe("Tooltip", () => {
  const html = renderToStaticMarkup(
    <Tooltip text="Made with an earlier version">
      <span>Outdated</span>
    </Tooltip>,
  );

  it("renders the trigger and the text, hidden until shown", () => {
    expect(html).toContain("Outdated");
    expect(html).toMatch(/<span[^>]*role="tooltip"[^>]*hidden/);
    expect(html).toContain("Made with an earlier version");
  });

  it("links the trigger to the text with aria-describedby", () => {
    const id =
      /role="tooltip"[^>]*id="([^"]+)"|id="([^"]+)"[^>]*role="tooltip"/.exec(
        html,
      );
    const tooltipId = id?.[1] ?? id?.[2];
    expect(tooltipId).toBeTruthy();
    expect(html).toContain(`aria-describedby="${tooltipId}"`);
  });

  it("makes a plain text trigger reachable by keyboard", () => {
    expect(html).toContain('tabindex="0"');
  });

  it("does not add a tab stop around a control that is focusable already", () => {
    const control = renderToStaticMarkup(
      <Tooltip text="Download" interactive>
        <button type="button">Get</button>
      </Tooltip>,
    );
    expect(control).not.toContain('tabindex="0"');
  });

  it("shows where the keyboard focus is, also on the blue bar", () => {
    const read = (file: string) => readFileSync(join(__dirname, file), "utf8");
    expect(read("Tooltip.module.css")).toMatch(/\.trigger:focus-visible\s*{/);
    expect(read("Nav.module.css")).toMatch(/\[tabindex="0"\]:focus-visible/);
  });
});
