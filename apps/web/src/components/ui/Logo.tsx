import styles from "./Logo.module.css";

/** The product mark: a page with a filled line, next to the name. */
export function Logo() {
  return (
    <span className={styles.logo}>
      <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
        <rect width="28" height="28" rx="8" className={styles.tile} />
        <path
          d="M9 7h7l3 3v11H9z"
          fill="none"
          stroke="#fff"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
        <path
          d="M12 13h4M12 17h4"
          stroke="#fff"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
      </svg>
      CVForge
    </span>
  );
}
