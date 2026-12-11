/**
 * Draws a Word file in the browser. The file always comes from our API, which has checked it,
 * but a checked file may still hold links, so anything that could leave the page or run is
 * taken out before the drawing is put on the page. Every call answers with a result.
 */
export type DocumentRequest = {
  url: string;
  /** A JSON body makes it a POST. */
  body?: string;
};

export type Drawing =
  { ok: true; nodes: Node[] } | { ok: false; code: string | undefined };

/** The API puts a bookmark named `el.<key>.<n>` at each element; it is drawn as an id. */
const MARK = /^el\.(.+)\.\d+$/;

const UNSAFE = "script, iframe, object, embed, form, base, meta, link";

export async function drawDocument(
  { url, body }: DocumentRequest,
  signal: AbortSignal,
): Promise<Drawing> {
  try {
    const response = await fetch(url, {
      cache: "no-store",
      signal,
      ...(body !== undefined && {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
      }),
    });
    if (!response.ok) {
      const answer = await response.json().catch(() => undefined);
      const code = typeof answer?.code === "string" ? answer.code : undefined;
      return { ok: false, code };
    }
    // Loaded on first use: only the template pages need it.
    const { parseAsync, renderDocument } = await import("docx-preview");
    const options = { useBase64URL: true, renderAltChunks: false };
    const parsed = await parseAsync(await response.blob(), options);
    const nodes = await renderDocument(parsed, options);
    return { ok: true, nodes: makeInert(nodes) };
  } catch {
    return { ok: false, code: undefined };
  }
}

/** Links keep their text but go nowhere, and nothing that loads or runs content stays. */
export function makeInert(nodes: Node[]): Node[] {
  const holder = document.createDocumentFragment();
  holder.append(...nodes);
  for (const element of holder.querySelectorAll(UNSAFE)) element.remove();
  for (const link of holder.querySelectorAll("a")) {
    for (const name of ["href", "xlink:href", "target", "ping"])
      link.removeAttribute(name);
  }
  return [...holder.childNodes];
}

/** The paragraphs that show the element with this key. */
export function paragraphsOf(root: ParentNode, key: string): Element[] {
  const found = [...root.querySelectorAll('[id^="el."]')]
    .filter((mark) => MARK.exec(mark.id)?.[1] === key)
    .map((mark) => mark.closest("p"))
    .filter((p) => p !== null);
  return [...new Set(found)];
}

/**
 * The key of the element at a clicked spot: the last mark before it in its paragraph, because a
 * mark comes right before its value. A click on the label before the first mark counts as it.
 */
export function keyAt(target: EventTarget | undefined): string | undefined {
  if (!(target instanceof Element)) return undefined;
  const marks = [
    ...(target.closest("p")?.querySelectorAll('[id^="el."]') ?? []),
  ];
  const before = marks.filter(
    (mark) =>
      mark.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING,
  );
  const mark = before.at(-1) ?? marks[0];
  return mark && MARK.exec(mark.id)?.[1];
}
