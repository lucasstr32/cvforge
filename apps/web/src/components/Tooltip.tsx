"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import styles from "./Tooltip.module.css";

const WIDTH = 256; // 16rem, the width the CSS gives the tip
const MARGIN = 8;

type TooltipProps = {
  text: string;
  children: ReactNode;
  /** The child is a button or a link, so it takes the keyboard focus by itself. */
  interactive?: boolean;
};

/**
 * A short explanation that shows on hover and on keyboard focus, and goes away on Escape or
 * when the pointer or the focus leaves. The tip is `position: fixed`, placed from the
 * trigger's box, so a table's scroll area cannot cut it off. Plain text gets a tab stop
 * (`tabIndex=0`) so keyboard users reach it; a control already has one.
 */
export function Tooltip({ text, children, interactive = false }: TooltipProps) {
  const id = useId();
  const trigger = useRef<HTMLSpanElement>(null);
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);

  function show() {
    const box = trigger.current?.getBoundingClientRect();
    if (!box) return;
    const width = Math.min(WIDTH, window.innerWidth - 2 * MARGIN);
    const left = Math.max(
      MARGIN,
      Math.min(box.left, window.innerWidth - width - MARGIN),
    );
    setAt({ top: box.bottom + 2, left });
  }
  const hide = () => setAt(null);

  // A fixed tip would drift away from its trigger if the page scrolled under it.
  useEffect(() => {
    if (!at) return;
    window.addEventListener("scroll", hide, true);
    return () => window.removeEventListener("scroll", hide, true);
  }, [at]);

  return (
    <span
      ref={trigger}
      className={styles.trigger}
      tabIndex={interactive ? undefined : 0}
      aria-describedby={id}
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
      onKeyDown={(event) => {
        if (event.key === "Escape") hide();
      }}
    >
      {children}
      <span
        role="tooltip"
        id={id}
        className={styles.tip}
        style={at ?? undefined}
        hidden={at === null}
      >
        {text}
      </span>
    </span>
  );
}
