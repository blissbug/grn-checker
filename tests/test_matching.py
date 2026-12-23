from __future__ import annotations

from grn_checker.normalize import issue
from grn_checker.pipeline.runner import (
    _deterministic_matches,
    _fuzzy_candidates,
    _grn_is_matchable,
)
from tests.helpers import grn_line, inv_line


def test_exact_sku_match_beats_exact_name_match() -> None:
    invoice = [inv_line(1, "Widget Pro", 10, sku="SKU-1")]
    grn = [
        grn_line(1, "Widget Pro", 10, sku="OTHER"),
        grn_line(2, "Different label", 10, sku="sku 1"),
    ]
    auto, blocked, candidates, reserved = _deterministic_matches(invoice, grn)
    assert set(auto) == {"inv-1"}
    assert auto["inv-1"][0].id == "grn-2"
    assert auto["inv-1"][1] == "exact_sku"
    assert blocked == {}
    assert candidates == {}
    assert reserved == set()


def test_exact_normalized_name_matches_case_and_punctuation_variants() -> None:
    invoice = [
        inv_line(1, "Samsung Galaxy Buds2 Pro - Graphite", 9),
        inv_line(2, "Dell 27 inch 4K USB-C IPS Monitor", 2),
        inv_line(3, "Absent Product", 1),
    ]
    grn = [
        grn_line(1, "SAMSUNG GALAXY BUDS 2 PRO GRAPHITE", 9),
        grn_line(2, "DELL 27-inch 4K USB C IPS Monitor", 2),
        grn_line(3, "Some Other Product", 4),
    ]
    auto, blocked, candidates, reserved = _deterministic_matches(invoice, grn)
    assert {key: pair[0].id for key, pair in auto.items()} == {"inv-1": "grn-1", "inv-2": "grn-2"}
    assert all(pair[1] == "exact_name" for pair in auto.values())
    assert blocked == {}
    assert candidates == {}
    assert reserved == set()


def test_duplicate_grn_rows_are_blocked_and_reserved_for_review() -> None:
    invoice = [inv_line(1, "Widget Pro", 10)]
    grn = [
        grn_line(1, "Widget Pro", 4),
        grn_line(2, "widget-pro", 6),
        grn_line(3, "Other Item", 1),
    ]
    auto, blocked, candidates, reserved = _deterministic_matches(invoice, grn)
    assert auto == {}
    assert set(blocked) == {"inv-1"}
    assert [problem.code for problem in blocked["inv-1"]] == ["duplicate_name_rows"]
    assert "2 GRN rows" in blocked["inv-1"][0].message
    assert candidates["inv-1"] == ["grn-1", "grn-2"]
    assert reserved == {"grn-1", "grn-2"}


def test_duplicate_invoice_rows_are_blocked_and_candidates_recorded() -> None:
    invoice = [inv_line(1, "Widget Pro", 10), inv_line(2, "Widget Pro", 5)]
    grn = [grn_line(1, "Widget Pro", 15)]
    auto, blocked, candidates, reserved = _deterministic_matches(invoice, grn)
    assert auto == {}
    assert set(blocked) == {"inv-1", "inv-2"}
    for key in ("inv-1", "inv-2"):
        assert [problem.code for problem in blocked[key]] == ["duplicate_name_rows"]
        assert candidates[key] == ["grn-1"]
    assert reserved == {"grn-1"}


def test_duplicate_sku_group_reports_duplicate_sku_rows() -> None:
    invoice = [inv_line(1, "Widget Pro", 10, sku="SKU-9")]
    grn = [grn_line(1, "Other Label", 10, sku="sku-9"), grn_line(2, "Third Label", 5, sku="SKU9")]
    auto, blocked, candidates, reserved = _deterministic_matches(invoice, grn)
    assert auto == {}
    assert [problem.code for problem in blocked["inv-1"]] == ["duplicate_sku_rows"]
    assert "SKU" in blocked["inv-1"][0].message
    assert candidates["inv-1"] == ["grn-1", "grn-2"]
    assert reserved == {"grn-1", "grn-2"}


def test_single_invoice_line_and_duplicate_grn_rows_wording() -> None:
    invoice = [inv_line(1, "Widget Pro", 10)]
    grn = [grn_line(1, "Widget Pro", 10), grn_line(2, "Widget Pro", 10)]
    _, blocked, _, _ = _deterministic_matches(invoice, grn)
    message = blocked["inv-1"][0].message
    assert "2 GRN rows share normalized product name" in message
    assert "split/duplicate receipt" in message


def test_identity_issue_on_grn_line_prevents_matching() -> None:
    identity_broken = grn_line(
        1,
        "Widget Pro",
        10,
        valid=False,
        issues=[issue("product_not_in_quote", "Quoted text does not mention the product.")],
    )
    assert _grn_is_matchable(identity_broken) is False

    missing_name = grn_line(2, None, 10, valid=False, issues=[issue("product_name_missing", "No name")])
    assert _grn_is_matchable(missing_name) is False

    invoice = [inv_line(1, "Widget Pro", 10)]
    auto, blocked, _, _ = _deterministic_matches(invoice, [identity_broken, missing_name])
    assert auto == {}
    assert blocked == {}


def test_non_identity_issues_on_grn_line_still_allow_pairing() -> None:
    blank_quantity = grn_line(
        1,
        "Widget Pro",
        None,
        valid=False,
        issues=[issue("grn_quantity_missing", "GRN line has no usable quantity.")],
    )
    assert _grn_is_matchable(blank_quantity) is True

    invoice = [inv_line(1, "Widget Pro", 10)]
    auto, blocked, _, _ = _deterministic_matches(invoice, [blank_quantity])
    assert set(auto) == {"inv-1"}
    assert auto["inv-1"][0].id == "grn-1"
    assert blocked == {}


def test_invalid_invoice_line_is_not_auto_matched() -> None:
    invoice = [inv_line(1, "Widget Pro", 10, valid=False, issues=[issue("value_not_in_quote", "bad")])]
    grn = [grn_line(1, "Widget Pro", 10)]
    auto, blocked, _, reserved = _deterministic_matches(invoice, grn)
    assert auto == {}
    assert blocked == {}
    assert reserved == set()


def test_fuzzy_candidates_threshold_ordering_and_limit() -> None:
    invoice = inv_line(1, "Samsung Galaxy Tab S9 256GB Graphite", 7)
    grey = grn_line(1, "Samsung Galaxy Tab S9 256GB Grey", 7)
    beige = grn_line(2, "Samsung Galaxy Tab S9 256GB Beige", 7)
    headphones = grn_line(3, "Boat Rockerz 550 Bluetooth Headphones", 4)

    candidates = _fuzzy_candidates(invoice, [headphones, grey, beige], 0.62)
    assert [line.id for _, line in candidates] == ["grn-1", "grn-2"]
    scores = [score for score, _ in candidates]
    assert scores == sorted(scores, reverse=True)
    assert all(score >= 0.62 for score in scores)

    limited = _fuzzy_candidates(invoice, [headphones, grey, beige], 0.62, limit=1)
    assert [line.id for _, line in limited] == ["grn-1"]


def test_fuzzy_candidates_empty_for_unrelated_products() -> None:
    invoice = inv_line(1, "Samsung Galaxy Tab S9 256GB Graphite", 7)
    grn = [grn_line(1, "Boat Rockerz 550 Bluetooth Headphones", 4)]
    assert _fuzzy_candidates(invoice, grn, 0.62) == []
    assert _fuzzy_candidates(invoice, [], 0.62) == []
