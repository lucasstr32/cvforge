import { afterEach, describe, expect, it, vi } from "vitest";
import {
  otherTheme,
  readStoredTheme,
  resolveTheme,
  storeTheme,
  THEME_SCRIPT,
} from "./theme";

afterEach(() => vi.unstubAllGlobals());

describe("resolveTheme", () => {
  it("uses a stored choice over the system setting", () => {
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });

  it("follows the system when nothing valid is stored", () => {
    expect(resolveTheme(null, true)).toBe("dark");
    expect(resolveTheme(null, false)).toBe("light");
    expect(resolveTheme("blue", true)).toBe("dark");
  });
});

describe("otherTheme", () => {
  it("flips between light and dark", () => {
    expect(otherTheme("light")).toBe("dark");
    expect(otherTheme("dark")).toBe("light");
  });
});

describe("storage", () => {
  it("stores and reads the choice", () => {
    const data = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => data.set(k, v),
    });
    storeTheme("dark");
    expect(readStoredTheme()).toBe("dark");
  });

  it("does not throw when storage is blocked", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    });
    expect(readStoredTheme()).toBeNull();
    expect(() => storeTheme("dark")).not.toThrow();
  });
});

describe("THEME_SCRIPT", () => {
  function run(stored: string | null, systemDark: boolean) {
    const attributes: Record<string, string> = {};
    const document = {
      documentElement: {
        setAttribute: (k: string, v: string) => (attributes[k] = v),
      },
    };
    new Function("localStorage", "matchMedia", "document", THEME_SCRIPT)(
      { getItem: () => stored },
      () => ({ matches: systemDark }),
      document,
    );
    return attributes["data-theme"];
  }

  it("applies the stored choice", () => {
    expect(run("dark", false)).toBe("dark");
    expect(run("light", true)).toBe("light");
  });

  it("falls back to the system setting", () => {
    expect(run(null, true)).toBe("dark");
    expect(run("junk", false)).toBe("light");
  });

  it("still applies the system setting when storage throws", () => {
    const attributes: Record<string, string> = {};
    new Function("localStorage", "matchMedia", "document", THEME_SCRIPT)(
      {
        getItem: () => {
          throw new Error("blocked");
        },
      },
      () => ({ matches: true }),
      {
        documentElement: {
          setAttribute: (k: string, v: string) => (attributes[k] = v),
        },
      },
    );
    expect(attributes["data-theme"]).toBe("dark");
  });
});
