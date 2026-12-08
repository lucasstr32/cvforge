export type Theme = "light" | "dark";

export const THEME_KEY = "theme";

function isTheme(value: string | null): value is Theme {
  return value === "light" || value === "dark";
}

/** A stored choice wins. Without one, follow the system setting. */
export function resolveTheme(
  stored: string | null,
  systemDark: boolean,
): Theme {
  if (isTheme(stored)) return stored;
  return systemDark ? "dark" : "light";
}

export function otherTheme(theme: Theme): Theme {
  return theme === "dark" ? "light" : "dark";
}

// Storage can be blocked (private window, site data off), and even reaching
// `localStorage` can throw. So every access is wrapped, and the page works without it.
export function readStoredTheme(): string | null {
  try {
    return localStorage.getItem(THEME_KEY);
  } catch {
    return null;
  }
}

export function storeTheme(theme: Theme): void {
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // The choice only lasts until the page closes.
  }
}

/**
 * Runs in the page head before the first paint, so the page never flashes the wrong theme.
 * It reads no request data, which keeps `cacheComponents` working. It repeats the logic of
 * `resolveTheme` in plain ES5 because it cannot import anything.
 */
export const THEME_SCRIPT = `(function(){var t=null;try{t=localStorage.getItem("${THEME_KEY}")}catch(e){}if(t!=="light"&&t!=="dark"){try{t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){t=null}}if(t)document.documentElement.setAttribute("data-theme",t)})()`;
