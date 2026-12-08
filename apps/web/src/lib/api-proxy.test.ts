import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("./api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { forwardJson, forwardJsonForId } from "./api-proxy";

const ID = "11111111-1111-1111-1111-111111111111";

beforeEach(() => {
  apiFetch.mockReset();
});

describe("forwardJson", () => {
  it("returns the API's answer and status when it succeeds", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ id: ID, status: "confirmed" }, { status: 200 }),
    );

    const response = await forwardJson("/templates/x/confirm", {
      method: "POST",
    });

    expect(apiFetch).toHaveBeenCalledWith("/templates/x/confirm", {
      method: "POST",
    });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ id: ID, status: "confirmed" });
  });

  it("passes a 204 through without a body", async () => {
    apiFetch.mockResolvedValue(new Response(null, { status: 204 }));

    const response = await forwardJson("/candidates/x", { method: "DELETE" });

    expect(response.status).toBe(204);
    expect(await response.text()).toBe("");
  });

  it("keeps a 202 as a 202", async () => {
    apiFetch.mockResolvedValue(Response.json({ id: ID }, { status: 202 }));

    expect((await forwardJson("/templates")).status).toBe(202);
  });

  it("sends only a code when the API refuses", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "INVALID_STATE", detail: "leak" }, { status: 409 }),
    );

    const response = await forwardJson("/templates/x/confirm");

    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "INVALID_STATE" });
  });

  it("sends UNKNOWN when the refusal has no code", async () => {
    apiFetch.mockResolvedValue(new Response("<html>", { status: 502 }));

    const response = await forwardJson("/templates");

    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ code: "UNKNOWN" });
  });

  it("answers 401 when the session has no token", async () => {
    apiFetch.mockImplementation(() => {
      throw new FakeSignInRequiredError();
    });

    const response = await forwardJson("/templates");

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "UNAUTHENTICATED" });
  });
});

describe("forwardJsonForId", () => {
  it("builds the path from the id", async () => {
    apiFetch.mockResolvedValue(Response.json({}));

    await forwardJsonForId(ID, (id) => `/templates/${id}/review`);

    expect(apiFetch).toHaveBeenCalledWith(`/templates/${ID}/review`, undefined);
  });

  it("refuses an id that is not a UUID without calling the API", async () => {
    const response = await forwardJsonForId("../secret", (id) => `/x/${id}`);

    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ code: "NOT_FOUND" });
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
