import { useEffect, useState } from "react";
import { formatTimestamp } from "../format";
import type { Health, ReviewRequest, RowOut, RunDetail } from "../types";
import { AlertIcon, CheckIcon, ChevronRightIcon, SparkIcon } from "./Icons";
import { EvidencePanel } from "./EvidencePanel";
import { ResultsTable } from "./ResultsTable";
import { RunTracker } from "./RunTracker";

function boolLabel(value: boolean | null | undefined, yes: string, no: string, unset = "Not printed"): string {
  if (value == null) return unset;
  return value ? yes : no;
}

function PairCheckBanner({ detail }: { detail: RunDetail }) {
  const report = detail.report;
  if (!report) return null;
  const check = report.pair_check;
  if (check.valid) {
    return (
      <div className="pair-banner pair-banner--ok" role="status">
        <CheckIcon size={16} />
        <div>
          <strong>Document pair passed reference checks.</strong>{" "}
          <span>
            Supplier: {boolLabel(check.supplier_match, "matches", "differs")} · Invoice reference:{" "}
            {boolLabel(check.invoice_reference_match, "matches", "differs")} · PO reference:{" "}
            {boolLabel(check.po_reference_match, "matches", "differs", "not printed")}
          </span>
        </div>
      </div>
    );
  }
  return (
    <div className="pair-banner pair-banner--invalid" role="alert">
      <AlertIcon size={18} />
      <div>
        <strong>This document pair is flagged and cannot be reconciled or reviewed.</strong>
        <p>
          Supplier: {boolLabel(check.supplier_match, "matches", "differs")} · Invoice reference:{" "}
          {boolLabel(check.invoice_reference_match, "matches", "differs")} · PO reference:{" "}
          {boolLabel(check.po_reference_match, "matches", "differs", "not printed")}
        </p>
        {check.issues.length > 0 && (
          <ul className="pair-banner__issues">
            {check.issues.map((issue) => (
              <li key={issue.code}>{issue.message}</li>
            ))}
          </ul>
        )}
        <p className="small">Start a new run with the correct invoice and GRN.</p>
      </div>
    </div>
  );
}

function RunMetaStrip({ detail, health }: { detail: RunDetail; health: Health | null }) {
  const report = detail.report;
  if (!report) return null;
  const promptVersions = Object.entries(report.prompt_versions ?? {});
  return (
    <div className="meta-strip" aria-label="Run configuration and provenance">
      <span className="meta-chip">
        <SparkIcon size={13} />
        {report.provider ?? health?.provider ?? "unknown"} · {report.model ?? "unknown"}
      </span>
      {report.cloud_used ? (
        <span className="meta-chip meta-chip--cloud">
          <AlertIcon size={13} />
          Cloud API used
        </span>
      ) : (
        <span className="meta-chip meta-chip--local">
          <CheckIcon size={13} />
          No cloud API used
        </span>
      )}
      {report.catalogue_version && (
        <span className="meta-chip">Catalogue {report.catalogue_version}</span>
      )}
      {promptVersions.map(([key, value]) => (
        <span key={key} className="meta-chip mono">
          {key}: {value}
        </span>
      ))}
      {report.pair_check.po_reference_match == null && report.pair_check.valid && (
        <span className="meta-chip">PO not printed</span>
      )}
    </div>
  );
}

