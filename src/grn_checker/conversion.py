from __future__ import annotations

from dataclasses import dataclass

from .catalogue import Catalogue, PackFact
from .normalize import issue, normalize_identifier, normalize_name
from .schemas import ConversionOut, Issue, LineItemOut
from .units import display_unit, unit_info


@dataclass
class _FactorChoice:
    factor: float
    description: str
    fact_id: str | None = None
    evidence_id: str | None = None


def _doc_fact(line: LineItemOut, side: str) -> tuple[_FactorChoice | None, list[Issue]]:
    """Return an explicit pack conversion printed on the line itself."""
    problems: list[Issue] = []
    if line.pack_size is None and not line.pack_base_unit:
        return None, problems
    if line.pack_size is None or not line.pack_base_unit:
        problems.append(
            issue(
                "pack_evidence_incomplete",
                f"{side.title()} line states only part of a pack conversion (need both pack size and base unit).",
                "pack_size",
            )
        )
        return None, problems
    if line.pack_size <= 0:
        problems.append(issue("pack_size_invalid", f"{side.title()} line pack size must be greater than zero."))
        return None, problems
    base = unit_info(line.pack_base_unit)
    if base.kind != "count":
        problems.append(
            issue(
                "pack_evidence_invalid",
                f"{side.title()} line pack base unit '{line.pack_base_unit}' is not a recognised count unit.",
            )
        )
        return None, problems
    unit = unit_info(line.unit)
    if unit.kind != "pack":
        # A pack conversion printed on a count line is not applicable to line quantity units.
        return None, problems
    return (
        _FactorChoice(
            factor=float(line.pack_size),
            description=f"{side} line text: 1 {unit.canonical} = {line.pack_size:g} {base.canonical}",
            fact_id=None,
            evidence_id=line.evidence_id,
        ),
        problems,
    )


def _side_factor(
    *,
    line: LineItemOut,
    side: str,
    catalogue: Catalogue,
    catalogue_facts: list[PackFact],
    selected_fact_id: str | None,
    selected_consumed: list[bool],
) -> tuple[float | None, str | None, list[str], str, list[Issue]]:
    info = unit_info(line.unit)
    problems: list[Issue] = []
    if info.kind == "count":
        return 1.0, None, [], f"1 {info.canonical}", problems
    if info.kind != "pack" or not info.canonical:
        problems.append(
            issue("unit_unrecognised", f"{side.title()} unit '{line.unit or '—'}' is not a recognised count or pack unit.")
        )
        return None, None, [], "", problems

    candidates: list[_FactorChoice] = []
    evidence_ids: list[str] = []
    doc_choice, doc_problems = _doc_fact(line, side)
    problems.extend(doc_problems)
    if doc_choice is not None:
        candidates.append(doc_choice)
        if doc_choice.evidence_id:
            evidence_ids.append(doc_choice.evidence_id)

    for fact in catalogue_facts:
        fact_pack = unit_info(fact.pack_unit)
        fact_base = unit_info(fact.base_unit)
        if fact_pack.canonical != info.canonical:
            continue
        if selected_fact_id and fact.id == selected_fact_id:
            selected_consumed[0] = True
        if fact_base.kind != "count":
            continue
        candidates.append(
            _FactorChoice(
                factor=float(fact.pack_size),
                description=f"catalogue {fact.id}: 1 {fact_pack.canonical} = {fact.pack_size:g} {fact_base.canonical}",
                fact_id=fact.id,
                evidence_id=fact.evidence_id,
            )
        )
        evidence_ids.append(fact.evidence_id)

    if not candidates:
        problems.append(
            issue(
                "pack_fact_missing",
                f"No pack size evidence for {side} unit '{line.unit}' on this product. Needs a document statement or catalogue fact.",
            )
        )
        return None, None, evidence_ids, "", problems

    factors = sorted({round(c.factor, 6) for c in candidates})
    if len(factors) > 1:
        detail = "; ".join(c.description for c in candidates)
        problems.append(
            issue(
                "pack_fact_conflict",
                f"Conflicting pack sizes ({', '.join(f'{f:g}' for f in factors)}) for {side} unit '{line.unit}': {detail}",
            )
        )
        return None, None, evidence_ids, "", problems

    chosen = candidates[0]
    # Prefer the explicitly selected catalogue fact id when one was used.
    fact_id = chosen.fact_id
    for candidate in candidates:
        if candidate.fact_id and candidate.fact_id == selected_fact_id:
            fact_id = candidate.fact_id
            break
    return chosen.factor, fact_id, list(dict.fromkeys(evidence_ids)), chosen.description, problems


