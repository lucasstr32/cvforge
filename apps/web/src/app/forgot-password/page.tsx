import type { Metadata } from "next";
import { ForgotPasswordPanel } from "@/components/ForgotPasswordPanel";

export const metadata: Metadata = { title: "Forgot password" };

/** Public, and independent of any session: it reads none and shows nothing about one. */
export default function ForgotPasswordPage() {
  return <ForgotPasswordPanel />;
}
