import type { LineItem, RowOut, Status } from "./types";

export function formatNumber(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  const rounded = Math.round(value * 1e6) / 1e6;
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 }).format(rounded);
}

export function formatSignedDifference(value: number, baseLabel: string | null): string {
  const rounded = Math.round(value * 1e6) / 1e6;
  const sign = rounded > 0 ? "+" : "";
  return `${sign}${formatNumber(rounded)}${baseLabel ? ` ${baseLabel}` : ""}`;
}

export function formatQty(value: number | null | undefined, unit: string | null | undefined): string {
  if (value == null) return "Missing";
  return `${formatNumber(value)}${unit ? ` ${unit}` : ""}`;
}

export function formatPercent(value: number | null | undefined): string {
  if (value == null) return "—";
  return `${Math.round(value * 100)}%`;
}

/** GRN pairing data should only be shown publicly when the proposal is live. */
export function visibleGrnLine(row: RowOut): LineItem | null {
  return row.pairing_state === "none" ? null : row.grn_line;
}

export function computedRow(row: RowOut): boolean {
  return (
    row.status === "Matched" ||
    row.status === "Short" ||
    row.status === "Over-received"
  );
}

export function statusDetail(row: RowOut): string {
  if (computedRow(row) && row.difference != null) {
    const base = row.base_label ?? "";
    return `${row.status_phrase.detail ?? ""}${base && row.status_phrase.detail && !row.status_phrase.detail.includes(base) ? ` ${base}` : ""}`.trim();
  }
  return row.status_phrase.detail ?? "";
}

export function sourceLabel(source: RowOut["source"]): string {
  switch (source) {
    case "exact_sku":
      return "Exact SKU match";
    case "exact_name":
      return "Normalised name match";
    case "agent":
      return "Agent proposal";
    case "reviewer":
      return "Reviewer edit";
    default:
      return "No pairing";
  }
}

export function decisionLabel(state: RowOut["decision_state"]): string {
  switch (state) {
    case "auto":
      return "Automatic";
    case "pending":
      return "Awaiting confirmation";
    case "confirmed":
      return "Confirmed by reviewer";
    case "edited":
      return "Edited by reviewer";
    case "rejected":
      return "Rejected by reviewer";
  }
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return count === 1 ? singular : plural;
}

export function statusOrder(status: Status): number {
  switch (status) {
    case "Short":
      return 0;
    case "Needs review":
      return 1;
    case "Not on GRN":
      return 2;
    case "Over-received":
      return 3;
    case "Matched":
      return 4;
  }
}

export function downloadText(filename: string, text: string, mime = "text/plain"): void {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
