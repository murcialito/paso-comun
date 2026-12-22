"""Isletas y cruces cortos con la red asfaltada del IGN por trozo de indicio (historia #850,
ADR 0150).

Lee el informe INTERNO de discrepancias y la capa derivada de red asfaltada, halla las caras
cerradas de la red, deja las isletas y marca, por trozo, el intervalo que cae dentro de una
isleta y si es un cruce corto. Escribe un informe interno propio. Sin red ni LLM.
"""

from parcel_intel.domain.built_zone import line_length
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.published_discrepancy import is_publishable_indicio
from parcel_intel.domain.road_crossing import (
    ROAD_CROSSING_METHOD,
    ROAD_LAYER_MISSING_REASON,
    MunicipalRoadCrossingReport,
    RoadSegmentIndex,
    StretchRoadCrossing,
    island_radius_buckets,
    road_islands,
    short_crossing,
    stretch_road_crossing,
    stretch_road_crossing_unavailable,
)
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.enclosed_faces import EnclosedFacesPort
from parcel_intel.ports.errors import DiscrepancyReportUnavailableError, InternalReportRequiredError
from parcel_intel.ports.line_zone_intervals import LineZoneIntervalsPort
from parcel_intel.ports.paved_road_layer_source import PavedRoadLayerSource
from parcel_intel.ports.road_crossing_store import RoadCrossingSink


class AssessRoadCrossingsUseCase:
    def __init__(
        self,
        reports: DiscrepancyReportSource,
        layers: PavedRoadLayerSource,
        faces: EnclosedFacesPort,
        intervals: LineZoneIntervalsPort,
        sink: RoadCrossingSink,
    ) -> None:
        self._reports = reports
        self._layers = layers
        self._faces = faces
        self._intervals = intervals
        self._sink = sink

    def execute(self, municipality_code: str) -> MunicipalRoadCrossingReport | None:
        """`None` si no hay informe de discrepancias (no escribe). Un informe publicable
        (redactado) lanza `InternalReportRequiredError`. Sin capa, todos los trozos salen
        `sin_datos` y se escribe."""
        try:
            report = self._reports.get_report(municipality_code)
        except DiscrepancyReportUnavailableError:
            return None
        if report.redacted:
            raise InternalReportRequiredError(municipality_code)

        pieces: list[tuple[str, int, tuple[tuple[float, float], ...]]] = []
        for record in report.records:
            if not is_publishable_indicio(record.discrepancy):
                continue
            for k, piece in enumerate(indicio_pieces(record.discrepancy.zone)):
                pieces.append((record.record_id, k, piece))

        snapshot = self._layers.read(municipality_code)
        stretches: list[StretchRoadCrossing]
        buckets = island_radius_buckets(())
        if snapshot is None:
            stretches = [
                stretch_road_crossing_unavailable(
                    record_id, k, line_length(piece), ROAD_LAYER_MISSING_REASON
                )
                for record_id, k, piece in pieces
            ]
        else:
            islands = road_islands(self._faces.enclosed_faces(snapshot.lines))
            buckets = island_radius_buckets(islands)
            zones = [(island.part,) for island in islands]
            inside = (
                self._intervals.intervals_inside(
                    [piece for _, _, piece in pieces],
                    zones,
                    frozenset(range(len(zones))),
                )
                if pieces and zones
                else tuple(() for _ in pieces)
            )
            if len(inside) != len(pieces):
                raise ValueError("intervalos de isletas con otra forma")
            roads = RoadSegmentIndex.from_lines(snapshot.lines)
            stretches = [
                stretch_road_crossing(
                    record_id, k, line_length(piece), crossing, short_crossing(piece, roads)
                )
                for (record_id, k, piece), crossing in zip(pieces, inside, strict=True)
            ]

        result = MunicipalRoadCrossingReport(
            method=ROAD_CROSSING_METHOD,
            municipality_code=municipality_code,
            discrepancy_criterion_id=report.criterion_id,
            layer_sha256=snapshot.sha256 if snapshot is not None else None,
            layer_provenance=snapshot.provenance if snapshot is not None else None,
            islands_by_radius=buckets,
            stretches=tuple(stretches),
            layer_attribution=snapshot.attribution if snapshot is not None else None,
        )
        self._sink.write(result)
        return result
