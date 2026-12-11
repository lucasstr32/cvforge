"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  accountMessage,
  postAccount,
  takeFragmentToken,
} from "../lib/account-client";
import { PublicFormView } from "./PublicFormView";

/**
 * The set-password form for an invitation or reset link. The one-time value comes in the URL
 * fragment, which browsers never send to a server. It is read once and removed from the address
 * bar, then sent in the body of the request. The page shows nothing about any account signed
 * in on this browser and works the same with or without one. It always ends by asking the
 * user to sign in, and that button signs out any session still in this browser first.
 */
export function SetPasswordPanel({
  signOutAction,
}: {
  signOutAction: () => Promise<void>;
}) {
  const token = useRef("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [done, setDone] = useState<string>();

  useEffect(() => {
    // Strict Mode runs this twice in development, and the second read finds the fragment
    // already gone, so an empty read must not overwrite a value.
    const value = takeFragmentToken(window.location, window.history);
    if (value) token.current = value;
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token.current) {
      setError(accountMessage("INVALID_LINK"));
      return;
    }
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(undefined);
    const result = await postAccount("set-password", {
      token: token.current,
      password: String(form.get("password")),
    });
    setBusy(false);
    if (result.ok)
      setDone("Your password is set. Sign in with your new password.");
    else setError(accountMessage(result.code));
  }

  return (
    <PublicFormView
      title="Choose a password"
      fields={[
        {
          name: "password",
          label: "New password",
          type: "password",
          autoComplete: "new-password",
        },
      ]}
      submitLabel="Set password"
      busy={busy}
      error={error}
      // The password rules are the longest message, and need most of a narrow screen.
      errorLines={4}
      done={done}
      onSubmit={onSubmit}
    >
      {done ? (
        // The sign-in page sends a live session to Positions, so whatever account is still
        // signed in here is signed out first; the action then opens sign in.
        <form action={signOutAction}>
          <button type="submit">Go to sign in</button>
        </form>
      ) : (
        <Link href="/forgot-password">Ask for a new link</Link>
      )}
    </PublicFormView>
  );
}
