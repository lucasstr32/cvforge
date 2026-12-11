"use client";

import { useState } from "react";
import { DESCRIPTION_MAX, NAME_MAX, templateMessage } from "../lib/templates";
import { DialogButtons } from "./DialogButtons";
import styles from "./EditDetailsDialog.module.css";
import { Modal } from "./Modal";
import { Field, MessageLine } from "./ui/Field";

type EditDetailsDialogProps = {
  /** Which template, in words: "Sales (version 3)". */
  label: string;
  /** The values now saved. The fields start with them. */
  name: string | null;
  description: string | null;
  busy: boolean;
  /** The code of a refused save. What was typed stays, so it can be corrected. */
  error: string | undefined;
  onSave: (details: { name: string; description: string }) => void;
  onCancel: () => void;
};

/**
 * Changes the name and description of a template. The dialog is only in the page while it is
 * open, so each opening starts from the saved values and never from an earlier try.
 */
export function EditDetailsDialog(props: EditDetailsDialogProps) {
  const { busy, error } = props;
  const [name, setName] = useState(props.name ?? "");
  const [description, setDescription] = useState(props.description ?? "");
  const save = () => {
    if (!busy) props.onSave({ name, description });
  };
  return (
    <Modal labelledBy="details-title" onClose={props.onCancel}>
      <h2 id="details-title" className={styles.title}>
        Edit details of {props.label}
      </h2>
      <div
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          save();
        }}
      >
        <Field
          label="Name"
          value={name}
          maxLength={NAME_MAX}
          autoComplete="off"
          hint={`Up to ${NAME_MAX} characters. Leave it empty to use the version number.`}
          lines={2}
          onChange={(event) => setName(event.target.value)}
        />
        <Field
          label="Description"
          value={description}
          maxLength={DESCRIPTION_MAX}
          autoComplete="off"
          hint={`Up to ${DESCRIPTION_MAX} characters. Optional.`}
          lines={2}
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>
      <MessageLine
        error={error !== undefined ? templateMessage(error) : undefined}
        lines={2}
      />
      <DialogButtons
        confirmLabel="Save"
        busyLabel="Saving…"
        busy={busy}
        onConfirm={save}
        onCancel={props.onCancel}
      />
    </Modal>
  );
}
