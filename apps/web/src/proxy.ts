// Next.js 16 calls this "proxy" (it was "middleware"). It runs before every page request, sends
// signed-out users to sign in (the `authorized` callback) and ends an expired session.
export { auth as proxy } from "@/lib/auth";

export const config = {
  // `signin` is the sign-in page and `healthz` is the health check; both must stay reachable
  // when signed out. So must the setup, forgot-password and set-password pages and the
  // `api/account` routes behind them (the five public auth routes). Their API routes
  // do their own checks.
  matcher: [
    "/((?!api/auth|api/account(?:/|$)|setup(?:/|$)|forgot-password(?:/|$)|set-password(?:/|$)|signin|healthz|_next/static|_next/image|favicon.ico).*)",
  ],
};
