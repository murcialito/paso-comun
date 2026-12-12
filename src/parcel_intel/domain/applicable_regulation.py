"""Bloque «Normativa aplicable» del dossier — historia #189.

Función pura: del catálogo ya cargado (#187) y los tipos de fuente de un indicio saca el texto
fijo aprobado por el fundador más las citas literales de esos tipos, sin repetir ninguna y en
orden de `citation_id`. No interpreta la norma, no lee ficheros y no recibe nada de fincas,
tramos ni municipios. Sin citas devuelve `None`: el dossier omite la sección (decisión del
fundador, 2026-11-28).

Solo stdlib; importa solo de `domain`.
"""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import get_args

from parcel_intel.domain.normative_citation import (
    CitationAttribution,
    NormativeCatalog,
    NormativeCitation,
    citation_attribution,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.trail import SourceKind

APPLICABLE_REGULATION_TEXT = (
    "Normas que regulan este tipo de bien. "
    "Su aplicación a este tramo corresponde a la administración."
)

APPLICABLE_REGULATION_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 11, 28),
    validation_url="https://github.com/murcialito/paso-comun/issues/189#issuecomment-7246137418",
    text_hash="779a545cbf637450ec0dbd3ee91d6b7f19be86a40288cb56ffeafa936fa41e30",
)

# Palabras que el texto propio del bloque no puede llevar (el literal citado sí, CA5).
ACCUSATORY_WORDS = ("incumple", "infringe", "vulnera", "contraviene")


class InvalidApplicableRegulationError(ValueError):
    """Entrada no válida; el mensaje nunca repite el valor recibido."""


def compute_text_hash() -> str:
    return hashlib.sha256(APPLICABLE_REGULATION_TEXT.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CitedNorm:
    citation_id: str
    norm_title: str
    article: str
    text: str
    url: str
    retrieved_at: date
    attribution: CitationAttribution


@dataclass(frozen=True)
class ApplicableRegulationBlock:
    fixed_text: str
    citations: tuple[CitedNorm, ...]


def _cited(citation: NormativeCitation) -> CitedNorm:
    return CitedNorm(
        citation_id=citation.citation_id,
        norm_title=citation.norm_title,
        article=citation.article,
        text=citation.text,
        url=citation.url,
        retrieved_at=citation.retrieved_at,
        attribution=citation_attribution(citation),
    )


def build_applicable_regulation(
    catalog: NormativeCatalog, source_kinds: Iterable[SourceKind]
) -> ApplicableRegulationBlock | None:
    """Bloque para las fuentes de un indicio, o `None` si ningún tipo tiene citas."""
    if isinstance(source_kinds, str):
        raise InvalidApplicableRegulationError(
            "tipos de fuente: debe ser una colección de tipos, no un texto"
        )
    valid = get_args(SourceKind)
    kinds: set[SourceKind] = set()
    for kind in source_kinds:
        if not isinstance(kind, str) or kind not in valid:
            raise InvalidApplicableRegulationError(
                f"tipo de fuente no reconocido (válidos: {', '.join(sorted(valid))})"
            )
        kinds.add(kind)
    chosen: dict[str, NormativeCitation] = {}
    for kind in sorted(kinds):
        for citation in catalog.for_source(kind):
            chosen.setdefault(citation.citation_id, citation)
    if not chosen:
        return None
    return ApplicableRegulationBlock(
        fixed_text=APPLICABLE_REGULATION_TEXT,
        citations=tuple(_cited(chosen[cid]) for cid in sorted(chosen)),
    )


def render_applicable_regulation(block: ApplicableRegulationBlock) -> str:
    """Texto plano determinista: sin fecha de generación ni nada ajeno al catálogo."""
    parts = [block.fixed_text]
    for cited in block.citations:
        attribution = cited.attribution
        parts.append(
            "\n".join(
                (
                    f"{cited.norm_title}. {cited.article}",
                    f"«{cited.text}»",
                    f"URL oficial: {cited.url}",
                    f"Consultado: {cited.retrieved_at.isoformat()}",
                    f"{attribution.source_notice}. "
                    f"{attribution.date_label}: {attribution.last_updated.isoformat()}",
                    attribution.informative_notice,
                )
            )
        )
    return "\n\n".join(parts) + "\n"
