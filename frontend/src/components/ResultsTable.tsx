import { useMemo, useState } from "react";
import {
  formatNumber,
  formatQty,
  formatSignedDifference,
  statusOrder,
  visibleGrnLine,
} from "../format";
import type { Report, RowOut } from "../types";
import { FileTextIcon, SearchIcon, CloseIcon, MinusIcon } from "./Icons";
import { StatusChip } from "./StatusChip";
import { SummaryCards, type StatusFilter } from "./SummaryCards";

function differenceTone(row: RowOut, value: number): string {
  if (row.status === "Matched") return "diff diff--zero";
  if (value < 0) return "diff diff--short";
  if (value > 0) return "diff diff--over";
  return "diff";
}

function UnmatchedGrnTable({ report }: { report: Report }) {
  const [open, setOpen] = useState(false);
  const unmatched = report.unmatched_grn;
  return (
    <section className="unmatched card" aria-labelledby="unmatched-heading">
      <button
        type="button"
        className="unmatched__toggle"
        aria-expanded={open}
        aria-controls="unmatched-body"
        onClick={() => setOpen((value) => !value)}
      >
        <span className="unmatched__title">
          <MinusIcon size={16} />
          <span id="unmatched-heading">GRN lines not matched to the invoice</span>
          <span className="count-pill">{unmatched.length}</span>
        </span>
        <span className="unmatched__hint">{open ? "Hide" : "Show"}</span>
      </button>
      {open && (
        <div id="unmatched-body" className="unmatched__body">
          {unmatched.length === 0 ? (
            <p className="muted">Every valid GRN line is paired with an invoice line.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table data-table--compact">
                <thead>
                  <tr>
                    <th scope="col">GRN #</th>
                    <th scope="col">GRN product</th>
                    <th scope="col">SKU</th>
                    <th scope="col" className="num">
                      Received
                    </th>
                    <th scope="col">Why it is unpaired</th>
                  </tr>
                </thead>
                <tbody>
                  {unmatched.map(({ grn_line: line, reason }) => (
                    <tr key={line.id}>
                      <td className="mono">{line.index}</td>
                      <td>{line.product_name ?? "Unnamed GRN line"}</td>
                      <td className="mono muted">{line.sku ?? "—"}</td>
                      <td className="num mono">{formatQty(line.effective_quantity, line.unit)}</td>
                      <td className="muted">{reason ?? "No candidate invoice line met deterministic checks."}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export function ResultsTable({
  report,
  selectedRowId,
  onSelect,
}: {
  report: Report;
  selectedRowId: string | null;
  onSelect: (row: RowOut) => void;
}) {
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [query, setQuery] = useState("");

  const sortedRows = useMemo(
    () =>
      [...report.rows].sort(
        (a, b) =>
          statusOrder(a.status) - statusOrder(b.status) ||
          a.invoice_line.index - b.invoice_line.index,
      ),
    [report.rows],
  );

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return sortedRows.filter((row) => {
      if (filter !== "all" && row.status !== filter) return false;
      if (!needle) return true;
      const haystack = [
        row.invoice_line.product_name,
        row.invoice_line.sku,
        row.grn_line?.product_name,
        row.grn_line?.sku,
        row.status,
        row.issues.map((issue) => issue.code).join(" "),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [sortedRows, filter, query]);

  const summary = report.summary;

  return (
    <div className="results-stack">
      <section className="results card" aria-labelledby="results-heading">
        <div className="results__head">
          <div className="results__title-row">
            <div>
              <h2 id="results-heading" className="section-title">
                Reconciliation report
              </h2>
              <p className="section-subtitle">
                Sorted with shortages and review items first. Select a row to inspect its evidence.
              </p>
            </div>
            {summary.reviewable > 0 && (
              <button
                type="button"
                className="review-callout"
                onClick={() => setFilter(filter === "Needs review" ? "all" : "Needs review")}
              >
                <span className="review-callout__dot" aria-hidden="true" />
                {summary.reviewable} {summary.reviewable === 1 ? "row needs" : "rows need"} review
              </button>
            )}
          </div>
          <SummaryCards summary={summary} filter={filter} onFilter={setFilter} />
        </div>

        <div className="results__toolbar">
          <div className="search-field">
            <SearchIcon size={16} className="search-field__icon" />
            <input
              type="search"
              className="search-field__input"
              placeholder="Search product, SKU, issue…"
              aria-label="Search reconciliation rows"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            {query && (
              <button
                type="button"
                className="search-field__clear"
                aria-label="Clear search"
                onClick={() => setQuery("")}
              >
                <CloseIcon size={14} />
              </button>
            )}
          </div>
          <div className="results__count" aria-live="polite">
            Showing {rows.length} of {sortedRows.length} line{sortedRows.length === 1 ? "" : "s"}
            {filter !== "all" && (
              <>
                {" "}
                · filter: <strong>{filter}</strong>
                <button type="button" className="link-btn" onClick={() => setFilter("all")}>
                  Clear
                </button>
              </>
            )}
          </div>
        </div>

        <div className="table-wrap results__table-wrap">
          <table className="data-table results-table">
            <caption className="sr-only">
              Invoice lines reconciled against GRN lines. Rows are sorted by status: Short, Needs review,
              Not on GRN, Over-received, then Matched.
            </caption>
            <thead>
              <tr>
                <th scope="col">Status</th>
                <th scope="col">Invoice product</th>
                <th scope="col" className="num">
                  Invoiced
                </th>
                <th scope="col">GRN product</th>
                <th scope="col" className="num">
                  Received
                </th>
                <th scope="col" className="num">
                  Difference
                </th>
                <th scope="col">
                  <span className="sr-only">Evidence</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const selected = row.id === selectedRowId;
                const grnLine = visibleGrnLine(row);
                const pending = row.decision_state === "pending";
                return (
                  <tr
                    key={row.id}
                    className={`results-row ${selected ? "results-row--selected" : ""} results-row--${row.status.replaceAll(" ", "-").toLowerCase()}`}
                    tabIndex={0}
                    aria-selected={selected}
                    onClick={() => onSelect(row)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onSelect(row);
                      }
                    }}
                  >
                    <td>
                      <div className="status-cell">
                        <StatusChip status={row.status} size="sm" />
                        {pending && <span className="status-sub">awaiting confirm</span>}
                        {row.decision_state === "edited" && <span className="status-sub">edited</span>}
                      </div>
                    </td>
                    <td>
                      <div className="product-cell">
                        <span className="product-name">
                          {row.invoice_line.product_name ?? "Unnamed invoice line"}
                        </span>
                        <span className="product-meta mono">
                          #{row.invoice_line.index}
                          {row.invoice_line.sku ? ` · ${row.invoice_line.sku}` : ""}
                        </span>
                      </div>
                    </td>
                    <td className="num mono">
                      {formatQty(row.invoice_line.quantity, row.invoice_line.unit)}
                    </td>
                    <td>
                      {grnLine ? (
                        <div className="product-cell">
                          <span className="product-name">
                            {grnLine.product_name ?? "Unnamed GRN line"}
                          </span>
                          <span className="product-meta mono">
                            GRN #{grnLine.index}
                            {grnLine.sku ? ` · ${grnLine.sku}` : ""}
                          </span>
                        </div>
                      ) : (
                        <span className="muted">
                          {row.is_absence ? "No matching GRN line" : "Not paired"}
                        </span>
                      )}
                    </td>
                    <td className="num">
                      {grnLine ? (
                        <>
                          <div className="mono">
                            {formatQty(grnLine.effective_quantity, grnLine.unit)}
                          </div>
                          {(grnLine.accepted_quantity != null || grnLine.rejected_quantity != null) && (
                            <div className="qty-sub mono">
                              acc {formatNumber(grnLine.accepted_quantity ?? 0)}
                              {grnLine.rejected_quantity != null
                                ? ` · rej ${formatNumber(grnLine.rejected_quantity)}`
                                : ""}
                            </div>
                          )}
                          {grnLine.effective_quantity == null && grnLine.quantity != null && (
                            <div className="qty-sub">effective qty unknown</div>
                          )}
                        </>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                    <td className={`num mono ${row.difference != null ? differenceTone(row, row.difference) : ""}`}>
                      {row.difference != null && row.base_label != null
                        ? formatSignedDifference(row.difference, row.base_label)
                        : row.difference != null
                          ? formatNumber(row.difference)
                          : <span className="diff-pending">No difference yet</span>}
                    </td>
                    <td>
                      <button
                        type="button"
                        className={`evidence-link ${selected ? "evidence-link--active" : ""}`}
                        aria-label={`View evidence for invoice line ${row.invoice_line.index}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          onSelect(row);
                        }}
                      >
                        <FileTextIcon size={15} />
                        <span>View</span>
                      </button>
                    </td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={7}>
                    <div className="table-empty">
                      <p>No invoice lines match this filter.</p>
                      <button
                        type="button"
                        className="btn btn--secondary btn--sm"
                        onClick={() => {
                          setFilter("all");
                          setQuery("");
                        }}
                      >
                        Clear filters
                      </button>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="results__foot">
          <span>
            Decision state is shown per row; computed rows are labelled by plain Python after validation.
          </span>
          <span className="results__legend">
            {(["Short", "Needs review", "Not on GRN", "Over-received", "Matched"] as const).map((status) => (
              <span key={status} className="legend-item">
                <StatusChip status={status} size="sm" />
              </span>
            ))}
          </span>
        </div>
      </section>

      <UnmatchedGrnTable report={report} />
    </div>
  );
}
