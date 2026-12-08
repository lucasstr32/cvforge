import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  POLL_INTERVAL_MS,
  cancelTemplate,
  confirmTemplate,
  fetchReview,
  retryAnalysis,
  watchReview,
} from "./template-review-client";
import type { TemplateReview } from "./templates";

const ID = "11111111-1111-1111-1111-111111111111";

function respond(status: number, body: unknown) {
  return vi.fn(async () => Response.json(body, { status }));
}

const review = (status: string): TemplateReview => ({
  id: ID,
  status,
  note: null,
  tree: null,
});

describe("fetchReview", () => {
  it("returns the review from the web app's route", async () => {
    const fetchImpl = respond(200, review("analyzing"));

    expect(await fetchReview(ID, fetchImpl)).toEqual({
      ok: true,
      review: review("analyzing"),
    });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe(`/api/templates/${ID}/review`);
    expect(init.cache).toBe("no-store");
  });

  it("returns the code when the route refuses", async () => {
    expect(await fetchReview(ID, respond(404, { code: "NOT_FOUND" }))).toEqual({
      ok: false,
      code: "NOT_FOUND",
    });
  });

  it("returns no code for an answer it does not understand or a failed request", async () => {
    expect(await fetchReview(ID, respond(502, "<html>"))).toEqual({
      ok: false,
      code: undefined,
    });
    const broken = vi.fn(async () => {
      throw new TypeError("network");
    });
    expect(await fetchReview(ID, broken)).toEqual({
      ok: false,
      code: undefined,
    });
  });
});

describe("confirmTemplate", () => {
  it("posts only the changes and returns the number", async () => {
    const fetchImpl = respond(200, { id: ID, status: "confirmed", number: 3 });
    const changes = {
      fields: { residence: "remove_line" as const },
      sections: {},
    };

    expect(await confirmTemplate(ID, changes, fetchImpl)).toEqual({
      ok: true,
      number: 3,
    });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe(`/api/templates/${ID}/confirm`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual(changes);
  });

  it("returns the code when the API refuses", async () => {
    const result = await confirmTemplate(
      ID,
      { fields: {}, sections: {} },
      respond(409, { code: "INVALID_STATE" }),
    );
    expect(result).toEqual({ ok: false, code: "INVALID_STATE" });
  });
});

describe("cancelTemplate", () => {
  it("posts to the cancel route", async () => {
    const fetchImpl = respond(200, { id: ID, status: "cancelled" });

    expect(await cancelTemplate(ID, fetchImpl)).toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe(`/api/templates/${ID}/cancel`);
    expect(init.method).toBe("POST");
  });

  it("returns the code when the API refuses", async () => {
    expect(
      await cancelTemplate(ID, respond(409, { code: "INVALID_STATE" })),
    ).toEqual({ ok: false, code: "INVALID_STATE" });
  });
});

describe("retryAnalysis", () => {
  it("posts to the retry route", async () => {
    const fetchImpl = respond(200, { id: ID, status: "analyzing" });

    expect(await retryAnalysis(ID, fetchImpl)).toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe(`/api/templates/${ID}/retry`);
    expect(init.method).toBe("POST");
  });

  it("returns the code when the API refuses", async () => {
    expect(
      await retryAnalysis(ID, respond(409, { code: "INVALID_STATE" })),
    ).toEqual({ ok: false, code: "INVALID_STATE" });
  });

  it("returns no code when the request cannot be made", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new Error("offline");
    });

    expect(await retryAnalysis(ID, fetchImpl)).toEqual({
      ok: false,
      code: undefined,
    });
  });
});

describe("watchReview", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks at once, then every few seconds while the template is analyzing", async () => {
    const answers = [
      review("analyzing"),
      review("analyzing"),
      review("pending_review"),
    ];
    const fetchOne = vi.fn(async () => ({
      ok: true as const,
      review: answers.shift()!,
    }));
    const seen: string[] = [];

    watchReview(
      fetchOne,
      (r) => seen.push(r.status),
      () => {},
    );
    await vi.advanceTimersByTimeAsync(0);
    expect(seen).toEqual(["analyzing"]);
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    expect(seen).toEqual(["analyzing", "analyzing", "pending_review"]);

    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    expect(fetchOne).toHaveBeenCalledTimes(3); // it stopped by itself
  });

  it("stops at once for a template that is not analyzing", async () => {
    const fetchOne = vi.fn(async () => ({
      ok: true as const,
      review: review("failed"),
    }));

    watchReview(
      fetchOne,
      () => {},
      () => {},
    );
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);

    expect(fetchOne).toHaveBeenCalledTimes(1);
  });

  it("reports a refusal and stops, but tries again after a failed request", async () => {
    const answers = [
      { ok: false as const, code: undefined },
      { ok: false as const, code: "NOT_FOUND" },
    ];
    const fetchOne = vi.fn(async () => answers.shift()!);
    const problems: string[] = [];

    watchReview(
      fetchOne,
      () => {},
      (code) => problems.push(code),
    );
    await vi.advanceTimersByTimeAsync(0);
    expect(problems).toEqual([]);
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS);
    expect(problems).toEqual(["NOT_FOUND"]);

    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);
    expect(fetchOne).toHaveBeenCalledTimes(2);
  });

  it("stops when asked to", async () => {
    const fetchOne = vi.fn(async () => ({
      ok: true as const,
      review: review("analyzing"),
    }));

    const stop = watchReview(
      fetchOne,
      () => {},
      () => {},
    );
    await vi.advanceTimersByTimeAsync(0);
    stop();
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3);

    expect(fetchOne).toHaveBeenCalledTimes(1);
  });
});
