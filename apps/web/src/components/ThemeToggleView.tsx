import { Tooltip } from "./Tooltip";
import { Icon } from "./ui/Icon";
import styles from "./ThemeToggleView.module.css";

/**
 * Both icons are always in the markup. The CSS shows the sun in dark mode and the moon in
 * light mode, so the button needs no state and cannot cause a hydration mismatch.
 */
export function ThemeToggleView({ onToggle }: { onToggle: () => void }) {
  return (
    <Tooltip text="Switch between light and dark theme" interactive>
      <button
        type="button"
        className={styles.toggle}
        aria-label="Switch between light and dark theme"
        onClick={onToggle}
      >
        <span data-icon="sun" className={styles.sun} aria-hidden="true">
          <Icon name="sun" />
        </span>
        <span data-icon="moon" className={styles.moon} aria-hidden="true">
          <Icon name="moon" />
        </span>
      </button>
    </Tooltip>
  );
}
