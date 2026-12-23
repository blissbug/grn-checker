from __future__ import annotations

import pytest

from grn_checker.units import (
    canonical_unit,
    count_compatible,
    display_unit,
    same_pack_unit,
    unit_aliases,
    unit_info,
    unit_kind,
    unit_mentioned_in_quote,
)


@pytest.mark.parametrize(
    ("raw", "canonical", "kind"),
    [
        ("pcs", "pcs", "count"),
        ("PCS", "pcs", "count"),
        ("pieces", "pcs", "count"),
        ("pc", "pcs", "count"),
        ("no.s", "pcs", "count"),
        ("unit", "unit", "count"),
        ("Units", "unit", "count"),
        ("ea", "unit", "count"),
        ("bottle", "bottle", "count"),
        ("btls", "bottle", "count"),
        ("50 pcs", "pcs", "count"),
        ("carton", "carton", "pack"),
        ("Cartons", "carton", "pack"),
        ("ctn", "carton", "pack"),
        ("boxes", "box", "pack"),
        ("box", "box", "pack"),
        ("case", "case", "pack"),
        ("packs", "pack", "pack"),
        ("pkt", "pack", "pack"),
        ("crate", "crate", "pack"),
        ("boxes / case", "box", "pack"),
    ],
)
def test_unit_info_recognises_count_and_pack_units(raw: str, canonical: str, kind: str) -> None:
    info = unit_info(raw)
    assert info.canonical == canonical
    assert info.kind == kind
    assert canonical_unit(raw) == canonical
    assert unit_kind(raw) == kind


@pytest.mark.parametrize("raw", ["kg", "litres", "m", "", None, "   ", "unknown_unit", "unknown unit"])
def test_unit_info_rejects_unknown_or_empty_units(raw: str | None) -> None:
    info = unit_info(raw)
    assert info.canonical is None
    assert info.kind is None


def test_display_and_aliases() -> None:
    assert display_unit("pcs") == "pcs"
    assert display_unit("unit") == "units"
    assert display_unit("box") == "boxes"
    assert display_unit(None) == "units"
    assert {"pcs", "pieces", "pc", "nos"}.issubset(unit_aliases("pcs"))
    assert unit_aliases(None) == set()


def test_compatibility_helpers() -> None:
    assert count_compatible("pcs", "bottles")
    assert count_compatible("unit", "PCS")
    assert not count_compatible("pcs", "cartons")
    assert not count_compatible("kg", "pcs")
    assert same_pack_unit("cartons", "carton")
    assert same_pack_unit("boxes", "box")
    assert not same_pack_unit("boxes", "cartons")
    assert not same_pack_unit("cartons", "pcs")


@pytest.mark.parametrize(
    ("unit", "quote", "expected"),
    [
        ("pcs", "Widget 10 pcs", True),
        ("pieces", "Widget 10 PCS", True),
        ("cartons", "Widget 2 cartons", True),
        ("box", "Widget 3 boxes", True),
        ("kg", "Widget 4 kg", True),
        ("kg", "Widget 4 pcs", False),
        ("pcs", "Widget 4", False),
        ("pcs", "Widget 4 kg", False),
        ("pcs", None, False),
        ("", "Widget 4 pcs", False),
        ("no.s", "Widget 4 no.s", True),
        ("pcs", "Widget 40 pcs", True),
        ("pcs", "Widget 4 pcs.", True),
    ],
)
def test_unit_mentioned_in_quote(unit: str, quote: str | None, expected: bool) -> None:
    assert unit_mentioned_in_quote(unit, quote) is expected
