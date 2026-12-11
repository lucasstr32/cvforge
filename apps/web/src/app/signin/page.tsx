import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { SignedInGate } from "@/components/SignedInGate";
import { SignInView } from "@/components/SignInView";
import { signIn, signInChoice } from "@/lib/auth";
import { signInFailure } from "@/lib/credentials-failure";

export const metadata: Metadata = { title: "Sign in" };

// The providers check the role, the password and the mode again; these only pass the form on.
async function signInAsDev(formData: FormData) {
  "use server";
  await signIn("dev", { role: formData.get("role"), redirectTo: "/positions" });
}

async function signInWithPassword(formData: FormData) {
  "use server";
  try {
    await signIn("password", {
      email: formData.get("email"),
      password: formData.get("password"),
      redirectTo: "/positions",
    });
  } catch (error) {
    // A refused sign-in: back to the form with the reason. Any other error, including the
    // redirect of a successful sign-in, must pass through.
    const failure = signInFailure(error);
    if (failure) redirect(`/signin?error=${failure}`);
    throw error;
  }
}

/** The sign-in page. */
export default function SignInPage({ searchParams }: PageProps<"/signin">) {
  // The query string is request data, so it is read behind a boundary.
  return (
    <Suspense fallback={null}>
      <SignedInGate>
        <SignInContent searchParams={searchParams} />
      </SignedInGate>
    </Suspense>
  );
}

async function SignInContent({
  searchParams,
}: Pick<PageProps<"/signin">, "searchParams">) {
  const { error } = await searchParams;
  return (
    <SignInView
      mode={signInChoice}
      failure={error === "blocked" ? "blocked" : error ? "failed" : null}
      signInAsDev={signInAsDev}
      signInWithPassword={signInWithPassword}
    />
  );
}
