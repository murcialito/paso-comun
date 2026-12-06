"""Barreras y accesos cerrados cartografiados en OpenStreetMap (historia #643, ADR 0121).

Solo geometría y tipo: ninguna etiqueta de OSM (nombre, operador, nota...) entra en el dominio.
El tipo lo da la consulta, no el dato. Solo stdlib."""

import math
from dataclasses import dataclass
from typing import Literal, get_args

from parcel_intel.domain.geometry import BBox, Point
from parcel_intel.domain.provenance import Provenance, Redistribution

BarrierKind = Literal["gate", "fence", "access_private", "access_no"]
BARRIER_KINDS: tuple[BarrierKind, ...] = ("gate", "fence", "access_private", "access_no")

OSM_BBOX_PAD_M = 100.0
"""Ampliación de la caja del término, en metros, para recoger las barreras junto a un candidato
cercano al límite. Valor inicial no validado (ADR 0121)."""

OSM_SOURCE = "OpenStreetMap (Overpass API)"
OSM_LICENSE = "ODbL 1.0"
OSM_ATTRIBUTION = "© OpenStreetMap contributors, ODbL 1.0"


def _finite_point(point: Point) -> bool:
    return len(point) == 2 and all(math.isfinite(value) for value in point)


@dataclass(frozen=True)
class PhysicalBarrier:
    """Una barrera o un acceso cerrado: 1 punto = nodo, >= 2 puntos = vía. EPSG:25830.
    Sin id de OSM ni etiquetas."""

    kind: BarrierKind
    points: tuple[Point, ...]

    def __post_init__(self) -> None:
        if self.kind not in get_args(BarrierKind):
            raise ValueError("tipo de barrera desconocido")
        if not self.points:
            raise ValueError("una barrera necesita al menos un punto")
        if not all(_finite_point(point) for point in self.points):
            raise ValueError("los puntos de una barrera deben ser finitos")


@dataclass(frozen=True)
class BarrierDownload:
    """Resultado de una descarga por tipo: las barreras de la caja pedida, su procedencia y la
    marca de tiempo de la base de OSM (`osm3s.timestamp_osm_base`)."""

    kind: BarrierKind
    bbox: BBox  # caja pedida (la del término ampliada OSM_BBOX_PAD_M), EPSG:25830
    barriers: tuple[PhysicalBarrier, ...]
    provenance: Provenance
    data_timestamp: str

    def __post_init__(self) -> None:
        if self.kind not in get_args(BarrierKind):
            raise ValueError("tipo de barrera desconocido")
        if any(barrier.kind != self.kind for barrier in self.barriers):
            raise ValueError("todas las barreras de una descarga son del mismo tipo")
        if self.provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise ValueError("OSM es de uso interno: su procedencia no puede ser publicable")
        if self.provenance.license != OSM_LICENSE:
            raise ValueError("la licencia de OSM es ODbL 1.0")
        if not self.data_timestamp:
            raise ValueError("falta la marca de tiempo de la base de OSM")
