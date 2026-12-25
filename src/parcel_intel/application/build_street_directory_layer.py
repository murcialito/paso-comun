"""Capa interna de caminos del Callejero de la Comunidad de Madrid por municipio (historia
#624, ADR 0114).

Todo o nada, sin aislamiento por municipio: un municipio fuera de los 7 (antes de llamar a
ningún port), un callejero sin viales de un municipio pedido o un CDVIAL repetido hacen
fallar la ejecución entera. Manda `CDMUNICIPI`: cada vial se recorta, parte a parte, con el
límite del IGN de su municipio; lo de fuera no pasa al vecino. Sin LLM ni red propia.
"""

import math
from collections import Counter
from collections.abc import Sequence

from parcel_intel.domain.geometry import Line, LineGeometry, MultiLineGeometry, multiline_length
from parcel_intel.domain.municipality import SCOPE_MUNICIPALITY_CODES, MunicipalBoundary
from parcel_intel.domain.road_name import classify_road
from parcel_intel.domain.street_directory import (
    MIN_PART_LENGTH_M,
    STREET_DIRECTORY_SRID,
    MunicipalStreetRoadLayer,
    StreetDirectoryRoad,
    StreetDirectorySnapshot,
    StreetRoad,
)
from parcel_intel.ports.errors import MunicipalityOutsideScopeError, StreetDirectoryFormatError
from parcel_intel.ports.line_clipping import LineClippingPort
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.street_directory import StreetDirectoryPort


def _line_length(line: Line) -> float:
    return sum(
        math.hypot(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False)
    )


class BuildStreetDirectoryRoadLayersUseCase:
    def __init__(
        self,
        boundaries: MunicipalBoundaryPort,
        directory: StreetDirectoryPort,
        clipper: LineClippingPort,
    ) -> None:
        self._boundaries = boundaries
        self._directory = directory
        self._clipper = clipper

    def execute(self, ine_codes: Sequence[str]) -> tuple[MunicipalStreetRoadLayer, ...]:
        codes = list(dict.fromkeys(ine_codes))
        for code in codes:
            if code not in SCOPE_MUNICIPALITY_CODES:
                raise MunicipalityOutsideScopeError(code)
        boundaries = self._boundaries.get_municipal_boundaries(codes)
        for boundary in boundaries:
            if boundary.geometry.srid != STREET_DIRECTORY_SRID:
                raise ValueError(
                    f"el límite de {boundary.ine_code} está en EPSG:{boundary.geometry.srid}, "
                    f"se esperaba EPSG:{STREET_DIRECTORY_SRID}"
                )
        snapshot = self._directory.get_street_roads(codes)
        return tuple(self._layer(boundary, snapshot) for boundary in boundaries)

    def _layer(
        self, boundary: MunicipalBoundary, snapshot: StreetDirectorySnapshot
    ) -> MunicipalStreetRoadLayer:
        ine = boundary.ine_code
        own = [road for road in snapshot.roads if road.ine_code == ine]
        if not own:
            raise StreetDirectoryFormatError(f"el callejero no trae ningún vial de {ine}")
        repeated = [cdvial for cdvial, n in Counter(r.cdvial for r in own).items() if n > 1]
        if repeated:
            raise StreetDirectoryFormatError(
                f"{ine}: {len(repeated)} CDVIAL repetidos en el callejero"
            )
        roads: list[StreetRoad] = []
        discarded_outside = 0
        degenerate_parts = 0
        for road in own:
            criterion = classify_road(road.type_code, road.name)
            if criterion is None:
                continue
            lines, degenerate = self._clip(road, boundary)
            degenerate_parts += degenerate
            if not lines:
                discarded_outside += 1
                continue
            geometry = MultiLineGeometry(lines=lines, srid=STREET_DIRECTORY_SRID)
            roads.append(
                StreetRoad(
                    source=road,
                    criterion=criterion,
                    geometry=geometry,
                    length_m=multiline_length(geometry),
                )
            )
        roads.sort(key=lambda r: r.source.cdvial)
        return MunicipalStreetRoadLayer(
            municipality=boundary,
            roads=tuple(roads),
            provenance=snapshot.provenance,
            source_sha256=snapshot.source_sha256,
            data_date=snapshot.data_date,
            municipality_road_count=len(own),
            discarded_outside=discarded_outside,
            degenerate_parts=degenerate_parts,
            omitted_records=dict(snapshot.omitted_by_ine).get(ine, 0),
        )

    def _clip(
        self, road: StreetDirectoryRoad, boundary: MunicipalBoundary
    ) -> tuple[tuple[Line, ...], int]:
        kept: list[Line] = []
        degenerate = 0
        for part in road.geometry.lines:
            clipped = self._clipper.clip(
                LineGeometry(points=part, srid=STREET_DIRECTORY_SRID), boundary.geometry
            )
            for line in clipped.lines:
                if len(line) < 2 or _line_length(line) < MIN_PART_LENGTH_M:
                    degenerate += 1
                    continue
                kept.append(line)
        return tuple(kept), degenerate
