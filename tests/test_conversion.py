from __future__ import annotations

from grn_checker.catalogue import Catalogue, CatalogueProduct, PackFact
from grn_checker.conversion import resolve_conversion
from grn_checker.normalize import normalize_name
from grn_checker.schemas import Issue
from tests.helpers import grn_line, inv_line

SONY = "Sony Alpha ZV-E10 Mirrorless Kit 16-50"
BELKIN = "Belkin MagSafe 3-in-1 Wireless Charger"


def _make_catalogue(*, version: str = "test-cat-v1") -> Catalogue:
    fact = PackFact(
        id="pack-belkin-box",
        product_id="prod-belkin",
        sku="BEL-001",
        product_name=BELKIN,
        normalized_name=normalize_name(BELKIN),
        pack_unit="box",
        base_unit="pcs",
        pack_size=3,
        catalogue_version=version,
    )
    product = CatalogueProduct(
        id="prod-belkin",
        sku="BEL-001",
        name=BELKIN,
        base_unit="pcs",
        pack_facts=[fact],
    )
    return Catalogue(version=version, synthetic=True, products=[product])


def _codes(conversion) -> set[str]:
    return {problem.code for problem in conversion.issues}


def test_same_count_units_need_no_conversion(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 9, unit="pcs"),
        grn_line=grn_line(1, SONY, 9, unit="pieces"),
        catalogue=catalogue,
    )
    assert out.kind == "same_unit"
    assert out.invoice_factor_to_base == 1.0
    assert out.grn_factor_to_base == 1.0
    assert out.base_label == "pcs"
    assert out.issues == []
    assert out.description and "Both lines use count units" in out.description


def test_same_pack_units_need_no_conversion(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 2, unit="cartons"),
        grn_line=grn_line(1, SONY, 2, unit="carton"),
        catalogue=catalogue,
    )
    assert out.kind == "same_unit"
    assert out.invoice_factor_to_base == 1.0
    assert out.grn_factor_to_base == 1.0
    assert out.base_label == "cartons"
    assert out.issues == []


def test_unrecognised_unit_is_unresolved(catalogue: Catalogue) -> None:
    bad_invoice = resolve_conversion(
        invoice_line=inv_line(1, SONY, 2, unit="kg"),
        grn_line=grn_line(1, SONY, 2, unit="pcs"),
        catalogue=catalogue,
    )
    assert bad_invoice.kind == "unresolved"
    assert "unit_unrecognised" in _codes(bad_invoice)
    assert any("Invoice unit 'kg'" in problem.message for problem in bad_invoice.issues)

    bad_grn = resolve_conversion(
        invoice_line=inv_line(1, SONY, 2, unit="pcs"),
        grn_line=grn_line(1, SONY, 2, unit="kg"),
        catalogue=catalogue,
    )
    assert bad_grn.kind == "unresolved"
    assert "unit_unrecognised" in _codes(bad_grn)
    assert any("GRN unit 'kg'" in problem.message for problem in bad_grn.issues)


def test_catalogue_fact_converts_carton_grn_to_pieces(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="pcs"),
        grn_line=grn_line(1, SONY, 2, unit="cartons"),
        catalogue=catalogue,
    )
    assert out.kind == "converted"
    assert out.invoice_factor_to_base == 1.0
    assert out.grn_factor_to_base == 5.0
    assert out.base_label == "pcs"
    assert out.pack_fact_id == "pack-sony-zve10-carton"
    assert out.pack_evidence_ids == ["ev-cat-pack-sony-zve10-carton"]
    assert out.issues == []
    assert out.description and "1 carton = 5 pcs" in out.description


def test_catalogue_fact_lookup_normalizes_product_name_variants(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, "sony alpha zv e 10 mirrorless kit 16 50", 10, unit="pcs"),
        grn_line=grn_line(1, "SONY ALPHA ZV-E10 MIRRORLESS KIT 16-50", 2, unit="cartons"),
        catalogue=catalogue,
    )
    assert out.kind == "converted"
    assert out.grn_factor_to_base == 5.0


def test_explicit_catalogue_pool_override_is_respected(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="pcs"),
        grn_line=grn_line(1, SONY, 2, unit="cartons"),
        catalogue=catalogue,
        catalogue_facts=[],
    )
    assert out.kind == "unresolved"
    assert "pack_fact_missing" in _codes(out)


def test_selected_catalogue_fact_is_used(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="pcs"),
        grn_line=grn_line(1, SONY, 2, unit="cartons"),
        catalogue=catalogue,
        selected_fact_id="pack-sony-zve10-carton",
    )
    assert out.kind == "converted"
    assert out.grn_factor_to_base == 5.0
    assert out.pack_fact_id == "pack-sony-zve10-carton"
    assert out.pack_evidence_ids == ["ev-cat-pack-sony-zve10-carton"]


def test_unknown_selected_fact_is_rejected(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="pcs"),
        grn_line=grn_line(1, SONY, 2, unit="cartons"),
        catalogue=catalogue,
        selected_fact_id="pack-does-not-exist",
    )
    assert out.kind == "unresolved"
    assert _codes(out) == {"pack_fact_unknown"}


