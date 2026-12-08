"""Derivación de los casos de campo — historia #547, ADR 0125.

Por municipio: lee primero las comprobaciones de campo; sin ninguna no lee nada más (lección de
#655) y el municipio no tiene fichero (lo retira si lo había). Con comprobaciones lee lo
publicado, el informe interno de candidatos y las revisiones de las dos colecciones, las cruza
(`reconcile_indicios`, `candidate_review.reconcile`, `reconcile_field_checks`) y deriva los
casos con `derive_field_cases`. Escribe solo a través del sink; con `check_only` solo compara.
Sin red, LLM ni reloj. Un municipio que falla no frena el lote, y ningún motivo de fallo lleva
valores leídos.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain import candidate_review
from parcel_intel.domain.candidate_review import CandidateReviewState, InvalidCandidateReviewError
from parcel_intel.domain.field_case import (
    FieldCaseDerivation,
    InvalidFieldCaseError,
    derive_field_cases,
    metric_case_geometry,
)
from parcel_intel.domain.field_check import InvalidFieldCheckError, reconcile_field_checks
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    ReviewableIndicio,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_review import InvalidIndicioReviewError, reconcile_indicios
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CutCandidateFileError,
    FieldCaseSinkError,
    FieldCheckFileError,
    IndicioReviewFileError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.field_case_sink import FieldCaseSink
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.metric_projection import MetricProjection
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"
_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

FieldCaseOutcome = Literal[
    "escrito", "retirado", "sin_comprobaciones", "coincide", "difiere", "fallo"
]


@dataclass(frozen=True)
class MunicipalFieldCaseOutcome:
    municipality_code: str
    outcome: FieldCaseOutcome
    derivation: FieldCaseDerivation | None = None  # con comprobaciones y sin fallo
    error: str | None = None  # solo con "fallo"; motivo sin valores

    @property
    def failed(self) -> bool:
        return self.outcome in ("fallo", "difiere")


class _Failure(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class DeriveFieldCasesUseCase:
    def __init__(
        self,
        published: PublishedIndicioSource,
        candidates: CutCandidateSource,
        indicio_reviews: IndicioReviewSource,
        candidate_reviews: CandidateReviewSource,
        checks: FieldCheckSource,
        projection: MetricProjection,
        sink: FieldCaseSink,
    ) -> None:
        self._published = published
        self._candidates = candidates
        self._indicio_reviews = indicio_reviews
        self._candidate_reviews = candidate_reviews
        self._checks = checks
        self._projection = projection
        self._sink = sink

    def execute(
        self, codes: Sequence[str], *, check_only: bool
    ) -> tuple[MunicipalFieldCaseOutcome, ...]:
        return tuple(self._one(code, check_only) for code in codes)

    def _one(self, code: str, check_only: bool) -> MunicipalFieldCaseOutcome:
        if not _MUNICIPALITY_RE.fullmatch(code):
            return MunicipalFieldCaseOutcome(
                code, "fallo", error="el código de municipio no cumple ^[0-9]{5}$"
            )
        try:
            return self._derive(code, check_only)
        except _Failure as failure:
            return MunicipalFieldCaseOutcome(code, "fallo", error=failure.reason)
        except PublishedIndicioFileError as error:
            return MunicipalFieldCaseOutcome(code, "fallo", error=f"{error}; {REPUBLISH_HINT}")
        except (
            FieldCheckFileError,
            CutCandidateFileError,
            CandidateReviewFileError,
            IndicioReviewFileError,
            FieldCaseSinkError,
        ) as error:
            # `detail` nombra el fichero y el campo; nunca la ruta ni el valor.
            return MunicipalFieldCaseOutcome(code, "fallo", error=error.detail)
        except (
            InvalidIndicioError,
            InvalidIndicioReviewError,
            InvalidCandidateReviewError,
            InvalidFieldCheckError,
            InvalidFieldCaseError,
        ) as error:
            return MunicipalFieldCaseOutcome(code, "fallo", error=str(error))

    def _indicios(self, code: str) -> tuple[ReviewableIndicio, ...]:
        file = self._published.read(code)
        if file is None or not file.features:
            return ()
        if file.format != PUBLISHED_FORMAT:
            raise _Failure(
                f"el fichero publicado no está en el formato {PUBLISHED_FORMAT}; {REPUBLISH_HINT}"
            )
        return reviewable_indicios(file)

    def _metric(self, item: ReviewableIndicio) -> MultiLineGeometry | None:
        lines: list[tuple[tuple[float, float], ...]] = []
        for raw in item.lines:
            assert isinstance(raw, list | tuple)
            points = tuple((float(p[0]), float(p[1])) for p in raw)
            lines.append(self._projection.to_metric(points))
        return metric_case_geometry(lines)

    def _derive(self, code: str, check_only: bool) -> MunicipalFieldCaseOutcome:
        found = self._checks.checks(code)
        if not found.checks:
            exists = not self._sink.matches(code, None)
            if check_only:
                return MunicipalFieldCaseOutcome(
                    code, "difiere" if exists else "sin_comprobaciones"
                )
            if exists:
                self._sink.remove(code)
                return MunicipalFieldCaseOutcome(code, "retirado")
            return MunicipalFieldCaseOutcome(code, "sin_comprobaciones")
        indicios = self._indicios(code)
        report = self._candidates.get_report(code)
        indicio_state = reconcile_indicios(code, indicios, self._indicio_reviews.reviews(code))
        candidate_state: CandidateReviewState | None = None
        if report is not None:
            candidate_state = candidate_review.reconcile(
                report, self._candidate_reviews.reviews(code)
            )
        field = reconcile_field_checks(
            code, indicios, None if report is None else report.candidates, found
        )
        lines = {item.tramo_id: self._metric(item) for item in indicios}
        derivation = derive_field_cases(code, indicio_state, lines, candidate_state, field)
        if check_only:
            same = self._sink.matches(code, derivation.file)
            return MunicipalFieldCaseOutcome(code, "coincide" if same else "difiere", derivation)
        self._sink.write(derivation.file)
        return MunicipalFieldCaseOutcome(code, "escrito", derivation)
