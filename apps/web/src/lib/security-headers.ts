// Static security headers for every response from the web app (no nonces).
//
// Next.js writes small inline scripts into each page, so without nonces `script-src` needs
// 'unsafe-inline'. That is the accepted trade-off; nonces in the proxy are the next step.
// 'unsafe-eval' is only for the development server and never reaches production.

export type Header = { key: string; value: string };

export function contentSecurityPolicy(production: boolean): string {
  const scripts = ["'self'", "'unsafe-inline'"];
  if (!production) scripts.push("'unsafe-eval'");
  return [
    "default-src 'self'",
    `script-src ${scripts.join(" ")}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export function securityHeaders(production: boolean): Header[] {
  return [
    {
      key: "Content-Security-Policy",
      value: contentSecurityPolicy(production),
    },
    {
      key: "Strict-Transport-Security",
      value: "max-age=63072000; includeSubDomains",
    },
    { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "Referrer-Policy", value: "no-referrer" },
    {
      key: "Permissions-Policy",
      value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    },
  ];
}
