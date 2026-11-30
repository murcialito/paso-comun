"""Constructores sintéticos para la anchura oficial de la ficha de inventario (#290).

Órdenes y catálogos de anchura con la forma de #283 (municipio sintético 28180, como sus
tests), elementos coincidentes con la forma de `LivestockTrailMatch` (#292) y el catálogo
normativo real o con la cita del art. 4 cambiada. Sin red.
"""

import dataclasses
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from parcel_intel.adapters.curated_legal_widths.files import CuratedLegalWidthCatalog
from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.domain import inventory_official_width as module
from parcel_intel.domain.inventory_connections import LivestockTrailMatch, MatchedLivestockElement
from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    ClassificationOrder,
    ClassifiedLivestockTrail,
    LegalWidth,
    LegalWidthCatalog,
    LivestockTrailClass,
    OrderKind,
    boe_record_url,
)
from parcel_intel.domain.normative_citation import (
    NormativeCatalog,
    build_catalog,
    text_fingerprint,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation

ROOT = Path(__file__).resolve().parents[3]
CURATED_WIDTHS = ROOT / "curated" / "vias_pecuarias"
CURATED_NORMATIVE = ROOT / "curated" / "normativa"
LAYER_28052 = Path(__file__).resolve().parent / "vias_pecuarias_28052.json"

MUNICIPIO = "28180"
PDF = "https://www.boe.es/boe/dias/1969/10/16/pdfs/A16179-16179.pdf"
ORDEN = "BOE-A-1969-49149"
ORDEN_MODIFICACION = "BOE-A-1980-11111"


def orden(
    identifier: str = ORDEN, *, survey_clause: bool = False, kind: OrderKind = "clasificacion"
) -> ClassificationOrder:
    return ClassificationOrder(
        identifier=identifier,
        kind=kind,
        order_date=date(1969, 10, 8),
        record_url=boe_record_url(identifier),
        pdf_url=PDF,
        attribution=BOE_ATTRIBUTION,
        survey_clause=survey_clause,
        provenance=Provenance(
            BOE_SOURCE, PDF, date(2026, 11, 27), BOE_REUSE_LICENSE, Redistribution.INTERNAL_ONLY
        ),
    )


def via(
    name: str,
    *widths: LegalWidth,
    order: ClassificationOrder | None = None,
    trail_class: LivestockTrailClass = "vereda",
) -> ClassifiedLivestockTrail:
    return ClassifiedLivestockTrail(
        name=name,
        trail_class=trail_class,
        municipality_code=MUNICIPIO,
        widths=widths or (LegalWidth(1, "fijada_en_orden", 20.89),),
        order=order or orden(),
    )


def catalogo(*trails: ClassifiedLivestockTrail) -> LegalWidthCatalog:
    orders: list[ClassificationOrder] = []
    for trail in trails:
        if trail.order not in orders:
            orders.append(trail.order)
    return LegalWidthCatalog(MUNICIPIO, tuple(orders), trails)


def elemento(
    identifier: str | None, name: str | None, trail_type: str | None
) -> MatchedLivestockElement:
    return MatchedLivestockElement(identifier=identifier, name=name, trail_type=trail_type)


def coincidencia(*elements: MatchedLivestockElement, name: str | None = "") -> LivestockTrailMatch:
    """Vía coincidente; por defecto el nombre del grupo es el del primer elemento."""
    group_name = elements[0].name if name == "" else name
    return LivestockTrailMatch(
        name=group_name, elements=tuple(sorted(elements, key=MatchedLivestockElement.sort_key))
    )


def normativa_real() -> NormativeCatalog:
    return CuratedNormativeCatalogFile(CURATED_NORMATIVE).catalog()


def anchuras_reales(municipio: str) -> LegalWidthCatalog | None:
    return CuratedLegalWidthCatalog(CURATED_WIDTHS).get_catalog(municipio)


def normativa_sin_art4() -> NormativeCatalog:
    real = normativa_real()
    citas = [c for c in real.citations if c.citation_id != module.LAW_CITATION_ID]
    return build_catalog(real.version, citas)


def normativa_con_texto_art4(text: str) -> NormativeCatalog:
    real = normativa_real()
    citas = [
        dataclasses.replace(c, text=text, text_sha256=text_fingerprint(text))
        if c.citation_id == module.LAW_CITATION_ID
        else c
        for c in real.citations
    ]
    return build_catalog(real.version, citas)


def capa_28052() -> list[dict[str, str]]:
    """id, nombre y tipo de las features publicadas de 28052 (fixture de CA19)."""
    data = json.loads(LAYER_28052.read_text(encoding="utf-8"))
    features: list[dict[str, str]] = data["features"]
    return features


@contextmanager
def textos_aprobados() -> Iterator[None]:
    """Simula el visto bueno del fundador con la huella actual (solo en tests)."""
    original = module.OFFICIAL_WIDTH_TEXT_VALIDATION
    module.OFFICIAL_WIDTH_TEXT_VALIDATION = TextValidation(
        validated_by_founder=date(2026, 11, 29),
        validation_url="https://example.invalid/aprobacion-de-prueba",
        text_hash=module.compute_official_width_text_hash(),
    )
    try:
        yield
    finally:
        module.OFFICIAL_WIDTH_TEXT_VALIDATION = original
