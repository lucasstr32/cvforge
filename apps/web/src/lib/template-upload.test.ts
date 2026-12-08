import { describe, expect, it, vi } from "vitest";
import { uploadTemplate } from "./template-upload";

const docx = (name = "template.docx", size = 10) =>
  new File([new Uint8Array(size)], name);

function respond(status: number, body: unknown) {
  return vi.fn(async () => Response.json(body, { status }));
}

describe("uploadTemplate", () => {
  it("posts the file as form data and returns the new version's id", async () => {
    const fetchImpl = respond(202, { id: "v1", status: "analyzing" });

    expect(await uploadTemplate(docx(), fetchImpl)).toEqual({
      ok: true,
      id: "v1",
    });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/templates");
    expect(init.method).toBe("POST");
    expect((init.body as FormData).getAll("file")).toHaveLength(1);
  });

  it("does not send a file that fails the browser check", async () => {
    const fetchImpl = respond(202, { id: "v1" });

    expect(await uploadTemplate(docx("template.pdf"), fetchImpl)).toEqual({
      ok: false,
      code: "UNSUPPORTED_FILE",
    });
    expect(
      await uploadTemplate(docx("t.docx", 6 * 1024 * 1024), fetchImpl),
    ).toEqual({ ok: false, code: "FILE_TOO_LARGE" });
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("returns the code the API gave when it refuses the file", async () => {
    const fetchImpl = respond(400, { code: "TEMPLATE_REJECTED" });

    expect(await uploadTemplate(docx(), fetchImpl)).toEqual({
      ok: false,
      code: "TEMPLATE_REJECTED",
    });
  });

  it("returns no code when the answer is not understood", async () => {
    expect(await uploadTemplate(docx(), respond(500, "oops"))).toEqual({
      ok: false,
      code: undefined,
    });
    expect(await uploadTemplate(docx(), respond(202, { nope: 1 }))).toEqual({
      ok: false,
      code: undefined,
    });
  });

  it("returns no code when the request itself fails", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError("network");
    });

    expect(await uploadTemplate(docx(), fetchImpl)).toEqual({
      ok: false,
      code: undefined,
    });
  });
});
