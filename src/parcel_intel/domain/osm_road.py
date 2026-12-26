"""Viales de OpenStreetMap descargados por clase (historia #1028, ADR de #1019, amplía el
ADR 0121).

Solo geometría y clase: ningún id ni etiqueta de OSM (nombre, referencia, operador...) entra en
el dominio. La clase la da la consulta, no el dato. Solo stdlib."""

import math
from dataclasses import dataclass
from typing import Literal, get_args

from parcel_intel.domain.geometry import BBox, Point
from parcel_intel.domain.physical_barrier import OSM_LICENSE
from parcel_intel.domain.provenance import Provenance, Redistribution

OsmRoadClass = Literal[
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "service",
    "track",
]
OSM_ROAD_CLASSES: tuple[OsmRoadClass, ...] = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "service",
    "track",
)
"""En este orden; desempata la clase dominante. Cada clase de `motorway` a `tertiary` incluye su
`_link` en la consulta. Fuera: `path`, `footway`, `bridleway`, `cycleway` y cualquier otro valor."""


def _finite_point(point: Point) -> bool:
    return len(point) == 2 and all(math.isfinite(value) for value in point)


@dataclass(frozen=True)
class OsmRoad:
    """Una vía de OSM con `highway` de una clase: al menos 2 puntos, EPSG:25830. Sin id ni
    etiquetas."""

    road_class: OsmRoadClass
    points: tuple[Point, ...]

    def __post_init__(self) -> None:
        if self.road_class not in get_args(OsmRoadClass):
            raise ValueError("clase de vial desconocida")
        if len(self.points) < 2:
            raise ValueError("un vial necesita al menos dos puntos")
        if not all(_finite_point(point) for point in self.points):
            raise ValueError("los puntos de un vial deben ser finitos")


@dataclass(frozen=True)
class OsmRoadDownload:
    """Una descarga por municipio y clase: los viales de la caja pedida, su procedencia y la
    marca de tiempo de la base de OSM (`osm3s.timestamp_osm_base`)."""

    road_class: OsmRoadClass
    bbox: BBox  # caja pedida (la del término ampliada OSM_BBOX_PAD_M), EPSG:25830
    roads: tuple[OsmRoad, ...]
    provenance: Provenance
    data_timestamp: str
    content_sha256: str | None = None  # sha256 del cuerpo cacheado (#1029; None si no se sabe)

    def __post_init__(self) -> None:
        if self.road_class not in get_args(OsmRoadClass):
            raise ValueError("clase de vial desconocida")
        if any(road.road_class != self.road_class for road in self.roads):
            raise ValueError("todos los viales de una descarga son de la misma clase")
        if self.provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise ValueError("OSM es de uso interno: su procedencia no puede ser publicable")
        if self.provenance.license != OSM_LICENSE:
            raise ValueError("la licencia de OSM es ODbL 1.0")
        if not self.data_timestamp:
            raise ValueError("falta la marca de tiempo de la base de OSM")
