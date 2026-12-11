import { describe, expect, it, vi } from "vitest";
import {
  deleteCandidate,
  deletePosition,
  regenerateReport,
  stopReport,
  uploadUpdatedCv,
} from "./candidate-actions-client";

const pdf = (size = 8) =>
  new File([new Uint8Array(size)], "cv.pdf", { type: "application/pdf" });

describe("regenerateReport", () => {
  it("posts to the candidate's regenerate route", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(Response.json({}, { status: 202 }));

    expect(await regenerateReport("c1", fetchImpl)).toEqual({ ok: true });
    expect(fetchImpl).toHaveBeenCalledWith("/api/candidates/c1/regenerate", {
      method: "POST",
    });
  });

  it("returns the code of a refusal", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(
        Response.json({ code: "INVALID_STATE" }, { status: 409 }),
      );

    expect(await regenerateReport("c1", fetchImpl)).toEqual({
      ok: false,
      code: "INVALID_STATE",
    });
  });

  it("returns no code when the request itself fails", async () => {
    const fetchImpl = vi.fn().mockRejectedValue(new Error("offline"));

    expect(await regenerateReport("c1", fetchImpl)).toEqual({
      ok: false,
      code: undefined,
    });
  });
});

describe("stopReport", () => {
  it("posts to the report's stop route, by the report's id", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(Response.json({}));

    expect(await stopReport("r1", fetchImpl)).toEqual({ ok: true });
    expect(fetchImpl).toHaveBeenCalledWith("/api/reports/r1/stop", {
      method: "POST",
    });
  });

  it("returns the code of a refusal", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(
        Response.json({ code: "INVALID_STATE" }, { status: 409 }),
      );

    expect(await stopReport("r1", fetchImpl)).toEqual({
      ok: false,
      code: "INVALID_STATE",
    });
  });
});

describe("uploadUpdatedCv", () => {
  it("sends one file in the files field", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(Response.json({}));

    expect(await uploadUpdatedCv("c1", pdf(), fetchImpl)).toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("/api/candidates/c1/uploads");
    expect((init.body as FormData).getAll("files")).toHaveLength(1);
  });

  it("refuses a file that is not a PDF or is too large without a request", async () => {
    const fetchImpl = vi.fn();
    const text = new File(["x"], "cv.txt", { type: "text/plain" });

    expect(await uploadUpdatedCv("c1", text, fetchImpl)).toEqual({
      ok: false,
      code: "UNSUPPORTED_FILE",
    });
    expect(
      await uploadUpdatedCv("c1", pdf(3 * 1024 * 1024), fetchImpl),
    ).toEqual({
      ok: false,
      code: "FILE_TOO_LARGE",
    });
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});

describe("deleteCandidate and deletePosition", () => {
  it("send a DELETE to the candidate's and the position's route", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(new Response(null, { status: 204 }));

    expect(await deleteCandidate("c1", fetchImpl)).toEqual({ ok: true });
    expect(await deletePosition("p1", fetchImpl)).toEqual({ ok: true });

    expect(fetchImpl).toHaveBeenNthCalledWith(1, "/api/candidates/c1", {
      method: "DELETE",
    });
    expect(fetchImpl).toHaveBeenNthCalledWith(2, "/api/positions/p1", {
      method: "DELETE",
    });
  });

  it("return the code of a refusal", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValue(Response.json({ code: "FORBIDDEN" }, { status: 403 }));

    expect(await deletePosition("p1", fetchImpl)).toEqual({
      ok: false,
      code: "FORBIDDEN",
    });
  });
});
