import { describe, expect, it, vi } from "vitest";
import { activateTemplate, fetchVersions } from "./template-versions-client";
import type { TemplateVersion } from "./templates";

const ID = "11111111-1111-1111-1111-111111111111";

function respond(status: number, body: unknown) {
  return vi.fn(async () => Response.json(body, { status }));
}

const version: TemplateVersion = {
  id: ID,
  number: 1,
  status: "confirmed",
  note: null,
  uploaded_by: "oid-u",
  uploaded_at: "2026-01-02T00:00:00Z",
  confirmed_by: "oid-c",
  confirmed_at: "2026-01-02T00:00:00Z",
  in_use: true,
};

describe("fetchVersions", () => {
  it("returns the list from the web app's route, never cached", async () => {
    const fetchImpl = respond(200, [version]);

    expect(await fetchVersions(fetchImpl)).toEqual({
      ok: true,
      versions: [version],
    });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/templates");
    expect(init.cache).toBe("no-store");
  });

  it("returns the code when the route refuses", async () => {
    expect(await fetchVersions(respond(403, { code: "FORBIDDEN" }))).toEqual({
      ok: false,
      code: "FORBIDDEN",
    });
  });

  it("returns no code for an answer it does not understand or a failed request", async () => {
    expect(await fetchVersions(respond(200, { not: "a list" }))).toEqual({
      ok: false,
      code: undefined,
    });
    const failing = vi.fn(async () => {
      throw new Error("network");
    });
    expect(await fetchVersions(failing)).toEqual({
      ok: false,
      code: undefined,
    });
  });
});

describe("activateTemplate", () => {
  it("posts to the activate route", async () => {
    const fetchImpl = respond(200, { id: ID, status: "confirmed", number: 1 });

    expect(await activateTemplate(ID, fetchImpl)).toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe(`/api/templates/${ID}/activate`);
    expect(init.method).toBe("POST");
  });

  it("returns the code when the version cannot be activated", async () => {
    expect(
      await activateTemplate(ID, respond(409, { code: "INVALID_STATE" })),
    ).toEqual({ ok: false, code: "INVALID_STATE" });
  });

  it("returns no code when the request fails", async () => {
    const failing = vi.fn(async () => {
      throw new Error("network");
    });
    expect(await activateTemplate(ID, failing)).toEqual({
      ok: false,
      code: undefined,
    });
  });
});
