import { describe, expect, it } from "vitest";
import {
  actionMessage,
  deleteMessage,
  updateOutdatedMessage,
  displayName,
  failureMessage,
  statusLabel,
  statusHelp,
  stopMessage,
  type CandidateRow,
} from "./candidates";

const row: CandidateRow = {
  id: "c1",
  display_name: null,
  file_name: "ana.pdf",
  report_id: "r1",
  report_status: "queued",
  error_code: null,
  is_outdated: false,
  download_report_id: null,
};

describe("displayName", () => {
  it("uses the file name until the name is extracted", () => {
    expect(displayName(row)).toBe("ana.pdf");
  });

  it("prefers the extracted name", () => {
    expect(displayName({ ...row, display_name: "Ana Example" })).toBe(
      "Ana Example",
    );
  });

  it("has a last resort", () => {
    expect(displayName({ ...row, file_name: null })).toBe("Unnamed CV");
  });
});

describe("statusLabel", () => {
  it.each([
    ["queued", "Queued"],
    ["reading_cv", "Reading CV"],
    ["extracting", "Extracting data"],
    ["rendering", "Writing report"],
    ["ready", "Ready"],
    ["failed", "Failed"],
  ])("words %s as %s", (status, label) => {
    expect(statusLabel(status)).toBe(label);
  });

  it.each([null, "", "something_new"])("says Unknown for %j", (status) => {
    expect(statusLabel(status)).toBe("Unknown");
  });
});

describe("statusLabel for an outdated report", () => {
  it("says Outdated instead of Ready", () => {
    expect(statusLabel("ready", true)).toBe("Outdated");
  });

  it("ignores the flag on a report that is not ready", () => {
    expect(statusLabel("failed", true)).toBe("Failed");
  });
});

describe("a stopped report", () => {
  it("is called Stopped, not Failed, only when the code is STOPPED", () => {
    expect(statusLabel("failed", false, "STOPPED")).toBe("Stopped");
    expect(statusLabel("failed", false, "AI_BUSY")).toBe("Failed");
    expect(statusLabel("failed")).toBe("Failed");
  });

  it("says it can be generated again instead of giving a reason", () => {
    expect(failureMessage("STOPPED")).toBe(
      "Stopped by a user. You can generate it again.",
    );
    expect(statusHelp("failed", false, "STOPPED")).toBe(
      "Stopped by a user. You can generate it again.",
    );
  });
});

describe("stopMessage", () => {
  it("has its own words for a report that already finished", () => {
    expect(stopMessage("INVALID_STATE")).toBe(
      "This report has already finished. Refresh the page.",
    );
  });

  it("falls back to the general messages", () => {
    expect(stopMessage("UNAUTHENTICATED")).toBe(
      "Your session has ended. Sign in again.",
    );
    expect(stopMessage(undefined)).toBe(
      "Something went wrong. Please try again.",
    );
  });
});

describe("failureMessage", () => {
  it("uses the catalog message for the code", () => {
    expect(failureMessage("AI_BUSY")).toContain("The AI service is busy");
  });

  it("tells the user to generate again tomorrow when the daily limit is reached", () => {
    expect(failureMessage("AI_DAILY_LIMIT")).toBe(
      "The daily AI limit has been reached. Your report wasn't generated — try 'Generate again' tomorrow.",
    );
  });

  it.each([null, "SOMETHING_NEW", "INTERNAL"])(
    "gives a generic message for %j",
    (code) => {
      expect(failureMessage(code)).toBe(
        "The report could not be generated. Try 'Generate again'.",
      );
    },
  );
});

describe("actionMessage", () => {
  it("says the file is over 2 MB when the request is too large", () => {
    expect(actionMessage("REQUEST_TOO_LARGE")).toBe(
      "This file is larger than 2 MB. Please upload a smaller PDF.",
    );
  });

  it("words the known codes", () => {
    expect(actionMessage("INVALID_STATE")).toContain("being made");
    expect(actionMessage("UNSUPPORTED_FILE")).toBe("This file is not a PDF.");
  });

  it("gives the generic message for an unknown code or none, never the code", () => {
    expect(actionMessage("<script>")).toBe(
      "Something went wrong. Please try again.",
    );
    expect(actionMessage(undefined)).toBe(
      "Something went wrong. Please try again.",
    );
  });
});

describe("updateOutdatedMessage", () => {
  it("words the refusals for the position, not for a candidate", () => {
    expect(updateOutdatedMessage("INVALID_STATE")).toContain("this position");
    expect(updateOutdatedMessage("NOT_FOUND")).toContain("This position");
  });

  it("falls back to the action messages", () => {
    expect(updateOutdatedMessage("UNAUTHENTICATED")).toContain("Sign in again");
    expect(updateOutdatedMessage("<x>")).toBe(
      "Something went wrong. Please try again.",
    );
  });
});

describe("deleteMessage", () => {
  it("words the refusals, and never prints the code", () => {
    expect(deleteMessage("FORBIDDEN")).toContain("Only Managers");
    expect(deleteMessage("NOT_FOUND")).toContain("already deleted");
    expect(deleteMessage("SOMETHING_ELSE")).toBe(
      "Something went wrong. Please try again.",
    );
  });
});
