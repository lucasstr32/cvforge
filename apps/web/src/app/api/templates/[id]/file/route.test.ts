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
const call = (id: string) =>
  GET(
    new Request("http://localhost") as never,
    {
      params: Promise.resolve({ id }),
    } as never,
  );

beforeEach(() => apiFetch.mockReset());

describe("GET /api/templates/[id]/file", () => {
  it("passes the original file through as an attachment", async () => {
    apiFetch.mockResolvedValue(
      new Response("docx", {
        headers: {
          "content-type": "application/octet-stream",
          "content-disposition": 'attachment; filename="template-v1.docx"',
          "set-cookie": "leak=1",
        },
      }),
    );

    const response = await call(ID);

    expect(response.status).toBe(200);
    expect(await response.text()).toBe("docx");
    expect(response.headers.get("content-disposition")).toBe(
      'attachment; filename="template-v1.docx"',
    );
    expect(response.headers.get("set-cookie")).toBeNull();
    expect(apiFetch.mock.calls[0][0]).toBe(`/templates/${ID}/file`);
  });

  it("returns only the code when the API has no file", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "NOT_FOUND" }, { status: 404 }),
    );

    const response = await call(ID);

    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ code: "NOT_FOUND" });
  });

  it("answers 404 for an id that is not a UUID, without calling the API", async () => {
    expect((await call("nope")).status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });
});
