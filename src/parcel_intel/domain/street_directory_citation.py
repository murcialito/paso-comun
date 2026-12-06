"""Cita «consta en el callejero oficial» en los indicios publicados (historia #625, ADR 0117).

Usa la capa INTERNA de caminos del Callejero de la Comunidad de Madrid (#624, ADR 0114). Por
feature publicada de un indicio (un tramo sobre el eje o, sin eje, el pseudo-eje del indicio)
se miden los metros a <= 10 m del eje de cada vial y de su unión; hay cita si la unión cubre
>= 50 m y >= 0,5 de la longitud (valores iniciales NO validados, decisión 3 del fundador).

La cita es una fila INFORMATIVA de la tabla de convergencia, fuera de `ConvergenceTable`: no
cambia la confianza, el veredicto ni el orden. Solo sale una frase fija, aprobada por el
fundador con marca por huella, con la atribución CC BY 4.0 y el aviso literal de la fuente;
nunca el nombre, el código, el tipo ni la geometría del vial. Sin coincidencia no hay fila
(«no consta» no se afirma: el callejero es postal y parcial).

El texto aprobado dice «no indica titularidad», que contiene la palabra vetada «titular»: es
la única excepción, por literal exacto y solo con la marca vigente
(`without_approved_street_citation`).

Solo stdlib; no importa ningún módulo de publicación (lecciones de #316 y #399).
"""

import hashlib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import (
    STREET_DIRECTORY_ATTRIBUTION,
    STREET_DIRECTORY_SOURCE_NOTICE,
)

STREET_CITATION_METHOD: Final = "cita_callejero@1"
STREET_CITATION_SOURCE_KEY: Final = "callejero_oficial"
"""`fuente` de la fila."""
STREET_CITATION_EVIDENCE_KIND: Final = "informativa"
"""`tipo_evidencia` de la fila: fuera del veredicto y de la huella de los indicios."""
STREET_CITATION_VALUE: Final = "consta"
STREET_CITATION_SRID: Final = 25830


@dataclass(frozen=True)
class StreetCitationThresholds:
    """Valores iniciales NO validados (decisión 3 del fundador, 2026-12-05); se anotan en el
    `.procedencia.json` con `validados: false`."""

    distance_m: float = 10.0  # a <= 10 m del eje del vial
    min_fraction: float = 0.5  # >= 0,5 de la longitud del tramo
    min_length_m: float = 50.0  # y >= 50 m

    def __post_init__(self) -> None:
        if not self.distance_m > 0.0:
            raise ValueError("la distancia debe ser positiva")
        if not 0.0 < self.min_fraction <= 1.0:
            raise ValueError("la fracción mínima debe estar en (0, 1]")
        if not self.min_length_m >= 0.0:
            raise ValueError("la longitud mínima no puede ser negativa")


STREET_CITATION_THRESHOLDS: Final = StreetCitationThresholds()
STREET_CITATION_THRESHOLDS_VALIDATED: Final = False

# --- Textos y marca ------------------------------------------------------------------------

STREET_CITATION_ROW_LABEL: Final = "Callejero oficial del municipio"
STREET_CITATION_TEXT: Final = (
    "Un vial con nombre de camino del callejero oficial del municipio coincide con este "
    "trazado. Prueba que el ayuntamiento lo nombra; no indica titularidad, anchura ni uso público."
)
"""Aprobado literalmente por el fundador (issue #625, 2026-12-05)."""
STREET_CITATION_NOTICE: Final = (
    STREET_DIRECTORY_SOURCE_NOTICE[0].upper() + STREET_DIRECTORY_SOURCE_NOTICE[1:] + "."
)
"""Aviso de «orientativo»: el literal del metadato de la fuente (#584) con la primera letra en
mayúscula y punto final, como los avisos literales de los vuelos."""

STREET_CITATION_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 5),
    validation_url="https://github.com/murcialito/paso-comun/issues/625#issuecomment-7445101130",
    text_hash="4bffef13bdcdcad590829535d97e7b4041f164999e55d3646864683035c7237f",
)
"""Marca del visto bueno del fundador: fecha, URL y sha256 del texto canónico de
`street_citation_text_fingerprint`. La PR de #625 muestra el texto canónico entero para que
el fundador confirme también la atribución y el aviso."""

STREET_CITATION_TEXTS_NOT_APPROVED: Final = (
    "los textos de la cita del callejero no tienen el visto bueno del fundador"
)


def street_citation_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador, en orden fijo."""
    return "\n".join(
        (
            f"ROTULO|{STREET_CITATION_ROW_LABEL}",
            f"VALOR|{STREET_CITATION_VALUE}",
            f"TEXTO|{STREET_CITATION_TEXT}",
            f"ATRIBUCION|{STREET_DIRECTORY_ATTRIBUTION}",
            f"AVISO|{STREET_CITATION_NOTICE}",
        )
    )


def compute_street_citation_text_hash() -> str:
    return hashlib.sha256(street_citation_text_fingerprint().encode("utf-8")).hexdigest()


def street_citation_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca
    vigente del módulo, leída en cada llamada)."""
    mark = STREET_CITATION_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_street_citation_text_hash()


