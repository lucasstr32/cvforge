import { beforeEach, describe, expect, it, vi } from "vitest";

const { forwardPublic, apiFetch, signOut } = vi.hoisted(() => ({
  forwardPublic: vi.fn(),
  apiFetch: vi.fn(),
  signOut: vi.fn(async () => undefined),
}));
vi.mock("../../../../lib/public-proxy", () => ({ forwardPublic }));
vi.mock("@/lib/api", () => ({ apiFetch }));
vi.mock("@/lib/auth", () => ({ signOut }));

import { POST } from "./route";

const request = () => new Request("http://localhost", { method: "POST" });
const passwordSet = () => new Response(null, { status: 204 });

beforeEach(() => {
  forwardPublic.mockReset();
  apiFetch.mockReset();
  signOut.mockClear();
});

describe("POST /api/account/set-password", () => {
  it("forwards only the link value and the password", async () => {
    forwardPublic.mockResolvedValue(passwordSet());
    apiFetch.mockResolvedValue(new Response(null, { status: 200 }));
    await POST(request());
    expect(forwardPublic.mock.calls[0].slice(1)).toEqual([
      "/auth/set-password",
      ["token", "password"],
    ]);
  });

  it("clears this browser's cookie when the API has ended its session", async () => {
    // The same account was signed in here: the new password ended its sessions.
    forwardPublic.mockResolvedValue(passwordSet());
    apiFetch.mockResolvedValue(new Response(null, { status: 401 }));
    const response = await POST(request());
    expect(response.status).toBe(204);
    expect(apiFetch.mock.calls[0][0]).toBe("/me");
    expect(signOut).toHaveBeenCalledWith({ redirect: false });
  });

  it("leaves the session of a different account alone", async () => {
    forwardPublic.mockResolvedValue(passwordSet());
    apiFetch.mockResolvedValue(new Response(null, { status: 200 }));
    const response = await POST(request());
    expect(response.status).toBe(204);
    expect(signOut).not.toHaveBeenCalled();
  });

  it("answers the same with no session in this browser", async () => {
    forwardPublic.mockResolvedValue(passwordSet());
    apiFetch.mockRejectedValue(new Error("sign-in required"));
    const response = await POST(request());
    expect(response.status).toBe(204);
    expect(signOut).not.toHaveBeenCalled();
  });

  it("keeps the session when the check itself fails", async () => {
    // A 5xx says nothing about the session, so a different account is not signed out for it.
    forwardPublic.mockResolvedValue(passwordSet());
    apiFetch.mockResolvedValue(new Response(null, { status: 503 }));
    const response = await POST(request());
    expect(response.status).toBe(204);
    expect(signOut).not.toHaveBeenCalled();
  });

  it("does not look at the session when the password was not set", async () => {
    forwardPublic.mockResolvedValue(
      Response.json({ code: "INVALID_LINK" }, { status: 400 }),
    );
    const response = await POST(request());
    expect(response.status).toBe(400);
    expect(apiFetch).not.toHaveBeenCalled();
    expect(signOut).not.toHaveBeenCalled();
  });
});
