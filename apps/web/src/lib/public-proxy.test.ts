import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { forwardPublic } from "./public-proxy";

const upstream = vi.fn();

beforeEach(() => {
  vi.stubEnv("API_URL", "http://api.test");
  vi.stubGlobal("fetch", upstream);
  upstream.mockReset();
  upstream.mockResolvedValue(new Response(null, { status: 202 }));
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function post(body: unknown, type: string | null = "application/json") {
  return new Request("http://web.test/api/account/x", {
    method: "POST",
    headers: type ? { "Content-Type": type } : {},
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

describe("forwardPublic", () => {
  it("sends only the listed fields to the API, with no token", async () => {
    const response = await forwardPublic(
      post({ email: "a@example.test", code: "c", extra: "x" }),
      "/auth/setup",
      ["email", "code"],
    );
    expect(response.status).toBe(202);
    const [url, init] = upstream.mock.calls[0];
    expect(url).toBe("http://api.test/auth/setup");
    expect(JSON.parse(init.body)).toEqual({
      email: "a@example.test",
      code: "c",
    });
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
  });

  it("passes a 204 through", async () => {
    upstream.mockResolvedValue(new Response(null, { status: 204 }));
    const response = await forwardPublic(post({ email: "a" }), "/x", ["email"]);
    expect(response.status).toBe(204);
  });

  it("refuses anything but JSON without calling the API", async () => {
    for (const type of [
      "text/plain",
      "application/x-www-form-urlencoded",
      null,
    ]) {
      const response = await forwardPublic(post({ email: "a" }, type), "/x", [
        "email",
      ]);
      expect(response.status).toBe(415);
    }
    expect(upstream).not.toHaveBeenCalled();
  });

  it.each(["not json", "[]", "null", { email: 5 }, {}])(
    "refuses a body with a missing or non-text field: %j",
    async (body) => {
      const response = await forwardPublic(post(body), "/x", ["email"]);
      expect(response.status).toBe(422);
      expect(upstream).not.toHaveBeenCalled();
    },
  );

  it("returns only the code and status of an API error", async () => {
    upstream.mockResolvedValue(
      Response.json(
        { code: "SETUP_CLOSED", detail: "secret" },
        { status: 409 },
      ),
    );
    const response = await forwardPublic(post({ email: "a" }), "/x", ["email"]);
    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "SETUP_CLOSED" });
  });

  it("gives UNKNOWN when the API error has no code", async () => {
    upstream.mockResolvedValue(new Response("boom", { status: 500 }));
    const response = await forwardPublic(post({ email: "a" }), "/x", ["email"]);
    expect(await response.json()).toEqual({ code: "UNKNOWN" });
  });
});