def resolve_conversion(
    *,
    invoice_line: LineItemOut,
    grn_line: LineItemOut,
    catalogue: Catalogue,
    catalogue_facts: list[PackFact] | None = None,
    selected_fact_id: str | None = None,
    manual_pack_size: float | None = None,
    manual_pack_base_unit: str | None = None,
    manual_pack_reason: str | None = None,
) -> ConversionOut:
    """Resolve both line quantities to a common base, or return an unresolved conversion.

    All factors and arithmetic here are deterministic. No model-provided number is trusted
    except through lines whose source quote has already been validated.
    """
    inv = unit_info(invoice_line.unit)
    grn = unit_info(grn_line.unit)
    problems: list[Issue] = []

    if inv.kind is None:
        problems.append(issue("unit_unrecognised", f"Invoice unit '{invoice_line.unit or '—'}' is not recognised."))
    if grn.kind is None:
        problems.append(issue("unit_unrecognised", f"GRN unit '{grn_line.unit or '—'}' is not recognised."))
    if problems:
        return ConversionOut(kind="unresolved", issues=problems)

    selected = catalogue.fact_by_id(selected_fact_id) if selected_fact_id else None
    if selected_fact_id and selected is None:
        problems.append(issue("pack_fact_unknown", f"Pack fact '{selected_fact_id}' does not exist in the catalogue."))
        return ConversionOut(kind="unresolved", issues=problems)

    if selected is not None:
        # A catalogue pack fact belongs to one product. Deterministically require its
        # product name or SKU to match at least one line before using its pack size.
        fact_name = normalize_name(selected.product_name)
        fact_sku = normalize_identifier(selected.sku)
        line_names = {normalize_name(invoice_line.product_name), normalize_name(grn_line.product_name)}
        line_skus = {
            normalize_identifier(invoice_line.sku),
            normalize_identifier(grn_line.sku),
        } - {""}
        name_ok = bool(fact_name) and fact_name in line_names
        sku_ok = bool(fact_sku) and fact_sku in line_skus
        if not (name_ok or sku_ok):
            problems.append(
                issue(
                    "pack_fact_product_mismatch",
                    f"Pack fact '{selected.id}' belongs to '{selected.product_name}', which does not match either line product.",
                )
            )
            return ConversionOut(kind="unresolved", issues=problems)

    if selected is not None:
        pool = [selected]
    elif catalogue_facts is not None:
        pool = catalogue_facts
    else:
        pool = catalogue.exact_facts_for_line(invoice_line.product_name)

    same_count = inv.kind == "count" and grn.kind == "count"
    same_pack = inv.kind == "pack" and grn.kind == "pack" and inv.canonical == grn.canonical
    if same_count or same_pack:
        if selected_fact_id:
            problems.append(
                issue("pack_fact_not_applicable", "Both lines already use compatible units; no pack fact is needed.")
            )
            return ConversionOut(kind="unresolved", issues=problems, pack_evidence_ids=[])
        base_canonical = inv.canonical if inv.kind == "count" else grn.canonical
        return ConversionOut(
            kind="same_unit",
            invoice_factor_to_base=1.0,
            grn_factor_to_base=1.0,
            base_label=display_unit(base_canonical),
            description=(
                f"Both lines use count units ({invoice_line.unit} vs {grn_line.unit}); no pack conversion needed."
                if same_count
                else f"Both lines use {display_unit(inv.canonical)}; no conversion needed."
            ),
        )

    manual_choice: _FactorChoice | None = None
    if manual_pack_size is not None or manual_pack_base_unit:
        if manual_pack_size is None or not manual_pack_base_unit:
            problems.append(issue("manual_pack_incomplete", "Reviewer conversion needs both a pack size and base unit."))
        else:
            base = unit_info(manual_pack_base_unit)
            if base.kind != "count":
                problems.append(
                    issue(
                        "manual_pack_invalid_unit",
                        f"Reviewer conversion base unit '{manual_pack_base_unit}' is not a recognised count unit.",
                    )
                )
            else:
                pack_lines = [
                    ("invoice", invoice_line) if inv.kind == "pack" else None,
                    ("GRN", grn_line) if grn.kind == "pack" else None,
                ]
                pack_side = next((side for side in pack_lines if side is not None), None)
                if pack_side is not None:
                    side, pack_line = pack_side
                    pack = unit_info(pack_line.unit)
                    count_line = invoice_line if inv.kind == "count" else grn_line
                    count = unit_info(count_line.unit)
                    if count.canonical != base.canonical:
                        problems.append(
                            issue(
                                "manual_pack_base_mismatch",
                                f"Reviewer conversion base unit '{base.canonical}' does not match "
                                f"the count unit '{count.canonical}' on the other line.",
                            )
                        )
                    else:
                        manual_choice = _FactorChoice(
                            factor=float(manual_pack_size),
                            description=(
                                f"reviewer: 1 {pack.canonical} = {manual_pack_size:g} "
                                f"{base.canonical} ({manual_pack_reason or 'explicit reviewer conversion'})"
                            ),
                        )

    selected_consumed = [False]
    if manual_choice is not None and inv.kind == "count" and grn.kind == "pack":
        inv_factor, inv_fact_id, inv_ev, inv_desc, inv_problems = 1.0, None, [], "1 count", []
        grn_factor, grn_fact_id, grn_ev, grn_desc, grn_problems = (
            manual_choice.factor,
            None,
            [],
            manual_choice.description,
            [],
        )
    elif manual_choice is not None and inv.kind == "pack" and grn.kind == "count":
        inv_factor, inv_fact_id, inv_ev, inv_desc, inv_problems = (
            manual_choice.factor,
            None,
            [],
            manual_choice.description,
            [],
        )
        grn_factor, grn_fact_id, grn_ev, grn_desc, grn_problems = 1.0, None, [], "1 count", []
    else:
        inv_factor, inv_fact_id, inv_ev, inv_desc, inv_problems = _side_factor(
            line=invoice_line,
            side="invoice",
            catalogue=catalogue,
            catalogue_facts=pool,
            selected_fact_id=selected_fact_id,
            selected_consumed=selected_consumed,
        )
        grn_factor, grn_fact_id, grn_ev, grn_desc, grn_problems = _side_factor(
            line=grn_line,
            side="GRN",
            catalogue=catalogue,
            catalogue_facts=pool,
            selected_fact_id=selected_fact_id,
            selected_consumed=selected_consumed,
        )
    problems.extend(inv_problems)
    problems.extend(grn_problems)

    if selected is not None and not selected_consumed[0]:
        problems.append(
            issue(
                "pack_fact_not_applicable",
                f"Pack fact '{selected.id}' (1 {selected.pack_unit} = {selected.pack_size:g} {selected.base_unit}) does not match either line's unit.",
            )
        )

    if problems or inv_factor is None or grn_factor is None:
        # Keep any evidence consulted (for example competing pack facts) attached
        # so an unresolved proposal can explain what was checked.
        return ConversionOut(
            kind="unresolved",
            pack_evidence_ids=list(dict.fromkeys(inv_ev + grn_ev)),
            issues=problems,
        )

    # Display base label: use the count unit printed on the line that is a count; otherwise generic units.
    if inv.kind == "count":
        base_label = display_unit(inv.canonical)
    elif grn.kind == "count":
        base_label = display_unit(grn.canonical)
    else:
        base_label = "units"

    descriptions: list[str] = []
    if inv_factor != 1.0:
        descriptions.append(f"invoice {inv_desc}")
    if grn_factor != 1.0:
        descriptions.append(f"GRN {grn_desc}")
    description = "Convert to base units: " + "; ".join(descriptions) + "." if descriptions else "Quantities converted to base units."

    return ConversionOut(
        kind="converted",
        invoice_factor_to_base=inv_factor,
        grn_factor_to_base=grn_factor,
        base_label=base_label,
        pack_fact_id=grn_fact_id or inv_fact_id or selected_fact_id,
        pack_evidence_ids=list(dict.fromkeys(inv_ev + grn_ev)),
        description=description,
        issues=[],
    )
