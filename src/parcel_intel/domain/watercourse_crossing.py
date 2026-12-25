"""Cruce de cauce: señal interna por tramo publicado, `cruce_cauce@2` (historias #1009 y #1021,
ADR 0169 y 0170).

Un tramo de indicio cuyo eje va en su mayor parte dentro de la zona de servidumbre de un cauce
(una vía pecuaria que cruza un río por donde no hay ni puede haber camino) se clasifica como
`cruce_cauce`. La unidad es la feature de la colección revisable, por `tramo_id` público. La
señal no cambia la confianza del indicio (ADR 0025, 0147): la usa el backoffice para dejar el
tramo al final de la cola con su motivo.

La regla es doble porque la franja incluye los 5 m de margen, por donde sí puede ir un camino
legítimo: al menos `MIN_INSIDE_FRACTION` de la longitud **y** al menos `MIN_INSIDE_M` metros
dentro de la unión de las zonas. Los dos valores los validó el fundador el 2026-12-25 (cada
cambio sube la versión).

Desde `cruce_cauce@2` hay un segundo tipo, `transversal`: el eje cruza la zona de lado a lado
(empieza y acaba fuera, con al menos dos trozos fuera), mide entre `TRANSVERSAL_MIN_LENGTH_M`
y `TRANSVERSAL_MAX_LENGTH_M` y al menos `TRANSVERSAL_MIN_BAND_FRACTION` de su longitud cae
dentro de la banda de `TRANSVERSAL_BAND_M` metros alrededor de la zona. Si cumple las dos
reglas, gana `a_lo_largo`.

Solo stdlib.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths
from parcel_intel.domain.line_area_traversal import LineAreaTraversal

WATERCOURSE_CROSSING_METHOD: Final = "cruce_cauce@2"
WATERCOURSE_CROSSING_FORMAT: Final = "cruce_cauce@2"
WATERCOURSE_CROSSING_METHOD_V1: Final = "cruce_cauce@1"
"""Método del documento `cauces.json` `@1` (hasta que la hija B de #1017 emita `@2`)."""
MIN_INSIDE_FRACTION: Final = 0.5
"""Fracción mínima del eje dentro de la unión de las zonas. Validado por el fundador el
2026-12-25 (marca en `watercourse_crossing_review_texts.py`)."""
MIN_INSIDE_M: Final = 50.0
"""Metros mínimos dentro de la unión de las zonas. Validado por el fundador el 2026-12-25."""
TRANSVERSAL_BAND_M: Final = 150.0
"""Banda alrededor de la unión de las zonas, en metros. Validado por el fundador el 2026-12-25
(#1017)."""
TRANSVERSAL_MIN_BAND_FRACTION: Final = 0.9
"""Fracción mínima del eje dentro de la banda. Validado por el fundador el 2026-12-25."""
TRANSVERSAL_MIN_LENGTH_M: Final = 100.0
"""Longitud mínima del tramo, en metros. Validado por el fundador el 2026-12-25."""
TRANSVERSAL_MAX_LENGTH_M: Final = 1000.0
"""Longitud máxima del tramo, en metros (inclusiva). Validado por el fundador el 2026-12-25."""
THRESHOLDS_VALIDATED: Final = True
THRESHOLDS_NOTE: Final = "valores validados por el fundador el 2026-12-25 (#1017)"

WatercourseCrossingStatus = Literal["cruce_cauce", "no", "sin_datos"]
CrossingKind = Literal["a_lo_largo", "transversal"]
NoDataReason = Literal["sin_capa", "sin_linea"]

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class InvalidWatercourseCrossingError(ValueError):
    """Un valor de la señal no cumple sus invariantes (mensajes sin valores)."""


@dataclass(frozen=True)
class WatercourseZone:
    """Todas las franjas de un mismo cauce (mismo `nombre`; las sin nombre forman otra),
    en EPSG:25830."""

    name: str | None
    parts: tuple[PolygonPart, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "parts", tuple(self.parts))
        if self.name is not None and not self.name.strip():
            raise InvalidWatercourseCrossingError("nombre de cauce vacío")
        if not self.parts:
            raise InvalidWatercourseCrossingError("zona de cauce sin polígonos")


def zone_order_key(name: str | None) -> tuple[bool, str]:
    """Orden de las zonas: por nombre en orden de texto y las sin nombre al final."""
    return (name is None, name or "")


@dataclass(frozen=True)
class WatercourseZones:
    """La capa publicada de un municipio: zonas por cauce más su procedencia."""

    municipality_code: str
    zones: tuple[WatercourseZone, ...]
    sha256: str  # de los bytes del fichero publicado
    source: str
    downloaded_on: date
    licence: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "zones", tuple(self.zones))
        if _MUNICIPALITY_RE.fullmatch(self.municipality_code) is None:
            raise InvalidWatercourseCrossingError("código INE de 5 dígitos esperado")
        if _SHA256_RE.fullmatch(self.sha256) is None:
            raise InvalidWatercourseCrossingError("sha256 de 64 hex esperado")
        names = [zone.name for zone in self.zones]
        if len(set(names)) != len(names):
            raise InvalidWatercourseCrossingError("dos zonas con el mismo nombre")
        if names != sorted(names, key=zone_order_key):
            raise InvalidWatercourseCrossingError("zonas fuera de orden")
        if not self.source or not self.licence:
            raise InvalidWatercourseCrossingError("procedencia incompleta")


