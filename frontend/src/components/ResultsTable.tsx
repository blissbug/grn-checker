import { useMemo, useState } from "react";
import {
  formatQty,
  formatSignedDifference,
  statusOrder,
  visibleGrnLine,
} from "../format";
import type { Report, RowOut, Status } from "../types";
import { SearchIcon, CloseIcon } from "./Icons";
import { StatusChip } from "./StatusChip";

type TableFilter = "all" | Status | "unmatched";

const FILTER_ORDER: Status[] = [
  "Needs review",
  "Short",
  "Over-received",
  "Not on GRN",
  "Matched",
];

function receivedLabel(row: RowOut): string {
  if (row.manual_quantity) {
    return formatQty(row.manual_quantity.quantity, row.manual_quantity.unit);
  }
  const grnLine = visibleGrnLine(row);
  if (!grnLine) return "—";
  return formatQty(grnLine.effective_quantity, grnLine.unit);
}

function differenceLabel(row: RowOut): string {
  if (row.difference == null) return "—";
  if (row.base_label != null) return formatSignedDifference(row.difference, row.base_label);
  return formatSignedDifference(row.difference, null);
}

function UnmatchedGrnTable({ report }: { report: Report }) {
  const unmatched = report.unmatched_grn;
  return (
    <div className="results-table-wrap">
      <table className="results-table results-table--unmatched">
        <caption className="sr-only">
          GRN lines that were not paired with any invoice line.
        </caption>
        <colgroup>
          <col className="col-grn-index" />
          <col />
          <col className="col-sku" />
          <col className="col-qty" />
          <col className="col-reason" />
        </colgroup>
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
            <tr key={line.id} className="unmatched-row">
              <td>{line.index}</td>
              <td>
                <span className="results-product">{line.product_name ?? "Unnamed GRN line"}</span>
              </td>
              <td>{line.sku ?? "—"}</td>
              <td className="num">{formatQty(line.effective_quantity, line.unit)}</td>
              <td className="unmatched-reason">
                {reason ?? "No candidate invoice line met deterministic checks."}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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
  const [filter, setFilter] = useState<TableFilter>("all");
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

  const counts = useMemo(() => {
    const base: Record<Status, number> = {
      Short: 0,
      "Needs review": 0,
      "Not on GRN": 0,
      "Over-received": 0,
      Matched: 0,
    };
    for (const row of report.rows) base[row.status] += 1;
    return base;
  }, [report.rows]);

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return sortedRows.filter((row) => {
      if (filter === "unmatched") return false;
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

  const filters: Array<{ key: TableFilter; label: string; count: number }> = [
    { key: "all", label: "All", count: report.rows.length },
    ...FILTER_ORDER.filter(
      (status) => counts[status] > 0 || status === "Needs review" || status === "Matched",
    ).map((status) => ({ key: status as TableFilter, label: status, count: counts[status] })),
    ...(report.unmatched_grn.length > 0
      ? [
          {
            key: "unmatched" as TableFilter,
            label: "Unmatched GRN",
            count: report.unmatched_grn.length,
          },
        ]
      : []),
  ];

  const searching = query.trim().length > 0;

  return (
    <section className="results-card" aria-labelledby="results-heading">
      <h2 id="results-heading" className="sr-only">
        Reconciliation items
      </h2>

      <div className="results-toolbar">
        <div className="filter-chips" role="group" aria-label="Filter lines by status">
          {filters.map((item) => {
            const active = filter === item.key;
            return (
              <button
                key={item.key}
                type="button"
                className="filter-chip"
                aria-pressed={active}
                onClick={() => setFilter(item.key)}
              >
                {item.label} {item.count}
              </button>
            );
          })}
        </div>
        <div className="search-field">
          <SearchIcon size={16} className="search-field__icon" />
          <input
            type="search"
            className="search-field__input"
            placeholder="Search product or SKU"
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
      </div>

      {searching && filter !== "unmatched" && (
        <p className="results-count" aria-live="polite">
          Showing {rows.length} of {sortedRows.length} line{sortedRows.length === 1 ? "" : "s"}
        </p>
      )}

      {filter === "unmatched" ? (
        report.unmatched_grn.length === 0 ? (
          <div className="results-empty">
            <p>Every valid GRN line is paired with an invoice line.</p>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              onClick={() => setFilter("all")}
            >
              Back to all lines
            </button>
          </div>
        ) : (
          <UnmatchedGrnTable report={report} />
        )
      ) : (
        <div className="results-table-wrap">
          <table className="results-table results-table--rows">
            <caption className="sr-only">
              Invoice lines reconciled against GRN lines. Rows are sorted by status: Short, Needs
              review, Not on GRN, Over-received, then Matched.
            </caption>
            <colgroup>
              <col className="col-status" />
              <col />
              <col className="col-qty" />
              <col className="col-received" />
              <col className="col-diff" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Status</th>
                <th scope="col">Product</th>
                <th scope="col" className="num">
                  Invoiced
                </th>
                <th scope="col" className="num">
                  Received
                </th>
                <th scope="col" className="num">
                  Difference
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const selected = row.id === selectedRowId;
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
                      <StatusChip status={row.status} />
                    </td>
                    <td>
                      <span className="results-product">
                        {row.invoice_line.product_name ?? "Unnamed invoice line"}
                      </span>
                    </td>
                    <td className="num">{formatQty(row.invoice_line.quantity, row.invoice_line.unit)}</td>
                    <td className="num">
                      {receivedLabel(row)}
                      {row.manual_quantity && <div className="qty-note">manual</div>}
                    </td>
                    <td className="num">
                      <span className="results-diff">{differenceLabel(row)}</span>
                    </td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={5}>
                    <div className="results-empty">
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
      )}
    </section>
  );
}
