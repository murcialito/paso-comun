"""Lectura por tramo de las señales de franja y sección pública de Catastro (historia #467).

Dos señales internas miden, por pieza `via` de la capa de vías pecuarias, qué hay en su
franja: parcelas de Catastro que no son camino (#443, ADR 0087) y recintos agrícolas de
SIGPAC (#241, ADR 0071). Este módulo lee las dos sobre las mismas piezas y dice dónde
coinciden, **sin sumar ni combinar confianzas**. La coincidencia es solo interna.

La sección pública («Qué fuentes muestran parcelas dentro de la franja») sale únicamente de
la lectura de Catastro y de su procedencia: no tiene ningún campo de SIGPAC y su texto lo
aprobó el fundador el 2026-12-01. No cambia la tabla de convergencia de #240.

Solo stdlib. Ningún motivo de error repite un valor leído de un fichero.
"""

import hashlib
import math
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.domain.convergence import CONVERGENCE_WARNING, VALUE_TEXT
from parcel_intel.domain.discrepancy import Discrepancy
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import CATASTRO_ATTRIBUTION, TextValidation, banned_words_in
from parcel_intel.domain.published_discrepancy import LIVESTOCK_TRAIL_SOURCE

STRIP_SOURCES_METHOD = "fuentes_parcelas_franja@1"

StripSignalName = Literal[
    "parcela_en_franja", "ocupacion_franja_sigpac", "estrechamiento_via_pecuaria"
]
SignalOutcome = Literal["indicio", "sin_indicio", "no_evaluable", "sin_datos"]
SourceValue = Literal["indicio", "sin_indicio", "no_evaluable", "sin_cobertura"]
Coincidence = Literal["convergente", "solo_catastro", "solo_sigpac", "ninguna", "no_comparable"]
Confidence = Literal["alta", "media", "baja"]

_OUTCOMES = ("indicio", "sin_indicio", "no_evaluable", "sin_datos")
_CONFIDENCES = ("alta", "media", "baja")

# Motivos fijos (nunca un valor leído de un fichero).
REASON_NOT_AN_INDICIO = "no figura como indicio (sin indicio o pieza no evaluable)"
REASON_NO_DATA = "sin datos de la fuente en esta pieza"
REASON_NOT_EVALUABLE = "pieza por debajo del área mínima evaluable"


class StripSourcesMismatchError(ValueError):
    """Un fichero que lista todas las piezas no trae una pieza `via` de la capa."""

    def __init__(self) -> None:
        super().__init__("el fichero de la señal no trae una pieza de la capa")


