import { beforeEach, expect, it, vi } from "vitest";

const liveSession = vi.fn();
const redirect = vi.fn();

vi.mock("@/lib/live-session", () => ({ liveSession: () => liveSession() }));
vi.mock("@/lib/sign-out", () => ({ signOutAction: vi.fn() }));
vi.mock("next/navigation", () => ({ redirect: (to: string) => redirect(to) }));
vi.mock("./Nav", () => ({ Nav: () => null }));

import { SessionNav } from "./SessionNav";

beforeEach(() => {
  liveSession.mockReset();
  redirect.mockReset();
});

it("renders nothing, and does not redirect, without a live session", async () => {
  // Covers signed out, a session the API ended, and an API that is down. The pages decide
  // where to send the user.
  liveSession.mockResolvedValue(null);
  expect(await SessionNav()).toBeNull();
  expect(redirect).not.toHaveBeenCalled();
});

it("renders the nav with the name for a live session", async () => {
  liveSession.mockResolvedValue({
    name: "Ana",
    email: "ana@example.test",
    roles: ["Manager"],
  });
  const nav = await SessionNav();
  expect(nav?.props).toMatchObject({ name: "Ana", roles: ["Manager"] });
});

it("shows only the part of an email before the @", async () => {
  liveSession.mockResolvedValue({
    name: "",
    email: "pepe@example.com",
    roles: ["Consultant"],
  });
  const nav = await SessionNav();
  expect(nav?.props).toMatchObject({ name: "pepe" });
});
