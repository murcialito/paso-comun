"""Tramos continuos y ordenados de cada indicio sobre el eje de su vía (historia #458,
ADR 0091).

Una vía con ramales o con partes separadas tiene ejes secundarios (#904, ADR 0160): sus
tramos se calculan sobre el eje más cercano de cada pieza (`AxisSetProjector`).

Lee el informe INTERNO de discrepancias (las zonas completas; nunca se publica) y, solo si
algún indicio publicable tiene por sujeto una vía pecuaria, las capas de vías pecuarias del
ámbito (el elemento COMPLETO de la IDEM de cada pieza da el eje). Escribe un informe interno
propio. No toca el informe de discrepancias. Sin LLM; la aplicación no conoce los errores de
la caché cruda (lección de #127): el composition root los traduce a
`LivestockTrailCacheUnavailableError`.
"""

import unicodedata

from parcel_intel.domain.discrepancy_report import DiscrepancyRecord
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import (
    AxisSetProjector,
    IndicioStretches,
    MunicipalIndicioStretchReport,
    MunicipalityRings,
    NoAxisReason,
    compute_stretches,
    without_axis,
)
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE, LivestockTrail
from parcel_intel.domain.livestock_trail_route import build_routes, mean_width_m, route_id
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
    livestock_trail_piece_ids,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_discrepancy import LIVESTOCK_TRAIL_SOURCE, is_publishable_indicio
from parcel_intel.domain.strip_axis import (
    AXIS_DENSIFY_STEP_M,
    AxisFailure,
    Segment,
    StripAxis,
    strip_axis,
)
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    DiscrepancyReportUnavailableError,
    InternalReportRequiredError,
    LayerMismatchError,
    StripSkeletonUnavailableError,
)
from parcel_intel.ports.indicio_stretch_sink import IndicioStretchSink
from parcel_intel.ports.strip_skeleton import StripSkeletonPort
from parcel_intel.ports.width_signal import MunicipalLivestockTrailLayerPort


class _ElementAxis:
    def __init__(self, axis: StripAxis | AxisFailure, mean_width: float) -> None:
        self.axis = axis
        self.mean_width = mean_width
        self.projector = AxisSetProjector(axis) if isinstance(axis, StripAxis) else None


