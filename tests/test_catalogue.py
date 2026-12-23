from __future__ import annotations

from pathlib import Path

from grn_checker.catalogue import (
    CATALOGUE_EVIDENCE_PREFIX,
    Catalogue,
    load_catalogue,
)


def test_fixture_catalogue_loads_with_version_and_only_declared_pack_fact(catalogue: Catalogue) -> None:
    assert catalogue.version == "fixture-catalogue-v1"
    assert catalogue.synthetic is True
    assert len(catalogue.products) == 18
    facts = catalogue.facts
    assert [fact.id for fact in facts] == ["pack-sony-zve10-carton"]
    fact = facts[0]
    assert fact.product_name == "Sony Alpha ZV-E10 Mirrorless Kit 16-50"
    assert fact.pack_unit == "carton"
    assert fact.base_unit == "pcs"
    assert fact.pack_size == 5
    assert fact.catalogue_version == "fixture-catalogue-v1"
    assert fact.evidence_id == f"{CATALOGUE_EVIDENCE_PREFIX}pack-sony-zve10-carton"


def test_catalogue_fact_lookup_and_exact_name_matching(catalogue: Catalogue) -> None:
    fact = catalogue.fact_by_id("pack-sony-zve10-carton")
    assert fact is not None
    assert catalogue.fact_by_id("nope") is None
    assert catalogue.fact_by_id(None) is None

    # Case/punctuation/spacing variants normalize to the same product.
    for name in (
        "Sony Alpha ZV-E10 Mirrorless Kit 16-50",
        "SONY ALPHA ZV E 10 MIRRORLESS KIT 16 50",
        "sony alpha zv-e10 mirrorless kit (16-50)",
    ):
        found = catalogue.exact_facts_for_name(name)
        assert [item.id for item in found] == ["pack-sony-zve10-carton"]

    assert catalogue.exact_facts_for_line("Belkin MagSafe 3-in-1 Wireless Charger") == []
    assert catalogue.exact_facts_for_name("") == []
    assert catalogue.exact_facts_for_name(None) == []


def test_catalogue_search_ranks_matching_products(catalogue: Catalogue) -> None:
    results = catalogue.search("Sony Alpha ZV-E10 Mirrorless Kit 16-50")
    assert results
    assert results[0].name == "Sony Alpha ZV-E10 Mirrorless Kit 16-50"
    assert results[0].pack_facts[0].id == "pack-sony-zve10-carton"

    belkin = catalogue.search("Belkin MagSafe wireless charger", limit=5)
    assert any(product.name == "Belkin MagSafe 3-in-1 Wireless Charger" for product in belkin)

    assert catalogue.search("") == []
    assert catalogue.search(None) == []
    assert catalogue.search("zzzz qqqq", limit=5) == []


def test_catalogue_evidence_for_fact(catalogue: Catalogue) -> None:
    fact = catalogue.fact_by_id("pack-sony-zve10-carton")
    assert fact is not None
    evidence = catalogue.evidence_for_fact(fact)
    assert evidence.id == "ev-cat-pack-sony-zve10-carton"
    assert evidence.source_type == "catalogue"
    assert evidence.role == "catalogue"
    assert evidence.valid is True
    assert evidence.page is None
    assert evidence.quote == "1 carton = 5 pcs"
    assert evidence.catalogue_fact_id == "pack-sony-zve10-carton"
    assert "Synthetic" in evidence.label
    assert evidence.note and "Synthetic fixture pack fact" in evidence.note


def test_missing_catalogue_file_returns_empty_catalogue(tmp_path: Path) -> None:
    empty = load_catalogue(tmp_path)
    assert empty.version == "none"
    assert empty.products == []
    assert empty.facts == []
