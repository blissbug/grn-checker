import type { Status } from "../types";
import { StatusIcon } from "./Icons";

const STATUS_SLUG: Record<Status, string> = {
  Matched: "matched",
  Short: "short",
  "Over-received": "over",
  "Needs review": "review",
  "Not on GRN": "absent",
};

export function statusSlug(status: Status): string {
  return STATUS_SLUG[status];
}

export function StatusChip({
  status,
  detail,
  size = "md",
}: {
  status: Status;
  detail?: string | null;
  size?: "sm" | "md";
}) {
  const slug = STATUS_SLUG[status];
  return (
    <span
      className={`status-chip status-chip--${slug} ${size === "sm" ? "status-chip--sm" : ""}`}
      title={detail ?? undefined}
    >
      <StatusIcon status={status} size={size === "sm" ? 12 : 14} />
      <span>{status}</span>
    </span>
  );
}
