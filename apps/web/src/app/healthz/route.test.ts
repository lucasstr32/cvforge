import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/server", () => ({ connection: async () => {} }));

import { GET } from "./route";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("GET /healthz", () => {
  it("shows the git SHA", async () => {
    vi.stubEnv("GIT_SHA", "abc1234");
    const response = await GET();
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ status: "ok", sha: "abc1234" });
  });

  it("says unknown without a git SHA", async () => {
    vi.stubEnv("GIT_SHA", "");
    expect((await (await GET()).json()).sha).toBe("unknown");
  });
});
