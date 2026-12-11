import type { Metadata } from "next";
import { THEME_SCRIPT } from "../lib/theme";
import "@fontsource-variable/inter";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "CVForge", template: "%s · CVForge" },
  description: "Generate candidate reports from CVs.",
};

/**
 * The shell of every page. It reads no session and shows nothing about one: the public pages
 * (sign-in, setup, forgot password, set password) render straight under it. The top bar for a
 * signed-in user lives in the `(app)` layout.
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The head script sets data-theme before React hydrates, so React must accept it.
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
