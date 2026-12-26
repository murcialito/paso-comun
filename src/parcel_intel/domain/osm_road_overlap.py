"""Vial de OSM: señal interna por tramo publicado, `vial_osm@1` (historia #1029, ADR 0171).

Un tramo de indicio cuyo eje va en su mayor parte pegado a un vial motorizable de OSM (carretera,
calle, servicio o pista) se clasifica como `vial`. La unidad es la feature de la colección
revisable, por `tramo_id` público. La señal no cambia la confianza del indicio (ADR 0025, 0147):
solo informa a la revisora del backoffice. Es de uso interno (ODbL, ADR 0121): nada de lo que
sale de aquí contiene geometría ni ids de OSM, solo números por tramo.

La regla es doble para que un cruce no cuente: `near_m` son los metros del eje (todas sus partes)
a como mucho `ROAD_DISTANCE_M` de la **unión** de los viales de las nueve clases (lo solapado
cuenta una vez); marca `vial` si `near_m` es al menos `MIN_NEAR_FRACTION` de la longitud **y** al
menos `MIN_NEAR_M` metros. Un cruce perpendicular da ~2·d = 30 m cerca y uno a 45° ~42 m: no
llegan a 30 m. Los tres valores (15 m, 0,5 y 30 m) los validó el fundador el 2026-12-26 tras la
medición de #1029 (`THRESHOLDS_VALIDATED`).

Solo stdlib.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.geometry import BBox, MultiLineGeometry, expand_bbox
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad, OsmRoadClass
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.street_directory_citation import LineProximity

OSM_ROAD_OVERLAP_METHOD: Final = "vial_osm@1"
OSM_ROAD_OVERLAP_FORMAT: Final = "viales_osm_interno@1"
ROAD_DISTANCE_M: Final = 15.0
"""Distancia al vial, en metros. Validado por el fundador (2026-12-26)."""
MIN_NEAR_FRACTION: Final = 0.5
"""Fracción mínima del eje cerca de la unión de los viales. Validada (2026-12-26)."""
MIN_NEAR_M: Final = 30.0
"""Metros mínimos cerca de la unión de los viales. Validado por el fundador (2026-12-26)."""
THRESHOLDS_VALIDATED: Final = True
THRESHOLDS_NOTE: Final = "umbrales validados por el fundador el 2026-12-26"

RoadOverlapStatus = Literal["vial", "no", "sin_datos"]
RoadOverlapNoDataReason = Literal["sin_cache", "sin_limite", "sin_linea", "fuera_de_caja"]
NO_DATA_REASONS: Final[tuple[RoadOverlapNoDataReason, ...]] = (
    "sin_cache",
    "sin_limite",
    "sin_linea",
    "fuera_de_caja",
)

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class InvalidRoadOverlapError(ValueError):
    """Un valor de la señal no cumple sus invariantes (mensajes sin valores)."""


@dataclass(frozen=True)
class RoadDownloadRef:
    """De qué descarga de OSM sale una clase: huella del cuerpo, URL canónica y fecha."""

    road_class: OsmRoadClass
    sha256: str
    url: str
    downloaded_on: date

    def __post_init__(self) -> None:
        if _SHA256_RE.fullmatch(self.sha256) is None:
            raise InvalidRoadOverlapError("sha256 de 64 hex esperado")
        if not self.url:
            raise InvalidRoadOverlapError("falta la URL de la descarga")


@dataclass(frozen=True)
class OsmRoadsSummary:
    """Las nueve descargas de un municipio y la marca de tiempo de la base de OSM más antigua."""

    base_osm: str
    downloads: tuple[RoadDownloadRef, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "downloads", tuple(self.downloads))
        if not self.base_osm:
            raise InvalidRoadOverlapError("falta la marca de tiempo de la base de OSM")
        if tuple(d.road_class for d in self.downloads) != OSM_ROAD_CLASSES:
            raise InvalidRoadOverlapError("una descarga por clase, en el orden de las clases")


@dataclass(frozen=True)
class StretchRoadOverlap:
    tramo_id: str
    fingerprint: str  # `huella_indicio@1` del tramo
    status: RoadOverlapStatus
    reason: RoadOverlapNoDataReason | None  # solo con `sin_datos`
    length_m: float  # 0 con `sin_linea`
    near_m: float | None  # None con `sin_datos`
    fraction: float | None  # None con `sin_datos`
    dominant_class: OsmRoadClass | None  # solo con `vial`
    high_confidence: bool = False  # confianza publicada `alta`; solo para el recuento

    def __post_init__(self) -> None:
        if _SHA256_RE.fullmatch(self.fingerprint) is None:
            raise InvalidRoadOverlapError("huella de 64 hex esperada")
        if (self.status == "sin_datos") != (self.reason is not None):
            raise InvalidRoadOverlapError("el motivo va solo con sin_datos")
        if (self.status == "sin_datos") != (self.near_m is None):
            raise InvalidRoadOverlapError("la medida falta solo con sin_datos")
        if (self.near_m is None) != (self.fraction is None):
            raise InvalidRoadOverlapError("metros y fracción van juntos")
        if (self.status == "vial") != (self.dominant_class is not None):
            raise InvalidRoadOverlapError("la clase va solo con vial")
        if self.length_m < 0.0:
            raise InvalidRoadOverlapError("longitud negativa")
        if self.near_m is not None and not 0.0 <= self.near_m <= self.length_m:
            raise InvalidRoadOverlapError("metros cerca fuera de rango")


@dataclass(frozen=True)
class RoadOverlapAssessment:
    municipality_code: str
    collection_fingerprint: str  # `publication_fingerprint` de toda la colección revisable
    osm: OsmRoadsSummary | None  # None si falta alguna descarga o el límite
    stretches: tuple[StretchRoadOverlap, ...]  # en el orden de `reviewable_indicios`

    def __post_init__(self) -> None:
        object.__setattr__(self, "stretches", tuple(self.stretches))
        if _MUNICIPALITY_RE.fullmatch(self.municipality_code) is None:
            raise InvalidRoadOverlapError("código INE de 5 dígitos esperado")
        if _SHA256_RE.fullmatch(self.collection_fingerprint) is None:
            raise InvalidRoadOverlapError("huella de 64 hex esperada")

    def counts(self) -> "RoadOverlapCounts":
        return count_stretches(self.stretches)


@dataclass(frozen=True)
class RoadOverlapCounts:
    vial: int
    vial_high: int
    no: int
    no_data: int
    by_class: dict[str, int]  # siempre las nueve clases
    by_reason: dict[str, int]  # siempre los cuatro motivos


def count_stretches(stretches: Sequence[StretchRoadOverlap]) -> RoadOverlapCounts:
    by_class: dict[str, int] = {road_class: 0 for road_class in OSM_ROAD_CLASSES}
    by_reason: dict[str, int] = {reason: 0 for reason in NO_DATA_REASONS}
    vial = vial_high = no = no_data = 0
    for stretch in stretches:
        if stretch.status == "vial":
            vial += 1
            vial_high += 1 if stretch.high_confidence else 0
            if stretch.dominant_class is not None:
                by_class[stretch.dominant_class] += 1
        elif stretch.status == "no":
            no += 1
        else:
            no_data += 1
            if stretch.reason is not None:
                by_reason[stretch.reason] += 1
    return RoadOverlapCounts(vial, vial_high, no, no_data, by_class, by_reason)


@dataclass(frozen=True)
class StoredStretchOverlap:
    """Un tramo tal como lo guarda el fichero interno (lo lee H3 para el backoffice)."""

    tramo_id: str
    fingerprint: str
    status: RoadOverlapStatus
    reason: RoadOverlapNoDataReason | None
    length_m: float
    near_m: float | None
    fraction: float | None
    dominant_class: OsmRoadClass | None


@dataclass(frozen=True)
class StoredRoadOverlaps:
    """El fichero interno de un municipio, ya validado."""

    municipality_code: str
    computed_on: date
    collection_fingerprint: str
    base_osm: str | None
    stretches: tuple[StoredStretchOverlap, ...]


def is_road_overlap(fraction: float, near_m: float) -> bool:
    """Los dos umbrales, inclusivos: 0,5 exacto y 50 m exactos marcan."""
    return fraction >= MIN_NEAR_FRACTION and near_m >= MIN_NEAR_M


def dominant_road_class(
    per_target: Sequence[float], classes: Sequence[OsmRoadClass]
) -> OsmRoadClass | None:
    """Clase con más metros cerca; con empate, la primera en `OSM_ROAD_CLASSES`. `None` si
    ninguna tiene metros."""
    if len(per_target) != len(classes):
        raise ValueError("una medida por clase")
    candidates = [
        (-metres, OSM_ROAD_CLASSES.index(road_class), road_class)
        for metres, road_class in zip(per_target, classes, strict=True)
        if metres > 0.0
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: (item[0], item[1]))[2]


def no_data_stretch(
    tramo_id: str,
    fingerprint: str,
    reason: RoadOverlapNoDataReason,
    length_m: float,
    high_confidence: bool = False,
) -> StretchRoadOverlap:
    return StretchRoadOverlap(
        tramo_id, fingerprint, "sin_datos", reason, length_m, None, None, None, high_confidence
    )


def classify_stretch(
    tramo_id: str,
    fingerprint: str,
    length_m: float,
    near: LineProximity,
    classes: Sequence[OsmRoadClass],
    high_confidence: bool = False,
) -> StretchRoadOverlap:
    """Pura. `near` es lo medido por `LineProximityCoverPort` con un objetivo por cada clase de
    `classes`. Sin línea medible (`length_m <= 0`) es `sin_datos/sin_linea`. Lo cercano se
    recorta a la longitud (el redondeo de la proyección puede pasarse un pelo)."""
    if length_m <= 0.0:
        return no_data_stretch(tramo_id, fingerprint, "sin_linea", 0.0, high_confidence)
    if len(near.per_target) != len(classes):
        raise ValueError("una medida por clase")
    if near.any_target < 0.0 or any(value < 0.0 for value in near.per_target):
        raise ValueError("medida negativa")
    near_m = min(near.any_target, length_m)
    fraction = near_m / length_m
    if is_road_overlap(fraction, near_m):
        dominant = dominant_road_class(near.per_target, classes)
        if dominant is not None:
            return StretchRoadOverlap(
                tramo_id, fingerprint, "vial", None, length_m, near_m, fraction, dominant,
                high_confidence,
            )  # fmt: skip
    return StretchRoadOverlap(
        tramo_id, fingerprint, "no", None, length_m, near_m, fraction, None, high_confidence
    )


def bbox_within(inner: BBox, outer: BBox) -> bool:
    """¿Cabe `inner` en `outer` (bordes incluidos)?"""
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def _road_bbox(road: OsmRoad) -> BBox:
    xs = [x for x, _ in road.points]
    ys = [y for _, y in road.points]
    return (min(xs), min(ys), max(xs), max(ys))


class RoadIndex:
    """Los viales de un municipio sobre un `GridIndex`, construido una vez. `near` devuelve los
    que pueden estar a `distance_m` de una caja, agrupados por clase y en el orden de
    `OSM_ROAD_CLASSES` (un objetivo por clase presente)."""

    def __init__(self, roads: Sequence[OsmRoad]) -> None:
        self._index: GridIndex[OsmRoad] = GridIndex.build([(_road_bbox(r), r) for r in roads])

    def __len__(self) -> int:
        return len(self._index)

    def near(
        self, bbox: BBox, distance_m: float
    ) -> tuple[tuple[OsmRoadClass, ...], tuple[MultiLineGeometry, ...]]:
        found = self._index.query(expand_bbox(bbox, distance_m))
        classes: list[OsmRoadClass] = []
        targets: list[MultiLineGeometry] = []
        for road_class in OSM_ROAD_CLASSES:
            lines = tuple(road.points for road in found if road.road_class == road_class)
            if lines:
                classes.append(road_class)
                targets.append(MultiLineGeometry(lines=lines, srid=25830))
        return tuple(classes), tuple(targets)
