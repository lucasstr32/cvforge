/** The line icons of the app, drawn in one style. */
const PATHS = {
  positions: "M4 8h16v11H4zM9 8V5h6v3M4 13h16",
  templates: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  accounts:
    "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5a6.5 6.5 0 0 1 3.5 5.5",
  download: "M12 3v12m0 0l-4-4m4 4l4-4M4 17v3h16v-3",
  upload: "M12 15V3m0 0L8 7m4-4l4 4M4 17v3h16v-3",
  trash: "M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 10v6M14 10v6",
  back: "M19 12H5m0 0l6-6m-6 6l6 6",
  chevron: "M9 6l6 6-6 6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  warning: "M12 4l9 16H3zM12 10v4M12 17v.01",
  close: "M6 6l12 12M18 6L6 18",
  signOut: "M14 4h5v16h-5M4 12h11m0 0l-4-4m4 4l-4 4",
} as const;

export type IconName = keyof typeof PATHS;

/** Decorative: the text or the aria-label of the control around it says what it means. */
export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flex: "none" }}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
