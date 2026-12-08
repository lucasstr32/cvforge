import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";

vi.mock("@/components/SessionNav", () => ({
  SessionNav: () => <nav>session bar</nav>,
}));

import SignedInLayout from "./(app)/layout";
import RootLayout from "./layout";

const page = <p>the page</p>;

it("keeps the session bar out of the root layout, which the public pages use", () => {
  // Sign-in, setup, forgot password and set password show nothing about a signed-in account.
  const html = renderToStaticMarkup(
    <RootLayout params={Promise.resolve({})}>{page}</RootLayout>,
  );
  expect(html).toContain("the page");
  expect(html).not.toContain("session bar");
});

it("shows the session bar above the signed-in pages", () => {
  const html = renderToStaticMarkup(<SignedInLayout>{page}</SignedInLayout>);
  expect(html).toContain("session bar");
  expect(html).toContain("the page");
});
