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

describe("POST /api/templates/[id]/stop", () => {
  it("asks the API to stop that template and returns its answer", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ id: ID, status: "failed", number: null }),
    );

    const response = await call(ID);

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({
      id: ID,
      status: "failed",
      number: null,
    });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/templates/${ID}/stop`);
    expect(init.method).toBe("POST");
  });

  it("returns only the code when it cannot be stopped", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "INVALID_STATE", detail: "x" }, { status: 409 }),
    );

    const response = await call(ID);

    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "INVALID_STATE" });
  });

  it("answers 404 for an id that is not a UUID, without calling the API", async () => {
    const response = await call("../x");

    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
