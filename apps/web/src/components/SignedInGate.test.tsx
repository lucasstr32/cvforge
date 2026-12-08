import { beforeEach, expect, it, vi } from "vitest";

const liveSession = vi.fn();
const redirect = vi.fn();

vi.mock("@/lib/live-session", () => ({ liveSession: () => liveSession() }));
vi.mock("next/navigation", () => ({ redirect: (to: string) => redirect(to) }));

import { SignedInGate } from "./SignedInGate";

beforeEach(() => {
  liveSession.mockReset();
  redirect.mockReset();
  redirect.mockImplementation((to: string) => {
    throw new Error(`NEXT_REDIRECT ${to}`);
  });
});

it("shows the page when there is no live session", async () => {
  liveSession.mockResolvedValue(null);
  const page = "the sign-in form";
  expect(await SignedInGate({ children: page })).toBe(page);
  expect(redirect).not.toHaveBeenCalled();
});

it("sends a live session to Positions", async () => {
  liveSession.mockResolvedValue({
    name: "A",
    email: "a@example.test",
    roles: [],
  });
  await expect(SignedInGate({ children: "form" })).rejects.toThrow(
    "NEXT_REDIRECT /positions",
  );
});
