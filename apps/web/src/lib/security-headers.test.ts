import { describe, expect, it } from "vitest";

import nextConfig from "../../next.config";
import { contentSecurityPolicy, securityHeaders } from "./security-headers";

function directive(csp: string, name: string): string[] {
  const found = csp.split("; ").find((d) => d.startsWith(`${name} `));
  return found ? found.split(" ").slice(1) : [];
}

describe("security headers", () => {
  const byName = Object.fromEntries(
    securityHeaders(true).map((h) => [h.key, h.value]),
  );

  it("sets the headers the page needs", () => {
    expect(Object.keys(byName).sort()).toEqual([
      "Content-Security-Policy",
      "Permissions-Policy",
      "Referrer-Policy",
      "Strict-Transport-Security",
      "X-Content-Type-Options",
    ]);
    expect(byName["X-Content-Type-Options"]).toBe("nosniff");
    expect(byName["Referrer-Policy"]).toBe("no-referrer");
    expect(byName["Strict-Transport-Security"]).toMatch(/max-age=\d{8,}/);
    expect(byName["Permissions-Policy"]).toContain("camera=()");
  });

  it("forbids framing, plugins and a changed base URL", () => {
    const csp = byName["Content-Security-Policy"];
    expect(directive(csp, "frame-ancestors")).toEqual(["'none'"]);
    expect(directive(csp, "object-src")).toEqual(["'none'"]);
    expect(directive(csp, "base-uri")).toEqual(["'self'"]);
    expect(directive(csp, "default-src")).toEqual(["'self'"]);
  });

  it("has no unsafe-eval in production, and needs it only in development", () => {
    expect(contentSecurityPolicy(true)).not.toContain("unsafe-eval");
    expect(directive(contentSecurityPolicy(false), "script-src")).toContain(
      "'unsafe-eval'",
    );
  });

  it("allows only our own origin for scripts and connections", () => {
    const csp = contentSecurityPolicy(true);
    expect(directive(csp, "script-src")).toEqual(["'self'", "'unsafe-inline'"]);
    expect(directive(csp, "connect-src")).toEqual(["'self'"]);
  });

  it("is applied to every route by the Next.js config", async () => {
    const rules = await nextConfig.headers?.();
    expect(rules).toHaveLength(1);
    expect(rules?.[0].source).toBe("/:path*");
    expect(rules?.[0].headers.map((h) => h.key).sort()).toEqual(
      securityHeaders(process.env.NODE_ENV === "production")
        .map((h) => h.key)
        .sort(),
    );
  });

  it("does not name the framework in a response header", () => {
    expect(nextConfig.poweredByHeader).toBe(false);
  });
});