@dataclass(frozen=True)
class StretchWatercourseCrossing:
    tramo_id: str
    status: WatercourseCrossingStatus
    reason: NoDataReason | None  # solo con `sin_datos`
    length_m: float
    inside_m: float | None  # None con `sin_datos`
    fraction: float | None  # None con `sin_datos`
    watercourse: str | None  # nombre del cauce dominante; solo con `cruce_cauce` (y con nombre)
    kind: CrossingKind | None  # obligatorio con `cruce_cauce`, `None` en otro caso
    band_m: float | None  # metros dentro de la banda; `None` solo con `sin_datos`

    def __post_init__(self) -> None:
        if (self.status == "sin_datos") != (self.reason is not None):
            raise InvalidWatercourseCrossingError("el motivo va solo con sin_datos")
        if (self.status == "sin_datos") != (self.inside_m is None):
            raise InvalidWatercourseCrossingError("la medida falta solo con sin_datos")
        if (self.inside_m is None) != (self.fraction is None):
            raise InvalidWatercourseCrossingError("metros y fracción van juntos")
        if self.watercourse is not None and self.status != "cruce_cauce":
            raise InvalidWatercourseCrossingError("el cauce va solo con cruce_cauce")
        if self.length_m < 0.0:
            raise InvalidWatercourseCrossingError("longitud negativa")
        if (self.kind is not None) != (self.status == "cruce_cauce"):
            raise InvalidWatercourseCrossingError("el tipo va solo con cruce_cauce")
        if (self.status == "sin_datos") != (self.band_m is None):
            raise InvalidWatercourseCrossingError("los metros de banda faltan solo con sin_datos")
        if (
            self.band_m is not None
            and self.inside_m is not None
            and not self.inside_m <= self.band_m <= self.length_m
        ):
            raise InvalidWatercourseCrossingError("metros de banda fuera de rango")


@dataclass(frozen=True)
class WatercourseCrossingAssessment:
    municipality_code: str
    layer: WatercourseZones | None  # None: el municipio no tiene capa publicada
    indicios_fingerprint: str  # `publication_fingerprint` de toda la colección revisable
    stretches: tuple[StretchWatercourseCrossing, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "stretches", tuple(self.stretches))
        if _SHA256_RE.fullmatch(self.indicios_fingerprint) is None:
            raise InvalidWatercourseCrossingError("huella de 64 hex esperada")
        if self.layer is not None and self.layer.municipality_code != self.municipality_code:
            raise InvalidWatercourseCrossingError("capa de otro municipio")

    def counts(self) -> dict[str, int]:
        """Recuento de los tres estados, siempre con las tres claves."""
        found = {"cruce_cauce": 0, "no": 0, "sin_datos": 0}
        for stretch in self.stretches:
            found[stretch.status] += 1
        return found


