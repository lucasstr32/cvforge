import type { FormEvent, ReactNode } from "react";
import styles from "./SignInView.module.css";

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
  done,
  onSubmit,
  children,
}: PublicFormViewProps) {
  return (
    <main className={styles.page}>
      <p className={styles.product}>CVForge</p>
      <h1>{title}</h1>
      {error && (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      )}
      {done ? (
        <p role="status">{done}</p>
      ) : (
        <>
          {intro && <p>{intro}</p>}
          <form onSubmit={onSubmit} className={styles.column}>
            {fields.map((field) => (
              <label key={field.name}>
                {field.label}
                <input
                  name={field.name}
                  type={field.type}
                  autoComplete={field.autoComplete}
                  required
                />
              </label>
            ))}
            <button type="submit" disabled={busy}>
              {submitLabel}
            </button>
          </form>
        </>
      )}
      {children}
    </main>
  );
}
