from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .schemas import Issue

_WS_RE = re.compile(r"\s+")
_ALPHA_DIGIT_RE = re.compile(r"(?<=[a-z])(?=\d)|(?<=[0-9])(?=[a-z])")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# Words that add little matching signal. Applied only to fuzzy candidates and absence checks.
STOPWORDS = {
    "a",
    "an",
    "and",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}


def compact_ws(value: str) -> str:
    return _WS_RE.sub(" ", value).strip()


def normalize_identifier(value: str | None) -> str:
    """Normalize document numbers / SKUs for equality checks."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value).casefold().strip()
    return _NON_ALNUM.sub("", text)


def normalize_name(value: str | None) -> str:
    """Normalize a product description for deterministic name comparison.

    Handles case, punctuation, separators, and alpha/digit boundaries so
    ``Buds2`` equals ``Buds 2`` and ``USB-C`` equals ``USB C``.
    """
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = text.replace("&", " and ")
    text = _NON_ALNUM.sub(" ", text)
    text = _ALPHA_DIGIT_RE.sub(" ", text)
    return compact_ws(text)


def name_tokens(value: str | None, *, drop_stopwords: bool = True) -> list[str]:
    tokens = normalize_name(value).split()
    if drop_stopwords:
        tokens = [t for t in tokens if t not in STOPWORDS]
    return tokens


def fuzzy_score(left: str | None, right: str | None) -> float:
    """Similarity in [0, 1] combining sequence similarity and token set overlap."""
    nl, nr = normalize_name(left), normalize_name(right)
    if not nl or not nr:
        return 0.0
    if nl == nr:
        return 1.0
    seq = SequenceMatcher(None, nl, nr).ratio()
    tl, tr = set(name_tokens(left)), set(name_tokens(right))
    if tl and tr:
        jaccard = len(tl & tr) / len(tl | tr)
        containment = len(tl & tr) / min(len(tl), len(tr))
        token_score = max(jaccard, containment * 0.9)
    else:
        token_score = 0.0
    return round(max(seq, token_score), 4)


def absence_scan_tokens(value: str | None) -> list[str]:
    """Distinctive tokens used to conservatively challenge an absence claim."""
    return [t for t in name_tokens(value) if len(t) >= 3 and not t.isdigit()]


def raw_text_mentions(page_texts: list[str], tokens: list[str]) -> list[str]:
    """Return distinctive tokens that appear as whole tokens in raw GRN text."""
    if not tokens:
        return []
    haystack = normalize_name(" \n ".join(page_texts))
    hay_tokens = set(haystack.split())
    joined = " " + haystack + " "
    hits: list[str] = []
    for token in tokens:
        if token in hay_tokens or f" {token} " in joined:
            hits.append(token)
    return hits


def issue(code: str, message: str, field: str | None = None) -> Issue:
    return Issue(code=code, message=message, field=field)
