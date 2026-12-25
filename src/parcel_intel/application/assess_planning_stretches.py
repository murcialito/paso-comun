"""Clasificación del planeamiento por trozo de indicio (historia #415, ADR 0096).

Lee el informe INTERNO de discrepancias (las zonas completas; nunca se publica) y la capa
derivada de planeamiento de #398, cruza todos los trozos del municipio con todas sus zonas
en una sola llamada al port de geometría y escribe un informe interno propio de «señal por
trozo» (ADR 0084 §7). No toca el informe de discrepancias. Sin red ni LLM; la aplicación no
conoce `pathlib`, `json` ni shapely.
"""

import math

from parcel_intel.domain.built_zone import line_length
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.planning_stretch import (
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    PlanningLayerSnapshot,
    PlanningZone,
    StretchPlanning,
    is_infrastructure_polygon,
    planning_zones,
    stretch_planning,
    stretch_planning_unavailable,
)
from parcel_intel.domain.published_discrepancy import is_publishable_indicio
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    DiscrepancyReportUnavailableError,
    InternalReportRequiredError,
    PlanningLayerUnavailableError,
)
from parcel_intel.ports.line_zone_cover import LineZoneCoverPort
from parcel_intel.ports.line_zone_intervals import LineZoneIntervalsPort
from parcel_intel.ports.planning_layer_source import PlanningLayerSource
from parcel_intel.ports.planning_stretch_sink import PlanningStretchSink

LAYER_MISSING_REASON = "capa de planeamiento ausente; ejecuta planeamiento-municipios --sin-red"
LAYER_EMPTY_REASON = "la capa de planeamiento no tiene polígonos en el municipio"


class AssessPlanningStretchesUseCase:
    def __init__(
        self,
        reports: DiscrepancyReportSource,
        layers: PlanningLayerSource,
        cover: LineZoneCoverPort,
        intervals: LineZoneIntervalsPort,
        sink: PlanningStretchSink,
    ) -> None:
        self._reports = reports
        self._layers = layers
        self._cover = cover
        self._intervals = intervals
        self._sink = sink

    def execute(self, municipality_code: str) -> MunicipalPlanningStretchReport | None:
        """`None` si no hay informe de discrepancias (no escribe). Un informe publicable
        (redactado) lanza `InternalReportRequiredError`. Sin capa o con una capa vacía, todos
        los trozos salen `sin_datos` con su motivo y se escribe. Una capa no válida
        (`PlanningLayerInvalidError`) o un cruce incoherente se propagan. Una clasificación
        fuera de la tabla no aborta: se cuenta como no clasificable (#997)."""
        try:
            report = self._reports.get_report(municipality_code)
        except DiscrepancyReportUnavailableError:
            return None
        if report.redacted:
            raise InternalReportRequiredError(municipality_code)

        pieces: list[tuple[str, int, tuple[tuple[float, float], ...]]] = []
        indicio_count = 0
        for record in report.records:
            if not is_publishable_indicio(record.discrepancy):
                continue
            indicio_count += 1
            for k, piece in enumerate(indicio_pieces(record.discrepancy.zone)):
                pieces.append((record.record_id, k, piece))

        snapshot: PlanningLayerSnapshot | None
        try:
            snapshot = self._layers.read(municipality_code)
        except PlanningLayerUnavailableError:
            snapshot = None

        reason: str | None = None
        if snapshot is None:
            reason = LAYER_MISSING_REASON
        elif not snapshot.polygons:
            reason = LAYER_EMPTY_REASON

        stretches: list[StretchPlanning]
        zones: tuple[PlanningZone, ...] = ()
        if reason is not None:
            stretches = [
                stretch_planning_unavailable(record_id, k, line_length(piece), reason)
                for record_id, k, piece in pieces
            ]
        else:
            assert snapshot is not None
            zones = planning_zones(snapshot.polygons)
            lengths = (
                self._cover.lengths_inside(
                    [piece for _, _, piece in pieces], [zone.parts for zone in zones]
                )
                if pieces
                else ()
            )
            if len(lengths) != len(pieces) or any(len(row) != len(zones) for row in lengths):
                raise ValueError("el cruce de trozos y zonas no tiene la forma esperada")
            # Suelo de infraestructuras (#706): sin polígonos de la lista no se llama al port.
            selected = frozenset(i for i, zone in enumerate(zones) if zone.infrastructure)
            infrastructure: tuple[tuple[tuple[float, float], ...], ...] = tuple(() for _ in pieces)
            if selected and pieces:
                infrastructure = self._intervals.intervals_inside(
                    [piece for _, _, piece in pieces], [zone.parts for zone in zones], selected
                )
                if len(infrastructure) != len(pieces):
                    raise ValueError("intervalos de infraestructura con otra forma")
            stretches = []
            for (record_id, k, piece), row, crossing in zip(
                pieces, lengths, infrastructure, strict=True
            ):
                inside: dict[PlanningContextCategory, list[float]] = {}
                for zone, metres in zip(zones, row, strict=True):
                    if zone.unclassifiable:
                        continue  # sus metros quedan en sin_clasificar (#997)
                    inside.setdefault(zone.category, []).append(metres)
                stretches.append(
                    stretch_planning(
                        record_id,
                        k,
                        line_length(piece),
                        {category: math.fsum(values) for category, values in inside.items()},
                        crossing,
                    )
                )

        result = MunicipalPlanningStretchReport(
            municipality_code=municipality_code,
            method=PLANNING_STRETCH_METHOD,
            discrepancy_criterion_id=report.criterion_id,
            indicio_count=indicio_count,
            layer_status="disponible" if reason is None else "sin_datos",
            layer_reason=reason,
            layer_polygon_count=len(snapshot.polygons) if snapshot is not None else 0,
            layer_sha256=snapshot.sha256 if snapshot is not None else None,
            layer_provenance=snapshot.provenance if snapshot is not None else None,
            stretches=tuple(stretches),
            layer_infrastructure_polygon_count=(
                sum(1 for p in snapshot.polygons if is_infrastructure_polygon(p))
                if snapshot is not None
                else 0
            ),
            layer_unclassifiable_polygon_count=sum(1 for z in zones if z.unclassifiable),
        )
        self._sink.write(result)
        return result
