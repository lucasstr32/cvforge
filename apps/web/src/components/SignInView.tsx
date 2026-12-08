import Link from "next/link";
import styles from "./SignInView.module.css";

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
      <main className={styles.page}>
        <p className={styles.product}>CVForge</p>
        <h1>Dev sign-in</h1>
        <p>Local use only. Pick a role to try the app without a password.</p>
        <form action={signInAsDev} className={styles.row}>
          <button type="submit" name="role" value="Consultant">
            Sign in as Consultant
          </button>
          <button type="submit" name="role" value="Manager">
            Sign in as Manager
          </button>
        </form>
      </main>
    );
  }
  return (
    <main className={styles.page}>
      <p className={styles.product}>CVForge</p>
      <h1>Sign in</h1>
      {failure && (
        <p role="alert" className={styles.error}>
          {MESSAGES[failure]}
        </p>
      )}
      <form action={signInWithPassword} className={styles.column}>
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
          />
        </label>
        <button type="submit">Sign in</button>
      </form>
      <Link href="/forgot-password">Forgot password?</Link>
    </main>
  );
}
