import { describe, expect, it, vi } from "vitest";

const { redirect } = vi.hoisted(() => ({ redirect: vi.fn() }));
// Next's redirect() ends the render by throwing.
vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    redirect(to);
    throw new Error("NEXT_REDIRECT");
  },
}));

import {
  createPosition,
  errorMessage,
  getPosition,
  listPositions,
  type FetchApi,
} from "./positions";

function respond(status: number, body: unknown): FetchApi {
  return vi.fn(async () => Response.json(body, { status }));
}

describe("errorMessage", () => {
  it("explains an invalid input in the user's terms", () => {
    expect(errorMessage("INVALID_INPUT")).toMatch(/job title.*hiring company/i);
    expect(errorMessage("INVALID_INPUT")).toContain("200");
  });

  it.each([undefined, "", "SOMETHING_NEW", "<script>", "NOT_FOUND"])(
    "gives one generic message for %j",
    (code) => {
      expect(errorMessage(code)).toBe(
        "Something went wrong. Please try again.",
      );
    },
  );
});

describe("listPositions", () => {
  it("returns the positions from the API", async () => {
    const position = {
      id: "p1",
      job_title: "Engineer",
      hiring_company: "Acme",
      created_at: "2026-11-15T10:00:00Z",
    };
    const fetchApi = respond(200, [position]);
    expect(await listPositions(fetchApi)).toEqual([position]);
    expect(fetchApi).toHaveBeenCalledWith("/positions");
  });

  it("fails without echoing the response when the API refuses", async () => {
    await expect(
      listPositions(respond(500, { detail: "secret" })),
    ).rejects.toThrow(/^could not load the positions$/);
  });
});

describe("createPosition", () => {
  it("posts the two fields as JSON and returns the new id", async () => {
    const fetchApi = respond(201, { id: "p1" });
    const result = await createPosition(fetchApi, {
      jobTitle: "Engineer",
      hiringCompany: "Acme",
    });
    expect(result).toEqual({ ok: true, id: "p1" });
    const [path, init] = vi.mocked(fetchApi).mock.calls[0];
    expect(path).toBe("/positions");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(init?.body as string)).toEqual({
      job_title: "Engineer",
      hiring_company: "Acme",
    });
  });

  it("returns the API's error code and nothing else", async () => {
    const result = await createPosition(
      respond(400, { code: "INVALID_INPUT" }),
      {
        jobTitle: "",
        hiringCompany: "",
      },
    );
    expect(result).toEqual({ ok: false, code: "INVALID_INPUT" });
  });

  it("has no code when the error body is not one", async () => {
    const result = await createPosition(respond(502, "<html>"), {
      jobTitle: "a",
      hiringCompany: "b",
    });
    expect(result).toEqual({ ok: false, code: undefined });
  });
});

describe("getPosition", () => {
  it("returns the position with its candidates", async () => {
    const detail = { id: "p1", candidates: [] };
    const fetchApi = respond(200, detail);
    expect(await getPosition(fetchApi, "p1")).toEqual(detail);
    expect(fetchApi).toHaveBeenCalledWith("/positions/p1");
  });

  it("returns nothing for an unknown position", async () => {
    expect(
      await getPosition(respond(404, { code: "NOT_FOUND" }), "p1"),
    ).toBeUndefined();
  });

  it("fails without echoing the response on any other error", async () => {
    await expect(
      getPosition(respond(500, { detail: "secret" }), "p1"),
    ).rejects.toThrow(/^could not load the position$/);
  });

  it("encodes the id, so it cannot change the path", async () => {
    const fetchApi = respond(200, {});
    await getPosition(fetchApi, "../admin");
    expect(fetchApi).toHaveBeenCalledWith("/positions/..%2Fadmin");
  });
});

describe("a session the API has ended", () => {
  it.each([
    ["listPositions", (f: FetchApi) => listPositions(f)],
    ["getPosition", (f: FetchApi) => getPosition(f, "p1")],
    [
      "createPosition",
      (f: FetchApi) =>
        createPosition(f, { jobTitle: "Engineer", hiringCompany: "Acme" }),
    ],
  ])("sends %s to sign in on a 401", async (_, call) => {
    redirect.mockClear();
    await expect(
      call(respond(401, { code: "UNAUTHENTICATED" })),
    ).rejects.toThrow("NEXT_REDIRECT");
    expect(redirect).toHaveBeenCalledWith("/signin");
  });
});
