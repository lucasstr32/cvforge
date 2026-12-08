import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("../../../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { GET } from "./route";

const ID = "11111111-1111-1111-1111-111111111111";
const call = (id = ID) =>
  GET(
    new Request("http://localhost/api/positions/x/reports") as never,
    {
      params: Promise.resolve({ id }),
    } as never,
  );

beforeEach(() => {
  apiFetch.mockReset();
});

describe("GET /api/positions/[id]/reports", () => {
  it("passes the statuses from the API through", async () => {
    const statuses = [{ report_id: "r1", status: "queued" }];
    apiFetch.mockResolvedValue(Response.json(statuses));

    const response = await call();

    expect(apiFetch).toHaveBeenCalledWith(`/positions/${ID}/reports`);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(statuses);
  });

  it("refuses an id that is not a UUID without calling the API", async () => {
    const response = await call("../secret");

    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("answers 401 when the session has no token", async () => {
    apiFetch.mockImplementation(() => {
      throw new FakeSignInRequiredError();
    });

    const response = await call();

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "UNAUTHENTICATED" });
  });

  it("sends only a code when the API refuses", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "NOT_FOUND", detail: "leak" }, { status: 404 }),
    );

    const response = await call();

    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ code: "NOT_FOUND" });
  });
});
