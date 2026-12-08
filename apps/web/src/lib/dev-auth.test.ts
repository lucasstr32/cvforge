import { createHmac, randomBytes } from "node:crypto";
import { describe, expect, it } from "vitest";
import { authMode, authorizeDev, signDevToken } from "./dev-auth";

const NOW = 1_000_000;
const secret = () => randomBytes(32).toString("hex");

function decode(token: string) {
  const [header, payload] = token.split(".");
  return {
    header: JSON.parse(Buffer.from(header, "base64url").toString()),
    payload: JSON.parse(Buffer.from(payload, "base64url").toString()),
  };
}

describe("authMode", () => {
  it("defaults to password", () => {
    expect(authMode({})).toBe("password");
    expect(authMode({ ENV: "production" })).toBe("password");
  });

  it.each(["local", "test"])("allows dev mode when ENV is %s", (env) => {
    expect(authMode({ AUTH_MODE: "dev", ENV: env })).toBe("dev");
  });

  it.each(["production", "prod", "Local", "locall", "staging", ""])(
    "refuses dev mode when ENV is '%s'",
    (env) => {
      expect(() => authMode({ AUTH_MODE: "dev", ENV: env })).toThrow(
        "AUTH_MODE=dev",
      );
    },
  );

  it("refuses dev mode when ENV is missing", () => {
    expect(() => authMode({ AUTH_MODE: "dev" })).toThrow("AUTH_MODE=dev");
  });

  it.each(["entra"])("refuses the removed mode '%s'", (mode) => {
    expect(() => authMode({ AUTH_MODE: mode, ENV: "local" })).toThrow(
      "AUTH_MODE must be",
    );
  });

  it("refuses a mistyped mode", () => {
    expect(() => authMode({ AUTH_MODE: "devv", ENV: "local" })).toThrow(
      "AUTH_MODE must be",
    );
  });
});

describe("signDevToken", () => {
  it("makes an HS256 token with the claims the API's dev mode expects", () => {
    const key = secret();
    const token = signDevToken(key, "Manager", NOW);
    const { header, payload } = decode(token);
    expect(header).toEqual({ alg: "HS256", typ: "JWT" });
    expect(payload).toMatchObject({
      iss: "reports-dev-issuer",
      aud: "reports-dev-audience",
      oid: "00000000-0000-0000-0000-00000000a001",
      scp: "access_as_user",
      roles: ["Manager"],
      iat: NOW,
    });
    expect(payload.exp).toBeGreaterThan(NOW);
  });

  it("uses a different identity for the Consultant", () => {
    const { payload } = decode(signDevToken(secret(), "Consultant", NOW));
    expect(payload.oid).toBe("00000000-0000-0000-0000-00000000c001");
    expect(payload.roles).toEqual(["Consultant"]);
  });

  it("is signed with the secret", () => {
    const key = secret();
    const [header, payload, signature] = signDevToken(
      key,
      "Manager",
      NOW,
    ).split(".");
    const expected = createHmac("sha256", key)
      .update(`${header}.${payload}`)
      .digest("base64url");
    expect(signature).toBe(expected);
  });
});

describe("authorizeDev", () => {
  const env = () => ({
    AUTH_MODE: "dev",
    ENV: "local",
    AUTH_DEV_SECRET: secret(),
  });

  it("returns a user with the role and an access token for a valid role", () => {
    const user = authorizeDev({ role: "Consultant" }, env(), NOW);
    expect(user).toMatchObject({
      roles: ["Consultant"],
      name: "Dev Consultant",
    });
    expect(user?.accessToken).toBeTruthy();
    expect(user?.expiresAt).toBeGreaterThan(NOW);
  });

  it.each([{ role: "Admin" }, { role: "" }, {}, null, undefined])(
    "refuses %j",
    (credentials) => {
      expect(authorizeDev(credentials, env(), NOW)).toBeNull();
    },
  );

  it("refuses when the mode is not dev", () => {
    const password = { ENV: "local", AUTH_DEV_SECRET: secret() };
    expect(authorizeDev({ role: "Manager" }, password, NOW)).toBeNull();
  });

  it("throws on a missing secret", () => {
    expect(() =>
      authorizeDev(
        { role: "Manager" },
        { AUTH_MODE: "dev", ENV: "local" },
        NOW,
      ),
    ).toThrow("AUTH_DEV_SECRET is not set");
  });

  it("throws on a short secret without echoing it", () => {
    const short = {
      AUTH_MODE: "dev",
      ENV: "local",
      AUTH_DEV_SECRET: "short-secret",
    };
    const call = () => authorizeDev({ role: "Manager" }, short, NOW);
    expect(call).toThrow("at least 32");
    expect(call).not.toThrow("short-secret");
  });
});
