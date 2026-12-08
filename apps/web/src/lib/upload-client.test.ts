import { describe, expect, it, vi } from "vitest";
import {
  planBatch,
  uploadAll,
  uploadFile,
  type UploadItem,
} from "./upload-client";

const file = (name = "cv.pdf") =>
  new File(["%PDF-1.7"], name, { type: "application/pdf" });

function respond(status: number, body: unknown) {
  return vi.fn(async () => Response.json(body, { status }));
}

describe("planBatch", () => {
  it("queues good files and rejects bad ones with a code", () => {
    const plan = planBatch([
      { name: "a.pdf", size: 10, type: "application/pdf" },
      { name: "b.docx", size: 10, type: "" },
      { name: "c.pdf", size: 3 * 1024 * 1024, type: "application/pdf" },
    ]);
    expect(plan.map((p) => [p.state, p.code])).toEqual([
      ["queued", undefined],
      ["rejected", "UNSUPPORTED_FILE"],
      ["rejected", "FILE_TOO_LARGE"],
    ]);
  });

  it("rejects everything after the tenth file", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({
      name: `${i}.pdf`,
      size: 10,
      type: "application/pdf",
    }));
    const plan = planBatch(many);
    expect(plan.filter((p) => p.state === "queued")).toHaveLength(10);
    expect(plan[10].code).toBe("TOO_MANY_FILES");
  });
});

describe("uploadFile", () => {
  it("posts one file as form data to the position's route", async () => {
    const fetchImpl = respond(202, { accepted: [{ index: 0 }], rejected: [] });
    expect(await uploadFile(file(), "p1", fetchImpl)).toEqual({
      state: "accepted",
    });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/positions/p1/uploads");
    expect(init.method).toBe("POST");
    expect((init.body as FormData).getAll("files")).toHaveLength(1);
  });

  it("reports the code the API gave for a rejected file", async () => {
    const fetchImpl = respond(202, {
      accepted: [],
      rejected: [{ index: 0, code: "UNSUPPORTED_FILE" }],
    });
    expect(await uploadFile(file(), "p1", fetchImpl)).toEqual({
      state: "rejected",
      code: "UNSUPPORTED_FILE",
    });
  });

  it("reports a whole-request error code", async () => {
    expect(
      await uploadFile(file(), "p1", respond(404, { code: "NOT_FOUND" })),
    ).toEqual({ state: "rejected", code: "NOT_FOUND" });
  });

  it("rejects without a code when the answer is not JSON or the network fails", async () => {
    const notJson = vi.fn(async () => new Response("<html>", { status: 502 }));
    expect(await uploadFile(file(), "p1", notJson)).toEqual({
      state: "rejected",
      code: undefined,
    });
    const down = vi.fn(async () => {
      throw new TypeError("network");
    });
    expect(await uploadFile(file(), "p1", down)).toEqual({ state: "rejected" });
  });
});

describe("uploadAll", () => {
  it("uploads only the queued items, at most three at once, and reports each", async () => {
    const files = Array.from({ length: 7 }, (_, i) => file(`${i}.pdf`));
    const items: UploadItem[] = files.map((f, i) =>
      i === 2
        ? { name: f.name, state: "rejected", code: "UNSUPPORTED_FILE" }
        : { name: f.name, state: "queued" },
    );
    let running = 0;
    let peak = 0;
    const fetchImpl = vi.fn(async () => {
      running += 1;
      peak = Math.max(peak, running);
      await new Promise((resolve) => setTimeout(resolve, 5));
      running -= 1;
      return Response.json({ accepted: [{}], rejected: [] }, { status: 202 });
    });
    const states: Record<number, string[]> = {};
    await uploadAll(
      files,
      items,
      "p1",
      (index, change) => {
        if (change.state) (states[index] ??= []).push(change.state);
      },
      fetchImpl,
    );

    expect(fetchImpl).toHaveBeenCalledTimes(6);
    expect(peak).toBe(3);
    expect(states[2]).toBeUndefined();
    expect(states[0]).toEqual(["uploading", "accepted"]);
  });
});