def test_selected_fact_for_another_product_is_rejected(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line=grn_line(1, BELKIN, 2, unit="cartons"),
        catalogue=catalogue,
        selected_fact_id="pack-sony-zve10-carton",
    )
    assert out.kind == "unresolved"
    assert "pack_fact_product_mismatch" in _codes(out)
    assert out.pack_evidence_ids == []


def test_selected_fact_not_applicable_when_both_lines_are_count_units(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="pcs"),
        grn_line=grn_line(1, SONY, 10, unit="pcs"),
        catalogue=catalogue,
        selected_fact_id="pack-sony-zve10-carton",
    )
    assert out.kind == "unresolved"
    assert "pack_fact_not_applicable" in _codes(out)


def test_selected_fact_with_wrong_pack_unit_is_rejected(catalogue: Catalogue) -> None:
    custom = _make_catalogue()
    out = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 9, unit="pcs"),
        grn_line=grn_line(1, BELKIN, 2, unit="cartons"),
        catalogue=custom,
        selected_fact_id="pack-belkin-box",
    )
    assert out.kind == "unresolved"
    codes = _codes(out)
    assert "pack_fact_missing" in codes
    assert "pack_fact_not_applicable" in codes


def test_missing_pack_fact_leaves_conversion_unresolved(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line=grn_line(1, BELKIN, 2, unit="cartons"),
        catalogue=catalogue,
    )
    assert out.kind == "unresolved"
    assert _codes(out) == {"pack_fact_missing"}
    assert out.invoice_factor_to_base is None
    assert out.grn_factor_to_base is None
    assert out.pack_evidence_ids == []


def test_document_stated_pack_fact_converts_without_catalogue(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line=grn_line(
            1,
            BELKIN,
            2,
            unit="boxes",
            pack_size=3,
            pack_base_unit="pcs",
            evidence_id="ev-grn-1",
        ),
        catalogue=catalogue,
    )
    assert out.kind == "converted"
    assert out.invoice_factor_to_base == 1.0
    assert out.grn_factor_to_base == 3.0
    assert out.base_label == "pcs"
    assert out.pack_fact_id is None
    assert out.pack_evidence_ids == ["ev-grn-1"]
    assert out.issues == []
    assert out.description and "GRN line text: 1 box = 3 pcs" in out.description


def test_document_stated_pack_fact_on_invoice_side(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(
            1,
            BELKIN,
            2,
            unit="boxes",
            pack_size=3,
            pack_base_unit="pcs",
            evidence_id="ev-inv-1",
        ),
        grn_line=grn_line(1, BELKIN, 6, unit="pcs"),
        catalogue=catalogue,
    )
    assert out.kind == "converted"
    assert out.invoice_factor_to_base == 3.0
    assert out.grn_factor_to_base == 1.0
    assert out.base_label == "pcs"
    assert out.pack_evidence_ids == ["ev-inv-1"]
    assert out.description and "invoice line text: 1 box = 3 pcs" in out.description


def test_document_fact_conflict_with_catalogue_is_unresolved(catalogue: Catalogue) -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="pcs"),
        grn_line=grn_line(
            1,
            SONY,
            2,
            unit="cartons",
            pack_size=4,
            pack_base_unit="pcs",
            evidence_id="ev-grn-1",
        ),
        catalogue=catalogue,
    )
    assert out.kind == "unresolved"
    assert "pack_fact_conflict" in _codes(out)
    message = next(problem.message for problem in out.issues if problem.code == "pack_fact_conflict")
    assert "4" in message and "5" in message
    assert "ev-cat-pack-sony-zve10-carton" in out.pack_evidence_ids


def test_incomplete_or_invalid_document_fact_is_unresolved() -> None:
    custom = _make_catalogue()
    incomplete = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line=grn_line(1, BELKIN, 2, unit="boxes", pack_size=3, pack_base_unit=None),
        catalogue=custom,
    )
    assert incomplete.kind == "unresolved"
    assert "pack_evidence_incomplete" in _codes(incomplete)

    invalid_base = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line=grn_line(1, BELKIN, 2, unit="boxes", pack_size=3, pack_base_unit="kg"),
        catalogue=custom,
    )
    assert invalid_base.kind == "unresolved"
    assert "pack_evidence_invalid" in _codes(invalid_base)

    non_positive = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line=grn_line(1, BELKIN, 2, unit="boxes", pack_size=0, pack_base_unit="pcs"),
        catalogue=custom,
    )
    assert non_positive.kind == "unresolved"
    assert "pack_size_invalid" in _codes(non_positive)


def test_document_pack_fact_is_ignored_on_count_unit_line(catalogue: Catalogue) -> None:
    # The pack conversion is not applicable to a count-unit line; line validation flags
    # that inconsistency separately, and conversion proceeds as count-to-count.
    out = resolve_conversion(
        invoice_line=inv_line(1, BELKIN, 6, unit="pcs", pack_size=3, pack_base_unit="pcs"),
        grn_line=grn_line(1, BELKIN, 6, unit="pcs"),
        catalogue=catalogue,
    )
    assert out.kind == "same_unit"
    assert out.issues == []


def test_conversion_issues_are_pydantic_issue_models() -> None:
    out = resolve_conversion(
        invoice_line=inv_line(1, SONY, 10, unit="kg"),
        grn_line=grn_line(1, SONY, 2, unit="cartons"),
        catalogue=_make_catalogue(),
    )
    assert out.issues
    assert all(isinstance(item, Issue) for item in out.issues)
