import Link from "next/link";
import { PublicShell } from "./PublicShell";
import styles from "./SignInView.module.css";
import { Field, MessageLine } from "./ui/Field";

type FormAction = (formData: FormData) => Promise<void>;

type SignInViewProps = {
  mode: "dev" | "password";
  /** Why a sign-in just failed, or null. A blocked account is shown only after the right password. */
  failure: "failed" | "blocked" | null;
  signInAsDev: FormAction;
  signInWithPassword: FormAction;
};

const MESSAGES = {
  failed: "The email or password is not correct.",
  blocked: "This account is blocked. Ask a Manager to unblock it.",
};

export function SignInView({
  mode,
  failure,
  signInAsDev,
  signInWithPassword,
}: SignInViewProps) {
  if (mode === "dev") {
    return (
      <PublicShell>
        <h1>Dev sign-in</h1>
        <p className="muted">
          Local use only. Pick a role to try the app without a password.
        </p>
        <form action={signInAsDev}>
          <button
            type="submit"
            name="role"
            value="Consultant"
            className={styles.secondary}
          >
            Sign in as Consultant
          </button>
          <button type="submit" name="role" value="Manager">
            Sign in as Manager
          </button>
        </form>
      </PublicShell>
    );
  }
  return (
    <PublicShell>
      <h1>Sign in</h1>
      <form action={signInWithPassword}>
        <Field
          label="Email"
          name="email"
          type="email"
          autoComplete="username"
          required
          lines={0}
        />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          lines={0}
        />
        {/* The room for a refusal is always there, so the button never moves. */}
        <MessageLine
          error={failure ? MESSAGES[failure] : undefined}
          lines={2}
        />
        <button type="submit">Sign in</button>
      </form>
      <Link href="/forgot-password">Forgot password?</Link>
    </PublicShell>
  );
}
