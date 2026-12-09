"""Clasificación del planeamiento por trozo de indicio (historia #415, ADR 0096).

Por cada trozo de un indicio (`indicio_pieces`, ADR 0084 §2), los metros dentro de cada
categoría de contexto del planeamiento y la categoría predominante. El cruce línea–polígono
lo hace un port (`LineZoneCoverPort`); aquí viven la tabla de categorías, el orden de las
zonas («menor área primero»), la suma y el predominante. Funciones puras, deterministas, sin
red ni LLM. Solo stdlib.
"""

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Literal, get_args

from parcel_intel.domain.geometry import PolygonPart, polygon_part_area
from parcel_intel.domain.planning_polygon import (
    PlanningCategory,
    UnknownPlanningClassificationError,
)
from parcel_intel.domain.provenance import Provenance


class PlanningContextCategory(Enum):
    """Categoría de contexto de un trozo. `sin_clasificar` = metros sin ningún polígono."""

    PARCELACION_CATALOGADA = "parcelacion_catalogada"
    SUELO_URBANO = "suelo_urbano"
    SUELO_URBANIZABLE_SECTORIZADO = "suelo_urbanizable_sectorizado"
    SUELO_URBANIZABLE_SIN_PRECISAR = "suelo_urbanizable_sin_precisar"
    SUELO_URBANIZABLE_NO_SECTORIZADO = "suelo_urbanizable_no_sectorizado"
    NO_URBANIZABLE = "no_urbanizable"
    SIN_CLASIFICAR = "sin_clasificar"


CATEGORY_ORDER: tuple[PlanningContextCategory, ...] = tuple(PlanningContextCategory)
"""Orden de las claves del informe y desempate del predominante (sesgo hacia la categoría
que retira, como el ADR 0084)."""

PLANNING_STRETCH_METHOD = "planeamiento_trozo@1"
PLANNING_SUM_TOLERANCE_M = 0.05
"""Tolerancia fija de redondeo entre la suma de metros (a 2 decimales) y la longitud."""
PLANNING_EXCESS_LIMIT_M = 0.01
"""Exceso máximo de la suma de metros sobre la longitud que se atribuye a coma flotante; por
encima, el cruce es incoherente y el municipio falla."""
PLANNING_OVERLAP_RULE = "lo solapado cuenta para el polígono de menor área (empate: id menor)"
PLANNING_CATEGORY_SOURCE = (
    "Ley 9/2001 del Suelo de la Comunidad de Madrid, disposición transitoria primera"
)
PLANNING_CATEGORY_SOURCE_URL = "https://www.boe.es/buscar/act.php?id=BOE-A-2001-18984#dtprimera"

PlanningStretchStatus = Literal["calculado", "sin_datos"]
LayerStatus = Literal["disponible", "sin_datos"]

_RECORD_ID_RE = re.compile(r"[0-9a-f]{16}")
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_PARENTHESIS_RE = re.compile(r"\([^)]*\)")


class PlanningCoverInconsistentError(ValueError):
    """La suma de metros por categoría supera la longitud del trozo en más de
    `PLANNING_EXCESS_LIMIT_M`: el cruce está mal (fallo del adapter), no se recorta."""


def _normalize(text: str) -> str:
    """Sin tildes ni mayúsculas, sin sufijos entre paréntesis («(APLAZADO)») y con los
    espacios colapsados."""
    without_suffix = _PARENTHESIS_RE.sub(" ", text)
    decomposed = unicodedata.normalize("NFD", without_suffix.casefold())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.split())


_Sectorization = Literal["sectorizado", "no_sectorizado", "sin_precisar"]


def _sectorization(text: str) -> _Sectorization:
    """Lectura de la sectorización de un texto de clasificación urbanizable. «no
    programado/no sectorizado» se comprueba antes que «programado/sectorizado», que es
    subcadena suya (lección de #398). Un texto que no encaja falla."""
    norm = _normalize(text)
    if "no programado" in norm or "no sectorizado" in norm:
        return "no_sectorizado"
    if "programado" in norm or "sectorizado" in norm or "apto para urbanizar" in norm:
        return "sectorizado"
    if norm in ("suelo urbanizable", "urbanizable"):
        return "sin_precisar"
    raise UnknownPlanningClassificationError("clasificación urbanizable fuera de la tabla")


