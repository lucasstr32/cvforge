import { beforeEach, describe, expect, it, vi } from "vitest";

const { auth, apiFetch, redirect } = vi.hoisted(() => ({
  auth: vi.fn(),
  apiFetch: vi.fn(),
  redirect: vi.fn(),
}));

vi.mock("./auth", () => ({ auth: () => auth() }));
vi.mock("./api", () => ({
  apiFetch,
  SignInRequiredError: class SignInRequiredError extends Error {},
}));
vi.mock("next/navigation", () => ({ redirect }));

import { SignInRequiredError } from "./api";
import { liveSession, managerSession } from "./live-session";

function me(roles: string[], status = 200) {
  return Response.json(
    {
      oid: "1",
      email: "ana@example.test",
      display_name: "Ana",
      roles,
    },
    { status },
  );
}

beforeEach(() => {
  auth.mockReset();
  apiFetch.mockReset();
  redirect.mockReset();
  // Next's redirect() ends the render by throwing.
  redirect.mockImplementation((to: string) => {
    throw new Error(`NEXT_REDIRECT ${to}`);
  });
  auth.mockResolvedValue({ user: { name: "A", roles: [] } });
});

describe("liveSession", () => {
  it("is null, without calling the API, when there is no cookie session", async () => {
    auth.mockResolvedValue(null);
    expect(await liveSession()).toBeNull();
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("is null, without calling the API, when the cookie session has expired", async () => {
    auth.mockResolvedValue({ error: "SessionExpired", user: { name: "A" } });
    expect(await liveSession()).toBeNull();
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("takes the name, email and roles from the API, and drops an unknown role", async () => {
    apiFetch.mockResolvedValue(me(["Manager", "Admin"]));
    expect(await liveSession()).toEqual({
      name: "Ana",
      email: "ana@example.test",
      roles: ["Manager"],
    });
  });

  it.each([401, 500])("is null when the API answers %i", async (status) => {
    apiFetch.mockResolvedValue(me(["Consultant"], status));
    expect(await liveSession()).toBeNull();
  });

  it.each([
    ["the network fails", new TypeError("fetch failed")],
    ["the call times out", new DOMException("timeout", "TimeoutError")],
    ["no access token is left", new SignInRequiredError()],
  ])("is null when %s", async (_, error) => {
    apiFetch.mockRejectedValue(error);
    expect(await liveSession()).toBeNull();
  });

  it("calls /me with a timeout", async () => {
    apiFetch.mockResolvedValue(me(["Consultant"]));
    await liveSession();
    expect(apiFetch).toHaveBeenCalledWith(
      "/me",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });
});

describe("managerSession", () => {
  it("sends an ended session to sign in", async () => {
    auth.mockResolvedValue(null);
    await expect(managerSession()).rejects.toThrow("NEXT_REDIRECT /signin");
  });

  it("sends a Consultant to Positions", async () => {
    apiFetch.mockResolvedValue(me(["Consultant"]));
    await expect(managerSession()).rejects.toThrow("NEXT_REDIRECT /positions");
  });

  it("returns a Manager without a redirect", async () => {
    apiFetch.mockResolvedValue(me(["Manager"]));
    expect((await managerSession()).email).toBe("ana@example.test");
    expect(redirect).not.toHaveBeenCalled();
  });
});
