import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { POST as block } from "./[id]/block/route";
import { POST as unblock } from "./[id]/unblock/route";
import { POST as invite } from "./invitations/route";
import { GET } from "./route";

const ID = "11111111-1111-1111-1111-111111111111";
const withId = (id: string) => ({ params: Promise.resolve({ id }) }) as never;
const json = (body: unknown, type = "application/json") =>
  new Request("http://localhost", {
    method: "POST",
    headers: { "Content-Type": type },
    body: typeof body === "string" ? body : JSON.stringify(body),
  }) as never;

beforeEach(() => apiFetch.mockReset());

describe("GET /api/accounts", () => {
  it("returns the API's list", async () => {
    apiFetch.mockResolvedValue(Response.json([{ id: ID }]));
    const response = await GET();
    expect(apiFetch.mock.calls[0][0]).toBe("/accounts");
    expect(await response.json()).toEqual([{ id: ID }]);
  });
});

describe("POST /api/accounts/invitations", () => {
  it("forwards only the email and the role", async () => {
    apiFetch.mockResolvedValue(Response.json({ id: ID }, { status: 202 }));
    const response = await invite(
      json({ email: "a@example.test", role: "Consultant", extra: "x" }),
    );
    expect(response.status).toBe(202);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/accounts/invitations");
    expect(JSON.parse(init.body)).toEqual({
      email: "a@example.test",
      role: "Consultant",
    });
  });

  it.each([
    ["not json", "application/json"],
    [{ email: "a@example.test", role: "Admin" }, "application/json"],
    [{ role: "Manager" }, "application/json"],
    [{ email: "a@example.test", role: "Manager" }, "text/plain"],
  ])("refuses %j (%s) without calling the API", async (body, type) => {
    const response = await invite(json(body, type));
    expect(response.status).toBeGreaterThanOrEqual(400);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("returns only the code of an API error", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "ACCOUNT_EXISTS" }, { status: 409 }),
    );
    const response = await invite(
      json({ email: "a@example.test", role: "Manager" }),
    );
    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "ACCOUNT_EXISTS" });
  });
});

describe.each([
  ["block", block],
  ["unblock", unblock],
])("POST /api/accounts/[id]/%s", (action, handler) => {
  it("forwards to the API for that account", async () => {
    apiFetch.mockResolvedValue(new Response(null, { status: 204 }));
    const response = await handler(json({}), withId(ID));
    expect(response.status).toBe(204);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/accounts/${ID}/${action}`);
    expect(init.method).toBe("POST");
  });

  it("answers 404 for an id that is not a UUID, without calling the API", async () => {
    const response = await handler(json({}), withId("../x"));
    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
