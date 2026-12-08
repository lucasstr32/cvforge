"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { accountMessage, postAccount } from "../lib/account-client";
import { PublicFormView } from "./PublicFormView";

/** The first-Manager form: an email and the setup code. The API emails the link. */
export function SetupPanel() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [done, setDone] = useState<string>();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(undefined);
    const result = await postAccount("setup", {
      email: String(form.get("email")),
      code: String(form.get("code")),
    });
    setBusy(false);
    if (result.ok) setDone("Check your email for a link to set your password.");
    else setError(accountMessage(result.code));
  }

  return (
    <PublicFormView
      title="Set up the first Manager"
      intro="Enter your email address and the setup code. We email you a link to set your password."
      fields={[
        {
          name: "email",
          label: "Email",
          type: "email",
          autoComplete: "username",
        },
        {
          name: "code",
          label: "Setup code",
          type: "password",
          autoComplete: "off",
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
