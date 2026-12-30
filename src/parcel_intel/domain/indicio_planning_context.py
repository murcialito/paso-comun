"""Contexto de planeamiento en la ficha del indicio (historia #403, ADR 0124).

Por feature publicada de un indicio sobre vía pecuaria (un tramo sobre el eje o, sin eje, el
pseudo-eje) se miden los metros dentro de la unión de los polígonos `parcelacion_catalogada`
de la capa derivada de planeamiento (#398, con huecos desde #494). Con >= 10 m (valor inicial
NO validado) la feature lleva un bloque con una frase fija, los metros redondeados y el
instrumento de planeamiento citado literalmente; nunca la geometría, el id ni el texto oficial
de la zona.

La frase es texto público propio y lleva marca del fundador por huella
(`PLANNING_CONTEXT_TEXT_VALIDATION`). Sin la marca, o con otra huella, no se lee la capa ni sale
ningún bloque, y nada falla (patrón «sin bloqueo» de #682).

Solo stdlib; no importa ningún módulo de publicación (lecciones de #316 y #399).
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_zone import PlanningZone
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation, banned_words_in

PLANNING_CONTEXT_METHOD: Final = "planeamiento_indicio@1"
PLANNING_CONTEXT_CATEGORY: Final = "parcelacion_catalogada"
PLANNING_CONTEXT_MIN_M: Final = 10.0
"""Metros mínimos dentro de la zona para que salga la línea. Valor inicial NO validado
(decisión 3 del fundador, 2026-12-08); se anota en el `.procedencia.json`."""
PLANNING_CONTEXT_MIN_M_VALIDATED: Final = False

# --- Textos y marca ------------------------------------------------------------------------

PLANNING_CONTEXT_TEMPLATE: Final = (
    "Contexto por comprobar: unos {metros} m de este tramo cruzan una zona que el planeamiento "
    "municipal ({instrumentos}) clasifica como parcelación catalogada; se ve en la capa "
    "«Planeamiento». La comprobación es consultar a la Comunidad de Madrid si la vía pecuaria "
    "está deslindada o si se modificó su trazado."
)
"""Aprobada literalmente por el fundador (issue #403, 2026-12-08): con un instrumento, el texto
que sale es el aprobado con `{instrumento}, {año}` en el paréntesis."""
PLANNING_CONTEXT_INSTRUMENT: Final = "{instrumento}, {anio}"
"""Literal de `DS_DOCU` (sin tocar) y año de `FC_AC`."""
PLANNING_CONTEXT_INSTRUMENT_SEPARATOR: Final = "; "

PLANNING_CONTEXT_TEXTS: Final[dict[str, str]] = {
    "PLANTILLA": PLANNING_CONTEXT_TEMPLATE,
    "INSTRUMENTO": PLANNING_CONTEXT_INSTRUMENT,
    "SEPARADOR": PLANNING_CONTEXT_INSTRUMENT_SEPARATOR,
}

PLANNING_CONTEXT_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/1125#issuecomment-8224352598",
    text_hash="d5dc6aad6f15c0e7ace618867b9f409b5a94209a5b8c680bd2ee85b2a724180b",
)
"""Marca del visto bueno del fundador: fecha, URL y sha256 de
`planning_context_text_fingerprint`. Si cambia un texto, la huella deja de casar y la línea
deja de publicarse hasta un visto bueno nuevo."""


def planning_context_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador: «CLAVE|texto» ordenado por clave."""
    return "\n".join(
        f"{key}|{PLANNING_CONTEXT_TEXTS[key]}" for key in sorted(PLANNING_CONTEXT_TEXTS)
    )


def compute_planning_context_text_hash() -> str:
    return hashlib.sha256(planning_context_text_fingerprint().encode("utf-8")).hexdigest()


def planning_context_texts_approved(validation: TextValidation | None) -> bool:
    """La marca existe y su huella es la de los textos de hoy."""
    return validation is not None and validation.text_hash == compute_planning_context_text_hash()


def planning_context_text_problems() -> tuple[str, ...]:
    """Una entrada «CLAVE: palabra» por palabra vetada en cada texto (CA9)."""
    return tuple(
        f"{key}: {word}"
        for key in sorted(PLANNING_CONTEXT_TEXTS)
        for word in banned_words_in(PLANNING_CONTEXT_TEXTS[key])
    )


# --- Medida y bloque publicable ------------------------------------------------------------


class InvalidPlanningContextError(ValueError):
    """Un bloque de contexto de planeamiento no cumple sus invariantes (mensajes sin valores)."""


@dataclass(frozen=True)
class LineAreaLengths:
    """Lo que devuelve `LineAreaLengthPort` para una línea."""

    per_zone: tuple[float, ...]  # metros dentro de cada zona, en su orden
    union: float  # metros dentro de la unión (lo que se publica)


@dataclass(frozen=True)
class PlanningInstrumentCitation:
    instrument: str  # DS_DOCU literal
    instrument_date: date  # FC_AC

    def __post_init__(self) -> None:
        if not self.instrument:
            raise InvalidPlanningContextError("instrumento de planeamiento vacío")


def render_planning_context(metres: int, instruments: Sequence[PlanningInstrumentCitation]) -> str:
    """La frase publicada: la plantilla con los metros y los instrumentos en su orden."""
    if not instruments:
        raise InvalidPlanningContextError("contexto de planeamiento sin instrumento")
    cited = PLANNING_CONTEXT_INSTRUMENT_SEPARATOR.join(
        PLANNING_CONTEXT_INSTRUMENT.format(
            instrumento=item.instrument, anio=f"{item.instrument_date.year:04d}"
        )
        for item in instruments
    )
    return PLANNING_CONTEXT_TEMPLATE.format(metros=metres, instrumentos=cited)


@dataclass(frozen=True)
class PublishedPlanningContext:
    """Bloque `planeamiento` de una feature: sin geometría, id ni texto oficial de la zona."""

    category: Literal["parcelacion_catalogada"]
    metres_inside: int  # round(union), >= 10
    text: str  # render_planning_context(...)
    instruments: tuple[PlanningInstrumentCitation, ...]  # únicos, ordenados (fecha, texto)
    consulted_on: date  # fecha de descarga de la capa

    def __post_init__(self) -> None:
        object.__setattr__(self, "instruments", tuple(self.instruments))
        if self.category != PLANNING_CONTEXT_CATEGORY:
            raise InvalidPlanningContextError("categoría de planeamiento no admitida")
        if isinstance(self.metres_inside, bool) or not isinstance(self.metres_inside, int):
            raise InvalidPlanningContextError("metros dentro: se esperaba un entero")
        if self.metres_inside < PLANNING_CONTEXT_MIN_M:
            raise InvalidPlanningContextError("metros dentro por debajo del umbral")
        if not self.instruments:
            raise InvalidPlanningContextError("contexto de planeamiento sin instrumento")
        if self.text != render_planning_context(self.metres_inside, self.instruments):
            raise InvalidPlanningContextError("el texto no es el de la plantilla")


def planning_context_for_feature(
    lengths: LineAreaLengths, zones: Sequence[PlanningZone], consulted_on: date
) -> PublishedPlanningContext | None:
    """Pura. None si la línea va menos de `PLANNING_CONTEXT_MIN_M` dentro de la unión; si no,
    el bloque con los instrumentos de las zonas que la línea cruza (`per_zone > 0`)."""
    if len(lengths.per_zone) != len(zones):
        raise ValueError("una medida por zona")
    if lengths.union < 0.0 or any(value < 0.0 for value in lengths.per_zone):
        raise ValueError("medida negativa")
    if lengths.union < PLANNING_CONTEXT_MIN_M:
        return None
    instruments = sorted(
        {
            (zone.instrument_date, zone.instrument)
            for zone, inside in zip(zones, lengths.per_zone, strict=True)
            if inside > 0.0
        }
    )
    if not instruments:
        raise ValueError("la unión cruza la línea sin ninguna zona que la cruce")
    citations = tuple(
        PlanningInstrumentCitation(instrument=text, instrument_date=when)
        for when, text in instruments
    )
    metres = round(lengths.union)
    return PublishedPlanningContext(
        category=PLANNING_CONTEXT_CATEGORY,
        metres_inside=metres,
        text=render_planning_context(metres, citations),
        instruments=citations,
        consulted_on=consulted_on,
    )


def is_planning_context_zone(zone: PlanningZone) -> bool:
    return zone.category is PlanningCategory.PARCELACION_CATALOGADA


# --- Notas del .procedencia.json ------------------------------------------------------------

PlanningContextStatus = Literal["disponible", "sin_capa", "no_redistribuible", "sin_marca"]


@dataclass(frozen=True)
class PlanningContextNotes:
    """Bloque `planeamiento` del `.procedencia.json` (CA5): sin ids ni geometría."""

    status: PlanningContextStatus
    method: str
    min_metres: float
    validation: TextValidation | None
    layer_provenance: Provenance | None  # solo con `disponible` (y zonas) o `no_redistribuible`
    with_block: int  # features con la línea
    below_threshold: int  # features que cruzan menos de `min_metres`
    without_livestock_trail: int  # features que cruzan >= umbral sin ser de vía pecuaria
