"""Caso de uso: cita «consta en el callejero oficial» de cada feature de los indicios de un
municipio (historia #625, ADR 0117).

Lo usa `publicar-discrepancias` después del estado jurídico y solo si el municipio tiene
indicios publicables. Comprueba la marca de los textos ANTES de leer la capa; lee la capa
interna de #624 una vez, indexa los viales por caja y, por feature, pide al port solo los
viales cuya caja toca la de la feature ampliada la distancia; luego `match_street_road`.

Motivos fijos (CA3), sin valores ni rutas, con la pista del comando que regenera la capa. Una
capa con cero viales da todo «sin coincidencia», nunca error.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.geometry import (
    BBox,
    MultiLineGeometry,
    expand_bbox,
    multiline_length,
    shape_bbox,
)
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_TEXTS_NOT_APPROVED,
    STREET_CITATION_THRESHOLDS,
    CitableStreetRoad,
    StreetCitationMatch,
    StreetCitationThresholds,
    StreetRoadLayerSnapshot,
    match_street_road,
    street_citation_texts_approved,
)
from parcel_intel.ports.errors import StreetRoadLayerInvalidError, StreetRoadLayerUnavailableError
from parcel_intel.ports.line_proximity_cover import LineProximityCoverPort
from parcel_intel.ports.street_road_layer import StreetRoadLayerSource

STREET_LAYER_COMMAND: Final = "callejero-caminos-municipios"
STREET_LAYER_MISSING: Final = f"sin capa del callejero; regenera con {STREET_LAYER_COMMAND}"
STREET_LAYER_OTHER_MUNICIPALITY: Final = (
    f"capa del callejero de otro municipio; regenera con {STREET_LAYER_COMMAND}"
)


def street_layer_invalid(field: str) -> str:
    return f"capa del callejero no válida ({field}); regenera con {STREET_LAYER_COMMAND}"


class StreetCitationError(Exception):
    """El municipio no puede llevar la cita. `reason` es un texto fijo, sin valores."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class StreetCitations:
    snapshot: StreetRoadLayerSnapshot
    # Por `record_id`, una entrada por feature publicada del indicio, en su orden.
    matches: Mapping[str, tuple[StreetCitationMatch | None, ...]]


def _road_bbox(road: CitableStreetRoad) -> BBox:
    return shape_bbox(road.geometry)


class BuildStreetCitationsUseCase:
    def __init__(
        self,
        layers: StreetRoadLayerSource,
        cover: LineProximityCoverPort,
        thresholds: StreetCitationThresholds = STREET_CITATION_THRESHOLDS,
    ) -> None:
        self._layers = layers
        self._cover = cover
        self._thresholds = thresholds

    def execute(
        self, municipality_code: str, features: Mapping[str, tuple[MultiLineGeometry, ...]]
    ) -> StreetCitations:
        """`features`: por `record_id`, la geometría de cada feature publicada del indicio, en
        el orden de sus tramos (o una sola, el pseudo-eje, si no tiene eje)."""
        if not street_citation_texts_approved():
            raise StreetCitationError(STREET_CITATION_TEXTS_NOT_APPROVED)
        try:
            snapshot = self._layers.read(municipality_code)
        except StreetRoadLayerUnavailableError as error:
            raise StreetCitationError(STREET_LAYER_MISSING) from error
        except StreetRoadLayerInvalidError as error:
            if error.other_municipality:
                raise StreetCitationError(STREET_LAYER_OTHER_MUNICIPALITY) from error
            raise StreetCitationError(street_layer_invalid(error.reason)) from error
        if snapshot.municipality_code != municipality_code:
            raise StreetCitationError(STREET_LAYER_OTHER_MUNICIPALITY)
        index = GridIndex[CitableStreetRoad].build(
            [(_road_bbox(road), road) for road in snapshot.roads if road.geometry.lines]
        )
        distance = self._thresholds.distance_m
        matches: dict[str, tuple[StreetCitationMatch | None, ...]] = {}
        for record_id, geometries in features.items():
            matches[record_id] = tuple(
                self._match(geometry, index, distance) for geometry in geometries
            )
        return StreetCitations(snapshot=snapshot, matches=matches)

    def _match(
        self,
        geometry: MultiLineGeometry,
        index: GridIndex[CitableStreetRoad],
        distance: float,
    ) -> StreetCitationMatch | None:
        parts = tuple(line for line in geometry.lines if len(line) >= 2)
        if not parts or len(index) == 0:
            return None
        length = multiline_length(geometry)
        box = expand_bbox(shape_bbox(MultiLineGeometry(parts, geometry.srid)), distance)
        candidates = index.query(box)
        if not candidates:
            return None
        proximity = self._cover.lengths_near(
            parts, [road.geometry for road in candidates], distance
        )
        return match_street_road(length, candidates, proximity, self._thresholds)
