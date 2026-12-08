/**
 * Signs the HS256 tokens the web app makes for the API in local dev mode. The caller passes its
 * own secret and claims. The API checks the signature, the issuer, the audience and the expiry
 * itself, and accepts a token only while it runs in dev mode.
 */
import { createHmac } from "node:crypto";

export function signHs256(secret: string, payload: object): string {
  const header = { alg: "HS256", typ: "JWT" };
  const unsigned = `${encode(header)}.${encode(payload)}`;
  const signature = createHmac("sha256", secret)
    .update(unsigned)
    .digest("base64url");
  return `${unsigned}.${signature}`;
}

function encode(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString("base64url");
}