class ComputeIndicioStretchesUseCase:
    def __init__(
        self,
        reports: DiscrepancyReportSource,
        layers: MunicipalLivestockTrailLayerPort,
        skeleton: StripSkeletonPort,
        sink: IndicioStretchSink,
        scope: tuple[str, ...],
    ) -> None:
        self._reports = reports
        self._layers = layers
        self._skeleton = skeleton
        self._sink = sink
        self._scope = scope
        self._layer_cache: dict[str, MunicipalLivestockTrailLayer] = {}
        self._route_municipalities: dict[str, tuple[str, ...]] | None = None
        self._axes: dict[str, _ElementAxis] = {}

    def _layer(self, code: str) -> MunicipalLivestockTrailLayer:
        if code not in self._layer_cache:
            self._layer_cache[code] = self._layers.get_layer(code)
        return self._layer_cache[code]

    def _municipalities_by_code(self) -> dict[str, tuple[str, ...]]:
        if self._route_municipalities is None:
            routes = build_routes([self._layer(code) for code in self._scope])
            self._route_municipalities = {r.trail_code: r.municipalities for r in routes.routes}
        return self._route_municipalities

    def _element_axis(self, source: LivestockTrail) -> _ElementAxis:
        code = source.trail_code
        if code not in self._axes:
            parts: list[tuple[tuple[tuple[float, float], ...], tuple[Segment, ...] | None]] = []
            for ring in source.geometry.rings:
                try:
                    parts.append((ring, self._skeleton.skeleton(ring, AXIS_DENSIFY_STEP_M)))
                except StripSkeletonUnavailableError:
                    parts.append((ring, None))
            axis = strip_axis(route_id(code), source.length_m, parts)
            self._axes[code] = _ElementAxis(axis, mean_width_m(source.geometry))
        return self._axes[code]

    def execute(self, municipality_code: str) -> MunicipalIndicioStretchReport | None:
        """`None` si no hay informe de discrepancias (no escribe). Un informe publicable
        (redactado) lanza `InternalReportRequiredError`; un `trail_id` de vía pecuaria que la
        caché no da, `LayerMismatchError`. Sin indicios sobre vías pecuarias no lee ninguna
        capa y escribe igual."""
        try:
            report = self._reports.get_report(municipality_code)
        except DiscrepancyReportUnavailableError:
            return None
        if report.redacted:
            raise InternalReportRequiredError(municipality_code)
        records = [r for r in report.records if is_publishable_indicio(r.discrepancy)]

        pieces_by_id: dict[str, ClippedLivestockTrail] = {}
        municipalities: dict[str, tuple[str, ...]] = {}
        rings: MunicipalityRings | None = None
        if any(r.discrepancy.subject.source.kind == LIVESTOCK_TRAIL_SOURCE for r in records):
            layer = self._layer(municipality_code)
            pieces_by_id = dict(
                zip(livestock_trail_piece_ids(layer.trails), layer.trails, strict=True)
            )
            municipalities = self._municipalities_by_code()
            rings = MunicipalityRings(layer.municipality.geometry.rings)

        indicios: list[IndicioStretches] = []
        used: dict[str, _ElementAxis] = {}
        provenance: set[Provenance] = set()
        for record in records:
            indicios.append(
                self._indicio(
                    record, municipality_code, pieces_by_id, municipalities, rings, used, provenance
                )
            )

        result = MunicipalIndicioStretchReport(
            municipality_code=municipality_code,
            discrepancy_criterion_id=report.criterion_id,
            indicios=tuple(indicios),
            axes=tuple(used[key].axis for key in sorted(used)),
            livestock_provenance=tuple(
                sorted(provenance, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or ""))
            ),
        )
        self._sink.write(result)
        return result

    def _indicio(
        self,
        record: DiscrepancyRecord,
        municipality_code: str,
        pieces_by_id: dict[str, ClippedLivestockTrail],
        municipalities: dict[str, tuple[str, ...]],
        rings: MunicipalityRings | None,
        used: dict[str, _ElementAxis],
        provenance: set[Provenance],
    ) -> IndicioStretches:
        discrepancy = record.discrepancy
        pieces = indicio_pieces(discrepancy.zone)
        kind = discrepancy.kind
        counterpart = discrepancy.counterpart_source.kind
        if discrepancy.subject.source.kind != LIVESTOCK_TRAIL_SOURCE:
            return without_axis(
                record.record_id, kind, counterpart, pieces, None, "sin_eje_via_no_pecuaria", None
            )
        piece = pieces_by_id.get(discrepancy.subject.trail_id)
        if piece is None or rings is None:
            raise LayerMismatchError(municipality_code)
        source = piece.source
        route = route_id(source.trail_code)
        trail_type = unicodedata.normalize("NFC", source.trail_type.strip())
        role = LIVESTOCK_TRAIL_TYPE_ROLE.get(trail_type)
        if role is None:
            return without_axis(
                record.record_id, kind, counterpart, pieces, route, "sin_eje_tipo_desconocido", None
            )
        if role == "anejo":
            return without_axis(
                record.record_id, kind, counterpart, pieces, route, "sin_eje_anejo", None
            )
        element = self._element_axis(source)
        used[route] = element
        provenance.add(source.provenance)
        axis = element.axis
        if isinstance(axis, AxisFailure):
            reason: NoAxisReason = (
                "sin_eje_sin_geometria"
                if axis.detail == "sin_geometria"
                else "sin_eje_no_ordenable"
            )
            return without_axis(
                record.record_id, kind, counterpart, pieces, route, reason, axis.detail
            )
        return compute_stretches(
            record.record_id,
            kind,
            counterpart,
            pieces,
            axis,
            element.mean_width,
            municipality_code,
            municipalities.get(source.trail_code, ()),
            rings,
            projector=element.projector,
        )