def is_watercourse_crossing(fraction: float, inside_m: float) -> bool:
    """Los dos umbrales, inclusivos: 0,5 exacto y 50 m exactos marcan."""
    return fraction >= MIN_INSIDE_FRACTION and inside_m >= MIN_INSIDE_M


def is_transversal_crossing(length_m: float, band_m: float, crosses: bool) -> bool:
    """`crosses` y los umbrales, inclusivos: 100 m, 1000 m y 0,9 exactos marcan."""
    return (
        crosses
        and TRANSVERSAL_MIN_LENGTH_M <= length_m <= TRANSVERSAL_MAX_LENGTH_M
        and band_m / length_m >= TRANSVERSAL_MIN_BAND_FRACTION
    )


def dominant_watercourse(per_zone: Sequence[float], zones: Sequence[WatercourseZone]) -> str | None:
    """Nombre de la zona con más metros dentro. Con empate, el nombre menor en orden de texto
    y el que no tiene nombre va después. `None` si ninguna zona tiene metros o la dominante no
    tiene nombre."""
    if len(per_zone) != len(zones):
        raise ValueError("una medida por zona")
    candidates = [
        (-metres, zone_order_key(zone.name), zone.name)
        for metres, zone in zip(per_zone, zones, strict=True)
        if metres > 0.0
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: (item[0], item[1]))[2]


def classify_stretch(
    tramo_id: str,
    length_m: float,
    lengths: LineAreaLengths | None,
    zones: WatercourseZones | None,
    traversal: LineAreaTraversal | None = None,
) -> StretchWatercourseCrossing:
    """Pura. `lengths` es lo medido por `LineAreaLengthPort` con una zona por cada de `zones`;
    `traversal`, lo medido por `LineAreaTraversalPort` (sin él no hay tipo `transversal`).
    Sin línea medible (`length_m <= 0`) es `sin_datos/sin_linea`; sin capa, `sin_datos/sin_capa`.
    Lo de dentro se recorta a la longitud (el redondeo de la proyección puede pasarse un pelo).
    Si cumple «a lo largo» y «transversal», gana «a lo largo» (ADR 0170)."""
    if length_m <= 0.0:
        return StretchWatercourseCrossing(
            tramo_id, "sin_datos", "sin_linea", 0.0, None, None, None, None, None
        )
    if zones is None or lengths is None:
        return StretchWatercourseCrossing(
            tramo_id, "sin_datos", "sin_capa", length_m, None, None, None, None, None
        )
    if len(lengths.per_zone) != len(zones.zones):
        raise ValueError("una medida por zona")
    if lengths.union < 0.0 or any(value < 0.0 for value in lengths.per_zone):
        raise ValueError("medida negativa")
    inside = min(lengths.union, length_m)
    fraction = inside / length_m
    band = inside if traversal is None else min(max(traversal.band_m, inside), length_m)
    if is_watercourse_crossing(fraction, inside):
        kind: CrossingKind = "a_lo_largo"
    elif traversal is not None and is_transversal_crossing(length_m, band, traversal.crosses):
        kind = "transversal"
    else:
        return StretchWatercourseCrossing(
            tramo_id, "no", None, length_m, inside, fraction, None, None, band
        )
    return StretchWatercourseCrossing(
        tramo_id,
        "cruce_cauce",
        None,
        length_m,
        inside,
        fraction,
        dominant_watercourse(lengths.per_zone, zones.zones),
        kind,
        band,
    )
