"""Marca interna de «zona edificada» por trozo de indicio (historia #414, ADR 0083).

Lee el informe INTERNO de discrepancias (las zonas completas; nunca se publica), pide las
construcciones de Catastro de las teselas de la rejilla de #37 que tocan algún trozo
ampliado `BUILT_ZONE_DISTANCE_M` y escribe un informe interno propio. No toca el informe de
discrepancias. Sin LLM; la aplicación no conoce `RawCacheMissError` (lección de #127): el
composition root lo convierte en un error de port.
"""

from parcel_intel.application.cut_signals import TILE_UNAVAILABLE
from parcel_intel.domain.built_zone import (
    BUILT_ZONE_DISTANCE_M,
    BUILT_ZONE_METHOD,
    BuiltZoneAssessment,
    ConstructionFootprint,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
    assess_indicio,
    index_footprints,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    Line,
    MultiLineGeometry,
    municipality_tiles,
    shape_bbox,
)
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_discrepancy import is_publishable_indicio
from parcel_intel.domain.spatial_index import tiles_touching
from parcel_intel.ports.built_zone_sink import BuiltZoneSink
from parcel_intel.ports.cadastral_constructions import ConstructionsInAreaPort
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    DiscrepancyReportUnavailableError,
    InternalReportRequiredError,
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
)
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort

_METRIC_SRID = 25830


class _Indicio:
    def __init__(self, record_id: str, pieces: tuple[Line, ...], loops: bool) -> None:
        self.record_id = record_id
        self.pieces = pieces
        self.loops = loops


def _as_shape(piece: Line) -> MultiLineGeometry:
    return MultiLineGeometry((piece,), _METRIC_SRID)


class AssessBuiltZonesUseCase:
    def __init__(
        self,
        reports: DiscrepancyReportSource,
        constructions: ConstructionsInAreaPort,
        boundaries: MunicipalBoundaryPort,
        sink: BuiltZoneSink,
        tile_side_m: float,
    ) -> None:
        self._reports = reports
        self._constructions = constructions
        self._boundaries = boundaries
        self._sink = sink
        self._tile_side_m = tile_side_m

    def execute(self, municipality_code: str) -> MunicipalBuiltZoneReport | None:
        """`None` si no hay informe de discrepancias (no escribe). Un informe publicable
        (redactado) lanza `InternalReportRequiredError`. Un límite del IGN no disponible deja
        todos los trozos `sin_datos` y se escribe. Cualquier error de tesela que no sea de
        `TILE_UNAVAILABLE` se propaga."""
        try:
            report = self._reports.get_report(municipality_code)
        except DiscrepancyReportUnavailableError:
            return None
        if report.redacted:
            raise InternalReportRequiredError(municipality_code)
        indicios = [
            _Indicio(
                record.record_id,
                indicio_pieces(record.discrepancy.zone),
                isinstance(record.discrepancy.zone, Geometry),
            )
            for record in report.records
            if is_publishable_indicio(record.discrepancy)
        ]
        all_pieces = [piece for indicio in indicios for piece in indicio.pieces]

        footprints: list[ConstructionFootprint] = []
        provenance: set[Provenance] = set()
        failed: list[tuple[BBox, str]] = []
        requested = 0
        boundary_reason: str | None = None
        if all_pieces:
            try:
                [boundary] = self._boundaries.get_municipal_boundaries([municipality_code])
            except (MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError) as error:
                boundary_reason = f"límite municipal del IGN no disponible: {error}"
            else:
                tiles = municipality_tiles(shape_bbox(boundary.geometry), self._tile_side_m)
                needed = tiles_touching(
                    tiles,
                    [_as_shape(piece) for piece in all_pieces],
                    self._tile_side_m,
                    pad_m=BUILT_ZONE_DISTANCE_M,
                )
                for tile in needed:
                    requested += 1
                    try:
                        found = self._constructions.get_constructions_in_bbox(tile)
                    except TILE_UNAVAILABLE as error:
                        failed.append((tile, str(error)))
                        continue
                    footprints.extend(found.footprints)
                    provenance.update(found.provenance)

        index = index_footprints(footprints)
        failed_tiles = [tile for tile, _ in failed]
        failure_reason = dict(failed)
        stretches: list[StretchBuiltZone] = []
        for indicio in indicios:
            unavailable: list[str | None] = []
            for piece in indicio.pieces:
                if boundary_reason is not None:
                    unavailable.append(boundary_reason)
                    continue
                touched = tiles_touching(
                    failed_tiles, [_as_shape(piece)], self._tile_side_m, BUILT_ZONE_DISTANCE_M
                )
                unavailable.append(
                    f"tesela de Catastro sin datos: {failure_reason[touched[0]]}"
                    if touched
                    else None
                )
            assessments: tuple[BuiltZoneAssessment, ...] = assess_indicio(
                indicio.pieces, index, unavailable, loops=indicio.loops
            )
            stretches.extend(
                StretchBuiltZone(indicio.record_id, k, assessment)
                for k, assessment in enumerate(assessments)
            )

        result = MunicipalBuiltZoneReport(
            municipality_code=municipality_code,
            method=BUILT_ZONE_METHOD,
            discrepancy_criterion_id=report.criterion_id,
            indicio_count=len(indicios),
            construction_provenance=tuple(
                sorted(provenance, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or ""))
            ),
            tiles_requested=requested,
            tiles_failed=len(failed),
            stretches=tuple(stretches),
        )
        self._sink.write(result)
        return result
