import type { Status, Summary } from "../types";
import { StatusIcon } from "./Icons";

export type StatusFilter = "all" | Status;

interface CardDef {
  key: StatusFilter;
  label: string;
  count: number;
  tone: "neutral" | "matched" | "short" | "over" | "review" | "absent";
}

export function SummaryCards({
  summary,
  filter,
  onFilter,
}: {
  summary: Summary;
  filter: StatusFilter;
  onFilter: (filter: StatusFilter) => void;
}) {
  const cards: CardDef[] = [
    { key: "all", label: "All lines", count: summary.total, tone: "neutral" },
    { key: "Short", label: "Short", count: summary.short, tone: "short" },
    { key: "Needs review", label: "Needs review", count: summary.needs_review, tone: "review" },
    { key: "Over-received", label: "Over-received", count: summary.over_received, tone: "over" },
    { key: "Not on GRN", label: "Not on GRN", count: summary.not_on_grn, tone: "absent" },
    { key: "Matched", label: "Matched", count: summary.matched, tone: "matched" },
  ];

  return (
    <div className="summary-grid" role="group" aria-label="Summary by status; choose a card to filter the table">
      {cards.map((card) => {
        const active = filter === card.key;
        return (
          <button
            key={card.key}
            type="button"
            className={`summary-card summary-card--${card.tone} ${active ? "summary-card--active" : ""}`}
            aria-pressed={active}
            onClick={() => onFilter(card.key)}
          >
            <span className="summary-card__top">
              <span className="summary-card__icon" aria-hidden="true">
                {card.key === "all" ? (
                  <span className="summary-card__all-glyph">Σ</span>
                ) : (
                  <StatusIcon status={card.key as Status} size={15} />
                )}
              </span>
              <span className="summary-card__label">{card.label}</span>
            </span>
            <span className="summary-card__count">{card.count}</span>
          </button>
        );
      })}
    </div>
  );
}
