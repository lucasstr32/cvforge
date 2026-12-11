import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { PageLoading } from "./PageLoading";

it("is a main with a polite live region holding the spinner", () => {
  const html = renderToStaticMarkup(<PageLoading />);
  expect(html).toMatch(/^<main>/);
  expect(html).toContain('aria-live="polite"');
  expect(html).toContain("Loading…");
});
