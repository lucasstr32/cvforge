import { expect, it } from "vitest";
import { readableDay } from "./dates";

it("writes a day as day, short month and year", () => {
  expect(readableDay("2026-11-16T10:00:00Z")).toBe("16 Nov 2026");
  expect(readableDay("2026-01-02T00:00:00Z")).toBe("2 Jan 2026");
});

it("uses the UTC day, so the server and the browser agree", () => {
  expect(readableDay("2026-11-16T23:30:00-03:00")).toBe("17 Nov 2026");
});

it("returns the text unchanged when it is not a date", () => {
  expect(readableDay("not a date")).toBe("not a date");
});
