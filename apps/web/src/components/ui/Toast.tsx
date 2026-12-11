"use client";

import { useEffect } from "react";
import { Icon } from "./Icon";
import styles from "./Toast.module.css";

const VISIBLE_MS = 8000;

type ToastProps = {
  /** The text to show, or undefined for none. */
  message: string | undefined;
  tone?: "success" | "error";
  onDismiss: () => void;
};

/**
 * The result of an action, over the page, so nothing on the page moves. A success goes away by
 * itself; an error stays until it is dismissed. The region is always in the page: screen
 * readers only announce changes to a region they already know.
 */
export function Toast({ message, tone = "success", onDismiss }: ToastProps) {
  useEffect(() => {
    if (message === undefined || tone === "error") return;
    const timer = setTimeout(onDismiss, VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [message, tone, onDismiss]);

  return (
    <div className={styles.region} aria-live="polite">
      {message !== undefined && (
        <div className={`${styles.toast} ${styles[tone]}`}>
          <Icon name={tone === "error" ? "warning" : "check"} />
          <p role={tone === "error" ? "alert" : "status"}>{message}</p>
          <button
            type="button"
            className={styles.close}
            aria-label="Dismiss"
            onClick={onDismiss}
          >
            <Icon name="close" size={16} />
          </button>
        </div>
      )}
    </div>
  );
}