def without_approved_street_citation(text: str) -> str:
    """`text` sin las apariciones del literal exacto `STREET_CITATION_TEXT`, SOLO si la marca
    está vigente (si no, `text` tal cual). Es la única excepción a las palabras vetadas: el
    texto aprobado dice «titularidad» en negativo (ADR 0117 §6). Las búsquedas de referencias,
    localizadores, DNI e ids internos se hacen sobre el texto entero."""
    if not street_citation_texts_approved():
        return text
    return text.replace(STREET_CITATION_TEXT, "")


# --- Capa leída y medida -------------------------------------------------------------------


@dataclass(frozen=True)
class CitableStreetRoad:
    """Un vial de la capa de #624 tal como la lee el lector. `cdvial` sirve solo para validar
    y desempatar: nunca sale."""

    cdvial: str
    name: str
    criterion: RoadCriterion
    geometry: MultiLineGeometry  # EPSG:25830

    def __post_init__(self) -> None:
        if self.geometry.srid != STREET_CITATION_SRID:
            raise ValueError(f"vial del callejero: se esperaba EPSG:{STREET_CITATION_SRID}")


@dataclass(frozen=True)
class StreetRoadLayerSnapshot:
    municipality_code: str
    roads: tuple[CitableStreetRoad, ...]  # ordenados por cdvial, sin repetir
    provenance: Provenance  # la de la capa (licencia CC BY 4.0 Comunidad de Madrid)
    source_sha256: str  # sha256 del ZIP de origen (procedencia de #624)
    data_date: str  # `fecha_dato` (AAAA-MM-DD…): de aquí sale el año de la fila

    def __post_init__(self) -> None:
        ids = [road.cdvial for road in self.roads]
        if ids != sorted(ids) or len(set(ids)) != len(ids):
            raise ValueError("los viales deben ir ordenados por cdvial y sin repetir")


@dataclass(frozen=True)
class LineProximity:
    """Lo que devuelve `LineProximityCoverPort`."""

    per_target: tuple[float, ...]  # metros de las líneas a <= d de cada objetivo, en su orden
    any_target: float  # metros a <= d de la unión de todos (lo solapado cuenta una vez)


@dataclass(frozen=True)
class StreetCitationMatch:
    """Resultado interno (CA2): sin cdvial ni geometría. El nombre no se publica."""

    road_name: str
    criterion: RoadCriterion
    covered_m: float  # del vial elegido
    union_covered_m: float
    stretch_length_m: float
    fraction: float  # union_covered_m / stretch_length_m


_TOLERANCE_M: Final = 0.01


def _round(value: float) -> float:
    return round(value, 2)


def match_street_road(
    stretch_length_m: float,
    candidates: Sequence[CitableStreetRoad],
    proximity: LineProximity,
    thresholds: StreetCitationThresholds = STREET_CITATION_THRESHOLDS,
) -> StreetCitationMatch | None:
    """Pura. Redondea las longitudes a 0,01 m antes de comparar (reproducible); recorta un
    exceso <= 0,01 m sobre la longitud del tramo y falla (`ValueError`) por encima (lección
    de #415). Hay coincidencia si la unión cubre >= `min_length_m` y >= `min_fraction` de la
    longitud. Gana el vial de mayor longitud cubierta (> 0); empate: nombre, luego cdvial."""
    if len(proximity.per_target) != len(candidates):
        raise ValueError("una medida por vial candidato")
    length = _round(stretch_length_m)
    if length < 0.0:
        raise ValueError("longitud negativa")
    union = _round(proximity.any_target)
    per_target = [_round(value) for value in proximity.per_target]
    if union < 0.0 or any(value < 0.0 for value in per_target):
        raise ValueError("medida negativa")
    if union > length + _TOLERANCE_M or any(v > length + _TOLERANCE_M for v in per_target):
        raise ValueError("la medida supera la longitud del tramo")
    union = min(union, length)
    per_target = [min(value, length) for value in per_target]
    if length <= 0.0 or union < thresholds.min_length_m:
        return None
    fraction = union / length
    if fraction < thresholds.min_fraction:
        return None
    ranked = sorted(
        (
            (-covered, road.name, road.cdvial, index)
            for index, (road, covered) in enumerate(zip(candidates, per_target, strict=True))
            if covered > 0.0
        )
    )
    if not ranked:
        raise ValueError("la unión cubre el tramo sin ningún vial que lo cubra")
    best = candidates[ranked[0][3]]
    return StreetCitationMatch(
        road_name=best.name,
        criterion=best.criterion,
        covered_m=per_target[ranked[0][3]],
        union_covered_m=union,
        stretch_length_m=length,
        fraction=fraction,
    )


