"use client";

import { useActionState } from "react";
import { errorMessage, type CreateFailure } from "../lib/position-errors";
import styles from "./NewPositionForm.module.css";
import { Field, MessageLine } from "./ui/Field";

const MAX_LENGTH = 200;

type NewPositionFormProps = {
  /** Goes to the new position when it works; when it fails, answers with the code and the values. */
  action: (
    previous: CreateFailure | null,
    formData: FormData,
  ) => Promise<CreateFailure | null>;
};

/** The New position card. A failed create keeps what was typed, and says why in a fixed line. */
export function NewPositionForm({ action }: NewPositionFormProps) {
  const [failure, formAction, pending] = useActionState(action, null);
  return (
    <form action={formAction} className={`card ${styles.form}`}>
      <h2>New position</h2>
      {/* React empties a form after its action. The key makes the inputs new ones, which
          start from the values that were sent. */}
      <div
        key={`${failure?.jobTitle}\n${failure?.hiringCompany}`}
        className={styles.fields}
      >
        <Field
          label="Job title"
          name="jobTitle"
          type="text"
          maxLength={MAX_LENGTH}
          required
          lines={0}
          defaultValue={failure?.jobTitle}
        />
        <Field
          label="Hiring company"
          name="hiringCompany"
          type="text"
          maxLength={MAX_LENGTH}
          required
          lines={0}
          defaultValue={failure?.hiringCompany}
        />
      </div>
      <MessageLine
        error={failure ? errorMessage(failure.code) : undefined}
        lines={2}
      />
      <button type="submit" disabled={pending}>
        Create position
      </button>
    </form>
  );
}
