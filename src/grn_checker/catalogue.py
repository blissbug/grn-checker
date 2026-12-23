from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from .normalize import fuzzy_score, normalize_name
from .schemas import Evidence

CATALOGUE_EVIDENCE_PREFIX = "ev-cat-"


class PackFact(BaseModel):
    id: str
    product_id: str
    sku: str | None = None
    product_name: str
    normalized_name: str
    pack_unit: str
    base_unit: str
    pack_size: float
    note: str | None = None
    synthetic: bool = True
    catalogue_version: str = ""

    @property
    def evidence_id(self) -> str:
        return f"{CATALOGUE_EVIDENCE_PREFIX}{self.id}"


class CatalogueProduct(BaseModel):
    id: str
    sku: str | None = None
    name: str
    base_unit: str = "pcs"
    pack_facts: list[PackFact] = Field(default_factory=list)

    @property
    def normalized_name(self) -> str:
        return normalize_name(self.name)


class Catalogue(BaseModel):
    version: str = "none"
    synthetic: bool = True
    disclaimer: str = ""
    products: list[CatalogueProduct] = Field(default_factory=list)

    @property
    def facts(self) -> list[PackFact]:
        return [fact for product in self.products for fact in product.pack_facts]

    def fact_by_id(self, fact_id: str | None) -> PackFact | None:
        if not fact_id:
            return None
        for fact in self.facts:
            if fact.id == fact_id:
                return fact
        return None

    def exact_facts_for_name(self, product_name: str | None) -> list[PackFact]:
        norm = normalize_name(product_name)
        if not norm:
            return []
        return [fact for product in self.products if product.normalized_name == norm for fact in product.pack_facts]

    def exact_facts_for_line(self, product_name: str | None) -> list[PackFact]:
        return self.exact_facts_for_name(product_name)

    def search(self, query: str | None, limit: int = 5) -> list[CatalogueProduct]:
        norm = normalize_name(query)
        if not norm:
            return []
        scored: list[tuple[float, CatalogueProduct]] = []
        for product in self.products:
            haystack = product.normalized_name
            query_tokens = set(norm.split())
            product_tokens = set(haystack.split())
            if norm in haystack or haystack in norm:
                score = 1.0
            elif query_tokens and product_tokens:
                overlap = len(query_tokens & product_tokens) / len(query_tokens)
                score = max(overlap, fuzzy_score(query, product.name))
            else:
                score = fuzzy_score(query, product.name)
            if score >= 0.34:
                scored.append((round(score, 4), product))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [product for _, product in scored[:limit]]

    def evidence_for_fact(self, fact: PackFact) -> Evidence:
        size = f"{fact.pack_size:g}"
        quote = f"1 {fact.pack_unit} = {size} {fact.base_unit}"
        return Evidence(
            id=fact.evidence_id,
            source_type="catalogue",
            role="catalogue",
            label=f"Synthetic catalogue · {fact.product_name}",
            page=None,
            quote=quote,
            context_before=f"{fact.product_name} — ",
            context_after=f" ({fact.id}; catalogue {self.version})",
            valid=True,
            note=(fact.note or "Synthetic fixture pack fact; not real supplier master data."),
            catalogue_fact_id=fact.id,
        )


def load_catalogue(fixtures_dir: Path) -> Catalogue:
    path = fixtures_dir / "catalogue" / "catalogue.json"
    if not path.exists():
        return Catalogue(version="none", synthetic=True, disclaimer="No catalogue loaded.", products=[])
    raw = Catalogue.model_validate_json(path.read_text(encoding="utf-8"))
    version = raw.version
    products: list[CatalogueProduct] = []
    for product in raw.products:
        facts: list[PackFact] = []
        for fact in product.pack_facts:
            facts.append(
                fact.model_copy(
                    update={
                        "product_id": product.id,
                        "sku": product.sku,
                        "product_name": product.name,
                        "normalized_name": normalize_name(product.name),
                        "synthetic": True,
                        "catalogue_version": version,
                    }
                )
            )
        products.append(product.model_copy(update={"pack_facts": facts}))
    return raw.model_copy(update={"products": products})
