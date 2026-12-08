import { describe, expect, it } from "vitest";
import { MAX_CV_BYTES, checkFile, uploadMessage } from "./upload-rules";

const pdf = { name: "cv.pdf", size: 1000, type: "application/pdf" };

describe("checkFile", () => {
  it("accepts a PDF", () => {
    expect(checkFile(pdf)).toBeUndefined();
  });

  it("accepts a PDF by its extension when the browser gives no type", () => {
    expect(checkFile({ ...pdf, name: "CV.PDF", type: "" })).toBeUndefined();
  });

  it("refuses other files", () => {
    expect(checkFile({ name: "cv.docx", size: 10, type: "" })).toBe(
      "UNSUPPORTED_FILE",
    );
  });

  it("accepts exactly the limit and refuses one byte more", () => {
    expect(checkFile({ ...pdf, size: MAX_CV_BYTES })).toBeUndefined();
    expect(checkFile({ ...pdf, size: MAX_CV_BYTES + 1 })).toBe(
      "FILE_TOO_LARGE",
    );
  });
});

describe("uploadMessage", () => {
  it("says the file is over 2 MB when the request is too large", () => {
    expect(uploadMessage("REQUEST_TOO_LARGE")).toBe(
      "This file is larger than 2 MB. Please upload a smaller PDF.",
    );
  });

  it("names the limit in the size message", () => {
    expect(uploadMessage("FILE_TOO_LARGE")).toContain("2 MB");
  });

  it("tells the consultant to ask a Manager when no template is in use", () => {
    expect(uploadMessage("NO_TEMPLATE")).toBe(
      "No template in use — ask a Manager.",
    );
  });

  it.each([undefined, "", "NOPE", "<b>x</b>"])("is generic for %j", (code) => {
    expect(uploadMessage(code)).toBe("Something went wrong. Please try again.");
  });
});
