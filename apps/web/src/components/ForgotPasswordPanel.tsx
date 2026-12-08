"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { accountMessage, postAccount } from "../lib/account-client";
import { PublicFormView } from "./PublicFormView";

/** The forgot-password form. The answer is the same whether or not the email has an account. */
export function ForgotPasswordPanel() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [done, setDone] = useState<string>();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(undefined);
    const result = await postAccount("forgot-password", {
      email: String(form.get("email")),
    });
    setBusy(false);
    if (result.ok)
      setDone(
        "If that email has an account, we sent a link to set a new password. It works for one hour.",
      );
    else setError(accountMessage(result.code));
  }

  return (
    <PublicFormView
      title="Forgot your password?"
      intro="Enter your email address and we send you a link to choose a new password."
      fields={[
        {
          name: "email",
          label: "Email",
          type: "email",
          autoComplete: "username",
        },
      ]}
      submitLabel="Send the link"
      busy={busy}
      error={error}
      done={done}
      onSubmit={onSubmit}
    >
      <Link href="/signin">Back to sign in</Link>
    </PublicFormView>
  );
}
