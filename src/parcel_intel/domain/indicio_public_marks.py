"""Tipos de la marca pública de revisión y de campo de un tramo de indicio — historia #735,
ADR 0129; enmendado por el ADR 0153 (#871): un rechazo vigente ya no da marca, retira el
tramo de lo publicado. Módulo ligero (sin imports de revisión ni de campo) para que
`published_discrepancy` pueda importarlo sin ciclos. Solo stdlib y `domain`."""

from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.field_check_texts import PublicFieldMark
from parcel_intel.domain.public_card import TextValidation

PublicReviewState = Literal["revisado"]
"""Único estado público de la marca de revisión (ADR 0153 §3)."""
ReviewOutcome = Literal["revisado", "retirado"]
"""Resultado de la revisión de un tramo: «revisado» da marca; «retirado» no se publica."""


@dataclass(frozen=True)
class PublicReviewMark:
    estado: PublicReviewState
    texto: str  # REVIEWED_MARK_TEXT


@dataclass(frozen=True)
class PublicInformativeMark:
    """Clave `informativo` de un tramo «revisado» con calificativos informativos vigentes
    (#825, ADR 0145): solo los textos aprobados, nunca el identificador del calificativo."""

    textos: tuple[str, ...]  # no vacía, sin repetidos, en el orden de INDICIO_QUALIFIERS

    def __post_init__(self) -> None:
        if not self.textos or len(set(self.textos)) != len(self.textos):
            raise ValueError("PublicInformativeMark: textos vacíos o repetidos")


@dataclass(frozen=True)
class IndicioPublicMarks:
    tramo_id: str
    review: PublicReviewMark | None
    field: PublicFieldMark | None
    informative: PublicInformativeMark | None = None


@dataclass(frozen=True)
class IndicioReviewNotes:
    """Bloque `revision_indicios` del `.procedencia.json` y avisos de la CLI."""

    reviewed: int
    withdrawn: int  # tramos con rechazo vigente: no se publican (#871, ADR 0153)
    unmarked: int
    field_marks: int
    validation: TextValidation | None  # marca vigente de los textos; None sin marcas de revisión
    # Solo para la CLI (no se publican):
    stale_reviews: int = 0
    orphan_reviews: int = 0
    stale_checks: int = 0
    orphan_checks: int = 0
    # Bloque `indicios_informativos` (#825, ADR 0145): tramos informativos y marca de sus textos.
    informative: int = 0
    informative_validation: TextValidation | None = None


@dataclass(frozen=True)
class IndicioPublicMarking:
    """Lo que la revisión y el campo hacen con la colección de un municipio (#871, ADR 0153):
    las marcas de los tramos que siguen, los `tramo_id` que se retiran (en el orden de la
    colección) y las notas (None sin revisiones ni comprobaciones)."""

    marks: tuple[IndicioPublicMarks, ...]
    retired: tuple[str, ...]
    notes: IndicioReviewNotes | None
