// Auth.js's own error classes, so the test checks the real errors, not a copy of them.
import { AuthError, CredentialsSignin } from "@auth/core/errors";
import { describe, expect, it } from "vitest";
import { BlockedSignin, signInFailure } from "./credentials-failure";

describe("signInFailure", () => {
  it("is 'failed' for a refused email and password", () => {
    expect(signInFailure(new CredentialsSignin())).toBe("failed");
  });

  it("is 'blocked' for a blocked account", () => {
    expect(signInFailure(new BlockedSignin())).toBe("blocked");
  });

  it("is null for other Auth.js errors, which must still surface", () => {
    expect(signInFailure(new AuthError("something else"))).toBeNull();
  });

  it("is null for a Next.js redirect, which a successful sign-in throws", () => {
    const redirect = Object.assign(new Error("NEXT_REDIRECT"), {
      digest: "NEXT_REDIRECT;replace;/positions;307;",
    });
    expect(signInFailure(redirect)).toBeNull();
  });

  it.each([new Error("boom"), "CredentialsSignin", null, undefined])(
    "is null for %j",
    (value) => {
      expect(signInFailure(value)).toBeNull();
    },
  );
});
