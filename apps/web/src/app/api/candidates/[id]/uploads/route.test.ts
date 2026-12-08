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

// The size, type and error rules are shared with the position route and tested there.
const ID = "11111111-1111-1111-1111-111111111111";

function upload(id = ID) {
  const form = new FormData();
  form.append(
    "files",
    new File(["%PDF-1.7"], "cv.pdf", { type: "application/pdf" }),
  );
  const request = new Request("http://localhost/api/candidates/x/uploads", {
    method: "POST",
    body: form,
  });
  return POST(request as never, { params: Promise.resolve({ id }) } as never);
}

beforeEach(() => apiFetch.mockReset());

describe("POST /api/candidates/[id]/uploads", () => {
  it("sends the file to the candidate's CV route and returns its 200 answer", async () => {
    apiFetch.mockResolvedValue(Response.json({ candidate_id: ID }));

    const response = await upload();

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ candidate_id: ID });
    expect(apiFetch.mock.calls[0][0]).toBe(`/candidates/${ID}/cv`);
  });

  it("returns only the code when a report is in progress", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "INVALID_STATE", detail: "x" }, { status: 409 }),
    );

    const response = await upload();

    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "INVALID_STATE" });
  });

  it("refuses an id that is not a UUID, before calling the API", async () => {
    expect((await upload("../x")).status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
