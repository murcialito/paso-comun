"""Señal interna de NDVI de Sentinel-2 por tramo de indicio (historia #954, ADR 0165).

Lee el fichero INTERNO de tramos de indicio (#458), las franjas de las vías pecuarias, las
parcelas de Catastro por teselas (solo `ordinaria`, como colindantes) y la caché cruda de
Sentinel-2 (el adapter se construye sin red), y escribe un informe INTERNO aparte. No toca el
fichero de tramos, `confidence` ni la huella de revisión, y no crea indicios. Sin LLM ni red.
La referencia catastral se usa solo para clasificar y deduplicar: no sale de este módulo.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from parcel_intel.application.cut_signals import TILE_UNAVAILABLE, footprint_kind
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    expand_bbox,
    municipality_tiles,
    shape_bbox,
)
from parcel_intel.domain.indicio_stretches import IndicioStretches
from parcel_intel.domain.livestock_trail import livestock_trail_role
from parcel_intel.domain.livestock_trail_route import route_id
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.sentinel_ndvi_signal import (
    CORRIDOR_M,
    EXCLUSION_M,
    NEIGHBOUR_BAND_M,
    SENTINEL_NDVI_METHOD,
    Campaign,
    MunicipalNdviReport,
    NoDataReason,
    PixelKey,
    SceneReading,
    StretchFootprint,
    StretchNdviReading,
    assess_stretch,
    footprint_shortfall,
    no_data_reading,
    pixels_in_bbox,
    scene_reading,
)
from parcel_intel.ports.cadastral_parcels import ParcelsInAreaPort
from parcel_intel.ports.errors import TrailLayerUnavailableError
from parcel_intel.ports.indicio_stretch_source import IndicioStretchSource
from parcel_intel.ports.sentinel_ndvi import (
    SentinelNdviScenesPort,
    SentinelNdviSignalSink,
    SentinelNdviUnavailableError,
    StretchFootprintPort,
)
from parcel_intel.ports.width_signal import MunicipalLivestockTrailLayerPort

logger = logging.getLogger(__name__)

_NEAR_M = CORRIDOR_M + EXCLUSION_M + NEIGHBOUR_BAND_M
"""Margen alrededor de un tramo en el que pueden estar su franja, sus colindantes y las franjas
de otras vías que las recortan."""


@dataclass(eq=False)
class _Stretch:
    stretch_id: str
    route_id: str
    length_m: float
    line: tuple[tuple[float, float], ...]
    indicio_ids: set[str]


def _overlaps(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _geometry_bbox(geometry: Geometry) -> BBox | None:
    xs = [x for ring in geometry.rings for x, _ in ring]
    ys = [y for ring in geometry.rings for _, y in ring]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _line_bbox(line: tuple[tuple[float, float], ...]) -> BBox:
    xs = [x for x, _ in line]
    ys = [y for _, y in line]
    return (min(xs), min(ys), max(xs), max(ys))


class ComputeSentinelNdviSignalUseCase:
    """Sin fichero de tramos devuelve `None` («sin tramos»): no escribe y no es fallo. Sin capa de
    vías, sin vía del tramo, sin caché de Sentinel-2, sin tesela o con una tesela de Catastro sin
    datos, los tramos salen `sin_datos` con su motivo y el informe se escribe igual (nunca «sin
    señal» sin datos). Un fichero de la caché roto (`SentinelNdviCacheError`) se propaga: es un
    fallo del municipio, no «sin datos» (ADR 0030 §3)."""

    def __init__(
        self,
        stretches: IndicioStretchSource,
        layers: MunicipalLivestockTrailLayerPort,
        parcels_for: Callable[[str], ParcelsInAreaPort],
        scenes: SentinelNdviScenesPort,
        footprints: StretchFootprintPort,
        sink: SentinelNdviSignalSink,
        tile_side_m: float,
    ) -> None:
        self._stretches = stretches
        self._layers = layers
        self._parcels_for = parcels_for
        self._scenes = scenes
        self._footprints = footprints
        self._sink = sink
        self._tile_side_m = tile_side_m

    def execute(self, municipality_code: str, campaign: Campaign) -> MunicipalNdviReport | None:
        file = self._stretches.get_stretches(municipality_code)
        if file is None:
            return None
        stretches = self._collect(file.indicios)
        provenance: set[Provenance] = set()
        readings: dict[str, StretchNdviReading] = {}
        pending = list(stretches)

        # Prioridad de los motivos: capa de vías, vía del tramo, caché, tesela, Catastro.
        route_strips: dict[str, list[Geometry]] = {}
        all_strips: list[Geometry] = []
        tiles: tuple[BBox, ...] = ()
        try:
            layer = self._layers.get_layer(municipality_code)
        except TrailLayerUnavailableError:
            layer = None
        if layer is not None:
            for piece in layer.trails:
                if livestock_trail_role(piece.source.trail_type, piece.source.trail_code) != "via":
                    continue
                route_strips.setdefault(route_id(piece.source.trail_code), []).append(
                    piece.geometry
                )
                all_strips.append(piece.geometry)
                provenance.add(piece.provenance)
            tiles = municipality_tiles(shape_bbox(layer.municipality.geometry), self._tile_side_m)
        if not all_strips:
            return self._finish(
                municipality_code, campaign, stretches, {}, "sin_capa_vias", 0, 0, provenance
            )
        for stretch in list(pending):
            if stretch.route_id not in route_strips:
                readings[stretch.stretch_id] = self._no_data(stretch, "tramo_sin_via")
                pending.remove(stretch)

        try:
            index = self._scenes.campaign_scenes(municipality_code, campaign)
        except SentinelNdviUnavailableError as error:
            reason: NoDataReason = (
                "sin_tesela" if error.reason == "sin_tesela" else "sin_cache_sentinel"
            )
            for stretch in pending:
                readings[stretch.stretch_id] = self._no_data(stretch, reason)
            return self._finish(
                municipality_code, campaign, stretches, readings, None, 0, 0, provenance
            )
        provenance.add(index.search_provenance)
        provenance.update(scene.provenance for scene in index.scenes)

        footprints = self._read_footprints(
            municipality_code, pending, route_strips, all_strips, tiles, readings, provenance
        )
        wanted: set[PixelKey] = set()
        for footprint in footprints.values():
            wanted |= footprint.strip_pixels | footprint.neighbour_pixels
        pixels = pixels_in_bbox(frozenset(wanted), index.window)
        series: dict[str, list[SceneReading]] = {s.stretch_id: [] for s in footprints}
        if pixels:
            for scene in index.scenes:  # una escena en memoria cada vez
                values = self._scenes.scene_values(scene, pixels)
                for stretch, footprint in footprints.items():
                    reading = scene_reading(scene, values, footprint)
                    if reading is not None:
                        series[stretch.stretch_id].append(reading)
                del values
        for stretch, footprint in footprints.items():
            readings[stretch.stretch_id] = assess_stretch(
                stretch.stretch_id,
                tuple(sorted(stretch.indicio_ids)),
                stretch.route_id,
                stretch.length_m,
                footprint,
                series[stretch.stretch_id],
            )
        return self._finish(
            municipality_code,
            campaign,
            stretches,
            readings,
            None,
            index.searched,
            index.failed,
            provenance,
        )

    @staticmethod
    def _collect(indicios: tuple[IndicioStretches, ...]) -> list[_Stretch]:
        found: dict[str, _Stretch] = {}
        for indicio in indicios:
            via = indicio.route_id
            if via is None:
                continue  # sin vía no hay franja: sus tramos no aparecen
            for item in indicio.stretches:
                known = found.get(item.stretch_id)
                if known is None:
                    found[item.stretch_id] = _Stretch(
                        item.stretch_id, via, item.length_m, item.line, {indicio.record_id}
                    )
                else:
                    known.indicio_ids.add(indicio.record_id)
        return [found[key] for key in sorted(found)]

    @staticmethod
    def _no_data(stretch: _Stretch, reason: NoDataReason) -> StretchNdviReading:
        return no_data_reading(
            stretch.stretch_id, tuple(sorted(stretch.indicio_ids)), stretch.route_id, reason
        )

    def _read_footprints(
        self,
        municipality_code: str,
        pending: list[_Stretch],
        route_strips: dict[str, list[Geometry]],
        all_strips: list[Geometry],
        tiles: tuple[BBox, ...],
        readings: dict[str, StretchNdviReading],
        provenance: set[Provenance],
    ) -> dict[_Stretch, StretchFootprint]:
        port = self._parcels_for(municipality_code)
        fetched: dict[BBox, list[Parcel] | str] = {}

        def tile_parcels(tile: BBox) -> list[Parcel] | str:
            if tile not in fetched:
                try:
                    fetched[tile] = port.get_parcels_in_bbox(tile)
                except TILE_UNAVAILABLE as error:
                    fetched[tile] = str(error)
            return fetched[tile]

        strip_boxes = [(g, _geometry_bbox(g)) for g in all_strips]
        footprints: dict[_Stretch, StretchFootprint] = {}
        for stretch in pending:
            box = expand_bbox(_line_bbox(stretch.line), _NEAR_M)
            parcels: dict[str, Parcel] = {}
            unavailable = False
            for tile in tiles:
                if not _overlaps(tile, box):
                    continue
                found = tile_parcels(tile)
                if isinstance(found, str):
                    unavailable = True
                    break
                for parcel in found:
                    parcels.setdefault(parcel.cadastral_reference, parcel)  # gana la primera
            if unavailable:
                readings[stretch.stretch_id] = self._no_data(stretch, "sin_catastro")
                continue
            ordinary: list[Geometry] = []
            for reference in sorted(parcels):
                parcel = parcels[reference]
                parcel_box = _geometry_bbox(parcel.geometry)
                if parcel_box is None or not _overlaps(parcel_box, box):
                    continue
                if footprint_kind(parcel) != "ordinaria":
                    continue
                ordinary.append(parcel.geometry)
                provenance.add(parcel.provenance)
            nearby = [g for g, b in strip_boxes if b is not None and _overlaps(b, box)]
            footprint = self._footprints.footprint(
                stretch.line, route_strips[stretch.route_id], nearby, ordinary
            )
            if footprint_shortfall(stretch.length_m, footprint) is not None:
                readings[stretch.stretch_id] = assess_stretch(
                    stretch.stretch_id,
                    tuple(sorted(stretch.indicio_ids)),
                    stretch.route_id,
                    stretch.length_m,
                    footprint,
                    (),
                )
                continue
            footprints[stretch] = footprint
        return footprints

    def _finish(
        self,
        municipality_code: str,
        campaign: Campaign,
        stretches: list[_Stretch],
        readings: dict[str, StretchNdviReading],
        reason_for_rest: NoDataReason | None,
        searched: int,
        failed: int,
        provenance: set[Provenance],
    ) -> MunicipalNdviReport:
        ordered: list[StretchNdviReading] = []
        for stretch in stretches:
            reading = readings.get(stretch.stretch_id)
            if reading is None:
                assert reason_for_rest is not None
                reading = self._no_data(stretch, reason_for_rest)
            ordered.append(reading)
        report = MunicipalNdviReport(
            municipality_code=municipality_code,
            campaign=campaign,
            method=SENTINEL_NDVI_METHOD,
            readings=tuple(ordered),
            scenes_searched=searched,
            scenes_failed=failed,
            provenance=tuple(
                sorted(provenance, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or ""))
            ),
        )
        self._sink.write(report)
        return report
