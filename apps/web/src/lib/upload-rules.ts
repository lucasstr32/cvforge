/**
 * What the upload page checks before sending a file, and the message for each answer. The API
 * checks everything again (the first bytes of the file, not its name), so these checks only
 * save a round trip. No server-only code here: the browser uses this file.
 */
export const MAX_CV_BYTES = 2 * 1024 * 1024;
export const MAX_FILES_PER_BATCH = 10;

export type FileInfo = { name: string; size: number; type: string };

export function checkFile(
  file: FileInfo,
): "UNSUPPORTED_FILE" | "FILE_TOO_LARGE" | undefined {
  const looksLikePdf =
    file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (!looksLikePdf) return "UNSUPPORTED_FILE";
  if (file.size > MAX_CV_BYTES) return "FILE_TOO_LARGE";
  return undefined;
}

const MESSAGES: Record<string, string> = {
  UNSUPPORTED_FILE: "This file is not a PDF.",
  FILE_TOO_LARGE: "This file is larger than 2 MB. Please upload a smaller PDF.",
  TOO_MANY_FILES: "Upload at most 10 files at a time.",
  REQUEST_TOO_LARGE:
    "This file is larger than 2 MB. Please upload a smaller PDF.",
  STORAGE_UNAVAILABLE: "The file could not be saved. Please try again.",
  NO_TEMPLATE: "No template in use — ask a Manager.",
  UNAUTHENTICATED: "Your session has ended. Sign in again.",
};

/** Unknown codes, and text that is not a code at all, get the generic message. */
export function uploadMessage(code: string | undefined): string {
  return (
    (code !== undefined && MESSAGES[code]) ||
    "Something went wrong. Please try again."
  );
}
