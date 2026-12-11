import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("../../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { DELETE, PATCH } from "./route";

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

describe("PATCH /api/templates/[id]", () => {
  const patch = (id: string, body: string) =>
    PATCH(
      new Request("http://localhost", { method: "PATCH", body }) as never,
      { params: Promise.resolve({ id }) } as never,
    );

  it("passes the name and description on as a PATCH and returns the answer", async () => {
    const saved = { id: ID, name: "Senior", description: null };
    apiFetch.mockResolvedValue(Response.json(saved));

    const response = await patch(
      ID,
      JSON.stringify({ name: "Senior", description: null }),
    );

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(saved);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/templates/${ID}`);
    expect(init.method).toBe("PATCH");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(JSON.parse(init.body)).toEqual({
      name: "Senior",
      description: null,
    });
  });

  it("returns only the code when the API refuses the text", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "INVALID_INPUT", detail: "x" }, { status: 400 }),
    );

    const response = await patch(ID, "{}");

    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ code: "INVALID_INPUT" });
  });

  it("refuses a huge body and an id that is not a UUID without calling the API", async () => {
    expect((await patch(ID, "x".repeat(70 * 1024))).status).toBe(413);
    expect((await patch("../x", "{}")).status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
