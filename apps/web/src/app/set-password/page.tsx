import type { Metadata } from "next";
import { SetPasswordPanel } from "@/components/SetPasswordPanel";
import { signOutAction } from "@/lib/sign-out";

export const metadata: Metadata = { title: "Choose a password" };

/**
 * Public, and independent of any session: it reads none and shows nothing about one. Only the
 * final "Go to sign in" button signs out, when the user clicks it.
 */
export default function SetPasswordPage() {
  return <SetPasswordPanel signOutAction={signOutAction} />;
}
