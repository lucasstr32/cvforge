import { connection } from "next/server";
import { describe, expect, it, vi } from "vitest";
import {
  SignInRequiredError,
  apiFetch as apiFetchFromEnv,
  createApiFetch,
} from "./api";

vi.mock("next/server", () => ({ connection: vi.fn(async () => undefined) }));

function setup(accessToken: string | null = "tok") {
  const fetchImpl = vi.fn().mockResolvedValue(new Response("{}"));
  const apiFetch = createApiFetch({
    baseUrl: "http://api.test",
    getAccessToken: async () => accessToken ?? undefined,
    fetch: fetchImpl,
  });
  return { apiFetch, fetchImpl };
}

describe("apiFetch", () => {
  it("adds the bearer token and keeps the caller's other options", async () => {
    const { apiFetch, fetchImpl } = setup();
    await apiFetch("/me", { method: "POST", headers: { "X-Test": "1" } });
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("http://api.test/me");
    expect(init.method).toBe("POST");
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBe("Bearer tok");
    expect(headers.get("X-Test")).toBe("1");
  });

  it("does not let the caller override the Authorization header", async () => {
    const { apiFetch, fetchImpl } = setup();
    await apiFetch("/me", { headers: { Authorization: "Bearer other" } });
    expect(
      new Headers(fetchImpl.mock.calls[0][1].headers).get("Authorization"),
    ).toBe("Bearer tok");
  });

  it("sends a new UUID as the correlation ID on every call", async () => {
    const { apiFetch, fetchImpl } = setup();
    await apiFetch("/me");
    await apiFetch("/me");
    const ids = fetchImpl.mock.calls.map((call) =>
      new Headers(call[1].headers).get("X-Correlation-ID"),
    );
    expect(ids[0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(ids[1]).not.toBe(ids[0]);
  });

  it("does not let the caller choose the correlation ID", async () => {
    const { apiFetch, fetchImpl } = setup();
    await apiFetch("/me", { headers: { "X-Correlation-ID": "mine" } });
    expect(
      new Headers(fetchImpl.mock.calls[0][1].headers).get("X-Correlation-ID"),
    ).not.toBe("mine");
  });

  it("asks for sign-in and sends nothing when there is no token", async () => {
    const { apiFetch, fetchImpl } = setup(null);
    await expect(apiFetch("/me")).rejects.toBeInstanceOf(SignInRequiredError);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it.each(["https://evil.test/x", "//evil.test/x", "me"])(
    "refuses %s, so the token only goes to the API",
    async (path) => {
      const { apiFetch, fetchImpl } = setup();
      await expect(apiFetch(path)).rejects.toThrow(
        "path must start with a single /",
      );
      expect(fetchImpl).not.toHaveBeenCalled();
    },
  );
});

describe("apiFetch from the environment", () => {
  it("waits for a request before reading API_URL, so `next build` never calls the API", async () => {
    vi.stubEnv("API_URL", "");
    await expect(apiFetchFromEnv("/accounts")).rejects.toThrow(
      "API_URL is not set",
    );
    expect(connection).toHaveBeenCalled();
    vi.unstubAllEnvs();
  });
});
