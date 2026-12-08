import { expect, it } from "vitest";
import { shortName } from "./short-name";

it("cuts an email before the @", () => {
  expect(shortName("pepe@example.com")).toBe("pepe");
});

it("leaves a name that is not an email as it is", () => {
  expect(shortName("Ana Example")).toBe("Ana Example");
});

it("keeps the whole text when nothing stands before the @", () => {
  expect(shortName("@example.test")).toBe("@example.test");
});
