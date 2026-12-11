import Link from "next/link";
import buttons from "../buttons.module.css";
import { Tooltip } from "../Tooltip";
import { Icon, type IconName } from "./Icon";

type IconActionProps = {
  icon: IconName;
  /** What it does, in a word or two, shown on hover and on focus: "Edit details". */
  tip: string;
  /** The same, naming the item, for screen readers: "Edit details of version 2". */
  label: string;
};

/** A button of a row or a card that is only an icon. */
export function IconButton({
  icon,
  tip,
  label,
  danger = false,
  disabled,
  onClick,
}: IconActionProps & {
  /** For a deletion. */
  danger?: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <Tooltip text={tip} interactive>
      <button
        type="button"
        className={`${buttons.icon} ${danger ? buttons.quietDanger : ""}`}
        aria-label={label}
        disabled={disabled}
        onClick={onClick}
      >
        <Icon name={icon} />
      </button>
    </Tooltip>
  );
}

/** The same look for a link to another page of the app. */
export function IconLink({
  icon,
  tip,
  label,
  href,
}: IconActionProps & { href: string }) {
  return (
    <Tooltip text={tip} interactive>
      <Link href={href} className={buttons.icon} aria-label={label}>
        <Icon name={icon} />
      </Link>
    </Tooltip>
  );
}
