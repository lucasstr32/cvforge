import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("../../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { DELETE } from "./route";

const ID = "11111111-1111-1111-1111-111111111111";
const call = (id: string) =>
  DELETE(
    new Request("http://localhost") as never,
    { params: Promise.resolve({ id }) } as never,
  );

beforeEach(() => apiFetch.mockReset());

describe("DELETE /api/templates/[id]", () => {
  it("asks the API to delete and returns its 204 answer", async () => {
    apiFetch.mockResolvedValue(new Response(null, { status: 204 }));

    const response = await call(ID);

    expect(response.status).toBe(204);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/templates/${ID}`);
    expect(init.method).toBe("DELETE");
  });

  it("returns only the code when the API refuses", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "INVALID_STATE", detail: "x" }, { status: 409 }),
    );

    const response = await call(ID);

    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "INVALID_STATE" });
  });

  it("refuses an id that is not a UUID without calling the API", async () => {
    const response = await call("../secret");

    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