def planning_context_category(
    category: PlanningCategory, general: str, detail: str
) -> PlanningContextCategory:
    """Categoría de contexto de un polígono de #398 (tabla del ADR 0096).

    El urbanizable se reparte por la disposición transitoria primera de la Ley 9/2001:
    programado y apto para urbanizar → sectorizado; no programado → no sectorizado;
    «Suelo Urbanizable» sin más, o general y detalle con sectorizaciones distintas →
    sin precisar. El detalle vacío no cuenta. Un texto fuera de la tabla lanza
    `UnknownPlanningClassificationError` (sin repetir el valor)."""
    if category is PlanningCategory.PARCELACION_CATALOGADA:
        return PlanningContextCategory.PARCELACION_CATALOGADA
    if category is PlanningCategory.URBANO:
        return PlanningContextCategory.SUELO_URBANO
    if category is PlanningCategory.NO_URBANIZABLE:
        return PlanningContextCategory.NO_URBANIZABLE
    if category is not PlanningCategory.URBANIZABLE:
        raise UnknownPlanningClassificationError("categoría de planeamiento desconocida")
    readings = {_sectorization(general)}
    if detail.strip():
        readings.add(_sectorization(detail))
    definite = readings - {"sin_precisar"}
    if definite == {"sectorizado"}:
        return PlanningContextCategory.SUELO_URBANIZABLE_SECTORIZADO
    if definite == {"no_sectorizado"}:
        return PlanningContextCategory.SUELO_URBANIZABLE_NO_SECTORIZADO
    return PlanningContextCategory.SUELO_URBANIZABLE_SIN_PRECISAR


@dataclass(frozen=True)
class PlanningLayerPolygon:
    """Un polígono de la capa derivada de #398, ya validado por el lector: solo lo que hace
    falta para clasificarlo y cruzarlo (ni instrumento ni fechas, CA4)."""

    record_id: str  # CDID de IDEM
    category: PlanningCategory
    general_classification: str
    detailed_classification: str
    parts: tuple[PolygonPart, ...]  # EPSG:25830 (fijo), con sus huecos (#697)

    def __post_init__(self) -> None:
        if not isinstance(self.record_id, str) or not self.record_id:
            raise ValueError("record_id vacío")
        if not self.parts:
            raise ValueError("el polígono necesita al menos una parte")


@dataclass(frozen=True)
class PlanningLayerSnapshot:
    """Lo que devuelve el lector de la capa de planeamiento de un municipio."""

    municipality_code: str
    polygons: tuple[PlanningLayerPolygon, ...]
    provenance: Provenance  # la de la colección (IDEM; la del IGN si está vacía)
    sha256: str  # de los bytes del fichero leído

    def __post_init__(self) -> None:
        if not _MUNICIPALITY_RE.fullmatch(self.municipality_code):
            raise ValueError("municipality_code debe tener 5 dígitos")
        ids = [polygon.record_id for polygon in self.polygons]
        if len(set(ids)) != len(ids):
            raise ValueError("identificadores de polígono repetidos")


@dataclass(frozen=True)
class PlanningZone:
    record_id: str  # CDID
    category: PlanningContextCategory
    parts: tuple[PolygonPart, ...]  # EPSG:25830, con huecos (#697)


def planning_zones(polygons: Sequence[PlanningLayerPolygon]) -> tuple[PlanningZone, ...]:
    """Categoría de contexto de cada polígono (la tabla puede lanzar
    `UnknownPlanningClassificationError`), en orden de cubrimiento."""
    return zone_cover_order(
        [
            PlanningZone(
                polygon.record_id,
                planning_context_category(
                    polygon.category,
                    polygon.general_classification,
                    polygon.detailed_classification,
                ),
                polygon.parts,
            )
            for polygon in polygons
        ]
    )


def _net_area(parts: Sequence[PolygonPart]) -> float:
    return math.fsum(polygon_part_area(part) for part in parts)


def zone_cover_order(zones: Sequence[PlanningZone]) -> tuple[PlanningZone, ...]:
    """Orden por (área neta, id): «menor área primero»; el área neta es la del exterior menos
    la de los huecos, sumada por partes (#697). Una isla que ocupa el hueco de otro
    polígono siempre es menor que él y gana sea cual sea su categoría (CA7), y el resultado
    no depende del orden de entrada (CA2)."""
    return tuple(sorted(zones, key=lambda zone: (_net_area(zone.parts), zone.record_id)))


def _finite_non_negative(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0.0
    )


