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

function upload(
  options: {
    id?: string;
    headers?: Record<string, string>;
    body?: BodyInit;
  } = {},
) {
  const form = new FormData();
  form.append(
    "files",
    new File(["%PDF-1.7"], "cv.pdf", { type: "application/pdf" }),
  );
  const request = new Request("http://localhost/api/positions/x/uploads", {
    method: "POST",
    body: options.body ?? form,
    headers: options.headers,
  });
  const ctx = { params: Promise.resolve({ id: options.id ?? ID }) };
  return POST(request as never, ctx as never);
}

beforeEach(() => {
  // A block body: a returned function would be run by vitest as a cleanup hook.
  apiFetch.mockReset();
});

describe("POST /api/positions/[id]/uploads", () => {
  it("forwards the upload to the API and returns its answer", async () => {
    apiFetch.mockResolvedValue(
      Response.json(
        { accepted: [{ index: 0 }], rejected: [] },
        { status: 202 },
      ),
    );
    const response = await upload();

    expect(response.status).toBe(202);
    expect(await response.json()).toEqual({
      accepted: [{ index: 0 }],
      rejected: [],
    });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/positions/${ID}/cvs`);
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toMatch(
      /^multipart\/form-data; boundary=/,
    );
  });

  it("refuses an id that is not a UUID, before calling the API", async () => {
    const response = await upload({ id: "../../admin" });
    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses a body that is not a form", async () => {
    const response = await upload({
      body: "{}",
      headers: { "Content-Type": "application/json" },
    });
    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ code: "INVALID_INPUT" });
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses a declared size over the limit without reading the body", async () => {
    const response = await upload({
      headers: { "Content-Length": String(3 * 1024 * 1024) },
    });
    expect(response.status).toBe(413);
    expect(await response.json()).toEqual({ code: "REQUEST_TOO_LARGE" });
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses a body that turns out larger than the limit", async () => {
    const big = new FormData();
    big.append("files", new File([new Uint8Array(3 * 1024 * 1024)], "cv.pdf"));
    const response = await upload({ body: big });
    expect(response.status).toBe(413);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("returns 401 with a code when the user is signed out", async () => {
    apiFetch.mockImplementation(async () => {
      throw new FakeSignInRequiredError();
    });
    const response = await upload();
    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "UNAUTHENTICATED" });
  });

  it("passes on only the code of an API error, never its text", async () => {
    apiFetch.mockResolvedValue(
      Response.json(
        { code: "NOT_FOUND", detail: "secret text" },
        { status: 404 },
      ),
    );
    const response = await upload();
    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ code: "NOT_FOUND" });
  });

  it("gives an unknown code when the API's error is not JSON", async () => {
    apiFetch.mockResolvedValue(
      new Response("<html>boom</html>", { status: 502 }),
    );
    const response = await upload();
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ code: "UNKNOWN" });
  });
});
