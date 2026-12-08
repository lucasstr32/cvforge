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

describe("POST /api/candidates/[id]/regenerate", () => {
  it("asks the API to generate again and returns its 202 answer", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ candidate_id: ID, report_id: "r1" }, { status: 202 }),
    );

    const response = await call(ID);

    expect(response.status).toBe(202);
    expect(await response.json()).toEqual({
      candidate_id: ID,
      report_id: "r1",
    });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/candidates/${ID}/regenerate`);
    expect(init.method).toBe("POST");
  });

  it("returns only the code when a report is in progress", async () => {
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
