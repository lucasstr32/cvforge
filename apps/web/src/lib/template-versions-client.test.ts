import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POLL_INTERVAL_MS } from "./template-review-client";
import {
  activateTemplate,
  deleteTemplate,
  fetchVersions,
  watchVersions,
} from "./template-versions-client";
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

describe("deleteTemplate", () => {
  it("sends a DELETE for that template", async () => {
    const fetchImpl = vi.fn(async () => new Response(null, { status: 204 }));

    expect(await deleteTemplate(ID, fetchImpl)).toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe(`/api/templates/${ID}`);
    expect(init.method).toBe("DELETE");
  });

  it("returns the code when the template is in use", async () => {
    expect(
      await deleteTemplate(ID, respond(409, { code: "INVALID_STATE" })),
    ).toEqual({ ok: false, code: "INVALID_STATE" });
  });
});

describe("watchVersions", () => {
  const list = (status: string) => ({
    ok: true as const,
    versions: [{ ...version, status }],
  });
  const failure = (code?: string) => ({ ok: false as const, code });
  const onUpdate = vi.fn();
  const onProblem = vi.fn();
  const pass = () => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);

  beforeEach(() => {
    vi.useFakeTimers();
    onUpdate.mockReset();
    onProblem.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("asks again while a template is analysed, and stops when it is done", async () => {
    const fetchAll = vi
      .fn()
      .mockResolvedValueOnce(list("analyzing"))
      .mockResolvedValue(list("pending_review"));
    watchVersions(fetchAll, onUpdate, onProblem);

    await pass();
    await pass();
    await pass();

    expect(fetchAll).toHaveBeenCalledTimes(2);
    expect(onUpdate).toHaveBeenLastCalledWith(list("pending_review").versions);
  });

  it("asks once when nothing is being analysed", async () => {
    const fetchAll = vi.fn().mockResolvedValue(list("confirmed"));
    watchVersions(fetchAll, onUpdate, onProblem);

    await pass();

    expect(fetchAll).toHaveBeenCalledTimes(1);
  });

  it("goes on after a lost request, and stops after a refusal", async () => {
    const fetchAll = vi
      .fn()
      .mockResolvedValueOnce(list("analyzing"))
      .mockResolvedValueOnce(failure())
      .mockResolvedValue(failure("UNAUTHENTICATED"));
    watchVersions(fetchAll, onUpdate, onProblem);

    for (let i = 0; i < 4; i++) await pass();

    expect(fetchAll).toHaveBeenCalledTimes(3);
    expect(onProblem).toHaveBeenLastCalledWith("UNAUTHENTICATED");
  });

  it("stops, and reports nothing more, when the page is left", async () => {
    const fetchAll = vi.fn().mockResolvedValue(list("analyzing"));
    const stop = watchVersions(fetchAll, onUpdate, onProblem);

    stop();
    await pass();

    expect(fetchAll).toHaveBeenCalledTimes(1);
    expect(onUpdate).not.toHaveBeenCalled();
  });
});
