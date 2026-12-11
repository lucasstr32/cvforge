// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  drawDocument,
  keyAt,
  makeInert,
  paragraphsOf,
} from "./document-preview";

const TEMPLATE = join(
  __dirname,
  "../../../../fixtures/synthetic/templates/base.docx",
);

const html = (markup: string) => {
  const box = document.createElement("div");
  box.innerHTML = markup;
  return box;
};

afterEach(() => vi.unstubAllGlobals());

describe("drawDocument", () => {
  const signal = () => new AbortController().signal;

  it("draws a real Word file as text", async () => {
    const bytes = readFileSync(TEMPLATE);
    vi.stubGlobal("fetch", async () => new Response(new Uint8Array(bytes)));
    const result = await drawDocument({ url: "/x" }, signal());
    if (!result.ok) throw new Error("it was not drawn");
    const box = document.createElement("div");
    box.append(...result.nodes);
    expect(box.querySelectorAll("section p").length).toBeGreaterThan(5);
  });

  it("sends the choices as JSON, and only reads when there are none", async () => {
    const fetched = vi.fn(async () => new Response(null, { status: 500 }));
    vi.stubGlobal("fetch", fetched);
    await drawDocument({ url: "/x", body: "{}" }, signal());
    expect(fetched).toHaveBeenLastCalledWith(
      "/x",
      expect.objectContaining({ method: "POST", body: "{}" }),
    );
    await drawDocument({ url: "/x" }, signal());
    expect(fetched.mock.lastCall).not.toHaveProperty("1.method");
  });

  it("answers with the code of a refusal, and with none when nothing can be drawn", async () => {
    vi.stubGlobal("fetch", async () =>
      Response.json({ code: "NOT_FOUND" }, { status: 404 }),
    );
    expect(await drawDocument({ url: "/x" }, signal())).toEqual({
      ok: false,
      code: "NOT_FOUND",
    });
    vi.stubGlobal("fetch", async () => new Response("not a Word file"));
    expect(await drawDocument({ url: "/x" }, signal())).toEqual({
      ok: false,
      code: undefined,
    });
  });
});

describe("makeInert", () => {
  it("keeps the text of links but leaves them nowhere to go", () => {
    const box = html(
      `<p><a href="javascript:alert(1)" target="_blank">one</a> <a href="https://example.test">two</a></p>`,
    );
    const out = document.createElement("div");
    out.append(...makeInert([...box.childNodes]));
    expect(out.textContent).toBe("one two");
    expect(out.querySelector("[href], [target]")).toBeNull();
  });

  it("takes out what could load or run something, at any depth", () => {
    const frame = document.createElement("iframe");
    const box = html(
      "<div><object></object><p>kept</p><form><input></form></div>",
    );
    const out = document.createElement("div");
    out.append(...makeInert([frame, ...box.childNodes]));
    expect(out.querySelector("iframe, object, form")).toBeNull();
    expect(out.textContent).toBe("kept");
  });
});

describe("finding elements", () => {
  const box = html(
    `<p id="a"><b>Name: </b><span id="el.name.1"></span><i>X</i><span id="el.birth_date.2"></span><u>Y</u></p>
     <p id="b"><span id="el.name.3"></span>Z</p>
     <p id="c"><em>free text</em></p>`,
  );
  const ids = (key: string) => paragraphsOf(box, key).map((p) => p.id);

  it("finds every paragraph of an element, and no other element's", () => {
    expect(ids("name")).toEqual(["a", "b"]);
    expect(ids("birth_date")).toEqual(["a"]);
    expect(ids("birth")).toEqual([]);
  });

  it("takes the value that was clicked when a line has several", () => {
    expect(keyAt(box.querySelector("i")!)).toBe("name");
    expect(keyAt(box.querySelector("u")!)).toBe("birth_date");
  });

  it("takes the label of a line as its first element", () => {
    expect(keyAt(box.querySelector("b")!)).toBe("name");
  });

  it("finds nothing on text that is not an element", () => {
    expect(keyAt(box.querySelector("em")!)).toBeUndefined();
    expect(keyAt(undefined)).toBeUndefined();
  });
});
