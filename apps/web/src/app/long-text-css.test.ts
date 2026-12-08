import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Long text must never push the page wider than the screen. Layout cannot be measured in a
 * unit test, so this guards the CSS rules that prevent it; the browser accessibility test
 * checks the real result.
 */

const SRC = join(__dirname, "..");

function cssFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (name.startsWith(".")) return []; // tool folders, not source
    if (statSync(path).isDirectory()) return cssFiles(path);
    return path.endsWith(".css") ? [path] : [];
  });
}

describe("long text in the CSS", () => {
  const globals = readFileSync(join(SRC, "app/globals.css"), "utf8");

  it("lets the page break a word that does not fit", () => {
    expect(globals).toMatch(/body\s*{[^}]*overflow-wrap:\s*break-word/);
  });

  it("lets a fieldset shrink below the width of its longest word", () => {
    expect(globals).toMatch(/fieldset\s*{[^}]*min-width:\s*0/);
  });

  it("never uses a bare 1fr track, which grows to fit unbreakable text", () => {
    for (const file of cssFiles(SRC)) {
      const css = readFileSync(file, "utf8");
      for (const line of css.match(/grid-template-columns:[^;]*;/g) ?? []) {
        expect(line.replaceAll("minmax(0, 1fr)", ""), file).not.toContain(
          "1fr",
        );
      }
    }
  });
});
