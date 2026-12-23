from __future__ import annotations

from grn_checker.normalize import (
    absence_scan_tokens,
    fuzzy_score,
    name_tokens,
    normalize_identifier,
    normalize_name,
    raw_text_mentions,
)


def test_normalize_name_handles_case_punctuation_and_alpha_digit_boundaries() -> None:
    assert normalize_name("Samsung Galaxy Buds2 Pro - Graphite") == "samsung galaxy buds 2 pro graphite"
    assert normalize_name("DELL 27-inch 4K USB-C IPS Monitor") == "dell 27 inch 4 k usb c ips monitor"
    assert normalize_name("  TP-Link   Archer AX73  ") == "tp link archer ax 73"
    assert normalize_name("Salt & Pepper") == "salt and pepper"


def test_normalize_name_equates_expected_variants() -> None:
    canonical = normalize_name("Sony Alpha ZV-E10 Mirrorless Kit 16-50")
    assert normalize_name("sony alpha zv e 10 mirrorless kit 16 50") == canonical
    assert normalize_name("SONY ALPHA ZV-E10 MIRRORLESS KIT (16-50)") == canonical
    assert normalize_name("GoPro Hero 12 Black Action Camera") == normalize_name("gopro hero12 black action camera")
    assert normalize_name("Samsung T7 Shield 1TB Portable SSD") == normalize_name("SAMSUNG T7 SHIELD 1TB PORTABLE SSD")


def test_normalize_name_does_not_conflate_distinct_storage_sizes() -> None:
    assert normalize_name("Samsung T7 Shield 1TB Portable SSD") != normalize_name("Samsung T7 Shield 2TB Portable SSD")
    assert normalize_name("Samsung Galaxy Tab S9 256GB Graphite") != normalize_name(
        "Samsung Galaxy Tab S9 256GB Grey"
    )


def test_normalize_name_and_identifier_empty_inputs() -> None:
    assert normalize_name(None) == ""
    assert normalize_name("   ---  ") == ""
    assert normalize_identifier(None) == ""
    assert normalize_identifier("INV-2024/001 A") == "inv2024001a"
    assert normalize_identifier("inv 2024 001a") == normalize_identifier("INV-2024/001 A")


def test_name_tokens_drop_stopwords_by_default() -> None:
    assert name_tokens("The Monitor for a Desk") == ["monitor", "desk"]
    assert name_tokens("The Monitor for a Desk", drop_stopwords=False) == ["the", "monitor", "for", "a", "desk"]


def test_fuzzy_score_bounds_and_ordering() -> None:
    assert fuzzy_score("Widget Pro", "widget  pro") == 1.0
    high = fuzzy_score("Samsung Galaxy S24 256GB Phantom Black", "Samsung Galaxy S24 256GB Phantom Black")
    close = fuzzy_score(
        "Samsung Galaxy Tab S9 256GB Graphite",
        "Samsung Galaxy Tab S9 256GB Grey",
    )
    unrelated = fuzzy_score("Samsung Galaxy Tab S9 256GB Graphite", "Boat Rockerz 550 Bluetooth Headphones")
    assert high == 1.0
    assert 0.62 <= close < 1.0
    assert unrelated < 0.62
    assert fuzzy_score("", "anything") == 0.0


def test_absence_scan_tokens_filter_short_words_and_digits() -> None:
    tokens = absence_scan_tokens("LG 27 inch 4K Monitor")
    assert "monitor" in tokens
    assert "inch" in tokens
    assert "lg" not in tokens  # two letters
    assert "27" not in tokens  # digits
    assert "4k" not in tokens  # digits are excluded entirely


def test_raw_text_mentions_does_not_match_substrings() -> None:
    pages = ["GRN for Samsung Galaxy Tab S9 256GB Grey\nTotal line items: 2"]
    assert raw_text_mentions(pages, ["samsung", "graphite"]) == ["samsung"]
    # 'tab' must not match inside 'table'
    assert raw_text_mentions(["Table of contents"], ["tab"]) == []
    assert raw_text_mentions(["the tab is listed"], ["tab"]) == ["tab"]
    assert raw_text_mentions([], ["samsung"]) == []
    assert raw_text_mentions(pages, []) == []
