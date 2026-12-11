/**
 * Dates for people. Days only: the app is used in many time zones, so a time of day would
 * mean different things to different readers. The day is read in UTC, so the server and the
 * browser write the same text.
 */

const DAY = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const MINUTE = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});

/** `16 Nov 2026, 10:00 UTC`. Text that is not a date comes back unchanged. */
export function readableMinute(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : `${MINUTE.format(date)} UTC`;
}

/** `16 Nov 2026`. Text that is not a date comes back unchanged. */
export function readableDay(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : DAY.format(date);
}
