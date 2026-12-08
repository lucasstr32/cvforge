import { connection } from "next/server";

// Open on purpose: the smoke test and the container health check call it without signing in.
export async function GET() {
  // Wait for a real request, so the SHA is read at run time, not frozen at build time.
  await connection();
  return Response.json({ status: "ok", sha: process.env.GIT_SHA || "unknown" });
}
