"""Caso de uso: publicar los tramos a verificar aprobados de uno o varios municipios
(historia #170, ADR 0048).

Lee primero el informe de medición de `medir-candidatos` (#111): sin informe utilizable
no se mira ningún municipio. Por municipio, reconcilia candidatos (#128) y revisiones
(#168) y deja solo los aprobados vigentes con su ficha (`build_candidate_layer`) y sus
imágenes de comparación del manifiesto de `imagenes-comparacion` (#172, ADR 0049) y su
tabla de convergencia de fuentes (#315, ADR 0057). Todo o nada: si un municipio falla, no
se llama al sink y no se escribe nada.

Orden (CA12 de #315): primero las comprobaciones de #170 y #172, con sus mensajes de
siempre; solo si pasan se leen las capas derivadas y `curated/historico/` para la tabla.

Los mensajes nunca incluyen `trail_id` ni `review_note`; los `candidate_id` sí, porque ya
son públicos en `revision.json`.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from parcel_intel.application.build_convergence_tables import BuildConvergenceTablesUseCase
from parcel_intel.domain.cadastre_codes import (
    CadastreCodeStatus,
    CadastreMunicipalityNotFoundError,
    cadastre_municipality,
)
from parcel_intel.domain.candidate_review import (
    CandidateReviewSet,
    CandidateReviewState,
    InvalidCandidateReviewError,
    StaleCandidateApprovalError,
    reconcile,
)
from parcel_intel.domain.convergence import (
    ConvergenceNotComputableError,
    ConvergenceTable,
    InvalidConvergenceRowError,
    InvalidConvergenceStretchError,
    InvalidConvergenceTableError,
    stretch_from_candidate,
)
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.disappearance import (
    InvalidYearObservationError,
    StaleYearObservationError,
)
from parcel_intel.domain.public_candidate_card import MissingCatastroDateError
from parcel_intel.domain.publication import NotRedistributableError
from parcel_intel.domain.published_candidate import (
    CANDIDATE_PUBLISHABLE_MUNICIPALITIES,
    NO_APPROVED_CANDIDATES_REASON,
    CandidateConvergenceMissingError,
    CandidateLayerBuild,
    CandidateLayerPublication,
    CandidatesNotPublishableError,
    MeasurementNotUsableError,
    MeasurementReport,
    build_candidate_layer,
    check_approved_publishable,
    summarize_measurement,
)
from parcel_intel.domain.published_comparison import ComparisonManifestNotUsableError
from parcel_intel.domain.published_convergence import ConvergenceNotPublishableError
from parcel_intel.domain.published_layers import PublishedFile
from parcel_intel.domain.review_transfer import transfer_problem
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.comparison_manifest_source import ComparisonManifestSource
from parcel_intel.ports.comparison_series import ComparisonSeriesSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    FieldCheckFileError,
    HistoricCoverageError,
    MeasurementReportUnavailableError,
    TrailLayerFileError,
    YearObservationFileError,
)
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.measurement_report_source import MeasurementReportSource
from parcel_intel.ports.published_candidate_sink import PublishedCandidateSink
from parcel_intel.ports.year_observation_source import YearObservationSource


@dataclass(frozen=True)
class CandidatePublicationFailure:
    municipality_code: str
    reason: str
    no_approved: bool = False  # el único motivo es que no hay ningún tramo aprobado (#831)


@dataclass(frozen=True)
class CandidateReviewCounts:
    """Recuentos de revisión de un municipio (#244). Solo números: ni tramos ni personas."""

    municipality_code: str
    simple: int  # aprobados por modalidad
    double: int
    tiebreak: int
    proposed: int
    pending_second: int
    disputed: int
    rejected: int


@dataclass(frozen=True)
class CandidatePublicationResult:
    published: tuple[PublishedFile, ...]  # () si hay cualquier fallo
    failures: tuple[CandidatePublicationFailure, ...]
    measurement_error: str | None  # si no hay informe utilizable, no se mira ningún municipio
    counts: tuple[tuple[str, int, int, int], ...]  # (ine, aprobados, propuestos, rechazados)
    measurement_texts: tuple[str, ...] = ()  # el resumen publicado (igual en todos)
    with_interval: tuple[tuple[str, int], ...] = ()  # (ine, tramos publicados con intervalo)
    review_counts: tuple[CandidateReviewCounts, ...] = ()  # por municipio (#244)
    # (ine, ((motivo, n), ...)): candidatos aprobados que ya no existen y el traslado dejó en
    # `sin_traslado` (ADR 0148 §4); solo motivos y números, nunca ids.
    listed_orphans: tuple[tuple[str, tuple[tuple[str, int], ...]], ...] = ()


class _MunicipalityFailed(Exception):
    def __init__(self, reason: str, no_approved: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.no_approved = no_approved


def _pairs(pairs: Sequence[tuple[str, str]]) -> str:
    return ", ".join(f"{candidate_id} {vintage}" for candidate_id, vintage in pairs) or "ninguna"


def _review_counts(build: CandidateLayerBuild) -> CandidateReviewCounts:
    simple, double, tiebreak = build.count_by_mode()
    return CandidateReviewCounts(
        municipality_code=build.publication.municipality_code,
        simple=simple,
        double=double,
        tiebreak=tiebreak,
        proposed=build.proposed,
        pending_second=build.pending_second,
        disputed=build.disputed,
        rejected=build.rejected,
    )


_VERIFIED_CODES = ", ".join(sorted(CANDIDATE_PUBLISHABLE_MUNICIPALITIES))


def _unverified_suffix(code: str) -> str:
    """Historia #511: si el municipio está en la tabla de códigos de Catastro sin verificar,
    lo dice (`pendiente_local` o `desconocido`)."""
    try:
        entry = cadastre_municipality(code)
    except CadastreMunicipalityNotFoundError:
        return ""
    if entry.status is CadastreCodeStatus.VERIFIED:
        return ""
    return f"; el código de Catastro de este municipio está sin verificar ({entry.status.value})"


_TABLE = "tabla de convergencia"
_INVALID_ROW = "fila no válida"


class PublishCandidatesUseCase:
    def __init__(
        self,
        measurement: MeasurementReportSource,
        candidates: CutCandidateSource,
        reviews: CandidateReviewSource,
        comparisons: ComparisonManifestSource,
        sink: PublishedCandidateSink,
        convergence: BuildConvergenceTablesUseCase,
        series: ComparisonSeriesSource,
        observations: YearObservationSource | None = None,
        field_checks: FieldCheckSource | None = None,
    ) -> None:
        self._measurement = measurement
        self._observations = observations
        # Solo para validar los traslados (#847, ADR 0148): un origen con una comprobación de
        # campo y sin revisión es válido.
        self._field_checks = field_checks
        self._convergence = convergence
        self._candidates = candidates
        self._reviews = reviews
        self._comparisons = comparisons
        self._series = series
        self._sink = sink
        self._listed: dict[str, tuple[tuple[str, int], ...]] = {}

    def execute(self, municipality_codes: Sequence[str]) -> CandidatePublicationResult:
        try:
            measurement = self._measurement.get_measurement()
        except MeasurementReportUnavailableError as error:
            return CandidatePublicationResult(
                published=(), failures=(), measurement_error=str(error), counts=()
            )
        self._listed = {}
        builds: list[CandidateLayerBuild] = []
        failures: list[CandidatePublicationFailure] = []
        for code in municipality_codes:
            try:
                builds.append(self._build(code, measurement))
            except _MunicipalityFailed as error:
                failures.append(CandidatePublicationFailure(code, error.reason, error.no_approved))
        counts = tuple(
            (b.publication.municipality_code, b.approved, b.proposed, b.rejected) for b in builds
        )
        review_counts = tuple(_review_counts(b) for b in builds)
        listed = tuple(
            (code, self._listed[code]) for code in municipality_codes if self._listed.get(code)
        )
        if failures:
            return CandidatePublicationResult(
                published=(),
                failures=tuple(failures),
                measurement_error=None,
                counts=counts,
                review_counts=review_counts,
                listed_orphans=listed,
            )
        publications: list[CandidateLayerPublication] = [b.publication for b in builds]
        published = self._sink.publish(publications) if publications else ()
        texts = publications[0].measurement.texts if publications else ()
        return CandidatePublicationResult(
            published=published,
            failures=(),
            measurement_error=None,
            counts=counts,
            review_counts=review_counts,
            listed_orphans=listed,
            measurement_texts=texts,
            with_interval=tuple(
                (
                    p.municipality_code,
                    sum(1 for item in p.content.items if item.disappearance is not None),
                )
                for p in publications
            ),
        )

    def _build(self, code: str, measurement: MeasurementReport) -> CandidateLayerBuild:
        name = CANDIDATE_PUBLISHABLE_MUNICIPALITIES.get(code)
        if name is None:
            raise _MunicipalityFailed(
                "solo se publican candidatos de municipios con código de Catastro "
                f"verificado ({_VERIFIED_CODES}){_unverified_suffix(code)}"
            )
        try:
            report = self._candidates.get_report(code)
            if report is None:
                raise _MunicipalityFailed("sin fichero de candidatos; ejecuta candidatos-corte")
            if report.municipality_code != code:
                raise _MunicipalityFailed(
                    f"el fichero de candidatos es del municipio {report.municipality_code}"
                )
            manifest = self._comparisons.get_manifest(code)
            if manifest is None:
                raise _MunicipalityFailed(
                    "sin manifiesto de imágenes de comparación; ejecuta imagenes-comparacion"
                )
            series = self._series.get_series(code)
            if series is None:
                raise _MunicipalityFailed(
                    "sin manifiesto de la serie de vuelos; ejecuta imagenes-serie"
                )
            summary = summarize_measurement(measurement, report.method)
            review_set = self._reviews.reviews(code)
            self._check_transfers(code, report, review_set)
            state = reconcile(report, review_set)
            by_reason = Counter(
                reason
                for _, reason in dict.fromkeys(
                    (r.candidate_id, reason) for r, reason in state.listed_orphans()
                )
            )
            self._listed[code] = tuple(sorted(by_reason.items()))
            # Lo de #170 y #172 primero, sin leer capas ni curated/historico (CA12 de #315).
            check_approved_publishable(state, manifest, series)
            tables, failures = self._tables(code, state)
            observations = self._observations.observations(code) if self._observations else ()
            return build_candidate_layer(
                state, summary, name, manifest, tables, failures, observations, series
            )
        except (
            CutCandidateFileError,
            CandidateReviewFileError,
            ComparisonManifestFileError,
        ) as error:
            raise _MunicipalityFailed(str(error)) from error
        except FieldCheckFileError as error:
            raise _MunicipalityFailed(error.detail) from error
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
        except ComparisonManifestNotUsableError as error:
            raise _MunicipalityFailed(
                f"manifiesto de imágenes no utilizable: {error.reason}"
            ) from error
        except InvalidCandidateReviewError as error:
            raise _MunicipalityFailed(f"revisión no válida: {error}") from error
        except MeasurementNotUsableError as error:
            raise _MunicipalityFailed(
                f"informe de medición no utilizable: {error.reason}"
            ) from error
        except StaleCandidateApprovalError as error:
            raise _MunicipalityFailed(
                "revisiones no vigentes; caducadas: "
                f"{', '.join(error.stale_ids) or 'ninguna'}; huérfanas: "
                f"{', '.join(error.orphan_ids) or 'ninguna'}; "
                f"corrígelas en curated/candidatos/{code}/revision.json"
            ) from error
        except CandidatesNotPublishableError as error:
            raise _MunicipalityFailed(
                f"no publicable: {error.reason}",
                no_approved=error.reason == NO_APPROVED_CANDIDATES_REASON,
            ) from error
        except MissingCatastroDateError as error:
            raise _MunicipalityFailed(f"no publicable: {error}") from error
        except NotRedistributableError as error:
            provenance = error.provenance
            raise _MunicipalityFailed(
                f"no redistribuible: procedencia '{provenance.source}' marcada "
                f"'{provenance.redistribution.value}'"
            ) from error
        except CandidateConvergenceMissingError as error:
            raise _MunicipalityFailed(
                f"el candidato {error.candidate_id}: {_TABLE}: {error.reason}"
            ) from error
        except (ConvergenceNotPublishableError, ConvergenceNotComputableError) as error:
            raise _MunicipalityFailed(f"{_TABLE}: {error.reason}") from error
        except (InvalidConvergenceRowError, InvalidConvergenceTableError) as error:
            raise _MunicipalityFailed(f"{_TABLE}: {_INVALID_ROW}") from error

    def _check_transfers(
        self, code: str, report: MunicipalCutCandidateReport, review_set: CandidateReviewSet
    ) -> None:
        """Traslados de candidatos válidos ante el fichero que se publica (#847, CA6)."""
        transfers = tuple(t for t in review_set.transfers if t.collection == "candidatos")
        if not transfers:
            return
        origins = {r.candidate_id for r in review_set.reviews if r.status != "proposed"}
        listed = {n.origin_id for n in review_set.no_transfers if n.collection == "candidatos"}
        if self._field_checks is not None:
            checks = self._field_checks.checks(code)
            origins |= {c.element_id for c in checks.checks if c.collection == "candidatos"}
            listed |= {n.origin_id for n in checks.no_transfers if n.collection == "candidatos"}
        present: dict[str, str | None] = {c.candidate_id: None for c in report.candidates}
        problem = transfer_problem(transfers, present, origins, listed)
        if problem is not None:
            raise _MunicipalityFailed(problem)

    def _tables(
        self, code: str, state: CandidateReviewState
    ) -> tuple[dict[str, ConvergenceTable], dict[str, str]]:
        """Tablas y motivos fijos por `candidate_id`, sin lanzar todavía por un aprobado sin
        tabla (lo decide `build_candidate_layer`, después de sus comprobaciones)."""
        try:
            stretches = [stretch_from_candidate(c) for c in state.approved()]
            result = self._convergence.execute(code, stretches)
        except InvalidConvergenceStretchError as error:
            raise _MunicipalityFailed(f"{_TABLE}: tramo no válido") from error
        except TrailLayerFileError as error:
            # Motivo fijo: ni la ruta ni el mensaje de pydantic (CA13 de #315).
            raise _MunicipalityFailed(
                f"{_TABLE}: capa {error.source} no válida; regenera las capas derivadas"
            ) from error
        except HistoricCoverageError as error:
            raise _MunicipalityFailed(
                f"{_TABLE}: cobertura histórica: la unidad {error.unit_id} no es utilizable: "
                f"{error.reason}"
            ) from error
        tables = {r.stretch_id: r.table for r in result.results if r.table is not None}
        failures = {r.stretch_id: r.failure for r in result.results if r.failure is not None}
        return tables, failures
