/**
 * Local dev sign-in: pick a role, get a token signed with a local secret, no password.
 *
 * It exists for local work and tests only, and the app refuses to start with it anywhere else:
 * `authMode` throws unless ENV is `local` or `test`. The token has the same claims as the API's
 * dev mode (reports_app/auth/dev.py), so the API accepts it only when it runs in dev mode too.
 * The secret comes from the AUTH_DEV_SECRET environment variable and is never logged.
 */
import { KNOWN_ROLES, type Role, type SignInUser } from "./auth-callbacks";
import { signHs256 } from "./hs256";

const DEV_SECRET_ENV = "AUTH_DEV_SECRET";
const MIN_SECRET_LENGTH = 32;
const LOCAL_ENVS = ["local", "test"];
// The same as the session lifetime, so a dev session never needs a refresh.
const TOKEN_LIFETIME_SECONDS = 8 * 60 * 60;

// One fixed identity per role, the same as the API's dev helper.
const DEV_USERS: Record<Role, { oid: string; name: string }> = {
  Consultant: {
    oid: "00000000-0000-0000-0000-00000000c001",
    name: "Dev Consultant",
  },
  Manager: { oid: "00000000-0000-0000-0000-00000000a001", name: "Dev Manager" },
};

export type Env = Record<string, string | undefined>;

/**
 * Reads AUTH_MODE: `password` (the default) or `dev`. Throws if dev mode is asked for outside
 * local and test, or for any other value.
 */
export function authMode(env: Env): "password" | "dev" {
  const mode = env.AUTH_MODE || "password";
  if (mode === "password") return mode;
  if (mode !== "dev") {
    throw new Error("AUTH_MODE must be 'password' or 'dev'");
  }
  if (!LOCAL_ENVS.includes(env.ENV ?? "")) {
    throw new Error(
      "AUTH_MODE=dev is allowed only when ENV is 'local' or 'test'",
    );
  }
  return "dev";
}

export function signDevToken(secret: string, role: Role, now: number): string {
  return signHs256(secret, {
    iss: "reports-dev-issuer",
    aud: "reports-dev-audience",
    iat: now,
    exp: now + TOKEN_LIFETIME_SECONDS,
    oid: DEV_USERS[role].oid,
    name: DEV_USERS[role].name,
    preferred_username: `${role.toLowerCase()}@dev.invalid`,
    scp: "access_as_user",
    roles: [role],
  });
}

/** The sign-in check for the dev provider. Null means the sign-in is refused. */
export function authorizeDev(
  credentials: Partial<Record<string, unknown>> | null | undefined,
  env: Env,
  now: number,
): SignInUser | null {
  if (authMode(env) !== "dev") return null;
  const role = KNOWN_ROLES.find((known) => known === credentials?.role);
  if (!role) return null;
  const secret = readSecret(env);
  return {
    id: DEV_USERS[role].oid,
    name: DEV_USERS[role].name,
    email: `${role.toLowerCase()}@dev.invalid`,
    roles: [role],
    accessToken: signDevToken(secret, role, now),
    expiresAt: now + TOKEN_LIFETIME_SECONDS,
  };
}

function readSecret(env: Env): string {
  const secret = env[DEV_SECRET_ENV] ?? "";
  if (!secret) throw new Error(`${DEV_SECRET_ENV} is not set`);
  if (secret.length < MIN_SECRET_LENGTH) {
    throw new Error(
      `${DEV_SECRET_ENV} must be at least ${MIN_SECRET_LENGTH} characters`,
    );
  }
  return secret;
}
