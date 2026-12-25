"""Viales del Callejero de la Comunidad de Madrid y capa interna de caminos por municipio
(historia #624, ADR 0114). Solo stdlib.

El callejero es el callejero postal oficial: que un vial figure prueba que el municipio lo
nombra, no su titularidad, su anchura ni su uso público. Capa interna: nunca se publica.
"""

import re
from dataclasses import dataclass, field
from typing import Final

from parcel_intel.domain.geometry import MultiLineGeometry, multiline_length
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.road_name import RoadCriterion

STREET_DIRECTORY_SOURCE: Final = "callejero_madrid"
STREET_DIRECTORY_SRID: Final = 25830
STREET_DIRECTORY_LICENSE: Final = "CC BY 4.0 Comunidad de Madrid"
STREET_DIRECTORY_ATTRIBUTION: Final = (
    "Comunidad de Madrid. Instituto de Estadística, Callejero de la Comunidad de Madrid (CC BY 4.0)"
)
STREET_DIRECTORY_SOURCE_NOTICE: Final = (
    "los datos geográficos y servicios de información geográfica que se facilitan tienen "
    "carácter meramente orientativo y en ningún caso podrán ser vinculantes para la "
    "resolución de los procedimientos administrativos en los que pudieran ser utilizados"
)
"""Literal del metadato (CSW) de la fuente (REGISTRY.md, #584)."""

STREET_DIRECTORY_NOTICE: Final = (
    "callejero oficial de uso postal, meramente orientativo: que un vial figure prueba que "
    "el municipio lo nombra, no su titularidad, su anchura ni su uso público"
)
STREET_ROADS_METHOD: Final = "callejero_caminos@1"
CDVIAL_RE: Final = re.compile(r"^\d{3}[0-9A-Z]\d{4}$")
MIN_PART_LENGTH_M: Final = 0.01
"""Una parte recortada más corta que esto es degenerada: se descarta y se cuenta."""

_INE_RE = re.compile(r"^\d{5}$")


def _check_geometry(geometry: MultiLineGeometry, what: str) -> None:
    if geometry.srid != STREET_DIRECTORY_SRID:
        raise ValueError(f"{what}: se esperaba EPSG:{STREET_DIRECTORY_SRID}")
    if not geometry.lines:
        raise ValueError(f"{what}: sin partes")
    if any(len(line) < 2 for line in geometry.lines):
        raise ValueError(f"{what}: parte con menos de 2 puntos")


@dataclass(frozen=True)
class StreetDirectoryRoad:
    """Un vial del callejero reducido a la lista blanca (cualquier tipo, no solo caminos)."""

    cdvial: str
    type_code: str  # CDTVIA descodificado en CP850, sin espacios de borde
    name: str  # DSVIAL
    ine_code: str  # "28" + CDMUNICIPI
    geometry: MultiLineGeometry  # EPSG:25830, al menos una parte

    def __post_init__(self) -> None:
        if not CDVIAL_RE.match(self.cdvial):
            raise ValueError("CDVIAL sin la forma esperada")
        if not _INE_RE.match(self.ine_code):
            raise ValueError("el código INE debe tener 5 dígitos")
        _check_geometry(self.geometry, "vial del callejero")


@dataclass(frozen=True)
class StreetDirectorySnapshot:
    """Lo que devuelve el port: todos los viales de los municipios pedidos."""

    roads: tuple[StreetDirectoryRoad, ...]
    provenance: Provenance
    source_sha256: str
    data_date: str  # <updated> de la entrada del ZIP en el feed del dataset
    deleted_records: int  # registros borrados del DBF (de toda la Comunidad)
    omitted_by_ine: tuple[tuple[str, int], ...] = ()  # CDVIAL de forma inesperada (#997)


@dataclass(frozen=True)
class StreetRoad:
    """Un vial de camino ya recortado al término de su municipio."""

    source: StreetDirectoryRoad
    criterion: RoadCriterion
    geometry: MultiLineGeometry  # partes dentro del término, cada una >= MIN_PART_LENGTH_M
    length_m: float

    def __post_init__(self) -> None:
        _check_geometry(self.geometry, "camino recortado")


@dataclass(frozen=True)
class MunicipalStreetRoadLayer:
    """Capa interna de caminos del callejero de un municipio."""

    municipality: MunicipalBoundary
    roads: tuple[StreetRoad, ...]
    provenance: Provenance
    source_sha256: str
    data_date: str
    municipality_road_count: int  # viales del municipio en el callejero (camino o no)
    discarded_outside: int  # descartados_fuera_del_termino
    degenerate_parts: int  # partes < MIN_PART_LENGTH_M tras recortar
    notice: str = field(default=STREET_DIRECTORY_NOTICE)
    omitted_records: int = 0  # CDVIAL de forma inesperada (#997); no se serializa

    def __post_init__(self) -> None:
        ids = [road.source.cdvial for road in self.roads]
        if ids != sorted(ids):
            raise ValueError("los caminos deben ir ordenados por CDVIAL")
        if len(set(ids)) != len(ids):
            raise ValueError("CDVIAL repetido en la capa")
        if any(road.source.ine_code != self.municipality.ine_code for road in self.roads):
            raise ValueError("un camino de la capa es de otro municipio")

    @property
    def criterion_counts(self) -> dict[str, int]:
        """Recuento por criterio, con las tres claves siempre presentes (orden del enum)."""
        counts = {criterion.value: 0 for criterion in RoadCriterion}
        for road in self.roads:
            counts[road.criterion.value] += 1
        return counts

    @property
    def total_length_m(self) -> float:
        return sum(multiline_length(road.geometry) for road in self.roads)
