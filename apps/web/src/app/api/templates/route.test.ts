import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { MAX_TEMPLATE_BYTES } from "../../../lib/templates";
import { GET, POST } from "./route";

function upload(
  options: { headers?: Record<string, string>; body?: BodyInit } = {},
) {
  const form = new FormData();
  form.append("file", new File(["PK"], "template.docx"));
  const request = new Request("http://localhost/api/templates", {
    method: "POST",
    body: options.body ?? form,
    headers: options.headers,
  });
  return POST(request as never);
}

beforeEach(() => {
  apiFetch.mockReset();
});

describe("POST /api/templates", () => {
  it("forwards the upload to the API and returns its answer", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ id: "x", status: "analyzing" }, { status: 202 }),
    );

    const response = await upload();

    expect(response.status).toBe(202);
    expect(await response.json()).toEqual({ id: "x", status: "analyzing" });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/templates");
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toMatch(
      /^multipart\/form-data; boundary=/,
    );
  });

  it("refuses a body that is not a form upload, before calling the API", async () => {
    const response = await upload({
      body: "{}",
      headers: { "content-type": "application/json" },
    });

    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ code: "INVALID_INPUT" });
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses a declared size over the limit, before calling the API", async () => {
    const response = await upload({
      headers: { "content-length": String(MAX_TEMPLATE_BYTES + 1024 * 1024) },
    });

    expect(response.status).toBe(413);
    expect(await response.json()).toEqual({ code: "REQUEST_TOO_LARGE" });
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses a body that is bigger than it said, before calling the API", async () => {
    const big = new File(
      [new Uint8Array(MAX_TEMPLATE_BYTES + 128 * 1024)],
      "t.docx",
    );
    const form = new FormData();
    form.append("file", big);

    const response = await upload({ body: form });

    expect(response.status).toBe(413);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("answers 401 when the session has no token", async () => {
    apiFetch.mockImplementation(() => {
      throw new FakeSignInRequiredError();
    });

    const response = await upload();

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "UNAUTHENTICATED" });
  });
});

describe("GET /api/templates", () => {
  it("returns the API's list of versions", async () => {
    const list = [{ id: "x", number: 2, in_use: true }];
    apiFetch.mockResolvedValue(Response.json(list));

    const response = await GET();

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(list);
    expect(apiFetch.mock.calls[0][0]).toBe("/templates");
  });

  it("returns only a code when the API refuses", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "FORBIDDEN", detail: "secret" }, { status: 403 }),
    );

    const response = await GET();

    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ code: "FORBIDDEN" });
  });
});
