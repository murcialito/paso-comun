"""Parcela en la franja de la vía pecuaria (historia #443, ADR 0087).

Por municipio: lee las piezas de vía pecuaria (#36), pide las parcelas de Catastro por teselas
(#37, la misma rejilla que #128 y #243), las clasifica por su referencia (camino, no camino,
otra), mide con el port qué parte de cada franja cae en cada clase y el núcleo no camino tras
la banda de tolerancia, y aplica `assess_parcel_strip`. Devuelve **indicios a verificar**, nunca
dictámenes. Sin LLM ni reloj. La referencia catastral se usa aquí solo para clasificar,
deduplicar y ordenar: no cruza el port ni sale de este módulo.
"""

import logging
from collections.abc import Callable

from parcel_intel.application.cut_signals import TILE_UNAVAILABLE, footprint_kind
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    expand_bbox,
    municipality_tiles,
    polygon_area,
    shape_bbox,
)
from parcel_intel.domain.livestock_trail import livestock_trail_role
from parcel_intel.domain.municipal_livestock_trails import ClippedLivestockTrail
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.parcel_strip import (
    MIN_PIECE_AREA_M2,
    PARCEL_STRIP_METHOD,
    PARCEL_STRIP_TOLERANCE_M,
    STRIP_SOURCE_IDEM,
    MunicipalParcelStripReport,
    ParcelStripAssessment,
    PieceParcelStripResult,
    assess_parcel_strip,
    no_data,
    too_small,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.width_signal import piece_ids
from parcel_intel.ports.cadastral_parcels import ParcelsInAreaPort
from parcel_intel.ports.parcel_strip import ParcelStripCoverPort, ParcelStripSink
from parcel_intel.ports.width_signal import MunicipalLivestockTrailLayerPort

logger = logging.getLogger(__name__)


def _overlaps(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _geometry_bbox(geometry: Geometry) -> BBox | None:
    xs = [x for ring in geometry.rings for x, _ in ring]
    ys = [y for ring in geometry.rings for _, y in ring]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


class DetectParcelInStripUseCase:
    """Sin vías pecuarias: `sin_vias`, no pide Catastro ni escribe. Una tesela no disponible
    (`TILE_UNAVAILABLE`) deja `sin_datos` las piezas cuya franja ampliada la toca. Cualquier
    otro error se propaga (fallo del municipio)."""

    def __init__(
        self,
        layers: MunicipalLivestockTrailLayerPort,
        parcels_for: Callable[[str], ParcelsInAreaPort],
        cover: ParcelStripCoverPort,
        sink: ParcelStripSink,
        tile_side_m: float,
        tolerance_m: float = PARCEL_STRIP_TOLERANCE_M,
    ) -> None:
        self._layers = layers
        self._parcels_for = parcels_for
        self._cover = cover
        self._sink = sink
        self._tile_side_m = tile_side_m
        self._tolerance_m = tolerance_m

    def execute(self, municipality_code: str) -> MunicipalParcelStripReport:
        layer = self._layers.get_layer(municipality_code)
        pieces = [
            p
            for p in layer.trails
            if livestock_trail_role(p.source.trail_type, p.source.trail_code) == "via"
        ]
        if not pieces:
            logger.info("municipio %s sin vías pecuarias", municipality_code)
            return MunicipalParcelStripReport(
                municipality_code, "sin_vias", PARCEL_STRIP_METHOD, STRIP_SOURCE_IDEM, (), (), ()
            )

        tiles = municipality_tiles(shape_bbox(layer.municipality.geometry), self._tile_side_m)
        port = self._parcels_for(municipality_code)
        fetched: dict[BBox, list[Parcel] | str] = {}

        def tile_parcels(tile: BBox) -> list[Parcel] | str:
            if tile not in fetched:
                try:
                    fetched[tile] = port.get_parcels_in_bbox(tile)
                except TILE_UNAVAILABLE as error:
                    fetched[tile] = str(error)
            return fetched[tile]

        used: set[Provenance] = set()
        results: list[PieceParcelStripResult] = []
        ids = piece_ids([p.source.trail_code for p in pieces])
        for piece, piece_id in zip(pieces, ids, strict=True):
            assessment = self._assess(piece, tiles, tile_parcels, used)
            results.append(
                PieceParcelStripResult(
                    piece_id, piece.source.trail_code, piece.source.name, piece.geometry, assessment
                )
            )
        report = MunicipalParcelStripReport(
            municipality_code=municipality_code,
            outcome="evaluado",
            method=PARCEL_STRIP_METHOD,
            strip_source=STRIP_SOURCE_IDEM,
            trail_provenance=_sorted({p.provenance for p in pieces}),
            cadastral_provenance=_sorted(used),
            pieces=tuple(results),
        )
        self._sink.write(report)
        return report

    def _assess(
        self,
        piece: ClippedLivestockTrail,
        tiles: tuple[BBox, ...],
        tile_parcels: Callable[[BBox], list[Parcel] | str],
        used: set[Provenance],
    ) -> ParcelStripAssessment:
        area = polygon_area(piece.geometry)
        if area < MIN_PIECE_AREA_M2 or not piece.geometry.rings:
            return too_small(area)  # no se pide ninguna tesela
        box = expand_bbox(shape_bbox(piece.geometry), self._tolerance_m)
        parcels: dict[str, Parcel] = {}
        for tile in tiles:
            if not _overlaps(tile, box):
                continue
            found = tile_parcels(tile)
            if isinstance(found, str):
                return no_data(f"tesela de Catastro sin datos: {found}")
            for parcel in found:
                parcels.setdefault(parcel.cadastral_reference, parcel)  # gana la primera
        classes: dict[str, list[Geometry]] = {"infraestructura": [], "ordinaria": [], "otra": []}
        for reference in sorted(parcels):
            parcel = parcels[reference]
            parcel_box = _geometry_bbox(parcel.geometry)
            if parcel_box is None or not _overlaps(parcel_box, box):
                continue
            classes[footprint_kind(parcel)].append(parcel.geometry)
            used.add(parcel.provenance)
        cover = self._cover.cover(
            piece.geometry,
            classes["infraestructura"],
            classes["ordinaria"],
            classes["otra"],
            self._tolerance_m,
        )
        return assess_parcel_strip(cover)


def _sorted(items: set[Provenance]) -> tuple[Provenance, ...]:
    return tuple(sorted(items, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or "")))