@dataclass(frozen=True)
class StretchPlanning:
    record_id: str
    piece_index: int
    length_m: float
    status: PlanningStretchStatus
    metres: tuple[tuple[PlanningContextCategory, float], ...] | None  # las 7 en CATEGORY_ORDER
    predominant: PlanningContextCategory | None
    reason: str | None  # solo con sin_datos

    def __post_init__(self) -> None:
        if not isinstance(self.record_id, str) or not _RECORD_ID_RE.fullmatch(self.record_id):
            raise ValueError("record_id debe ser 16 hexadecimales en minúscula")
        if (
            not isinstance(self.piece_index, int)
            or isinstance(self.piece_index, bool)
            or self.piece_index < 0
        ):
            raise ValueError("piece_index debe ser un entero no negativo")
        if not _finite_non_negative(self.length_m):
            raise ValueError("length_m debe ser un número finito no negativo")
        if self.status not in get_args(PlanningStretchStatus):
            raise ValueError("estado de planeamiento desconocido")
        if self.status == "sin_datos":
            if self.metres is not None or self.predominant is not None:
                raise ValueError("sin_datos no lleva metros ni predominante")
            if not isinstance(self.reason, str) or not self.reason.strip():
                raise ValueError("sin_datos exige un motivo")
            return
        if self.reason is not None:
            raise ValueError("solo sin_datos lleva motivo")
        if self.metres is None or tuple(c for c, _ in self.metres) != CATEGORY_ORDER:
            raise ValueError("metres debe llevar las 7 categorías en CATEGORY_ORDER")
        if not all(_finite_non_negative(m) for _, m in self.metres):
            raise ValueError("los metros deben ser finitos y no negativos")
        if self.predominant not in CATEGORY_ORDER:
            raise ValueError("calculado exige la categoría predominante")

    def metres_of(self, category: PlanningContextCategory) -> float:
        if self.metres is None:
            raise ValueError("un trozo sin_datos no tiene metros")
        return dict(self.metres)[category]


def stretch_planning(
    record_id: str,
    piece_index: int,
    length_m: float,
    inside: Mapping[PlanningContextCategory, float],
) -> StretchPlanning:
    """`sin_clasificar` = longitud − Σ `inside` (que no puede traer `sin_clasificar`). Un
    exceso de la suma de más de `PLANNING_EXCESS_LIMIT_M` lanza
    `PlanningCoverInconsistentError`; uno menor se recorta (a costa de la categoría con más
    metros, para que la suma siga siendo la longitud). Predominante = la de más metros (sin
    redondear); empate exacto por `CATEGORY_ORDER`. Longitud 0: todo 0 y `sin_clasificar`."""
    if PlanningContextCategory.SIN_CLASIFICAR in inside:
        raise ValueError("sin_clasificar no se mide: es el resto")
    if not all(_finite_non_negative(value) for value in inside.values()):
        raise ValueError("los metros dentro deben ser finitos y no negativos")
    values = {category: float(inside.get(category, 0.0)) for category in CATEGORY_ORDER}
    total = math.fsum(values.values())
    excess = total - length_m
    if excess > PLANNING_EXCESS_LIMIT_M:
        raise PlanningCoverInconsistentError(
            f"los metros por categoría superan la longitud del trozo en {excess:.3f} m"
        )
    if excess > 0.0:
        largest = max(CATEGORY_ORDER[:-1], key=lambda c: values[c])
        values[largest] = max(0.0, values[largest] - excess)
        rest = 0.0
    else:
        rest = -excess
    values[PlanningContextCategory.SIN_CLASIFICAR] = rest
    best = max(values.values())
    predominant = next(c for c in CATEGORY_ORDER if values[c] == best)
    if length_m == 0.0:
        predominant = PlanningContextCategory.SIN_CLASIFICAR
    return StretchPlanning(
        record_id,
        piece_index,
        length_m,
        "calculado",
        tuple((c, values[c]) for c in CATEGORY_ORDER),
        predominant,
        None,
    )


def stretch_planning_unavailable(
    record_id: str, piece_index: int, length_m: float, reason: str
) -> StretchPlanning:
    return StretchPlanning(record_id, piece_index, length_m, "sin_datos", None, None, reason)


@dataclass(frozen=True)
class MunicipalPlanningStretchReport:
    municipality_code: str
    method: str  # PLANNING_STRETCH_METHOD
    discrepancy_criterion_id: str
    indicio_count: int
    layer_status: LayerStatus
    layer_reason: str | None  # solo con sin_datos
    layer_polygon_count: int
    layer_sha256: str | None  # None sin fichero
    layer_provenance: Provenance | None  # None sin fichero
    stretches: tuple[StretchPlanning, ...]  # orden: indicio (orden del informe), luego trozo

    def __post_init__(self) -> None:
        if not _MUNICIPALITY_RE.fullmatch(self.municipality_code):
            raise ValueError("municipality_code debe tener 5 dígitos")
        if self.layer_status not in get_args(LayerStatus):
            raise ValueError("estado de la capa desconocido")
        if (self.layer_status == "sin_datos") != (self.layer_reason is not None):
            raise ValueError("solo una capa sin_datos lleva motivo (y lo lleva siempre)")
        if self.layer_status == "disponible" and (
            self.layer_sha256 is None or self.layer_provenance is None
        ):
            raise ValueError("una capa disponible lleva sha256 y procedencia")
        if self.indicio_count < 0 or self.layer_polygon_count < 0:
            raise ValueError("recuentos negativos")
