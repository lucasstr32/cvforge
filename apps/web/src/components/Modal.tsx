"use client";

import { useEffect, useRef, type ReactNode } from "react";
import styles from "./Modal.module.css";

type ModalProps = {
  /** The id of the heading inside, which names the popup for screen readers. */
  labelledBy: string;
  /** Called when the user presses Escape. */
  onClose: () => void;
  children: ReactNode;
};

/**
 * A popup over the page. The native dialog traps focus and dims the page.
 * On open, focus moves into it; on Escape it asks to close; when it goes away,
 * focus returns to the control that opened it.
 */
export function Modal({ labelledBy, onClose, children }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const opener = document.activeElement;
    ref.current?.showModal();
    return () => {
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      role="alertdialog"
      aria-labelledby={labelledBy}
      className={styles.modal}
      onCancel={(event) => {
        // The parent owns the state, so it decides when the popup goes away.
        event.preventDefault();
        onClose();
      }}
    >
      {children}
    </dialog>
  );
}
