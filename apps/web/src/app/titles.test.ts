import { expect, it, vi } from "vitest";

// The sign-in library loads Next's server runtime, which a test cannot. Only titles are read.
vi.mock("@/lib/auth", () => ({}));

import { metadata as root } from "./layout";
import { metadata as accounts } from "./(app)/accounts/page";
import { metadata as positions } from "./(app)/positions/page";
import { metadata as position } from "./(app)/positions/[id]/page";
import { metadata as templates } from "./(app)/templates/page";
import { metadata as template } from "./(app)/templates/[id]/page";
import { metadata as forgot } from "./forgot-password/page";
import { metadata as setPassword } from "./set-password/page";
import { metadata as setup } from "./setup/page";
import { metadata as signin } from "./signin/page";

it("puts the page name before the app name in every tab", () => {
  expect(root.title).toEqual({
    default: "CVForge",
    template: "%s · CVForge",
  });
});

it("gives each page its own title", () => {
  expect(
    [
      positions,
      position,
      templates,
      template,
      accounts,
      signin,
      setup,
      forgot,
      setPassword,
    ].map((m) => m.title),
  ).toEqual([
    "Positions",
    "Position",
    "Templates",
    "Template",
    "Accounts",
    "Sign in",
    "Set up",
    "Forgot password",
    "Choose a password",
  ]);
});
