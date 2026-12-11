import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("../../../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { POST } from "./route";

const ID = "11111111-1111-1111-1111-111111111111";
const call = (id: string) =>
  POST(
    new Request("http://localhost") as never,
    { params: Promise.resolve({ id }) } as never,
  );

beforeEach(() => apiFetch.mockReset());

describe("POST /api/positions/[id]/regenerate-outdated", () => {
  it("asks the API and returns its 202 answer", async () => {
    apiFetch.mockResolvedValue(Response.json({ queued: 2 }, { status: 202 }));

    const response = await call(ID);

    expect(response.status).toBe(202);
    expect(await response.json()).toEqual({ queued: 2 });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/positions/${ID}/regenerate-outdated`);
    expect(init.method).toBe("POST");
  });

  it("refuses an id that is not a UUID without calling the API", async () => {
    const response = await call("../secret");

    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
