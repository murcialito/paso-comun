"""Caso de uso: paquetes de evidencia por candidato para el backoffice (historia #393, ADR 0080).

Compone, por municipio y candidato, lo que ya calculan otras historias: candidatos (#128),
discrepancias del informe INTERNO (#94), capas derivadas recortadas a una ventana (#36, #27,
#183), anchura legal (#283), imágenes de comparación (#122, #172), medición (#111),
convergencia (#240, #315), parcelas en la franja (#467, #468), prioridad de red (#212),
intervalo de desaparición (#252, #253) y conexiones (#292). Sin red, sin LLM y sin reloj: nada
depende de la fecha del día.

Revisión ciega (CA7): no recibe ningún port de revisiones; nunca lee `revision.json`,
`revisiones/`, `revisoras.json` ni `inventario.json`.

Una fuente ausente se declara «sin datos» con un motivo fijo; un fichero roto hace fallar el
municipio, que no frena el lote. Todo o nada por municipio: el sink escribe o no escribe nada.
Ningún motivo lleva `trail_id`, notas ni valores leídos.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.application.associate_legal_widths import (
    REASON_NO_LAYER,
    REASON_OUT_OF_SCOPE,
    AssociateLegalWidthsUseCase,
    MunicipalLegalWidthFailure,
)
from parcel_intel.application.build_convergence_tables import (
    NO_MANIFEST,
    BuildConvergenceTablesUseCase,
    StretchConvergence,
)
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.application.list_candidate_reviews import (
    NO_PRIORITY_FILE,
    NOT_IN_PRIORITY_REPORT,
)
from parcel_intel.application.read_strip_parcel_sources import (
    ReadStripParcelSourcesUseCase,
    StripParcelSourcesError,
)
from parcel_intel.domain.comparison_image import ComparisonManifest
from parcel_intel.domain.convergence import (
    ConvergenceNotComputableError,
    InvalidConvergenceRowError,
    InvalidConvergenceStretchError,
    InvalidConvergenceTableError,
    stretch_from_candidate,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.disappearance import (
    DisappearanceInterval,
    InvalidYearObservationError,
    MunicipalObservationState,
    PublishedDisappearance,
    StaleYearObservationError,
    build_published_disappearance,
    check_observations_current,
    reconcile_candidate_observations,
)
from parcel_intel.domain.discrepancy import describe
from parcel_intel.domain.discrepancy_criterion import SOURCE_LABEL
from parcel_intel.domain.discrepancy_policy import REDISTRIBUTABLE_SOURCES
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport, TrailLayer
from parcel_intel.domain.dossier_inventory import InventoryConnection
from parcel_intel.domain.evidence_package import (
    DISCREPANCIES_DO_NOT_MATCH,
    MEASUREMENT_NOT_USABLE,
    NO_DISCREPANCY_REPORT,
    NO_LAYER,
    NO_LEGAL_WIDTH_LAYER,
    NO_LEGAL_WIDTH_ORDER,
    NO_LIVESTOCK_PIECES,
    NO_MEASUREMENT,
    NO_OBSERVATIONS,
    NO_PUBLISHED_LAYERS,
    PACKAGE_LAYER_KEYS,
    PACKAGE_LAYER_SOURCE,
    ZONE_OMITTED,
    EvidencePackage,
    MunicipalEvidencePackages,
    NoData,
    PackageDiscrepancy,
    PackageLayer,
    PackageLayerElement,
    PackageLayerKey,
    PackageLegalWidth,
    PackageStripParcels,
    build_evidence_index,
    build_evidence_package,
    disappearance_no_data,
    package_provenance,
    package_strip_parcels,
    package_window,
    window_geometry,
)
from parcel_intel.domain.geometry import (
    BBox,
    Geometry,
    LineGeometry,
    MultiLineGeometry,
    TrailShape,
    shape_bbox,
)
from parcel_intel.domain.inventory_connections import ConnectionsError
from parcel_intel.domain.legal_width import MunicipalLegalWidthReport, describe_legal_width
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.network_priority import MunicipalNetworkPriorityReport, NetworkPriority
from parcel_intel.domain.published_candidate import (
    MeasurementNotUsableError,
    MeasurementReport,
    MeasurementSummary,
    summarize_measurement,
)
from parcel_intel.domain.published_comparison import (
    ComparisonManifestNotUsableError,
    ComparisonNotPublishableError,
    PublishedComparison,
    build_published_comparison,
    check_comparison_manifest,
)
from parcel_intel.domain.published_convergence import (
    ConvergenceNotPublishableError,
    PublishedConvergence,
    publish_convergence,
)
from parcel_intel.domain.strip_parcel_sources import (
    TramoStripSources,
    discrepancy_livestock_piece_ids,
)
from parcel_intel.domain.trail import Trail
from parcel_intel.ports.comparison_manifest_source import ComparisonManifestSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    ClippedGeometryHasHolesError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    DiscrepancyReportUnavailableError,
    EvidencePackageRejectedError,
    EvidencePackageWriteError,
    HistoricCoverageError,
    MeasurementReportUnavailableError,
    NetworkPriorityFileError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
    YearObservationFileError,
)
from parcel_intel.ports.evidence_package_sink import EvidencePackageSink, WrittenPackages
from parcel_intel.ports.line_clipping import LineClippingPort
from parcel_intel.ports.measurement_report_source import MeasurementReportSource
from parcel_intel.ports.network_priority_source import NetworkPrioritySource
from parcel_intel.ports.polygon_clipping import PolygonClippingPort
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort
from parcel_intel.ports.year_observation_source import YearObservationSource

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

EvidenceOutcome = Literal["escrito", "sin_candidatos", "fallo"]

_TABLE = "tabla de convergencia"
_LAYER_DIRECTORY: Mapping[PackageLayerKey, str] = {
    "vias_pecuarias": "vias_pecuarias",
    "camino_actual": "camino_actual",
    "camino_asfaltado": "camino_asfaltado",
}


@dataclass(frozen=True)
class MunicipalEvidenceResult:
    municipality_code: str
    outcome: EvidenceOutcome
    written: WrittenPackages | None = None  # solo "escrito"
    packages: int = 0
    reason: str | None = None  # solo "fallo"; texto fijo, sin valores leídos


class _MunicipalityFailed(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _pairs(pairs: Sequence[tuple[str, str]]) -> str:
    return ", ".join(f"{candidate_id} {vintage}" for candidate_id, vintage in pairs) or "ninguna"


def _bboxes_touch(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


@dataclass(frozen=True)
class _Layers:
    """Las capas del municipio: la del IGN partida en sin asfaltar y asfaltada (ADR 0050)."""

    blocks: Mapping[PackageLayerKey, tuple[tuple[Trail, ...], PackageLayer] | NoData]


class BuildEvidencePackagesUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        discrepancies: DiscrepancyReportSource,
        layers: MunicipalTrailLayerPort,
        line_clipping: LineClippingPort,
        polygon_clipping: PolygonClippingPort,
        comparisons: ComparisonManifestSource,
        measurement: MeasurementReportSource,
        priorities: NetworkPrioritySource,
        observations: YearObservationSource,
        convergence: BuildConvergenceTablesUseCase,
        connections: ComputeInventoryConnectionsUseCase,
        legal_widths: AssociateLegalWidthsUseCase,
        strip_sources: ReadStripParcelSourcesUseCase,
        sink: EvidencePackageSink,
    ) -> None:
        self._candidates = candidates
        self._discrepancies = discrepancies
        self._layers = layers
        self._line_clipping = line_clipping
        self._polygon_clipping = polygon_clipping
        self._comparisons = comparisons
        self._measurement = measurement
        self._priorities = priorities
        self._observations = observations
        self._convergence = convergence
        self._connections = connections
        self._legal_widths = legal_widths
        self._strip_sources = strip_sources
        self._sink = sink

    def execute(
        self,
        municipality_codes: Sequence[str],
        livestock_layers: Sequence[MunicipalLivestockTrailLayer] | None,
    ) -> tuple[MunicipalEvidenceResult, ...]:
        measurement: MeasurementReport | NoData
        try:
            measurement = self._measurement.get_measurement()
        except MeasurementReportUnavailableError as error:
            measurement = NoData(NO_MEASUREMENT.format(detalle=error.detail))
        return tuple(self._one(code, measurement, livestock_layers) for code in municipality_codes)

    def _one(
        self,
        code: str,
        measurement: MeasurementReport | NoData,
        livestock_layers: Sequence[MunicipalLivestockTrailLayer] | None,
    ) -> MunicipalEvidenceResult:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalEvidenceResult(
                code, "fallo", reason="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            report = self._candidates.get_report(code)
        except CutCandidateFileError as error:
            return MunicipalEvidenceResult(code, "fallo", reason=str(error))
        if report is None:
            return MunicipalEvidenceResult(code, "sin_candidatos")
        try:
            packages = self._build(code, report, measurement, livestock_layers)
            written = self._sink.write(packages)
        except _MunicipalityFailed as error:
            return MunicipalEvidenceResult(code, "fallo", reason=error.reason)
        except EvidencePackageRejectedError as error:
            return MunicipalEvidenceResult(
                code, "fallo", reason="; ".join(error.problems[:20]) or "paquetes rechazados"
            )
        except EvidencePackageWriteError as error:
            return MunicipalEvidenceResult(code, "fallo", reason=error.detail)
        return MunicipalEvidenceResult(
            code, "escrito", written=written, packages=len(packages.packages)
        )

    # --- Lecturas por municipio -----------------------------------------------------------

    def _build(
        self,
        code: str,
        report: MunicipalCutCandidateReport,
        measurement: MeasurementReport | NoData,
        livestock_layers: Sequence[MunicipalLivestockTrailLayer] | None,
    ) -> MunicipalEvidencePackages:
        if report.municipality_code != code:
            raise _MunicipalityFailed(
                f"el fichero de candidatos es del municipio {report.municipality_code}"
            )
        discrepancies = self._discrepancy_report(code)
        layers = self._load_layers(code)
        legal = self._legal_widths_report(code, layers, livestock_layers)
        manifest = self._manifest(code)
        priorities = self._priority_by_candidate(code, report)
        observations = self._observation_state(code, report, manifest)
        summary = self._measurement_summary(measurement, report)
        convergence = self._convergence_by_candidate(code, report)
        strip_parcels = self._strip_parcels_by_candidate(code, report, discrepancies)

        packages: list[EvidencePackage] = []
        for candidate in sorted(report.candidates, key=lambda c: c.candidate_id):
            packages.append(
                build_evidence_package(
                    candidate,
                    discrepancies=self._candidate_discrepancies(candidate, discrepancies),
                    layers=self._clipped_layers(candidate, layers, legal),
                    images=self._images(candidate, manifest),
                    measurement=summary,
                    convergence=convergence[candidate.candidate_id],
                    strip_parcels=strip_parcels[candidate.candidate_id],
                    priority=priorities[candidate.candidate_id],
                    disappearance=self._disappearance(candidate, observations),
                    connections=self._candidate_connections(code, candidate),
                )
            )
        return MunicipalEvidencePackages(
            municipality_code=code,
            method=report.method,
            packages=tuple(packages),
            index=build_evidence_index(packages, priorities),
        )

    def _discrepancy_report(self, code: str) -> MunicipalDiscrepancyReport | NoData:
        try:
            discrepancies = self._discrepancies.get_report(code)
        except DiscrepancyReportUnavailableError:
            return NoData(NO_DISCREPANCY_REPORT)
        if discrepancies.redacted:
            raise _MunicipalityFailed(
                "el informe de discrepancias es la versión publicable; pasa el interno"
            )
        return discrepancies

    def _layer(self, source_key: PackageLayerKey, code: str) -> TrailLayer | NoData:
        try:
            return self._layers.get_layer(PACKAGE_LAYER_SOURCE[source_key], code)
        except TrailLayerUnavailableError:
            return NoData(NO_LAYER.format(fuente=_LAYER_DIRECTORY[source_key]))
        except TrailLayerFileError as error:
            raise _MunicipalityFailed(
                f"capa {error.source} no válida; regenera las capas derivadas"
            ) from error

    def _load_layers(self, code: str) -> _Layers:
        blocks: dict[PackageLayerKey, tuple[tuple[Trail, ...], PackageLayer] | NoData] = {}
        livestock = self._layer("vias_pecuarias", code)
        if isinstance(livestock, NoData):
            blocks["vias_pecuarias"] = livestock
        else:
            blocks["vias_pecuarias"] = (
                livestock.trails,
                PackageLayer(
                    "via_pecuaria_oficial", False, (), package_provenance(livestock.provenance)
                ),
            )
        network = self._layer("camino_actual", code)
        if isinstance(network, NoData):
            blocks["camino_actual"] = network
            blocks["camino_asfaltado"] = NoData(NO_LAYER.format(fuente="camino_asfaltado"))
        else:
            unpaved = tuple(t for t in network.trails if not t.counterpart_only)
            paved = tuple(t for t in network.trails if t.counterpart_only)
            paved_provenance = paved[0].provenance if paved else network.provenance
            blocks["camino_actual"] = (
                unpaved,
                PackageLayer(
                    "ign_red_transporte", False, (), package_provenance(network.provenance)
                ),
            )
            blocks["camino_asfaltado"] = (
                paved,
                PackageLayer("ign_red_transporte", True, (), package_provenance(paved_provenance)),
            )
        return _Layers(blocks)

    def _legal_widths_report(
        self,
        code: str,
        layers: _Layers,
        livestock_layers: Sequence[MunicipalLivestockTrailLayer] | None,
    ) -> MunicipalLegalWidthReport | NoData:
        if isinstance(layers.blocks["vias_pecuarias"], NoData) or livestock_layers is None:
            return NoData(NO_LEGAL_WIDTH_LAYER)
        result = self._legal_widths.execute(livestock_layers, [code])[0]
        if isinstance(result, MunicipalLegalWidthFailure):
            if result.reason in (REASON_NO_LAYER, REASON_OUT_OF_SCOPE):
                return NoData(NO_LEGAL_WIDTH_LAYER)
            raise _MunicipalityFailed(f"anchura legal: {result.reason}")
        if not result.has_catalog:
            return NoData(NO_LEGAL_WIDTH_ORDER)
        return result

    def _manifest(self, code: str) -> ComparisonManifest | None:
        try:
            manifest = self._comparisons.get_manifest(code)
            if manifest is not None:
                check_comparison_manifest(manifest, code)
        except ComparisonManifestFileError as error:
            raise _MunicipalityFailed(str(error)) from error
        except ComparisonManifestNotUsableError as error:
            raise _MunicipalityFailed(
                f"manifiesto de imágenes no utilizable: {error.reason}"
            ) from error
        return manifest

    def _priority_by_candidate(
        self, code: str, report: MunicipalCutCandidateReport
    ) -> dict[str, NetworkPriority | NoData]:
        try:
            priority_report: MunicipalNetworkPriorityReport | None = self._priorities.get_report(
                code
            )
        except NetworkPriorityFileError as error:
            raise _MunicipalityFailed(str(error)) from error
        by_id = (
            {p.candidate_id: p for p in priority_report.priorities}
            if priority_report is not None
            else {}
        )
        priorities: dict[str, NetworkPriority | NoData] = {}
        for candidate in report.candidates:
            found = by_id.get(candidate.candidate_id)
            if priority_report is None:
                priorities[candidate.candidate_id] = NoData(NO_PRIORITY_FILE)
            elif priority_report.status == "sin_datos":
                priorities[candidate.candidate_id] = NoData(
                    priority_report.reason or NO_PRIORITY_FILE
                )
            elif found is None:
                priorities[candidate.candidate_id] = NoData(NOT_IN_PRIORITY_REPORT)
            elif found.status == "sin_datos":
                priorities[candidate.candidate_id] = NoData(found.reason or NOT_IN_PRIORITY_REPORT)
            else:
                priorities[candidate.candidate_id] = found
        return priorities

    def _observation_state(
        self,
        code: str,
        report: MunicipalCutCandidateReport,
        manifest: ComparisonManifest | None,
    ) -> MunicipalObservationState | None:
        if manifest is None:
            return None
        try:
            observations = self._observations.observations(code)
            state = reconcile_candidate_observations(
                code, report.candidates, manifest, observations
            )
            check_observations_current(state)
        except YearObservationFileError as error:
            raise _MunicipalityFailed(
                f"{error}; corrígelo en curated/candidatos/{code}/observaciones.json"
            ) from error
        except InvalidYearObservationError as error:
            raise _MunicipalityFailed(
                f"observación no válida: {error}; "
                f"corrígela en curated/candidatos/{code}/observaciones.json"
            ) from error
        except StaleYearObservationError as error:
            raise _MunicipalityFailed(
                "observaciones por vuelo no vigentes; caducadas: "
                f"{_pairs(error.stale)}; huérfanas: {_pairs(error.orphans)}; "
                f"corrígelas en curated/candidatos/{code}/observaciones.json"
            ) from error
        return state

    @staticmethod
    def _measurement_summary(
        measurement: MeasurementReport | NoData, report: MunicipalCutCandidateReport
    ) -> MeasurementSummary | NoData:
        if isinstance(measurement, NoData):
            return measurement
        try:
            return summarize_measurement(measurement, report.method)
        except MeasurementNotUsableError as error:
            return NoData(MEASUREMENT_NOT_USABLE.format(motivo=error.reason))

    def _convergence_by_candidate(
        self, code: str, report: MunicipalCutCandidateReport
    ) -> dict[str, PublishedConvergence | NoData]:
        try:
            stretches = [stretch_from_candidate(c) for c in report.candidates]
            result = self._convergence.execute(code, stretches)
        except InvalidConvergenceStretchError as error:
            raise _MunicipalityFailed(f"{_TABLE}: tramo no válido") from error
        except TrailLayerFileError as error:
            raise _MunicipalityFailed(
                f"{_TABLE}: capa {error.source} no válida; regenera las capas derivadas"
            ) from error
        except HistoricCoverageError as error:
            raise _MunicipalityFailed(
                f"{_TABLE}: cobertura histórica: la unidad {error.unit_id} no es utilizable: "
                f"{error.reason}"
            ) from error
        except ConvergenceNotComputableError as error:
            raise _MunicipalityFailed(f"{_TABLE}: {error.reason}") from error
        except (InvalidConvergenceRowError, InvalidConvergenceTableError) as error:
            raise _MunicipalityFailed(f"{_TABLE}: fila no válida") from error
        return {r.stretch_id: _published_convergence(r) for r in result.results}

    def _strip_parcels_by_candidate(
        self,
        code: str,
        report: MunicipalCutCandidateReport,
        discrepancies: MunicipalDiscrepancyReport | NoData,
    ) -> dict[str, PackageStripParcels | NoData]:
        """Una sola lectura (#467) con las piezas `via` de los registros base de cada
        candidato. Sin informe o sin los registros base, el mismo motivo que `discrepancias`."""
        if isinstance(discrepancies, NoData):
            return {c.candidate_id: discrepancies for c in report.candidates}
        by_id = {record.record_id: record for record in discrepancies.records}
        out: dict[str, PackageStripParcels | NoData] = {}
        tramos: list[tuple[str, tuple[str, ...]]] = []
        for candidate in report.candidates:
            if any(record_id not in by_id for record_id in candidate.discrepancy_ids):
                out[candidate.candidate_id] = NoData(DISCREPANCIES_DO_NOT_MATCH)
                continue
            tramos.append(
                (
                    candidate.candidate_id,
                    discrepancy_livestock_piece_ids(
                        by_id[record_id].discrepancy for record_id in candidate.discrepancy_ids
                    ),
                )
            )
        try:
            read: dict[str, TramoStripSources] = self._strip_sources.execute(code, tramos)
        except StripParcelSourcesError as error:
            raise _MunicipalityFailed(f"parcelas en la franja: {error.reason}") from error
        for candidate_id, _ in tramos:
            tramo = read.get(candidate_id)
            out[candidate_id] = (
                package_strip_parcels(tramo) if tramo is not None else NoData(NO_LIVESTOCK_PIECES)
            )
        return out

    # --- Por candidato --------------------------------------------------------------------

    @staticmethod
    def _candidate_discrepancies(
        candidate: CutCandidate, report: MunicipalDiscrepancyReport | NoData
    ) -> tuple[PackageDiscrepancy, ...] | NoData:
        if isinstance(report, NoData):
            return report
        by_id = {record.record_id: record for record in report.records}
        if any(record_id not in by_id for record_id in candidate.discrepancy_ids):
            return NoData(DISCREPANCIES_DO_NOT_MATCH)
        found: list[PackageDiscrepancy] = []
        for record_id in candidate.discrepancy_ids:
            record = by_id[record_id]
            discrepancy = record.discrepancy
            redistributable = (
                discrepancy.subject.source.kind in REDISTRIBUTABLE_SOURCES
                and not record.zone_redacted
            )
            other = discrepancy.counterpart_source
            found.append(
                PackageDiscrepancy(
                    kind=discrepancy.kind,
                    description=describe(discrepancy),
                    confidence=discrepancy.confidence,
                    evidence=discrepancy.evidence,
                    counterpart_label=SOURCE_LABEL[other.kind],
                    counterpart_date=other.data_date,
                    zone=discrepancy.zone if redistributable else None,
                    zone_omitted=None if redistributable else ZONE_OMITTED,
                )
            )
        return tuple(found)

    def _clip(self, shape: TrailShape, window: Geometry, window_bbox: BBox) -> TrailShape | None:
        """La forma recortada a la ventana, o None si no la toca."""
        parts = shape.rings if isinstance(shape, Geometry) else shape.lines
        if not any(parts) or not _bboxes_touch(shape_bbox(shape), window_bbox):
            return None
        if isinstance(shape, Geometry):
            try:
                clipped = self._polygon_clipping.clip(shape, window)
            except ClippedGeometryHasHolesError as error:
                raise _MunicipalityFailed(
                    "una vía pecuaria recortada a la ventana de un paquete tiene huecos"
                ) from error
            return clipped if clipped.rings else None
        lines: list[tuple[tuple[float, float], ...]] = []
        for line in shape.lines:
            if len(line) < 2:
                continue
            piece = self._line_clipping.clip(LineGeometry(line, shape.srid), window)
            lines.extend(part for part in piece.lines if len(part) >= 2)
        return MultiLineGeometry(tuple(lines), shape.srid) if lines else None

    def _legal_width(
        self, trail: Trail, legal: MunicipalLegalWidthReport | NoData
    ) -> PackageLegalWidth | NoData:
        if isinstance(legal, NoData):
            return legal
        for match in legal.matches:
            if match.trail_code == trail.identifier:
                text = (
                    describe_legal_width(match.width, match.order)
                    if match.outcome == "casada" and match.width and match.order
                    else None
                )
                if match.outcome == "casada" and text is None:
                    return NoData(NO_LEGAL_WIDTH_ORDER)
                return PackageLegalWidth(
                    outcome=match.outcome,
                    text=text,
                    reason=match.reason if match.outcome == "sin_casar" else None,
                )
        return NoData(NO_LEGAL_WIDTH_ORDER)

    def _clipped_layers(
        self,
        candidate: CutCandidate,
        layers: _Layers,
        legal: MunicipalLegalWidthReport | NoData,
    ) -> dict[PackageLayerKey, PackageLayer | NoData]:
        window_bbox = package_window(candidate.stretch)
        window = window_geometry(window_bbox)
        out: dict[PackageLayerKey, PackageLayer | NoData] = {}
        for key in PACKAGE_LAYER_KEYS:
            block = layers.blocks[key]
            if isinstance(block, NoData):
                out[key] = block
                continue
            trails, empty = block
            elements: list[PackageLayerElement] = []
            ordered = sorted(enumerate(trails), key=lambda item: (item[1].identifier, item[0]))
            for _, trail in ordered:
                clipped = self._clip(trail.geometry, window, window_bbox)
                if clipped is None:
                    continue
                elements.append(
                    PackageLayerElement(
                        role=trail.role,
                        name=trail.name,
                        trail_type=trail.trail_type,
                        shape=clipped,
                        legal_width=(
                            self._legal_width(trail, legal) if key == "vias_pecuarias" else None
                        ),
                    )
                )
            out[key] = PackageLayer(empty.source, empty.paved, tuple(elements), empty.provenance)
        return out

    @staticmethod
    def _images(
        candidate: CutCandidate, manifest: ComparisonManifest | None
    ) -> PublishedComparison | NoData:
        if manifest is None:
            return NoData(NO_MANIFEST)
        try:
            return build_published_comparison(
                candidate.stretch, manifest.stretch(candidate.candidate_id)
            )
        except ComparisonNotPublishableError as error:
            return NoData(error.reason)

    @staticmethod
    def _disappearance(
        candidate: CutCandidate, state: MunicipalObservationState | None
    ) -> PublishedDisappearance | NoData:
        if state is None:
            return NoData(NO_MANIFEST)
        for series in state.candidates:
            if series.candidate_id != candidate.candidate_id:
                continue
            if isinstance(series.result, DisappearanceInterval):
                try:
                    return build_published_disappearance(series.result)
                except ValueError as error:
                    return NoData(str(error))
            return disappearance_no_data(series.result)
        return NoData(NO_OBSERVATIONS)

    def _candidate_connections(
        self, code: str, candidate: CutCandidate
    ) -> tuple[InventoryConnection, ...] | NoData:
        try:
            result = self._connections.execute(code, candidate.stretch.lines)
        except ConnectionsError:
            return NoData(NO_PUBLISHED_LAYERS)
        except PublishedLayerFileError as error:
            raise _MunicipalityFailed(
                "capa publicada no válida (conexiones); vuelve a publicar las capas"
            ) from error
        return result.connections


def _published_convergence(result: StretchConvergence) -> PublishedConvergence | NoData:
    if result.table is None:
        return NoData(result.failure or "sin tabla de convergencia")
    try:
        return publish_convergence(result.table)
    except ConvergenceNotPublishableError as error:
        return NoData(error.reason)
