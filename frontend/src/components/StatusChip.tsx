import type { Status } from "../types";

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
}: {
  status: Status;
  detail?: string | null;
  size?: "sm" | "md";
}) {
  const slug = STATUS_SLUG[status];
  return (
    <span className={`status-chip status-chip--${slug}`} title={detail ?? undefined}>
      {status}
    </span>
  );
}
