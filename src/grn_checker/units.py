from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

UnitKind = Literal["count", "pack"]

_COUNT_ALIASES: dict[str, tuple[str, ...]] = {
    "pcs": ("pcs", "pc", "piece", "pieces", "nos", "no.s"),
    "unit": ("unit", "units", "ea", "each", "item", "items"),
    "bottle": ("bottle", "bottles", "btl", "btls"),
}

_PACK_ALIASES: dict[str, tuple[str, ...]] = {
    "carton": ("carton", "cartons", "ctn", "ctns"),
    "box": ("box", "boxes"),
    "case": ("case", "cases"),
    "pack": ("pack", "packs", "pk", "pkt", "packet", "packets"),
    "crate": ("crate", "crates"),
}

_DISPLAY = {
    "pcs": "pcs",
    "unit": "units",
    "bottle": "bottles",
    "carton": "cartons",
    "box": "boxes",
    "case": "cases",
    "pack": "packs",
    "crate": "crates",
}

_ALIAS_TO_CANONICAL: dict[str, tuple[str, UnitKind]] = {}
for _canonical, _aliases in _COUNT_ALIASES.items():
    for _alias in _aliases:
        _ALIAS_TO_CANONICAL[_alias] = (_canonical, "count")
for _canonical, _aliases in _PACK_ALIASES.items():
    for _alias in _aliases:
        _ALIAS_TO_CANONICAL[_alias] = (_canonical, "pack")


@dataclass(frozen=True)
class UnitInfo:
    raw: str | None
    canonical: str | None
    kind: UnitKind | None


def _clean_token(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold().strip()
    return text.strip(".,;:()[]{}")


def unit_info(unit: str | None) -> UnitInfo:
    raw = unit.strip() if isinstance(unit, str) else None
    if not raw:
        return UnitInfo(raw, None, None)
    tokens = [t for t in raw.casefold().replace("_", " ").replace("-", " ").split() if t]
    if not tokens:
        return UnitInfo(raw, None, None)
    # Try the full phrase first (e.g. "no.s"), then the leading token. Only allow a
    # trailing token (e.g. "50 pcs") when the leading token is a quantity, so an
    # arbitrary phrase like "unknown unit" is not misread as a recognised unit.
    candidates = [" ".join(tokens), _clean_token(tokens[0])]
    if re.fullmatch(r"\d+(?:[.,]\d+)?", tokens[0]):
        candidates.append(_clean_token(tokens[-1]))
    for candidate in candidates:
        match = _ALIAS_TO_CANONICAL.get(candidate)
        if match:
            return UnitInfo(raw, match[0], match[1])
    return UnitInfo(raw, None, None)


def canonical_unit(unit: str | None) -> str | None:
    return unit_info(unit).canonical


def unit_kind(unit: str | None) -> UnitKind | None:
    return unit_info(unit).kind


def display_unit(canonical: str | None) -> str:
    if not canonical:
        return "units"
    return _DISPLAY.get(canonical, canonical)


def unit_aliases(canonical: str | None) -> set[str]:
    if not canonical:
        return set()
    aliases: set[str] = {canonical}
    for alias, (canon, _kind) in _ALIAS_TO_CANONICAL.items():
        if canon == canonical:
            aliases.add(alias)
    return aliases


def unit_mentioned_in_quote(unit: str | None, quote: str | None) -> bool:
    info = unit_info(unit)
    if not quote:
        return False
    quote_norm = unicodedata.normalize("NFKC", quote).casefold()
    quote_tokens = set(quote_norm.replace(".", " ").replace(",", " ").split())
    if info.canonical:
        aliases = unit_aliases(info.canonical)
        if any(a in quote_tokens or a in quote_norm for a in aliases):
            return True
        # Multi-word raw unit (e.g. "no.s") fallback.
        if info.raw and info.raw.casefold() in quote_norm:
            return True
        return False
    return bool(info.raw and info.raw.casefold() in quote_norm)


def count_compatible(left: str | None, right: str | None) -> bool:
    a, b = unit_info(left), unit_info(right)
    return a.kind == "count" and b.kind == "count"


def same_pack_unit(left: str | None, right: str | None) -> bool:
    a, b = unit_info(left), unit_info(right)
    return a.kind == "pack" and b.kind == "pack" and a.canonical == b.canonical
