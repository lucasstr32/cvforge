"use client";

import { useEffect, useRef, useState } from "react";
import {
  drawDocument,
  keyAt,
  paragraphsOf,
  type DocumentRequest,
} from "../lib/document-preview";
import { templateMessage } from "../lib/templates";
import styles from "./DocumentViewer.module.css";
import { Spinner } from "./Spinner";

/** Styles of the drawing's own world: the app's CSS does not reach inside the shadow root. */
const PAPER_CSS = `
  .docx-wrapper { background: none !important; padding: 0 !important; }
  .docx-wrapper > section.docx {
    box-shadow: 0 1px 3px rgb(20 20 40 / 25%) !important;
    margin-bottom: 16px !important;
    color: #000;
  }
  p:has([id^="el."]) { cursor: pointer; }
  p:has([id^="el."]):hover { background: #f3f2fe; }
  p[data-selected] {
    background: #e4e2fd !important;
    box-shadow: 0 0 0 3px #e4e2fd, -6px 0 0 0 #4f46e5;
  }
`;

type DocumentViewerProps = DocumentRequest & {
  /** Names the document for screen readers. */
  label: string;
  /** The key of the element to highlight. */
  selected?: string | null;
  onSelect?: (key: string) => void;
};

/**
 * A Word document on the page. While a new version loads the old one stays, dimmed, so nothing
 * jumps; only the answer to the latest request is shown. The drawing lives in a shadow root,
 * so its styles and the app's do not mix, and it is scaled to the width it has.
 */
export function DocumentViewer({
  url,
  body,
  label,
  selected = null,
  onSelect,
}: DocumentViewerProps) {
  const scroller = useRef<HTMLDivElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [code, setCode] = useState<string>();
  // Counts the drawings, so the highlight and the size are applied again to a new one.
  const [drawing, setDrawing] = useState(0);
  // What the state above is about. A new request is "loading" from its first render.
  const request = `${url} ${body ?? ""}`;
  const [shown, setShown] = useState("");
  const loading = shown !== request || state === "loading";

  useEffect(() => {
    const abort = new AbortController();
    void drawDocument({ url, body }, abort.signal).then((result) => {
      if (abort.signal.aborted || !host.current) return;
      if (result.ok) {
        const root =
          host.current.shadowRoot ??
          host.current.attachShadow({ mode: "open" });
        const paper = document.createElement("style");
        paper.textContent = PAPER_CSS;
        root.replaceChildren(...result.nodes, paper);
        setDrawing((n) => n + 1);
      } else {
        setCode(result.code);
      }
      setState(result.ok ? "ready" : "failed");
      setShown(`${url} ${body ?? ""}`);
    });
    return () => abort.abort();
  }, [url, body]);

  // Fit the page to the width there is, and keep it fitted.
  useEffect(() => {
    const box = scroller.current;
    const page = host.current?.shadowRoot?.querySelector("section");
    const wrapper = page?.parentElement;
    if (!box || !page || !wrapper) return;
    const natural = page.offsetWidth;
    const fit = () => {
      const room = box.clientWidth - 32;
      if (natural > 0 && room > 0)
        wrapper.style.setProperty(
          "zoom",
          String(Math.min(room / natural, 1.4)),
        );
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(box);
    return () => observer.disconnect();
  }, [drawing]);

  useEffect(() => {
    const root = host.current?.shadowRoot;
    const box = scroller.current;
    if (!root || !box) return;
    for (const old of root.querySelectorAll("[data-selected]"))
      old.removeAttribute("data-selected");
    if (selected === null) return;
    const paragraphs = paragraphsOf(root, selected);
    for (const paragraph of paragraphs)
      paragraph.setAttribute("data-selected", "");
    const first = paragraphs[0]?.getBoundingClientRect();
    const view = box.getBoundingClientRect();
    // Scroll only the document, and only when the element is out of sight.
    if (first && (first.top < view.top || first.bottom > view.bottom))
      box.scrollTop += first.top - view.top - view.height / 3;
  }, [selected, drawing]);

  const failed = !loading && state === "failed";
  return (
    <div className={styles.viewer}>
      <div
        ref={scroller}
        className={styles.scroller}
        role="region"
        aria-label={label}
        aria-busy={loading}
        tabIndex={0}
      >
        <div
          ref={host}
          className={styles.paper}
          data-dimmed={loading || undefined}
          hidden={failed}
          onClick={(event) => {
            const key = keyAt(event.nativeEvent.composedPath()[0]);
            if (key !== undefined) onSelect?.(key);
          }}
        />
        {drawing === 0 && loading && (
          <div className={styles.skeleton} aria-hidden="true" />
        )}
        {failed && (
          <p role="alert" className={styles.failed}>
            The preview could not be shown. {templateMessage(code)}
          </p>
        )}
      </div>
      <div className={styles.loading} aria-live="polite">
        {loading && <Spinner label="Drawing the document…" />}
      </div>
    </div>
  );
}
