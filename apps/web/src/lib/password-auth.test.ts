import { describe, expect, it, vi } from "vitest";
import { AccountBlockedError, authorizePassword } from "./password-auth";

const NOW = 1_000_000;
const API_URL = "http://api.test";

const loginBody = {
  access_token: "api-token",
  expires_in: 28800,
  user: { id: "u-1", email: "ana@example.test", role: "Manager" },
};

function reply(status: number, body: unknown) {
  return vi
    .fn()
    .mockResolvedValue(new Response(JSON.stringify(body), { status }));
}

function call(credentials: unknown, fetchImpl = reply(200, loginBody)) {
  return authorizePassword(credentials as Record<string, unknown>, {
    apiUrl: API_URL,
    fetch: fetchImpl,
    now: NOW,
  });
}

describe("authorizePassword", () => {
  it("posts the email and password as JSON to the API", async () => {
    const fetchImpl = reply(200, loginBody);
    await call({ email: "ana@example.test", password: "pw" }, fetchImpl);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("http://api.test/auth/login");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      email: "ana@example.test",
      password: "pw",
    });
  });

  it("returns the user with the API's token and its expiry", async () => {
    const user = await call({ email: "ana@example.test", password: "pw" });
    expect(user).toEqual({
      id: "u-1",
      name: "ana@example.test",
      email: "ana@example.test",
      roles: ["Manager"],
      accessToken: "api-token",
      expiresAt: NOW + 28800,
    });
  });

  it.each([
    { email: "a@example.test" },
    { password: "pw" },
    {},
    null,
    undefined,
  ])("refuses %j without calling the API", async (credentials) => {
    const fetchImpl = reply(200, loginBody);
    expect(await call(credentials, fetchImpl)).toBeNull();
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it.each([401, 422, 429, 500])("refuses on status %i", async (status) => {
    const body = { code: "INVALID_CREDENTIALS" };
    const user = await call(
      { email: "a@example.test", password: "pw" },
      reply(status, body),
    );
    expect(user).toBeNull();
  });

  it("throws AccountBlockedError when the API says the account is blocked", async () => {
    const blocked = reply(403, { code: "ACCOUNT_BLOCKED" });
    await expect(
      call({ email: "a@example.test", password: "pw" }, blocked),
    ).rejects.toBeInstanceOf(AccountBlockedError);
  });

  it.each([
    {
      access_token: "t",
      expires_in: 1,
      user: { id: "u", email: "a", role: "Admin" },
    },
    { access_token: 5, expires_in: 1, user: loginBody.user },
    { access_token: "t", user: loginBody.user },
    "not an object",
  ])("refuses a login answer with the wrong shape: %j", async (body) => {
    const user = await call(
      { email: "a@example.test", password: "pw" },
      reply(200, body),
    );
    expect(user).toBeNull();
  });
});
