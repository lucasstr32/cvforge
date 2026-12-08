"use client";

import { useEffect, useState } from "react";
import { Spinner } from "./Spinner";
import styles from "./AnalysingNotice.module.css";

/**
 * Shown while the template is analysed. The message is a polite live region; the seconds
 * counter is hidden from screen readers, so it does not announce every tick.
 */
export function AnalysingNotice() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className={styles.notice} aria-live="polite" aria-busy="true">
      <Spinner label="Analysing the template… this can take several minutes." />
      <p>You can leave this page open.</p>
      <p className={styles.elapsed} aria-hidden="true">
        {seconds} s
      </p>
    </div>
  );
}
