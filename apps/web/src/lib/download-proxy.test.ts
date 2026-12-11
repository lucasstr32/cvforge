import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiFetch, FakeSignInRequiredError } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  FakeSignInRequiredError: class extends Error {},
}));
vi.mock("./api", () => ({
  apiFetch,
  SignInRequiredError: FakeSignInRequiredError,
}));

import { proxyDownload } from "./download-proxy";

const ID = "11111111-1111-1111-1111-111111111111";
const path = (id: string) => `/reports/${id}/file`;

beforeEach(() => {
  apiFetch.mockReset();
});

describe("proxyDownload", () => {
  it("streams the file with its describing headers only", async () => {
    apiFetch.mockResolvedValue(
      new Response("docx-bytes", {
        headers: {
          "content-type": "application/zip",
          "content-disposition": 'attachment; filename="a.zip"',
          "cache-control": "no-store",
          "x-content-type-options": "nosniff",
          "set-cookie": "secret=1",
          "x-internal": "yes",
        },
      }),
    );

    const response = await proxyDownload(ID, path);

    expect(apiFetch).toHaveBeenCalledWith(`/reports/${ID}/file`, undefined);
    expect(await response.text()).toBe("docx-bytes");
    expect(response.headers.get("content-type")).toBe("application/zip");
    expect(response.headers.get("content-disposition")).toBe(
      'attachment; filename="a.zip"',
    );
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
    expect(response.headers.get("set-cookie")).toBeNull();
    expect(response.headers.get("x-internal")).toBeNull();
  });

  it("refuses an id that is not a UUID without calling the API", async () => {
    const response = await proxyDownload("../secret", path);

    expect(response.status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("answers 401 when the session has no token", async () => {
    apiFetch.mockImplementation(() => {
      throw new FakeSignInRequiredError();
    });

    const response = await proxyDownload(ID, path);

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "UNAUTHENTICATED" });
  });

  it("sends only a code when the API refuses", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "NOT_FOUND", detail: "leak" }, { status: 404 }),
    );

    const response = await proxyDownload(ID, path);

    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ code: "NOT_FOUND" });
  });

  it("sends UNKNOWN when the API's refusal has no code", async () => {
    apiFetch.mockResolvedValue(new Response("<html>", { status: 502 }));

    const response = await proxyDownload(ID, path);

    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ code: "UNKNOWN" });
  });
});