function AuditTrail({ detail }: { detail: RunDetail }) {
  const report = detail.report;
  if (!report) return null;
  const rowsById = new Map(report.rows.map((row) => [row.id, row]));
  const events = detail.review_events;

  return (
    <details className="audit card" open={events.length > 0}>
      <summary className="audit__summary">
        <span className="audit__title">
          Audit trail &amp; run metadata
          <span className="count-pill">{events.length} review decision{events.length === 1 ? "" : "s"}</span>
        </span>
        <ChevronRightIcon size={16} className="audit__chevron" />
      </summary>
      <div className="audit__body">
        <div className="audit__grid">
          <div>
            <div className="subheading">Documents</div>
            <table className="data-table data-table--compact audit-table">
              <thead>
                <tr>
                  <th scope="col">Role</th>
                  <th scope="col">File</th>
                  <th scope="col">Pages</th>
                  <th scope="col">Extracted by</th>
                  <th scope="col">SHA-256</th>
                </tr>
              </thead>
              <tbody>
                {detail.documents.map((doc) => (
                  <tr key={doc.id}>
                    <td className="capitalize">{doc.role}</td>
                    <td>{doc.filename}</td>
                    <td className="mono">{doc.page_count}</td>
                    <td className="mono">
                      {doc.provider ?? "—"} · {doc.model ?? "—"}
                    </td>
                    <td className="mono hash">{doc.sha256}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <div className="subheading">Review decisions</div>
            {events.length === 0 ? (
              <p className="muted small">
                No reviewer decisions recorded yet. Every Confirm, Edit or Reject is stored with its
                before/after state.
              </p>
            ) : (
              <ul className="audit-events">
                {events.map((event) => {
                  const row = rowsById.get(event.row_id);
                  const before = (event.payload.before ?? {}) as Record<string, unknown>;
                  const after = (event.payload.after ?? {}) as Record<string, unknown>;
                  const difference =
                    typeof after.difference === "number" ? after.difference : null;
                  const baseLabel =
                    typeof after.base_label === "string" ? after.base_label : row?.base_label ?? null;
                  return (
                    <li key={event.id} className="audit-event">
                      <div className="audit-event__top">
                        <span className="chip chip--action">{event.action}</span>
                        <span>
                          Invoice line {row ? row.invoice_line.index : "?"}
                          {row?.invoice_line.product_name ? ` · ${row.invoice_line.product_name}` : ""}
                        </span>
                        <span className="muted small">{formatTimestamp(event.created_at)}</span>
                      </div>
                      <div className="audit-event__detail mono">
                        <span>{String(before.status ?? "—")}</span>
                        <span aria-hidden="true">→</span>
                        <span>{String(after.status ?? "—")}</span>
                        <span className="muted">
                          decision {String(before.decision_state ?? "—")} →{" "}
                          {String(after.decision_state ?? "—")}
                        </span>
                        <span className="muted">
                          difference{" "}
                          {difference != null
                            ? `${difference > 0 ? "+" : ""}${difference}${baseLabel ? ` ${baseLabel}` : ""}`
                            : "none"}
                        </span>
                      </div>
                      {after.manual_quantity != null && (
                        <div className="audit-event__detail">
                          Manual quantity: {String((after.manual_quantity as Record<string, unknown>).quantity)}{" "}
                          {String((after.manual_quantity as Record<string, unknown>).unit)} —{" "}
                          {String((after.manual_quantity as Record<string, unknown>).reason)}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      </div>
    </details>
  );
}

export function RunView({
  detail,
  health,
  selectedRow,
  onSelectRow,
  onBack,
  onExport,
  exporting,
  exportError,
  reviewBusy,
  reviewError,
  reviewNotice,
  onReview,
  onClearReviewFeedback,
}: {
  detail: RunDetail;
  health: Health | null;
  selectedRow: RowOut | null;
  onSelectRow: (row: RowOut) => void;
  onBack: () => void;
  onExport: () => void;
  exporting: boolean;
  exportError: string | null;
  reviewBusy: boolean;
  reviewError: string | null;
  reviewNotice: string | null;
  onReview: (rowId: string, payload: ReviewRequest) => Promise<boolean>;
  onClearReviewFeedback: () => void;
}) {
  const [inspectorOpen, setInspectorOpen] = useState(false);
  useEffect(() => {
    if (!inspectorOpen) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setInspectorOpen(false);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [inspectorOpen]);
  const report = detail.report;
  const completed = detail.status === "completed" && report != null;
  const exportDisabled = !completed || exporting;
  const exportTitle = !completed
    ? "CSV export is available once the run completes."
    : "Download the reconciliation report as CSV (unresolved rows included with a blank difference).";

  return (
    <div className="run-view">
      <div className="run-top">
        <div className="run-top__left">
          <button type="button" className="run-back" onClick={onBack}>
            &lsaquo; New run
          </button>
          <h1 className="run-title">Reconciliation</h1>
          <div className="run-files">
            {detail.invoice_filename}
            {detail.invoice_filename && detail.grn_filename && " · "}
            {detail.grn_filename}
          </div>
          <div className="run-header__meta">
            {completed && report ? <>Processing complete · {!report.pair_check.valid
              ? "Document pair requires attention"
              : report.summary.needs_review > 0 ? `Awaiting review (${report.summary.needs_review})` : "Review complete"}</>
              : detail.status === "failed" ? "Processing failed" : "Processing"}
          </div>
        </div>
        <div className="run-top__right">
          <button
            type="button"
            className="run-export"
            disabled={exportDisabled}
            title={exportTitle}
            onClick={onExport}
          >
            {exporting ? "Exporting…" : report && (!report.pair_check.valid || report.summary.needs_review > 0) ? "Export draft CSV" : "Export CSV"}
          </button>
        </div>
        {exportError && (
          <div className="inline-error run-header__error" role="alert">
            {exportError}
          </div>
        )}
      </div>

      {!completed && <RunTracker detail={detail} />}

      {completed && report && (
        <>
          <div className="workspace">
            <ResultsTable report={report} selectedRowId={selectedRow?.id ?? null} onSelect={(row) => { onSelectRow(row); setInspectorOpen(true); }} />
            <div className={`inspector-shell ${inspectorOpen ? "inspector-shell--open" : ""}`}>
            <button className="inspector-close" type="button" onClick={() => setInspectorOpen(false)}>Close inspector</button>
            <EvidencePanel
              detail={detail}
              row={selectedRow}
              reviewBusy={reviewBusy}
              reviewError={reviewError}
              reviewNotice={reviewNotice}
              onReview={onReview}
              onClearReviewFeedback={onClearReviewFeedback}
            />
            </div>
          </div>

          <details className="technical-details"><summary>Technical details</summary>
            <PairCheckBanner detail={detail} />
            <RunMetaStrip detail={detail} health={health} />
            <RunTracker detail={detail} />
            <AuditTrail detail={detail} />
          </details>
        </>
      )}
    </div>
  );
}
