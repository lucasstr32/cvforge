import { beforeEach, expect, it, vi } from "vitest";

const { apiFetch, signOut, mode } = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  signOut: vi.fn(),
  mode: { value: "password" },
}));

vi.mock("./api", () => ({ apiFetch }));
vi.mock("./auth", () => ({
  signOut,
  get signInChoice() {
    return mode.value;
  },
}));

import { signOutAction } from "./sign-out";

beforeEach(() => {
  apiFetch.mockReset();
  signOut.mockReset();
  mode.value = "password";
});

it("ends the session on the API first, then clears the cookie", async () => {
  apiFetch.mockResolvedValue(new Response(null, { status: 204 }));

  await signOutAction();

  expect(apiFetch).toHaveBeenCalledWith(
    "/auth/logout",
    expect.objectContaining({ method: "POST" }),
  );
  expect(signOut).toHaveBeenCalledWith({ redirectTo: "/signin" });
  // The API token lives only in the cookie, so the API call must come first.
  expect(apiFetch.mock.invocationCallOrder[0]).toBeLessThan(
    signOut.mock.invocationCallOrder[0],
  );
});

it("clears the cookie when the API cannot be reached", async () => {
  apiFetch.mockRejectedValue(new TypeError("fetch failed"));

  await signOutAction();

  expect(signOut).toHaveBeenCalledWith({ redirectTo: "/signin" });
});

it.each([401, 500])(
  "clears the cookie when the API answers %i",
  async (status) => {
    apiFetch.mockResolvedValue(new Response(null, { status }));

    await signOutAction();

    expect(signOut).toHaveBeenCalledWith({ redirectTo: "/signin" });
  },
);

it("does not call the API in dev mode, and still clears the cookie", async () => {
  mode.value = "dev";

  await signOutAction();

  expect(apiFetch).not.toHaveBeenCalled();
  expect(signOut).toHaveBeenCalledWith({ redirectTo: "/signin" });
});
