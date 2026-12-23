import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  computedRow,
  decisionLabel,
  formatNumber,
  formatPercent,
  formatQty,
  formatSignedDifference,
  sourceLabel,
  visibleGrnLine,
} from "../format";
import type {
  DocumentOut,
  Evidence,
  Issue,
  ReviewRequest,
  RowOut,
  RunDetail,
} from "../types";
import {
  AlertIcon,
  CheckIcon,
  ChevronDownIcon,
  CloseIcon,
  FileTextIcon,
  MinusIcon,
  SparkIcon,
} from "./Icons";
import { StatusChip } from "./StatusChip";

interface Props {
  detail: RunDetail;
  row: RowOut | null;
  reviewBusy: boolean;
  reviewError: string | null;
  reviewNotice: string | null;
  onReview: (rowId: string, payload: ReviewRequest) => void;
  onClearReviewFeedback: () => void;
}

function mergeIssues(issues: Issue[], reasons: Issue[]): Issue[] {
  const seen = new Set<string>();
  const merged: Issue[] = [];
  for (const issue of [...issues, ...reasons]) {
    if (seen.has(issue.code)) continue;
    seen.add(issue.code);
    merged.push(issue);
  }
  return merged;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function findRanges(text: string, quotes: string[]): Array<[number, number]> {
  const ranges: Array<[number, number]> = [];
  for (const raw of quotes) {
    const quote = raw.trim();
    if (!quote) continue;
    let start = text.indexOf(quote);
    let end = start + quote.length;
    if (start < 0) {
      const pattern = new RegExp(escapeRegExp(quote).replace(/\s+/g, "\\s+"));
      const match = pattern.exec(text);
      if (match) {
        start = match.index;
        end = match.index + match[0].length;
      }
    }
    if (start >= 0) {
      const duplicate = ranges.some(([s, e]) => start >= s && end <= e);
      if (!duplicate) ranges.push([start, end]);
    }
  }
  ranges.sort((a, b) => a[0] - b[0]);
  const merged: Array<[number, number]> = [];
  for (const range of ranges) {
    const previous = merged[merged.length - 1];
    if (previous && range[0] <= previous[1]) {
      previous[1] = Math.max(previous[1], range[1]);
    } else {
      merged.push([...range] as [number, number]);
    }
  }
  return merged;
}

function HighlightedText({ text, quotes }: { text: string; quotes: string[] }) {
  const ranges = findRanges(text, quotes);
  if (ranges.length === 0) return <>{text}</>;
  const parts: ReactNode[] = [];
  let cursor = 0;
  ranges.forEach(([start, end], index) => {
    if (start > cursor) parts.push(text.slice(cursor, start));
    parts.push(
      <mark key={`${start}-${index}`} className="evidence-mark">
        {text.slice(start, end)}
      </mark>,
    );
    cursor = end;
  });
  if (cursor < text.length) parts.push(text.slice(cursor));
  return <>{parts}</>;
}

function DocumentColumn({
  role,
  doc,
  evidence,
}: {
  role: "invoice" | "grn";
  doc: DocumentOut | null;
  evidence: Evidence[];
}) {
  const title = role === "invoice" ? "Invoice excerpt" : "GRN excerpt";
  const docEvidence = evidence.filter((item) => item.role === role);
  const byPage = new Map<number, Evidence[]>();
  for (const item of docEvidence) {
    const page = item.page ?? 1;
    const list = byPage.get(page) ?? [];
    list.push(item);
    byPage.set(page, list);
  }
  const pages = [...byPage.entries()].sort((a, b) => a[0] - b[0]);

  return (
    <div className={`doc-pane doc-pane--${role}`}>
      <div className="doc-pane__head">
        <span className={`doc-badge doc-badge--${role}`}>
          <FileTextIcon size={14} />
          {title}
        </span>
        {doc && <span className="doc-pane__file" title={doc.filename}>{doc.filename}</span>}
      </div>
      {pages.length === 0 && (
        <div className="doc-pane__empty">No cited page excerpt for this line.</div>
      )}
      {pages.map(([page, items]) => {
        const pageText = doc?.pages[page - 1] ?? "";
        const quotes = items.map((item) => item.quote);
        const labels = items.map((item) => item.label).filter(Boolean);
        return (
          <div key={page} className="doc-excerpt">
            <div className="doc-excerpt__meta">
              <span className="page-pill">Page {page}</span>
              <span className="doc-excerpt__labels">
                {[...new Set(labels)].join(" · ")}
              </span>
            </div>
            {pageText ? (
              <pre className="page-text" tabIndex={0} aria-label={`${title}, page ${page} text`}>
                <HighlightedText text={pageText} quotes={quotes} />
              </pre>
            ) : (
              <div className="doc-excerpt__quote">
                <mark className="evidence-mark">{quotes.join(" · ")}</mark>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function CatalogueEvidence({ evidence }: { evidence: Evidence[] }) {
  const catEvidence = evidence.filter((item) => item.role === "catalogue" || item.source_type === "catalogue");
  if (catEvidence.length === 0) return null;
  return (
    <div className="catalogue-evidence">
      <div className="subheading">Catalogue evidence</div>
      {catEvidence.map((item) => (
        <div key={item.id} className="catalogue-card">
          <div className="catalogue-card__head">
            <span className="chip chip--catalogue">Catalogue fact</span>
            <span className="mono muted">{item.catalogue_fact_id ?? item.id}</span>
          </div>
          <div className="catalogue-card__quote mono">{item.quote}</div>
          {item.note && <div className="catalogue-card__note">{item.note}</div>}
        </div>
      ))}
    </div>
  );
}

function ConversionView({ row }: { row: RowOut }) {
  const conversion = row.conversion;
  if (!conversion) {
    return <p className="muted small">No unit conversion was required for this row.</p>;
  }
  return (
    <div className="conversion">
      <div className="conversion__head">
        <span className={`chip chip--conversion-${conversion.kind}`}>
          {conversion.kind === "same_unit"
            ? "Same unit"
            : conversion.kind === "converted"
              ? "Converted to base unit"
              : "Conversion unresolved"}
        </span>
        {conversion.base_label && (
          <span className="mono muted">base unit: {conversion.base_label}</span>
        )}
      </div>
      {conversion.description && <p className="conversion__desc">{conversion.description}</p>}
      {(conversion.invoice_factor_to_base != null || conversion.grn_factor_to_base != null) && (
        <div className="factor-row mono">
          {conversion.invoice_factor_to_base != null && (
            <span>invoice factor ×{formatNumber(conversion.invoice_factor_to_base)}</span>
          )}
          {conversion.grn_factor_to_base != null && (
            <span>GRN factor ×{formatNumber(conversion.grn_factor_to_base)}</span>
          )}
          {conversion.pack_fact_id && <span>fact {conversion.pack_fact_id}</span>}
        </div>
      )}
      {conversion.issues.length > 0 && (
        <ul className="issue-list issue-list--conversion">
          {conversion.issues.map((issue) => (
            <li key={issue.code}>
              <AlertIcon size={14} />
              <span>{issue.message}</span>
            </li>
          ))}
        </ul>
      )}
      {conversion.kind === "unresolved" && (
        <p className="conversion__note">
          No shortage is computed for this row. Confirm a pairing above with an explicit pack fact, or
          reject it.
        </p>
      )}
    </div>
  );
}

function AgentTrace({ row }: { row: RowOut }) {
  const trace = row.investigation_trace;
  if (trace.length === 0) return null;
  return (
    <details className="trace">
      <summary>
        <span className="trace__summary">
          <SparkIcon size={15} />
          Agent investigation trace
          <span className="count-pill">{trace.length} step{trace.length === 1 ? "" : "s"}</span>
        </span>
        <ChevronDownIcon size={16} />
      </summary>
      <ol className="trace__list">
        {trace.map((step) => (
          <li key={`${step.turn}-${step.action}`} className="trace-step">
            <div className="trace-step__head">
              <span className="trace-step__turn">Turn {step.turn}</span>
              <span className="chip chip--tool">{step.action}</span>
              {step.cloud && <span className="chip chip--cloud">Cloud API</span>}
              {step.provider && step.model && (
                <span className="mono muted small">
                  {step.provider} · {step.model}
                </span>
              )}
            </div>
            <div className="trace-step__block">
              <div className="trace-step__label">Tool input</div>
              <pre className="code-block">{JSON.stringify(step.input, null, 2)}</pre>
            </div>
            {step.observation && (
              <div className="trace-step__block">
                <div className="trace-step__label">Observation</div>
                <pre className="code-block">{step.observation}</pre>
              </div>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}

function ReviewBox({
  row,
  pairValid,
  editing,
  onToggleEdit,
  reviewBusy,
  reviewError,
  reviewNotice,
  onReview,
  onClearFeedback,
}: {
  row: RowOut;
  pairValid: boolean;
  editing: boolean;
  onToggleEdit: () => void;
  reviewBusy: boolean;
  reviewError: string | null;
  reviewNotice: string | null;
  onReview: (rowId: string, payload: ReviewRequest) => void;
  onClearFeedback: () => void;
}) {
  if (!pairValid) {
    return (
      <div className="review-box review-box--locked">
        <div className="review-box__title">
          <AlertIcon size={15} />
          Row-level review is locked
        </div>
        <p className="small">
          This document pair failed reference validation, so row decisions are disabled. Start a new
          run with matching documents.
        </p>
      </div>
    );
  }

  const confirmAvailable = row.can_confirm && row.decision_state === "pending" && row.grn_line != null;

  return (
    <div className="review-box">
      <div className="review-box__head">
        <div className="review-box__title">Reviewer decision</div>
        <span className="review-box__state">{decisionLabel(row.decision_state)}</span>
      </div>
      {row.status === "Needs review" && (
        <p className="review-box__hint">
          {row.can_confirm
            ? "The agent proposed a match and conversion. Confirm applies it; Edit or Reject overrides it."
            : "This row needs a human decision. Choose a GRN pairing with Edit or reject the row."}
        </p>
      )}
      {computedRow(row) && (
        <p className="review-box__hint">
          Computed automatically. Confirm is reserved for pending proposals; Edit or Reject overrides
          this result.
        </p>
      )}
      <div className="review-actions">
        <button
          type="button"
          className="btn btn--primary btn--sm"
          disabled={!confirmAvailable || reviewBusy}
          title={
            confirmAvailable
              ? "Confirm the proposed match and cited conversion"
              : "Confirm is only available for a pending, valid proposal"
          }
          onClick={() => {
            onClearFeedback();
            onReview(row.id, { action: "confirm" });
          }}
        >
          <CheckIcon size={15} />
          Confirm
        </button>
        <button
          type="button"
          className="btn btn--secondary btn--sm"
          aria-expanded={editing}
          disabled={reviewBusy}
          onClick={() => {
            onClearFeedback();
            onToggleEdit();
          }}
        >
          <FileTextIcon size={15} />
          {editing ? "Close edit" : "Edit"}
        </button>
        <button
          type="button"
          className="btn btn--danger-ghost btn--sm"
          disabled={reviewBusy || row.decision_state === "rejected"}
          onClick={() => {
            onClearFeedback();
            onReview(row.id, { action: "reject" });
          }}
        >
          <CloseIcon size={15} />
          Reject
        </button>
      </div>

      {reviewNotice && (
        <div className="inline-notice" role="status">
          <CheckIcon size={15} />
          {reviewNotice}
        </div>
      )}
      {reviewError && (
        <div className="inline-error" role="alert">
          {reviewError}
        </div>
      )}
    </div>
  );
}

// Edit form is separated so it has access to the full report lines and facts.
function EditForm({
  row,
  detail,
  reviewBusy,
  onReview,
  onClearFeedback,
  onDone,
}: {
  row: RowOut;
  detail: RunDetail;
  reviewBusy: boolean;
  onReview: (rowId: string, payload: ReviewRequest) => void;
  onClearFeedback: () => void;
  onDone: () => void;
}) {
  const report = detail.report;
  const [targetGrnId, setTargetGrnId] = useState<string>(row.grn_line_id ?? "");
  const [packFactId, setPackFactId] = useState<string>(row.pack_fact_id ?? "");

  useEffect(() => {
    setTargetGrnId(row.grn_line_id ?? "");
    setPackFactId(row.pack_fact_id ?? "");
  }, [row.id, row.grn_line_id, row.pack_fact_id]);

  if (!report) return null;

  const claimedBy = new Map<string, number>();
  for (const other of report.rows) {
    if (other.id === row.id) continue;
    if (other.decision_state === "rejected") continue;
    if (other.grn_line_id) claimedBy.set(other.grn_line_id, other.invoice_line.index);
  }

  function submit() {
    if (!targetGrnId) return;
    onClearFeedback();
    onReview(row.id, {
      action: "edit",
      grn_line_id: targetGrnId,
      pack_fact_id: packFactId || null,
    });
    onDone();
  }

  return (
    <div className="edit-form">
      <div className="field">
        <label className="field-label" htmlFor={`edit-grn-${row.id}`}>
          Pair with GRN line
        </label>
        <div className="select-wrap">
          <select
            id={`edit-grn-${row.id}`}
            className="select"
            value={targetGrnId}
            onChange={(event) => setTargetGrnId(event.target.value)}
            disabled={reviewBusy}
          >
            <option value="">Select a GRN line…</option>
            {report.grn_lines.map((line) => {
              const claimed = claimedBy.get(line.id);
              const suffix = claimed != null ? ` — paired with invoice line ${claimed}` : "";
              return (
                <option key={line.id} value={line.id} disabled={claimed != null}>
                  GRN #{line.index} · {line.product_name ?? "Unnamed"} ·{" "}
                  {formatQty(line.effective_quantity ?? line.quantity, line.unit)}
                  {suffix}
                </option>
              );
            })}
          </select>
          <ChevronDownIcon size={16} className="select-wrap__icon" />
        </div>
      </div>
      <div className="field">
        <label className="field-label" htmlFor={`edit-fact-${row.id}`}>
          Catalogue pack fact <span className="muted">(optional, must be explicit)</span>
        </label>
        <div className="select-wrap">
          <select
            id={`edit-fact-${row.id}`}
            className="select"
            value={packFactId}
            onChange={(event) => setPackFactId(event.target.value)}
            disabled={reviewBusy}
          >
            <option value="">No catalogue pack fact (document evidence only)</option>
            {report.catalogue_pack_facts.map((fact) => (
              <option key={fact.id} value={fact.id}>
                1 {fact.pack_unit} = {formatNumber(fact.pack_size)} {fact.base_unit} ·{" "}
                {fact.product_name}
              </option>
            ))}
          </select>
          <ChevronDownIcon size={16} className="select-wrap__icon" />
        </div>
        <p className="field-hint">
          Pack facts are never inferred. Only catalogue {report.catalogue_version ?? "facts"} or an
          explicit line statement can justify a conversion.
        </p>
      </div>
      <div className="edit-form__actions">
        <button
          type="button"
          className="btn btn--primary btn--sm"
          disabled={!targetGrnId || reviewBusy}
          onClick={submit}
        >
          {reviewBusy ? "Applying…" : "Apply edit"}
        </button>
        <button
          type="button"
          className="btn btn--secondary btn--sm"
          disabled={reviewBusy}
          onClick={onDone}
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

function EmptyPanel() {
  return (
    <aside className="evidence-panel card" aria-label="Evidence panel">
      <div className="card__body evidence-empty">
        <div className="evidence-empty__icon">
          <FileTextIcon size={24} />
        </div>
        <h2 className="section-title">Evidence &amp; review</h2>
        <p className="section-subtitle">
          Select an invoice line in the report to see its page excerpts, conversion evidence, issues
          and reviewer actions.
        </p>
      </div>
    </aside>
  );
}

export function EvidencePanel({
  detail,
  row,
  reviewBusy,
  reviewError,
  reviewNotice,
  onReview,
  onClearReviewFeedback,
}: Props) {
  const [editing, setEditing] = useState(false);
  useEffect(() => {
    setEditing(false);
  }, [row?.id, row?.decision_state]);

  const invoiceDoc = useMemo(
    () => detail.documents.find((doc) => doc.role === "invoice") ?? null,
    [detail.documents],
  );
  const grnDoc = useMemo(
    () => detail.documents.find((doc) => doc.role === "grn") ?? null,
    [detail.documents],
  );

  if (!row || !detail.report) return <EmptyPanel />;

  const grnLine = visibleGrnLine(row);
  const issues = mergeIssues(row.issues, row.review_reasons);
  const computed = computedRow(row);
  const pairValid = detail.report.pair_check.valid;
  const evidence = row.evidence;

  return (
    <aside className="evidence-panel card" aria-label="Evidence panel">
      <div className="evidence-panel__sticky">
        <div className="evidence-head">
          <div className="evidence-head__top">
            <span className="eyebrow">Invoice line {row.invoice_line.index}</span>
            <StatusChip status={row.status} />
          </div>
          <h2 className="evidence-head__title">
            {row.invoice_line.product_name ?? "Unnamed invoice line"}
          </h2>
          <div className="evidence-head__meta mono">
            {row.invoice_line.sku ? <span>SKU {row.invoice_line.sku}</span> : <span>No SKU printed</span>}
            <span>·</span>
            <span>{sourceLabel(row.source)}</span>
            {row.confidence != null && (
              <>
                <span>·</span>
                <span>model confidence {formatPercent(row.confidence)}</span>
              </>
            )}
          </div>
          <p className="evidence-head__phrase">{row.status_phrase.detail}</p>
        </div>
      </div>

      <div className="evidence-panel__body">
        <ReviewBox
          row={row}
          pairValid={pairValid}
          editing={editing}
          onToggleEdit={() => setEditing((value) => !value)}
          reviewBusy={reviewBusy}
          reviewError={reviewError}
          reviewNotice={reviewNotice}
          onReview={onReview}
          onClearFeedback={onClearReviewFeedback}
        />
        {pairValid && editing && (
          <div className="evidence-edit">
            <EditForm
              row={row}
              detail={detail}
              reviewBusy={reviewBusy}
              onReview={onReview}
              onClearFeedback={onClearReviewFeedback}
              onDone={() => setEditing(false)}
            />
          </div>
        )}

        {/* Quantity breakdown */}
        <section className="evidence-section" aria-labelledby="quantity-heading">
          <h3 id="quantity-heading" className="subheading">
            Quantity calculation
          </h3>
          <div className="qty-grid">
            <div className="qty-card">
              <div className="qty-card__label">Invoiced</div>
              <div className="qty-card__value mono">
                {formatQty(row.invoice_line.quantity, row.invoice_line.unit)}
              </div>
              {row.invoiced_base != null && (
                <div className="qty-card__sub mono">
                  = {formatNumber(row.invoiced_base)} {row.base_label ?? "base"}
                </div>
              )}
            </div>
            <div className="qty-card">
              <div
                className="qty-card__label"
                title={grnLine ? `GRN line ${grnLine.index}` : undefined}
              >
                {grnLine ? `GRN received #${grnLine.index}` : "GRN received"}
              </div>
              {grnLine ? (
                <>
                  <div className="qty-card__value mono">
                    {formatQty(grnLine.effective_quantity, grnLine.unit)}
                  </div>
                  {row.received_base != null && (
                    <div className="qty-card__sub mono">
                      = {formatNumber(row.received_base)} {row.base_label ?? "base"}
                    </div>
                  )}
                </>
              ) : (
                <div className="qty-card__value qty-card__value--muted">Not paired</div>
              )}
            </div>
            <div className={`qty-card qty-card--result ${computed ? (row.status === "Short" ? "qty-card--short" : row.status === "Over-received" ? "qty-card--over" : "qty-card--ok") : "qty-card--review"}`}>
              <div className="qty-card__label">
                {computed && row.difference != null && row.difference < 0
                  ? "Shortage"
                  : computed && row.difference != null && row.difference > 0
                    ? "Over-received by"
                    : "Difference"}
              </div>
              {computed && row.difference != null ? (
                <div className="qty-card__value mono">
                  {formatSignedDifference(row.difference, row.base_label)}
                </div>
              ) : (
                <div className="qty-card__value qty-card__value--muted">No difference yet</div>
              )}
              {!computed && <div className="qty-card__sub">Resolve the review item first</div>}
            </div>
          </div>
          {grnLine && (grnLine.accepted_quantity != null || grnLine.rejected_quantity != null) && (
            <p className="fine-print">
              GRN breakdown for line #{grnLine.index}: received{" "}
              {formatQty(grnLine.quantity, grnLine.unit)}
              {grnLine.accepted_quantity != null &&
                ` · accepted ${formatNumber(grnLine.accepted_quantity)}`}
              {grnLine.rejected_quantity != null &&
                ` · rejected ${formatNumber(grnLine.rejected_quantity)}`}.
              Reconciliation uses the accepted quantity when present, otherwise the received quantity.
            </p>
          )}
          {grnLine?.quantity_source === "source_quote" && (
            <p className="fine-print">
              GRN quantities were parsed deterministically from the complete quoted row.
              {(grnLine.quote_corrections?.length ?? 0) > 0 && (
                <>
                  {" "}
                  Model values corrected:{" "}
                  {grnLine.quote_corrections
                    ?.map((correction) => {
                      const labels = {
                        quantity: "received",
                        accepted_quantity: "accepted",
                        rejected_quantity: "rejected",
                      } as const;
                      const before = correction.model_value == null ? "blank" : formatNumber(correction.model_value);
                      const after = correction.quote_value == null ? "blank" : formatNumber(correction.quote_value);
                      return `${labels[correction.field]}: ${before} → ${after}`;
                    })
                    .join(" · ")}
                </>
              )}
            </p>
          )}
        </section>

        {/* Conversion */}
        <section className="evidence-section" aria-labelledby="conversion-heading">
          <h3 id="conversion-heading" className="subheading">
            Unit conversion
          </h3>
          <ConversionView row={row} />
        </section>

        {/* Evidence excerpts */}
        <section className="evidence-section" aria-labelledby="excerpts-heading">
          <h3 id="excerpts-heading" className="subheading">
            Source evidence
          </h3>
          <div className="doc-panes">
            <DocumentColumn
              role="invoice"
              doc={invoiceDoc}
              evidence={evidence}
            />
            <DocumentColumn role="grn" doc={grnDoc} evidence={evidence.filter((item) => item.role !== "catalogue" && item.source_type !== "catalogue")} />
          </div>
          <CatalogueEvidence evidence={evidence} />
          {evidence.length === 0 && (
            <p className="muted small">No cited evidence is attached to this row.</p>
          )}
        </section>

        {/* Issues & rationale */}
        {(issues.length > 0 || row.rationale) && (
          <section className="evidence-section" aria-labelledby="issues-heading">
            <h3 id="issues-heading" className="subheading">
              Why this result
            </h3>
            {issues.length > 0 && (
              <ul className="issue-list">
                {issues.map((issue) => (
                  <li key={issue.code}>
                    <AlertIcon size={14} />
                    <span>{issue.message}</span>
                  </li>
                ))}
              </ul>
            )}
            {row.rationale && <p className="rationale">{row.rationale}</p>}
            <div className="decision-meta">
              <span>Decision: {decisionLabel(row.decision_state)}</span>
              <span>Pairing: {row.pairing_state}</span>
              {row.pack_fact_id && <span className="mono">Fact: {row.pack_fact_id}</span>}
            </div>
          </section>
        )}

        <AgentTrace row={row} />

        {row.decision_state === "rejected" && (
          <div className="inline-notice inline-notice--muted">
            <MinusIcon size={15} />
            Rejected by reviewer. The row stays in Needs review with no numeric difference.
          </div>
        )}
      </div>
    </aside>
  );
}
