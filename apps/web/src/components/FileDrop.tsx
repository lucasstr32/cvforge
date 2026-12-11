"use client";

import {
  useEffect,
  useEffectEvent,
  useRef,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
} from "react";
import styles from "./FileDrop.module.css";
import { Icon } from "./ui/Icon";

type FileDropProps = {
  /** The text beside the button, such as "Drop PDF CVs here, or". */
  children: ReactNode;
  /** The words on the button. */
  buttonLabel: string;
  accept: string;
  multiple?: boolean;
  busy: boolean;
  /** The files chosen with the button or dropped. Only the first when `multiple` is off. */
  onFiles: (files: File[]) => void;
  /** Passed to the input: its name, aria-label and whether it is required. */
  input?: Pick<
    InputHTMLAttributes<HTMLInputElement>,
    "name" | "required" | "aria-label"
  >;
};

/**
 * A slim area to drop files on, with a button for choosing them. It keeps no files: the parent
 * gets them from `onFiles`. The real input stays in the page for keyboard and screen reader
 * users.
 */
export function FileDrop({
  children,
  buttonLabel,
  accept,
  multiple = false,
  busy,
  onFiles,
  input,
}: FileDropProps) {
  const [dragging, setDragging] = useState(false);

  const chooser = useRef<HTMLInputElement>(null);

  function pass(list: FileList | null) {
    const files = Array.from(list ?? []);
    onFiles(multiple ? files : files.slice(0, 1));
  }

  /** Hands over what the input holds and empties it, so the same file can be chosen again. */
  function takeFromInput(element: HTMLInputElement) {
    pass(element.files);
    element.value = "";
  }

  // On a slow connection the page shows before its script runs. A file chosen in that time
  // raised its change event with nobody listening, so it is taken here.
  const takeEarlyFiles = useEffectEvent(() => {
    if (chooser.current?.files?.length) takeFromInput(chooser.current);
  });
  useEffect(() => takeEarlyFiles(), []);

  return (
    <div
      className={`${styles.drop} ${dragging ? styles.over : ""}`}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        if (!busy) pass(event.dataTransfer.files);
      }}
    >
      <Icon name="upload" size={20} />
      <p className={styles.text}>{children}</p>
      <label className={styles.choose} aria-disabled={busy || undefined}>
        {buttonLabel}
        <input
          {...input}
          ref={chooser}
          type="file"
          accept={accept}
          multiple={multiple}
          disabled={busy}
          className={styles.input}
          onChange={(event) => takeFromInput(event.target)}
        />
      </label>
    </div>
  );
}
