import { describe, expect, it } from "vitest";
import { errorMessage } from "./position-errors";

describe("errorMessage", () => {
  it("explains an invalid input in the user's terms", () => {
    expect(errorMessage("INVALID_INPUT")).toMatch(/job title.*hiring company/i);
    expect(errorMessage("INVALID_INPUT")).toContain("200");
  });

  it.each([undefined, "", "SOMETHING_NEW", "<script>", "NOT_FOUND"])(
    "gives one generic message for %j",
    (code) => {
      expect(errorMessage(code)).toBe(
        "Something went wrong. Please try again.",
      );
    },
  );
});