class StripSectionNotPublishableError(ValueError):
    """La sección pública no se puede construir. `reason` es fijo, en castellano."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- Lectura de las dos señales ------------------------------------------------------------
@dataclass(frozen=True)
class PieceSignal:
    """Una feature de un fichero de señal de franja."""

    piece_id: str
    trail_code: str
    name: str
    outcome: SignalOutcome
    confidence: Confidence | None  # solo con indicio
    fraction: float | None  # núcleo (#443) o agrícola (#241); solo con indicio o sin_indicio

    def __post_init__(self) -> None:
        if self.outcome not in _OUTCOMES:
            raise ValueError("resultado de señal no reconocido")
        if self.confidence is not None and (
            self.outcome != "indicio" or self.confidence not in _CONFIDENCES
        ):
            raise ValueError("confianza solo con indicio y de las tres bandas")
        if self.fraction is not None:
            if self.outcome not in ("indicio", "sin_indicio"):
                raise ValueError("fracción solo con indicio o sin indicio")
            if not math.isfinite(self.fraction) or not 0.0 <= self.fraction <= 1.0:
                raise ValueError("fracción fuera de [0, 1]")


@dataclass(frozen=True)
class StripSignalFile:
    """Fichero interno de una señal de franja de un municipio."""

    signal: StripSignalName
    municipality_code: str
    method: str
    lists_all_pieces: bool  # True en #443 (todas las `via`); False en #241 (solo indicios)
    pieces: tuple[PieceSignal, ...]
    provenance: tuple[Provenance, ...]  # de Catastro o de SIGPAC, todas INTERNAL_ONLY

    def __post_init__(self) -> None:
        ids = [piece.piece_id for piece in self.pieces]
        if len(set(ids)) != len(ids):
            raise ValueError("piezas repetidas en el fichero de la señal")
        if not self.lists_all_pieces and any(p.outcome != "indicio" for p in self.pieces):
            raise ValueError("un fichero solo de indicios trae otro resultado")
        if any(p.redistribution is not Redistribution.INTERNAL_ONLY for p in self.provenance):
            raise ValueError("la procedencia de una señal de franja es de uso interno")

    def piece(self, piece_id: str) -> PieceSignal | None:
        for piece in self.pieces:
            if piece.piece_id == piece_id:
                return piece
        return None


@dataclass(frozen=True)
class SourceReading:
    """Lo que dice una fuente de una pieza. `reason` es un texto fijo."""

    value: SourceValue
    confidence: Confidence | None
    fraction: float | None
    reason: str | None


def reading_from_signal(
    signal: PieceSignal | None, file: StripSignalFile | None, absent_reason: str
) -> SourceReading:
    """Lectura de una pieza: sin fichero, `sin_cobertura` con `absent_reason`; un fichero
    que lista todas las piezas y no trae esta, `StripSourcesMismatchError`; uno solo de
    indicios que no la trae, `sin_indicio` («no es indicio»: el de #241 no distingue la
    astilla). `sin_datos` es `sin_cobertura` con motivo fijo; nunca se copia el motivo del
    fichero (lleva el texto del error de la tesela)."""
    if file is None:
        return SourceReading("sin_cobertura", None, None, absent_reason)
    if signal is None:
        if file.lists_all_pieces:
            raise StripSourcesMismatchError
        return SourceReading("sin_indicio", None, None, REASON_NOT_AN_INDICIO)
    if signal.outcome == "sin_datos":
        return SourceReading("sin_cobertura", None, None, REASON_NO_DATA)
    if signal.outcome == "no_evaluable":
        return SourceReading("no_evaluable", None, None, REASON_NOT_EVALUABLE)
    return SourceReading(signal.outcome, signal.confidence, signal.fraction, None)


def coincidence_of(catastro: SourceReading, sigpac: SourceReading) -> Coincidence:
    """Tabla de coincidencia. Nunca se suman ni se combinan confianzas."""
    c, s = catastro.value, sigpac.value
    if c == "indicio" and s == "indicio":
        return "convergente"
    if c == "indicio" and s == "sin_indicio":
        return "solo_catastro"
    if c == "sin_indicio" and s == "indicio":
        return "solo_sigpac"
    if c == "sin_indicio" and s == "sin_indicio":
        return "ninguna"
    return "no_comparable"


@dataclass(frozen=True)
class PieceStripSources:
    piece_id: str
    trail_code: str
    name: str
    catastro: SourceReading
    sigpac: SourceReading

    @property
    def coincidence(self) -> Coincidence:
        return coincidence_of(self.catastro, self.sigpac)


@dataclass(frozen=True)
class TramoStripSources:
    """Lectura de las dos señales en las piezas `via` de un tramo (INTERNA)."""

    tramo_id: str
    pieces: tuple[PieceStripSources, ...]  # >= 1, ordenadas por piece_id
    catastro_provenance: tuple[Provenance, ...]  # () sin fichero de #443
    sigpac_provenance: tuple[Provenance, ...]  # () sin fichero de #241
    catastro_method: str | None
    sigpac_method: str | None
    method: str = STRIP_SOURCES_METHOD

    def __post_init__(self) -> None:
        ids = [piece.piece_id for piece in self.pieces]
        if not ids or ids != sorted(set(ids)):
            raise ValueError("un tramo lleva piezas ordenadas por id, sin repetir y al menos una")

    @property
    def convergent(self) -> bool:
        return any(piece.coincidence == "convergente" for piece in self.pieces)


def discrepancy_livestock_piece_ids(discrepancies: Iterable[Discrepancy]) -> tuple[str, ...]:
    """Ids de pieza de vías pecuarias del sujeto y las contrapartes (regla de
    `indicio_livestock_trail_ids`, ADR 0088 §1), ordenados y sin repetir."""
    ids: set[str] = set()
    for discrepancy in discrepancies:
        if discrepancy.subject.source.kind == LIVESTOCK_TRAIL_SOURCE:
            ids.add(discrepancy.subject.trail_id)
        if discrepancy.counterpart_source.kind == LIVESTOCK_TRAIL_SOURCE:
            ids.update(trail.trail_id for trail in discrepancy.counterpart_trails)
    return tuple(sorted(ids))


# --- Sección pública (aprobada por el fundador el 2026-12-01) ------------------------------
STRIP_PARCELS_TITLE = "Qué fuentes muestran parcelas dentro de la franja"
CATASTRO_STRIP_PARCEL_TEXT = (
    "Según Catastro, parte de la franja de este tramo cae en parcelas que no "
    "figuran como camino. Está por comprobar, no es un dictamen"
)
PUBLIC_CATASTRO_CITATION = "Dirección General del Catastro, {fecha}"

STRIP_PARCELS_TEXT_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 12, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/1125#issuecomment-8224352598",
    text_hash="22f169a31d9ea39101b734b045082a195a105cdb54344120d19bbbf407d8e5e0",
)
"""Marca de aprobación del fundador (comentario de #445)."""

PublicStripValue = Literal["indicio", "sin_cobertura"]
_PUBLIC_VALUES = ("indicio", "sin_cobertura")
_CITATION_RE = re.compile(r"Dirección General del Catastro, [0-9]{2}/[0-9]{2}/[0-9]{4}")


def strip_parcels_text_fingerprint() -> str:
    """Texto canónico de lo que aprobó el fundador."""
    return "\n".join(
        (
            f"TITULO|{STRIP_PARCELS_TITLE}",
            f"INDICIO|{CATASTRO_STRIP_PARCEL_TEXT}",
            f"SIN_COBERTURA|{VALUE_TEXT['sin_cobertura']}",
            f"AVISO|{CONVERGENCE_WARNING}",
            f"ATRIBUCION|{CATASTRO_ATTRIBUTION}",
        )
    )


def compute_strip_parcels_text_hash() -> str:
    return hashlib.sha256(strip_parcels_text_fingerprint().encode("utf-8")).hexdigest()


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _fail(reason: str) -> None:
    raise StripSectionNotPublishableError(reason)


@dataclass(frozen=True)
class PublicStripParcelSection:
    """Sección pública de Catastro. No tiene ningún campo de SIGPAC."""

    title: str
    value: PublicStripValue
    text: str
    citation: str | None  # solo con indicio
    attribution: str | None  # CATASTRO_ATTRIBUTION, solo con indicio
    warning: str
    method: str

    def __post_init__(self) -> None:
        if self.title != STRIP_PARCELS_TITLE:
            _fail("título que no es el aprobado")
        if self.value not in _PUBLIC_VALUES:
            _fail("valor de sección no reconocido")
        if self.warning != CONVERGENCE_WARNING or self.method != STRIP_SOURCES_METHOD:
            _fail("aviso o método que no son los fijos")
        if self.value == "indicio":
            if self.text != CATASTRO_STRIP_PARCEL_TEXT:
                _fail("texto que no es el aprobado")
            if self.citation is None or not _CITATION_RE.fullmatch(self.citation):
                _fail("cita sin la forma «Dirección General del Catastro, dd/mm/aaaa»")
            if self.attribution != CATASTRO_ATTRIBUTION:
                _fail("atribución que no es la de Catastro")
        else:
            if self.text != VALUE_TEXT["sin_cobertura"]:
                _fail("texto que no es el aprobado")
            if self.citation is not None or self.attribution is not None:
                _fail("una sección sin cobertura no lleva cita ni atribución")
        every = " ".join(
            part
            for part in (self.title, self.text, self.citation, self.attribution, self.warning)
            if part is not None
        )
        folded = _fold(every)
        if banned_words_in(every) or any(_fold(term) in folded for term in OWNERSHIP_TERMS):
            _fail("texto con una palabra vetada")
        if "sigpac" in folded or "recinto" in folded:
            _fail("texto que nombra una fuente interna")
        if CADASTRAL_REFERENCE_RE.search(every) or PARCEL_LOCATOR_RE.search(every):
            _fail("texto con algo con forma de referencia o localizador de parcela")


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def public_strip_parcel_section(tramo: TramoStripSources) -> PublicStripParcelSection | None:
    """Sección pública de un tramo. Solo lee `pieces[*].catastro` y `catastro_provenance`:
    `indicio` si alguna pieza lo tiene (cita con la fecha de descarga más antigua);
    `sin_cobertura` si no y alguna no tiene cobertura; si no, `None` (no hay texto aprobado
    que diga «sin indicio», y decirlo sería una afirmación)."""
    values = [piece.catastro.value for piece in tramo.pieces]
    if "indicio" in values:
        if not tramo.catastro_provenance:
            raise StripSectionNotPublishableError("indicio sin procedencia de Catastro")
        oldest = min(p.retrieved_at for p in tramo.catastro_provenance)
        return PublicStripParcelSection(
            title=STRIP_PARCELS_TITLE,
            value="indicio",
            text=CATASTRO_STRIP_PARCEL_TEXT,
            citation=PUBLIC_CATASTRO_CITATION.format(fecha=_format_date(oldest)),
            attribution=CATASTRO_ATTRIBUTION,
            warning=CONVERGENCE_WARNING,
            method=STRIP_SOURCES_METHOD,
        )
    if "sin_cobertura" in values:
        return PublicStripParcelSection(
            title=STRIP_PARCELS_TITLE,
            value="sin_cobertura",
            text=VALUE_TEXT["sin_cobertura"],
            citation=None,
            attribution=None,
            warning=CONVERGENCE_WARNING,
            method=STRIP_SOURCES_METHOD,
        )
    return None


def strip_parcels_texts_approved() -> bool:
    """La marca de #445 coincide con los textos de hoy."""
    return STRIP_PARCELS_TEXT_VALIDATION.text_hash == compute_strip_parcels_text_hash()


def public_strip_parcel_section_for_piece(
    catastro_provenance: Iterable[Provenance],
) -> PublicStripParcelSection:
    """Sección `indicio` de una pieza entera con `parcela_en_franja` aprobada (#446): misma
    sección, texto y cita que la de un tramo (#467). Sin procedencia de Catastro o con los
    textos sin visto bueno, `StripSectionNotPublishableError`."""
    provenance = tuple(catastro_provenance)
    if not provenance:
        raise StripSectionNotPublishableError("indicio sin procedencia de Catastro")
    if not strip_parcels_texts_approved():
        raise StripSectionNotPublishableError("textos de la sección sin el visto bueno vigente")
    oldest = min(p.retrieved_at for p in provenance)
    return PublicStripParcelSection(
        title=STRIP_PARCELS_TITLE,
        value="indicio",
        text=CATASTRO_STRIP_PARCEL_TEXT,
        citation=PUBLIC_CATASTRO_CITATION.format(fecha=_format_date(oldest)),
        attribution=CATASTRO_ATTRIBUTION,
        warning=CONVERGENCE_WARNING,
        method=STRIP_SOURCES_METHOD,
    )


def public_strip_parcel_section_properties(section: PublicStripParcelSection) -> dict[str, object]:
    return {
        "titulo": section.title,
        "valor": section.value,
        "texto": section.text,
        "cita": section.citation,
        "atribucion": section.attribution,
        "aviso": section.warning,
        "metodo": section.method,
    }
