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
    {
      params: Promise.resolve({ id }),
    } as never,
  );

beforeEach(() => apiFetch.mockReset());

describe("POST /api/templates/[id]/activate", () => {
  it("asks the API to activate that version and returns its answer", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ id: ID, status: "confirmed", number: 1 }),
    );

    const response = await call(ID);

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({
      id: ID,
      status: "confirmed",
      number: 1,
    });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/templates/${ID}/activate`);
    expect(init.method).toBe("POST");
  });

  it("returns only the code when the version cannot be activated", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "INVALID_STATE" }, { status: 409 }),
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
