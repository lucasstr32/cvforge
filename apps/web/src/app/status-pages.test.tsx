import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ErrorPage from "./error";
import NotFound from "./not-found";

const retry = () => {};

describe("the error page", () => {
  it("offers a retry and a way back to Positions", () => {
    const html = renderToStaticMarkup(
      <ErrorPage error={new Error("x")} retry={retry} />,
    );
    expect(html).toContain("Something went wrong");
    expect(html).toContain("Try again");
    expect(html).toContain('href="/positions"');
  });

  it("never shows the error's own text", () => {
    const error = new Error("database password rejected for jane@example.test");
    const html = renderToStaticMarkup(
      <ErrorPage error={error} retry={retry} />,
    );
    expect(html).not.toContain("database password");
    expect(html).not.toContain("jane@example.test");
  });

  it("shows the digest as a reference when there is one", () => {
    const error = Object.assign(new Error("x"), { digest: "123456789" });
    const html = renderToStaticMarkup(
      <ErrorPage error={error} retry={retry} />,
    );
    expect(html).toContain("Reference: <code>123456789</code>");
  });

  it("shows no reference without a digest, or when it is not text", () => {
    for (const error of [new Error("x"), { digest: 42 }, null, "boom"]) {
      const html = renderToStaticMarkup(
        <ErrorPage error={error} retry={retry} />,
      );
      expect(html).not.toContain("Reference:");
    }
  });
});

describe("the not-found page", () => {
  it("says the page does not exist and links back, with no retry", () => {
    const html = renderToStaticMarkup(<NotFound />);
    expect(html).toContain("Page not found");
    expect(html).toContain('href="/positions"');
    expect(html).not.toContain("Try again");
  });
});
