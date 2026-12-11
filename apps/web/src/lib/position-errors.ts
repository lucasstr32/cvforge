/**
 * What the New position form shows for a failed create. No server-only code here: the browser
 * uses this file. Only a code reaches the browser, never text from the API.
 */

/** A failed create: the code, and what was typed, so the form keeps it. */
export type CreateFailure = {
  code: string;
  jobTitle: string;
  hiringCompany: string;
};

const GENERIC_MESSAGE = "Something went wrong. Please try again.";

// Only the codes this page can show. Anything else gets the generic message, so the page
// never prints what it was handed.
const MESSAGES: Record<string, string> = {
  INVALID_INPUT:
    "Enter a job title and a hiring company, each up to 200 characters.",
};

export function errorMessage(code: string | undefined): string {
  return (code !== undefined && MESSAGES[code]) || GENERIC_MESSAGE;
}
