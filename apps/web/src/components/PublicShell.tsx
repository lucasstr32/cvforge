import type { ReactNode } from "react";
import styles from "./PublicShell.module.css";
import { Logo } from "./ui/Logo";

/** What the product does, drawn as three sheets: a CV, a template, a finished report. */
function Drawing() {
  const lines = (x: number, widths: number[], first = 50) =>
    widths.map((width, i) => (
      <rect
        key={i}
        x={x + 10}
        y={first + i * 14}
        width={width}
        height="6"
        rx="3"
        className={styles.line}
      />
    ));
  return (
    <svg viewBox="0 0 400 150" className={styles.drawing}>
      {/* The CV */}
      <rect
        x="10"
        y="10"
        width="80"
        height="110"
        rx="6"
        className={styles.sheet}
      />
      <circle cx="28" cy="30" r="8" className={styles.line} />
      <rect
        x="42"
        y="26"
        width="38"
        height="6"
        rx="3"
        className={styles.line}
      />
      {lines(10, [60, 56, 60, 44, 58])}
      <path d="M105 65h40m-8-8l8 8-8 8" className={styles.arrow} />
      {/* The template, with empty slots */}
      <rect
        x="160"
        y="10"
        width="80"
        height="110"
        rx="6"
        className={styles.sheet}
      />
      <rect
        x="170"
        y="24"
        width="40"
        height="8"
        rx="4"
        className={styles.line}
      />
      {[46, 64, 82, 100].map((y) => (
        <rect
          key={y}
          x="170"
          y={y}
          width="60"
          height="10"
          rx="3"
          className={styles.slot}
        />
      ))}
      <path d="M255 65h40m-8-8l8 8-8 8" className={styles.arrow} />
      {/* The report, with the filled lines marked */}
      <rect
        x="310"
        y="10"
        width="80"
        height="110"
        rx="6"
        className={styles.sheet}
      />
      <rect
        x="320"
        y="24"
        width="40"
        height="8"
        rx="4"
        className={styles.line}
      />
      {lines(310, [60, 52, 60, 40], 46)}
      <rect
        x="316"
        y="43"
        width="68"
        height="12"
        rx="3"
        className={styles.mark}
      />
      <rect
        x="316"
        y="71"
        width="68"
        height="12"
        rx="3"
        className={styles.mark}
      />
      <text x="50" y="142" className={styles.label} textAnchor="middle">
        CV
      </text>
      <text x="200" y="142" className={styles.label} textAnchor="middle">
        Template
      </text>
      <text x="350" y="142" className={styles.label} textAnchor="middle">
        Report
      </text>
    </svg>
  );
}

/**
 * The frame of the pages shown before sign-in: the form on one side and, on a wide screen, a
 * picture of what the product does on the other. It is the page's one main.
 */
export function PublicShell({ children }: { children: ReactNode }) {
  return (
    <main className={styles.shell}>
      <div className={styles.formSide}>
        <div className={styles.form}>
          <Logo />
          {children}
        </div>
      </div>
      <div className={styles.art} aria-hidden="true">
        <p className={styles.promise}>CVs in, client-ready reports out</p>
        <Drawing />
      </div>
    </main>
  );
}
