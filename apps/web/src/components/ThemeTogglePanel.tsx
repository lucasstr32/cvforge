"use client";

import { useLayoutEffect } from "react";
import {
  otherTheme,
  readStoredTheme,
  resolveTheme,
  storeTheme,
  type Theme,
} from "../lib/theme";
import { ThemeToggleView } from "./ThemeToggleView";

function systemIsDark(): boolean {
  try {
    return matchMedia("(prefers-color-scheme: dark)").matches;
  } catch {
    return false;
  }
}

function currentTheme(): Theme {
  return resolveTheme(readStoredTheme(), systemIsDark());
}

function applyTheme(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

/** The theme switch. The head script sets the first theme, and this flips it and stores it. */
export function ThemeTogglePanel() {
  // React's Strict Mode remount in development clears the attribute the head script set,
  // so apply it again before paint. In production this changes nothing.
  useLayoutEffect(() => applyTheme(currentTheme()), []);

  function toggle() {
    const next = otherTheme(currentTheme());
    storeTheme(next);
    applyTheme(next);
  }

  return <ThemeToggleView onToggle={toggle} />;
}
