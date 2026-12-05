from collections.abc import Sequence

from parcel_intel.domain.geometry import TrailShape, bbox_with_margin, point_in_any_ring
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.named_place import (
    DISCARD_REASONS,
    NAMED_PLACE_SRID,
    PROXIMITY_THRESHOLD_M,
    DiscardReason,
    MunicipalNamedPlaceLayer,
    NamedPlacePoint,
    classify,
    is_near_trails,
    nearest_trail_distance,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import NamedPlaceLicenseMissingError, TrailLayerUnavailableError
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.named_place import NamedPlaceBboxPort
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort

_TRAIL_SOURCES: tuple[tuple[SourceKind, str], ...] = (
    ("via_pecuaria_oficial", "vias-pecuarias-municipios"),
    ("ign_red_transporte", "camino-actual-municipios"),
)
"""Capas derivadas contra las que se mide la cercanía y el comando que genera cada una."""

BBOX_MARGIN_M = 1.0
"""Margen del bbox con el que se pide el NGBE: el término ya se filtra por polígono."""


class BuildMunicipalNamedPlaceLayersUseCase:
    """Una capa de lugares con nombre (fuentes, manantiales, pozos y puentes) por municipio.

    Pasos por municipio: límite del IGN; descarga del bbox; fuera del término; clasificación
    por clase y palabra inicial; distancia a las piezas derivadas de vías pecuarias y camino
    actual. Todo descarte se cuenta por motivo. Sin LLM ni red propia. La etiqueta solo vive
    en memoria: no sale en el resultado ni en ningún mensaje."""

    def __init__(
        self,
        boundaries: MunicipalBoundaryPort,
        named_places: NamedPlaceBboxPort,
        trails: MunicipalTrailLayerPort,
    ) -> None:
        self._boundaries = boundaries
        self._named_places = named_places
        self._trails = trails

    def execute(self, ine_codes: Sequence[str]) -> tuple[MunicipalNamedPlaceLayer, ...]:
        boundaries = self._boundaries.get_municipal_boundaries(ine_codes)
        return tuple(self._layer(boundary) for boundary in boundaries)

    def _trail_shapes(self, ine: str) -> tuple[list[TrailShape], tuple[Provenance, Provenance]]:
        shapes: list[TrailShape] = []
        provenances: list[Provenance] = []
        for source, command in _TRAIL_SOURCES:
            try:
                layer = self._trails.get_layer(source, ine)
            except TrailLayerUnavailableError as error:
                raise TrailLayerUnavailableError(
                    source, ine, f"{error}; genera la capa con {command}"
                ) from error
            shapes.extend(trail.geometry for trail in layer.trails)
            provenances.append(layer.provenance)
        return shapes, (provenances[0], provenances[1])

    def _layer(self, boundary: MunicipalBoundary) -> MunicipalNamedPlaceLayer:
        ine = boundary.ine_code
        if boundary.geometry.srid != NAMED_PLACE_SRID:
            raise ValueError(
                f"el límite de {ine} está en EPSG:{boundary.geometry.srid}, "
                f"se esperaba EPSG:{NAMED_PLACE_SRID}"
            )
        shapes, trail_provenances = self._trail_shapes(ine)
        bbox = bbox_with_margin(boundary.geometry, BBOX_MARGIN_M)
        download = self._named_places.get_named_places_in_bbox(bbox, NAMED_PLACE_SRID)
        if not (download.provenance.license or "").strip():
            raise NamedPlaceLicenseMissingError()

        discards: dict[DiscardReason, int] = dict.fromkeys(DISCARD_REASONS, 0)
        points: list[NamedPlacePoint] = []
        for record in download.records:
            if not point_in_any_ring(record.point, boundary.geometry.rings):
                discards["fuera_del_termino"] += 1
                continue
            outcome = classify(record)
            if outcome == "clase_no_admitida" or outcome == "etiqueta_fuera_de_lista":
                discards[outcome] += 1
                continue
            distance = nearest_trail_distance(record.point, shapes, within_m=PROXIMITY_THRESHOLD_M)
            if not is_near_trails(distance) or distance is None:
                discards["lejos_de_trazados"] += 1
                continue
            points.append(
                NamedPlacePoint(
                    identifier=record.identifier,
                    subtype=outcome,
                    class_code=record.class_code,
                    source_tag=record.source_tag,
                    record_date=record.record_date,
                    point=record.point,
                    distance_m=round(distance, 1),
                )
            )
        points.sort(key=lambda p: (len(p.identifier), p.identifier))
        return MunicipalNamedPlaceLayer(
            municipality=boundary,
            points=tuple(points),
            returned=len(download.records),
            number_matched=download.number_matched,
            discards=discards,
            provenance=download.provenance,
            trail_provenances=trail_provenances,
        )