# --- Fila publicable -----------------------------------------------------------------------


class StreetCitationNotPublishableError(ValueError):
    """La cita no se puede publicar. `reason` es un texto fijo, sin valores."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_YEAR_RE = re.compile(r"^(\d{4})")
_INVALID_DATA_DATE = "la capa del callejero no trae un año del dato válido"
_FIELD_CHANGED = "un texto de la cita no es el aprobado"
_HAS_IDENTIFIER = "la cita lleva algo con forma de referencia o localizador de parcela"


def _data_year(data_date: str) -> str:
    found = _YEAR_RE.match(data_date)
    if found is None or not 1800 <= int(found.group(1)) <= 2100:
        raise StreetCitationNotPublishableError(_INVALID_DATA_DATE)
    return found.group(1)


@dataclass(frozen=True)
class PublishedStreetCitation:
    """La fila publicable; sin nombre de vial, cdvial ni geometría."""

    source_key: str
    label: str
    evidence_kind: str
    value: str
    text: str
    year: str  # AAAA de `data_date`
    consulted_on: date  # fecha de descarga de la capa
    attributions: tuple[str, ...]  # (atribución del callejero, aviso literal de la fuente)

    def strings(self) -> Iterator[str]:
        yield self.source_key
        yield self.label
        yield self.evidence_kind
        yield self.value
        yield self.text
        yield self.year
        yield self.consulted_on.isoformat()
        yield from self.attributions


def publish_street_citation(snapshot: StreetRoadLayerSnapshot) -> PublishedStreetCitation:
    """La fila fija de la cita para la capa leída. `StreetCitationNotPublishableError` sin la
    marca vigente o sin un año del dato válido."""
    if not street_citation_texts_approved():
        raise StreetCitationNotPublishableError(STREET_CITATION_TEXTS_NOT_APPROVED)
    citation = PublishedStreetCitation(
        source_key=STREET_CITATION_SOURCE_KEY,
        label=STREET_CITATION_ROW_LABEL,
        evidence_kind=STREET_CITATION_EVIDENCE_KIND,
        value=STREET_CITATION_VALUE,
        text=STREET_CITATION_TEXT,
        year=_data_year(snapshot.data_date),
        consulted_on=snapshot.provenance.retrieved_at,
        attributions=(STREET_DIRECTORY_ATTRIBUTION, STREET_CITATION_NOTICE),
    )
    check_published_street_citation(citation)
    return citation


def check_published_street_citation(citation: PublishedStreetCitation) -> None:
    """Última barrera: marca vigente, cada campo igual a su constante, año de 4 cifras y
    ninguna referencia ni localizador. `StreetCitationNotPublishableError` con texto fijo."""
    if not street_citation_texts_approved():
        raise StreetCitationNotPublishableError(STREET_CITATION_TEXTS_NOT_APPROVED)
    expected = (
        STREET_CITATION_SOURCE_KEY,
        STREET_CITATION_ROW_LABEL,
        STREET_CITATION_EVIDENCE_KIND,
        STREET_CITATION_VALUE,
        STREET_CITATION_TEXT,
        (STREET_DIRECTORY_ATTRIBUTION, STREET_CITATION_NOTICE),
    )
    actual = (
        citation.source_key,
        citation.label,
        citation.evidence_kind,
        citation.value,
        citation.text,
        citation.attributions,
    )
    if actual != expected:
        raise StreetCitationNotPublishableError(_FIELD_CHANGED)
    _data_year(citation.year)
    if len(citation.year) != 4:
        raise StreetCitationNotPublishableError(_INVALID_DATA_DATE)
    for text in citation.strings():
        if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
            raise StreetCitationNotPublishableError(_HAS_IDENTIFIER)


@dataclass(frozen=True)
class StreetCitationNotes:
    """Bloque `callejero` del `.procedencia.json` (CA10): sin nombres, cdvial ni ids."""

    method: str
    thresholds: StreetCitationThresholds
    provenance: Provenance
    source_sha256: str
    data_date: str
    validation: TextValidation
    with_citation: int  # features con la fila
    without_citation: int


def street_citation_notes(
    snapshot: StreetRoadLayerSnapshot,
    with_citation: int,
    without_citation: int,
    thresholds: StreetCitationThresholds = STREET_CITATION_THRESHOLDS,
) -> StreetCitationNotes:
    mark = STREET_CITATION_TEXT_VALIDATION
    if mark is None or not street_citation_texts_approved():
        raise StreetCitationNotPublishableError(STREET_CITATION_TEXTS_NOT_APPROVED)
    return StreetCitationNotes(
        method=STREET_CITATION_METHOD,
        thresholds=thresholds,
        provenance=snapshot.provenance,
        source_sha256=snapshot.source_sha256,
        data_date=snapshot.data_date,
        validation=mark,
        with_citation=with_citation,
        without_citation=without_citation,
    )
