import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  computedRow,
  decisionLabel,
  formatNumber,
  formatQty,
  formatSignedDifference,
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
  onReview: (rowId: string, payload: ReviewRequest) => Promise<boolean>;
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
            <div className="doc-excerpt__quote">
              <HighlightedText text={quotes.join("\n")} quotes={quotes} />
            </div>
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
  onReview: (rowId: string, payload: ReviewRequest) => Promise<boolean>;
  onClearFeedback: () => void;
}) {
  if (!pairValid) {
    return (
      <div className="review-locked" role="note">
        <AlertIcon size={16} />
        <div>
          <strong>Row-level review is locked</strong>
          <p>
            This document pair failed reference validation, so row decisions are disabled. Start a
            new run with matching documents.
          </p>
        </div>
      </div>
    );
  }

  const confirmAvailable = row.can_confirm && row.decision_state === "pending" && row.grn_line != null;

  return (
    <div className="review-box">
      <div className="review-actions">
        {confirmAvailable && (
          <button
            type="button"
            className="action-btn action-btn--approve"
            disabled={reviewBusy}
            title="Confirm the proposed match and cited conversion"
            onClick={() => {
              onClearFeedback();
              void onReview(row.id, { action: "confirm" });
            }}
          >
            Approve proposed match
          </button>
        )}
        <button
          type="button"
          className="action-btn action-btn--review"
          aria-expanded={editing}
          disabled={reviewBusy}
          onClick={() => {
            onClearFeedback();
            onToggleEdit();
          }}
        >
          {editing ? "Close review" : "Review / correct"}
        </button>
        <button
          type="button"
          className="action-btn action-btn--reject"
          disabled={reviewBusy || row.decision_state === "rejected"}
          onClick={() => {
            onClearFeedback();
            void onReview(row.id, { action: "reject" });
          }}
        >
          {row.pairing_state === "proposed" ? "Reject proposed match" : "Reject pairing"}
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
  reviewError,
  onReview,
  onClearFeedback,
  onDone,
}: {
  row: RowOut;
  detail: RunDetail;
  reviewBusy: boolean;
  reviewError: string | null;
  onReview: (rowId: string, payload: ReviewRequest) => Promise<boolean>;
  onClearFeedback: () => void;
  onDone: () => void;
}) {
  const report = detail.report;
  const [targetGrnId, setTargetGrnId] = useState<string>(row.grn_line_id ?? "");
  const [packFactId, setPackFactId] = useState<string>(row.pack_fact_id ?? "");
  const [manualEnabled, setManualEnabled] = useState(false);
  const [manualValue, setManualValue] = useState("");
  const [manualReason, setManualReason] = useState("");
  const [manualPackEnabled, setManualPackEnabled] = useState(false);
  const [manualPackSize, setManualPackSize] = useState("");
  const [manualPackBaseUnit, setManualPackBaseUnit] = useState("");
  const [manualPackReason, setManualPackReason] = useState("");

  useEffect(() => {
    setTargetGrnId(row.grn_line_id ?? "");
    setPackFactId(row.pack_fact_id ?? "");
    setManualEnabled(Boolean(row.manual_quantity));
    setManualValue(row.manual_quantity ? String(row.manual_quantity.quantity) : "");
    setManualReason(row.manual_quantity?.reason ?? "");
    setManualPackEnabled(false);
    setManualPackSize("");
    setManualPackBaseUnit("");
    setManualPackReason("");
  }, [row.id, row.grn_line_id, row.pack_fact_id, row.manual_quantity]);

  if (!report) return null;

  const claimedBy = new Map<string, number>();
  for (const other of report.rows) {
    if (other.id === row.id) continue;
    if (other.decision_state === "rejected") continue;
    if (other.grn_line_id) claimedBy.set(other.grn_line_id, other.invoice_line.index);
  }
  const normalizeName = (value: string | null | undefined) => (value ?? "").normalize("NFKC").toLowerCase()
    .replaceAll("&", " and ").replace(/[^a-z0-9]+/g, " ")
    .replace(/([a-z])([0-9])/g, "$1 $2").replace(/([0-9])([a-z])/g, "$1 $2").trim().replace(/\s+/g, " ");
  const normalizeId = (value: string | null | undefined) => (value ?? "").normalize("NFKC").toLowerCase().replace(/[^a-z0-9]+/g, "");
  const selectedLine = report.grn_lines.find((line) => line.id === targetGrnId);
  const unitsDiffer =
    Boolean(row.invoice_line.unit && selectedLine?.unit) &&
    row.invoice_line.unit!.toLowerCase() !== selectedLine!.unit!.toLowerCase();
  const packUnit =
    selectedLine?.unit?.match(/carton|ctn|box|case|pack|crate/i)?.[0] ??
    row.invoice_line.unit?.match(/carton|ctn|box|case|pack|crate/i)?.[0] ??
    "pack";
  const relevantFacts = report.catalogue_pack_facts.filter((fact) =>
    [row.invoice_line, selectedLine].some((line) => line && (
      (normalizeName(fact.product_name) && normalizeName(fact.product_name) === normalizeName(line.product_name)) ||
      (normalizeId(fact.sku) && normalizeId(fact.sku) === normalizeId(line.sku))
    )));

  async function submit() {
    const manualUnit = report?.grn_lines.find((line) => line.id === targetGrnId)?.unit ?? row.invoice_line.unit;
    if ((!targetGrnId && !manualEnabled) || (manualEnabled && (!manualUnit || !manualValue.trim() || !manualReason.trim() || !Number.isFinite(Number(manualValue)) || Number(manualValue) < 0))) return;
    onClearFeedback();
    const saved = await onReview(row.id, {
      action: "edit",
      grn_line_id: targetGrnId || null,
      pack_fact_id: packFactId || null,
      manual_quantity: manualEnabled ? { quantity: Number(manualValue), unit: manualUnit!, reason: manualReason.trim() } : null,
      manual_pack_conversion: manualPackEnabled
        ? {
            pack_size: Number(manualPackSize),
            pack_base_unit: manualPackBaseUnit.trim(),
            reason: manualPackReason.trim(),
          }
        : null,
    });
    if (saved) onDone();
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
            onChange={(event) => {
              setTargetGrnId(event.target.value);
              setPackFactId("");
              setManualPackEnabled(false);
              setManualPackSize("");
              setManualPackBaseUnit("");
              setManualPackReason("");
            }}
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
      {unitsDiffer && (
        <div className="field">
          <label>
            <input
              type="checkbox"
              checked={manualPackEnabled}
              onChange={(event) => setManualPackEnabled(event.target.checked)}
              disabled={reviewBusy}
            />{" "}
            Add a conversion for this product
          </label>
          <p className="field-hint">
            For example, enter <strong>1 {packUnit} = 12 pcs</strong>. This explicit reviewer
            conversion applies to this comparison and is saved in the audit log.
          </p>
          {manualPackEnabled && (
            <>
              <label className="field-label" htmlFor={`manual-pack-size-${row.id}`}>
                1 {packUnit} equals
              </label>
              <input
                id={`manual-pack-size-${row.id}`}
                className="input"
                type="number"
                min="0"
                step="any"
                value={manualPackSize}
                onChange={(event) => setManualPackSize(event.target.value)}
                disabled={reviewBusy}
                placeholder="e.g. 12"
              />
              <label className="field-label" htmlFor={`manual-pack-base-${row.id}`}>
                Base unit
              </label>
              <input
                id={`manual-pack-base-${row.id}`}
                className="input"
                type="text"
                value={manualPackBaseUnit}
                onChange={(event) => setManualPackBaseUnit(event.target.value)}
                disabled={reviewBusy}
                placeholder="pcs"
              />
              <label className="field-label" htmlFor={`manual-pack-reason-${row.id}`}>
                Why is this conversion valid?
              </label>
              <input
                id={`manual-pack-reason-${row.id}`}
                className="input"
                type="text"
                maxLength={1000}
                value={manualPackReason}
                onChange={(event) => setManualPackReason(event.target.value)}
                disabled={reviewBusy}
                placeholder="Confirmed with supplier packaging"
              />
            </>
          )}
        </div>
      )}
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
            {relevantFacts.map((fact) => (
              <option key={fact.id} value={fact.id}>
                1 {fact.pack_unit} = {formatNumber(fact.pack_size)} {fact.base_unit} ·{" "}
                {fact.product_name}
              </option>
            ))}
          </select>
          <ChevronDownIcon size={16} className="select-wrap__icon" />
        </div>
        {reviewError?.startsWith("Pack fact") && <p className="inline-error" role="alert">{reviewError}</p>}
        <p className="field-hint">
          Pack facts are never inferred. Only catalogue {report.catalogue_version ?? "facts"} or an
          explicit line statement can justify a conversion.
        </p>
      </div>
      <div className="field">
        <label>
          <input type="checkbox" checked={manualEnabled} onChange={(event) => setManualEnabled(event.target.checked)} disabled={reviewBusy} />
          {" "}Use manual received quantity
        </label>
        <p className="field-hint">This replaces the quantity used for reconciliation, including any accepted quantity, but does not change the printed values. Leave the GRN line unselected if the item was not on the receipt. A reason is required and saved in the review log.</p>
        {manualEnabled && (
          <>
            <p className="field-hint">Extracted: {formatQty(selectedLine?.effective_quantity ?? null, selectedLine?.unit ?? row.invoice_line.unit)} · Final: {manualValue || "—"} {selectedLine?.unit ?? row.invoice_line.unit}</p>
            <label className="field-label" htmlFor={`manual-qty-${row.id}`}>Manual quantity ({report.grn_lines.find((line) => line.id === targetGrnId)?.unit ?? row.invoice_line.unit ?? "unit unavailable"})</label>
            <input id={`manual-qty-${row.id}`} className="input" type="number" min="0" step="any" value={manualValue} onChange={(event) => setManualValue(event.target.value)} disabled={reviewBusy} />
            <label className="field-label" htmlFor={`manual-reason-${row.id}`}>Reason</label>
            <input id={`manual-reason-${row.id}`} className="input" type="text" maxLength={1000} value={manualReason} onChange={(event) => setManualReason(event.target.value)} disabled={reviewBusy} />
          </>
        )}
      </div>
      <div className="edit-form__actions">
        <button
          type="button"
          className="btn btn--primary btn--sm"
          disabled={
            reviewBusy ||
            (!targetGrnId && !manualEnabled) ||
            (manualEnabled &&
              (!manualValue.trim() ||
                !manualReason.trim() ||
                !Number.isFinite(Number(manualValue)) ||
                Number(manualValue) < 0)) ||
            (manualPackEnabled &&
              (!manualPackSize.trim() ||
                !manualPackBaseUnit.trim() ||
                !manualPackReason.trim() ||
                !Number.isFinite(Number(manualPackSize)) ||
                Number(manualPackSize) <= 0))
          }
          onClick={() => void submit()}
        >
          {reviewBusy ? "Saving…" : "Save correction"}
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
    <aside className="evidence-panel evidence-panel--empty" aria-label="Evidence panel">
      <div className="evidence-empty">
        <div className="evidence-empty__icon" aria-hidden="true">
          <FileTextIcon size={24} />
        </div>
        <h2 className="section-title">Select a line</h2>
        <p className="section-subtitle">
          Choose an invoice line to see its quantities, evidence excerpts and review actions.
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
  const diffKnown = computed && row.difference != null;
  const pairValid = detail.report.pair_check.valid;
  const evidence = row.evidence;

  const receivedValue = row.manual_quantity
    ? formatQty(row.manual_quantity.quantity, row.manual_quantity.unit)
    : grnLine
      ? formatQty(grnLine.effective_quantity, grnLine.unit)
      : "—";

  const receivedNotes: string[] = [];
  if (grnLine) {
    if (row.manual_quantity) {
      receivedNotes.push(`extracted ${formatQty(grnLine.effective_quantity, grnLine.unit)}`);
    }
    if (grnLine.accepted_quantity != null || grnLine.rejected_quantity != null) {
      const parts = [`received ${formatQty(grnLine.quantity, grnLine.unit)}`];
      if (grnLine.accepted_quantity != null) {
        parts.push(`accepted ${formatNumber(grnLine.accepted_quantity)}`);
      }
      if (grnLine.rejected_quantity != null) {
        parts.push(`rejected ${formatNumber(grnLine.rejected_quantity)}`);
      }
      receivedNotes.push(parts.join(" · "));
    }
  } else if (row.manual_quantity) {
    receivedNotes.push("manual receipt; no GRN line");
  }

  const diffTone = diffKnown
    ? row.difference! < 0
      ? "inspector-diff--short"
      : row.difference! > 0
        ? "inspector-diff--over"
        : ""
    : "";

  return (
    <aside className="evidence-panel" aria-label="Evidence panel">
      <div className="evidence-panel__body">
        <div className="evidence-head">
          <div className="inspector-top">
            <StatusChip status={row.status} />
            {diffKnown && (
              <span className={`inspector-diff ${diffTone}`}>
                {formatSignedDifference(row.difference!, row.base_label)}
              </span>
            )}
          </div>
          <h2 className="evidence-head__title">
            {row.invoice_line.product_name ?? "Unnamed invoice line"}
          </h2>
          <p className="evidence-head__phrase">{row.status_phrase.detail}</p>
          {row.manual_quantity && (
            <p className="inspector-manual">
              <strong>Manual quantity:</strong>{" "}
              {formatQty(row.manual_quantity.quantity, row.manual_quantity.unit)} —{" "}
              {row.manual_quantity.reason}
            </p>
          )}
        </div>

        <div className="qty-pair">
          <div className="qty-tile qty-tile--invoice">
            <div className="qty-tile__label">Invoiced</div>
            <div className="qty-tile__value">
              {formatQty(row.invoice_line.quantity, row.invoice_line.unit)}
            </div>
          </div>
          <div className="qty-tile qty-tile--received">
            <div className="qty-tile__label">
              {grnLine ? `Received · GRN #${grnLine.index}` : "Received"}
            </div>
            <div className="qty-tile__value">{receivedValue}</div>
            {receivedNotes.length > 0 && (
              <div className="qty-tile__note">{receivedNotes.join(" · ")}</div>
            )}
          </div>
        </div>

        <div className="review-group">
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
                reviewError={reviewError}
                onReview={onReview}
                onClearFeedback={onClearReviewFeedback}
                onDone={() => setEditing(false)}
              />
            </div>
          )}
        </div>

        <div className="inspector-details">
          <details className="inspector-section">
            <summary>GRN breakdown</summary>
            <div className="inspector-section__body">
              {row.grn_line ? (
                <p>
                  <strong>GRN line #{row.grn_line.index}:</strong>{" "}
                  {row.grn_line.product_name ?? "Unnamed GRN line"}{" "}
                  <span className="muted">({row.pairing_state})</span>
                </p>
              ) : (
                <p>
                  {row.manual_quantity
                    ? "Manual receipt; no GRN line paired."
                    : "No GRN line paired with this invoice line."}
                </p>
              )}
              {grnLine && (grnLine.accepted_quantity != null || grnLine.rejected_quantity != null) && (
                <p>
                  GRN line #{grnLine.index}: received {formatQty(grnLine.quantity, grnLine.unit)}
                  {grnLine.accepted_quantity != null &&
                    ` · accepted ${formatNumber(grnLine.accepted_quantity)}`}
                  {grnLine.rejected_quantity != null &&
                    ` · rejected ${formatNumber(grnLine.rejected_quantity)}`}.
                  Reconciliation uses the accepted quantity when present, otherwise the received
                  quantity.
                </p>
              )}
              {row.manual_quantity && grnLine && (
                <p>
                  Extracted quantity was{" "}
                  {formatQty(grnLine.effective_quantity, grnLine.unit)}; final manual quantity is{" "}
                  {formatQty(row.manual_quantity.quantity, row.manual_quantity.unit)}.
                </p>
              )}
              {grnLine?.quantity_source === "source_quote" && (
                <p>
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
                          const before =
                            correction.model_value == null
                              ? "blank"
                              : formatNumber(correction.model_value);
                          const after =
                            correction.quote_value == null
                              ? "blank"
                              : formatNumber(correction.quote_value);
                          return `${labels[correction.field]}: ${before} → ${after}`;
                        })
                        .join(" · ")}
                    </>
                  )}
                </p>
              )}
              {row.invoiced_base != null && (
                <p className="muted">
                  Invoiced in base units: {formatNumber(row.invoiced_base)}{" "}
                  {row.base_label ?? "base"}
                </p>
              )}
            </div>
          </details>

          <details className="inspector-section">
            <summary>Source excerpts</summary>
            <div className="inspector-section__body">
              <div className="doc-panes">
                <DocumentColumn role="invoice" doc={invoiceDoc} evidence={evidence} />
                <DocumentColumn
                  role="grn"
                  doc={grnDoc}
                  evidence={evidence.filter(
                    (item) => item.role !== "catalogue" && item.source_type !== "catalogue",
                  )}
                />
              </div>
              <CatalogueEvidence evidence={evidence} />
              {evidence.length === 0 && (
                <p className="muted">No cited evidence is attached to this row.</p>
              )}
            </div>
          </details>

          <details className="inspector-section">
            <summary>Conversion details</summary>
            <div className="inspector-section__body">
              <ConversionView row={row} />
            </div>
          </details>

          {(issues.length > 0 || row.rationale) && (
            <details className="inspector-section">
              <summary>Reasoning and decision details</summary>
              <div className="inspector-section__body">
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
                  {row.pack_fact_id && <span>Fact: {row.pack_fact_id}</span>}
                </div>
              </div>
            </details>
          )}

          <AgentTrace row={row} />

          {row.decision_state === "rejected" && (
            <div className="inline-notice inline-notice--muted">
              <MinusIcon size={15} />
              Rejected by reviewer. The row stays in Needs review with no numeric difference.
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
