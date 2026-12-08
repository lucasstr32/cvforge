import { describe, expect, it, vi } from "vitest";
import {
  accountMessage,
  postAccount,
  takeFragmentToken,
} from "./account-client";

describe("postAccount", () => {
  it("posts JSON to the account route and reports success", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(new Response(null, { status: 202 }));
    const result = await postAccount(
      "setup",
      { email: "a@example.test" },
      fetchImpl,
    );
    expect(result).toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("/api/account/setup");
    expect(init.headers).toMatchObject({ "Content-Type": "application/json" });
    expect(JSON.parse(init.body)).toEqual({ email: "a@example.test" });
  });

  it("returns the error code", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(
        Response.json({ code: "WEAK_PASSWORD" }, { status: 422 }),
      );
    expect(await postAccount("set-password", {}, fetchImpl)).toEqual({
      ok: false,
      code: "WEAK_PASSWORD",
    });
  });

  it("returns UNKNOWN for an answer without a code or a network failure", async () => {
    const noCode = vi
      .fn()
      .mockResolvedValue(new Response("x", { status: 500 }));
    expect(await postAccount("setup", {}, noCode)).toEqual({
      ok: false,
      code: "UNKNOWN",
    });
    const down = vi.fn().mockRejectedValue(new Error("offline"));
    expect(await postAccount("setup", {}, down)).toEqual({
      ok: false,
      code: "UNKNOWN",
    });
  });
});

describe("accountMessage", () => {
  it("has a text for each code the forms can get", () => {
    for (const code of [
      "SETUP_CODE_INVALID",
      "SETUP_CLOSED",
      "ACCOUNT_EXISTS",
      "INVALID_EMAIL",
      "INVALID_LINK",
      "WEAK_PASSWORD",
      "EMAIL_NOT_SENT",
      "ACCOUNT_NOT_FOUND",
      "OWN_ACCOUNT",
      "FORBIDDEN",
      "RATE_LIMITED",
    ])
      expect(accountMessage(code)).not.toBe(accountMessage("UNKNOWN"));
  });

  it("falls back to one generic text", () => {
    expect(accountMessage("UNKNOWN")).toMatch(/something went wrong/i);
  });
});

describe("takeFragmentToken", () => {
  it("returns the value after # and removes it from the address bar", () => {
    const replaceState = vi.fn();
    const token = takeFragmentToken(
      { hash: "#token=abc-123_x", pathname: "/set-password", search: "" },
      { replaceState },
    );
    expect(token).toBe("abc-123_x");
    expect(replaceState).toHaveBeenCalledWith(null, "", "/set-password");
  });

  it("ignores a fragment that has no token value", () => {
    const replaceState = vi.fn();
    expect(
      takeFragmentToken(
        { hash: "#other=1", pathname: "/set-password", search: "" },
        { replaceState },
      ),
    ).toBe("");
  });

  it("returns an empty string when there is no fragment", () => {
    const replaceState = vi.fn();
    expect(
      takeFragmentToken(
        { hash: "", pathname: "/set-password", search: "" },
        { replaceState },
      ),
    ).toBe("");
  });
});
