import type { FormEvent, ReactNode } from "react";
import { PublicShell } from "./PublicShell";
import { Field, MessageLine } from "./ui/Field";

export type PublicField = {
  name: string;
  label: string;
  type: "email" | "password" | "text";
  autoComplete: string;
};

type PublicFormViewProps = {
  title: string;
  intro?: string;
  fields: PublicField[];
  submitLabel: string;
  busy: boolean;
  error?: string;
  /** How many lines the longest error of this form needs at the narrowest width. */
  errorLines?: number;
  /** When set, this message replaces the form. */
  done?: string;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  /** Links under the form, such as "Back to sign in". */
  children?: ReactNode;
};

/** The form shared by the setup, forgot-password and set-password pages. */
export function PublicFormView({
  title,
  intro,
  fields,
  submitLabel,
  busy,
  error,
  errorLines = 2,
  done,
  onSubmit,
  children,
}: PublicFormViewProps) {
  return (
    <PublicShell>
      <h1>{title}</h1>
      {done ? (
        <p role="status">{done}</p>
      ) : (
        <>
          {intro && <p className="muted">{intro}</p>}
          <form onSubmit={onSubmit}>
            {fields.map((field) => (
              <Field
                key={field.name}
                label={field.label}
                name={field.name}
                type={field.type}
                autoComplete={field.autoComplete}
                required
                lines={0}
              />
            ))}
            {/* The room for the error is always there, so the button never moves. */}
            <MessageLine error={error} lines={errorLines} />
            <button type="submit" disabled={busy}>
              {submitLabel}
            </button>
          </form>
        </>
      )}
      {children}
    </PublicShell>
  );
}
