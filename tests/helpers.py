from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from grn_checker.schemas import Issue, LineItemOut


def make_line(
    *,
    id: str = "inv-1",
    role: str = "invoice",
    index: int = 1,
    product_name: str | None = "Widget Pro",
    sku: str | None = None,
    quantity: float | None = 10.0,
    unit: str | None = "pcs",
    accepted_quantity: float | None = None,
    rejected_quantity: float | None = None,
    accepted_unit: str | None = None,
    pack_size: float | None = None,
    pack_base_unit: str | None = None,
    source_page: int | None = 1,
    source_quote: str | None = "Widget Pro 10 pcs",
    evidence_id: str | None = None,
    valid: bool = True,
    issues: list[Issue] | None = None,
) -> LineItemOut:
    if role == "invoice":
        effective = quantity
        accepted_quantity = None
        rejected_quantity = None
        accepted_unit = None
    else:
        effective = accepted_quantity if accepted_quantity is not None else quantity
        if accepted_unit is None and accepted_quantity is not None:
            accepted_unit = unit
    return LineItemOut(
        id=id,
        role=role,  # type: ignore[arg-type]
        index=index,
        product_name=product_name,
        sku=sku,
        quantity=quantity,
        effective_quantity=effective,
        accepted_quantity=accepted_quantity,
        rejected_quantity=rejected_quantity,
        unit=unit,
        accepted_unit=accepted_unit,
        pack_size=pack_size,
        pack_base_unit=pack_base_unit,
        source_page=source_page,
        source_quote=source_quote,
        evidence_id=evidence_id or f"ev-{id}",
        valid=valid,
        issues=issues or [],
    )


def inv_line(index: int, product_name: str, quantity: float, **kwargs: Any) -> LineItemOut:
    return make_line(id=f"inv-{index}", role="invoice", index=index, product_name=product_name, quantity=quantity, **kwargs)


def grn_line(
    index: int,
    product_name: str,
    quantity: float | None,
    *,
    accepted_quantity: float | None = None,
    rejected_quantity: float | None = None,
    **kwargs: Any,
) -> LineItemOut:
    return make_line(
        id=f"grn-{index}",
        role="grn",
        index=index,
        product_name=product_name,
        quantity=quantity,
        accepted_quantity=accepted_quantity,
        rejected_quantity=rejected_quantity,
        **kwargs,
    )


def fixture_pairs(fixtures_dir: Path) -> dict[str, dict[str, Any]]:
    raw = json.loads((fixtures_dir / "pairs.json").read_text(encoding="utf-8"))
    entries = raw["pairs"] if isinstance(raw, dict) else raw
    return {entry["id"]: entry for entry in entries}


def expected_for(fixtures_dir: Path, pair_id: str) -> dict[str, Any]:
    return json.loads((fixtures_dir / "expected" / f"{pair_id}.json").read_text(encoding="utf-8"))
