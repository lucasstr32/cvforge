import { createHmac, randomBytes } from "node:crypto";
import { describe, expect, it } from "vitest";
import { signHs256 } from "./hs256";

describe("signHs256", () => {
  it("makes a three-part HS256 token with the given claims", () => {
    const token = signHs256(randomBytes(32).toString("hex"), {
      sub: "a",
      n: 1,
    });
    const [header, payload] = token.split(".");
    expect(JSON.parse(Buffer.from(header, "base64url").toString())).toEqual({
      alg: "HS256",
      typ: "JWT",
    });
    expect(JSON.parse(Buffer.from(payload, "base64url").toString())).toEqual({
      sub: "a",
      n: 1,
    });
  });

  it("signs the header and payload with the secret", () => {
    const secret = randomBytes(32).toString("hex");
    const [header, payload, signature] = signHs256(secret, { sub: "a" }).split(
      ".",
    );
    const expected = createHmac("sha256", secret)
      .update(`${header}.${payload}`)
      .digest("base64url");
    expect(signature).toBe(expected);
  });

  it("gives a different signature for a different secret", () => {
    const a = signHs256(randomBytes(32).toString("hex"), { sub: "a" });
    const b = signHs256(randomBytes(32).toString("hex"), { sub: "a" });
    expect(a.split(".")[2]).not.toBe(b.split(".")[2]);
  });
});
