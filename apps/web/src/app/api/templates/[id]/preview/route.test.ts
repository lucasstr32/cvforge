import type { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../../../../../lib/api", () => ({
  apiFetch,
  SignInRequiredError: class extends Error {},
}));

import { POST } from "./route";

const ID = "11111111-1111-1111-1111-111111111111";

const send = (id: string, body: string) =>
  POST(new Request("http://web/x", { method: "POST", body }) as NextRequest, {
    params: Promise.resolve({ id }),
  });

beforeEach(() => {
  apiFetch.mockReset();
});

describe("POST /api/templates/[id]/preview", () => {
  it("passes the choices on and streams the document back", async () => {
    apiFetch.mockResolvedValue(new Response("docx-bytes"));
    const body = JSON.stringify({ fields: {}, sections: {}, missing: "name" });

    const response = await send(ID, body);

    expect(apiFetch).toHaveBeenCalledWith(
      `/templates/${ID}/preview.docx`,
      expect.objectContaining({ method: "POST", body }),
    );
    expect(await response.text()).toBe("docx-bytes");
  });

  it("refuses a body far bigger than any set of choices, without calling the API", async () => {
    const response = await send(ID, "x".repeat(64 * 1024 + 1));
    expect(response.status).toBe(413);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses an id that is not a UUID", async () => {
    expect((await send("../accounts", "{}")).status).toBe(404);
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("gives back only the code of a refusal", async () => {
    apiFetch.mockResolvedValue(
      Response.json({ code: "FORBIDDEN", detail: "x" }, { status: 403 }),
    );
    const response = await send(ID, "{}");
    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ code: "FORBIDDEN" });
  });
});
