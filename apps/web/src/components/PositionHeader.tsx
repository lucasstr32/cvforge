import type { ReactNode } from "react";
import { readableDay } from "../lib/dates";
import { PageHeader } from "./ui/PageHeader";

/**
 * The top of a position page: the job title, then the company and the day it was made. Long
 * values wrap instead of being cut, so the page title never hides anything.
 */
export function PositionHeader({
  company,
  title,
  createdAt,
  actions,
}: {
  company: string;
  title: string;
  createdAt: string;
  actions?: ReactNode;
}) {
  return (
    <PageHeader
      back={{ href: "/positions", label: "Positions" }}
      title={title}
      description={
        <>
          {company} · <time dateTime={createdAt}>{readableDay(createdAt)}</time>
        </>
      }
      actions={actions}
    />
  );
}
