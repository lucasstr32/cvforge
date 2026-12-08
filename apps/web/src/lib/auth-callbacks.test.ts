import { describe, expect, it } from "vitest";
import { isAuthorized, jwtCallback, sessionCallback } from "./auth-callbacks";

const NOW = 1_000_000;

describe("jwtCallback", () => {
  it("stores the token, its expiry and the roles at sign-in, and clears an old error", () => {
    const token = jwtCallback(
      {
        token: { name: "A", error: "SessionExpired" },
        user: { accessToken: "a", expiresAt: NOW + 10, roles: ["Manager"] },
      },
      NOW,
    );
    expect(token).toMatchObject({
      accessToken: "a",
      expiresAt: NOW + 10,
      roles: ["Manager"],
    });
    expect(token.error).toBeUndefined();
  });

  it("keeps the token while it has time left", () => {
    const stored = { accessToken: "a", expiresAt: NOW + 1 };
    expect(jwtCallback({ token: stored }, NOW)).toEqual(stored);
  });

  it("marks the token expired when its time is up", () => {
    const stored = { accessToken: "a", expiresAt: NOW };
    expect(jwtCallback({ token: stored }, NOW).error).toBe("SessionExpired");
  });
});

describe("sessionCallback", () => {
  it("returns the name, email and roles, and no token", () => {
    const session = sessionCallback({
      session: {
        expires: "2030-01-01T00:00:00.000Z",
        user: { name: "A", email: "a@example.test" },
      },
      token: {
        name: "A",
        email: "a@example.test",
        roles: ["Consultant"],
        accessToken: "secret-access",
      },
    });
    expect(session.user).toEqual({
      name: "A",
      email: "a@example.test",
      roles: ["Consultant"],
    });
    expect(JSON.stringify(session)).not.toContain("secret-access");
  });

  it("passes the expiry error on so the shell can send the user to sign in", () => {
    const session = sessionCallback({
      session: { expires: "2030-01-01T00:00:00.000Z", user: {} },
      token: { error: "SessionExpired" },
    });
    expect(session.error).toBe("SessionExpired");
  });
});

describe("isAuthorized", () => {
  it("needs a signed-in user without an expiry error", () => {
    expect(isAuthorized(null)).toBe(false);
    expect(isAuthorized({ user: { name: "A" } })).toBe(true);
    expect(isAuthorized({ user: { name: "A" }, error: "SessionExpired" })).toBe(
      false,
    );
  });
});
