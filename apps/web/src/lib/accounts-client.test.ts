import { describe, expect, it, vi } from "vitest";
import { fetchAccounts, inviteAccount, setBlocked } from "./accounts-client";

const account = {
  id: "u-1",
  email: "a@example.test",
  role: "Manager",
  status: "active",
  created_at: "2026-11-01T10:00:00Z",
};

describe("fetchAccounts", () => {
  it("returns the list", async () => {
    const f = vi.fn().mockResolvedValue(Response.json([account]));
    expect(await fetchAccounts(f)).toEqual({ ok: true, accounts: [account] });
    expect(f.mock.calls[0][0]).toBe("/api/accounts");
  });

  it("returns the code, or undefined for a network failure", async () => {
    const f = vi
      .fn()
      .mockResolvedValue(Response.json({ code: "FORBIDDEN" }, { status: 403 }));
    expect(await fetchAccounts(f)).toEqual({ ok: false, code: "FORBIDDEN" });
    const down = vi.fn().mockRejectedValue(new Error("offline"));
    expect(await fetchAccounts(down)).toEqual({ ok: false, code: undefined });
  });
});

describe("inviteAccount", () => {
  it("posts the email and role as JSON", async () => {
    const f = vi.fn().mockResolvedValue(Response.json({}, { status: 202 }));
    expect(await inviteAccount("a@example.test", "Consultant", f)).toEqual({
      ok: true,
    });
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("/api/accounts/invitations");
    expect(JSON.parse(init.body)).toEqual({
      email: "a@example.test",
      role: "Consultant",
    });
  });

  it("returns the code of a refusal", async () => {
    const f = vi
      .fn()
      .mockResolvedValue(
        Response.json({ code: "ACCOUNT_EXISTS" }, { status: 409 }),
      );
    expect(await inviteAccount("a@example.test", "Manager", f)).toEqual({
      ok: false,
      code: "ACCOUNT_EXISTS",
    });
  });
});

describe("setBlocked", () => {
  it.each([
    [true, "block"],
    [false, "unblock"],
  ])("blocked=%s posts to /%s", async (blocked, action) => {
    const f = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    expect(await setBlocked("u-1", blocked, f)).toEqual({ ok: true });
    expect(f.mock.calls[0][0]).toBe(`/api/accounts/u-1/${action}`);
    expect(f.mock.calls[0][1].method).toBe("POST");
  });

  it("returns the code of a refusal", async () => {
    const f = vi
      .fn()
      .mockResolvedValue(
        Response.json({ code: "OWN_ACCOUNT" }, { status: 409 }),
      );
    expect(await setBlocked("u-1", true, f)).toEqual({
      ok: false,
      code: "OWN_ACCOUNT",
    });
  });
});
