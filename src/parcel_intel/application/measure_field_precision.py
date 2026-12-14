"""Precisión con casos de campo — historia #548, ADR 0142.

Por municipio: lee primero `curated/validacion/campo/<ine>.json`; sin fichero no lee nada más
(lecciones de #655 y #547). Con fichero, lee la **referencia** solo de las colecciones que
tienen casos (lo publicado para `indicios`, el informe interno de candidatos para
`candidatos`) para saber qué casos están caducados, y casa cada caso con el **método medido**
que le pasa quien llama. Sin red, LLM ni reloj. Un municipio que falla no frena el lote y su
motivo nunca lleva rutas ni valores leídos; quien llama decide no escribir.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.candidate_evaluation import EvaluableCandidate, MatchCriterion
from parcel_intel.domain.candidate_review import InvalidCandidateReviewError, fingerprints_of
from parcel_intel.domain.field_check import FieldCollection
from parcel_intel.domain.field_precision import (
    FIELD_PRECISION_COLLECTIONS,
    FieldPrecision,
    MunicipalFieldPrecision,
    measure_field_precision,
    merge_field_precision,
)
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    indicio_fingerprint,
    reviewable_indicios,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CutCandidateFileError,
    FieldCaseFileError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.field_case_source import FieldCaseSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

FieldPrecisionStatus = Literal["medido", "sin_fichero", "fallo"]

PUBLISHED_FORMAT_FAILURE = f"el fichero publicado no está en el formato {PUBLISHED_FORMAT}"


@dataclass(frozen=True)
class MunicipalFieldPrecisionOutcome:
    municipality_code: str
    status: FieldPrecisionStatus
    precision: MunicipalFieldPrecision | None = None
    error: str | None = None  # solo con "fallo"; motivo sin valores leídos


@dataclass(frozen=True)
class FieldPrecisionMeasurement:
    municipalities: tuple[MunicipalFieldPrecisionOutcome, ...]  # por código
    total: tuple[tuple[FieldCollection, FieldPrecision], ...]  # indicios, candidatos

    @property
    def failed(self) -> bool:
        return any(item.status == "fallo" for item in self.municipalities)

    @property
    def has_files(self) -> bool:
        return any(item.status == "medido" for item in self.municipalities)


class _Failure(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class MeasureFieldPrecisionUseCase:
    def __init__(
        self,
        cases: FieldCaseSource,
        published: PublishedIndicioSource,
        reference_candidates: CutCandidateSource,
    ) -> None:
        self._cases = cases
        self._published = published
        self._reference_candidates = reference_candidates

    def execute(
        self,
        codes: Sequence[str],
        measured: Sequence[EvaluableCandidate],
        criterion: MatchCriterion,
    ) -> FieldPrecisionMeasurement:
        outcomes = tuple(self._one(code, measured, criterion) for code in sorted(set(codes)))
        measured_ok = [o.precision for o in outcomes if o.precision is not None]
        total = tuple(
            (collection, merge_field_precision(p.collection(collection) for p in measured_ok))
            for collection in FIELD_PRECISION_COLLECTIONS
        )
        return FieldPrecisionMeasurement(outcomes, total)

    def _one(
        self, code: str, measured: Sequence[EvaluableCandidate], criterion: MatchCriterion
    ) -> MunicipalFieldPrecisionOutcome:
        try:
            file = self._cases.read(code)
            if file is None:
                return MunicipalFieldPrecisionOutcome(code, "sin_fichero")
            if file.municipality_code != code:
                raise _Failure("el fichero de casos de campo es de otro municipio")
            collections = {case.collection for case in file.cases}
            current: dict[tuple[str, str], str] = {}
            if "indicios" in collections:
                current.update(self._indicio_fingerprints(code))
            if "candidatos" in collections:
                current.update(self._candidate_fingerprints(code))
            precision = measure_field_precision(file, current, measured, criterion)
        except _Failure as failure:
            return MunicipalFieldPrecisionOutcome(code, "fallo", error=failure.reason)
        except (FieldCaseFileError, CutCandidateFileError) as error:
            # `detail` nombra el fichero y el campo; nunca la ruta ni el valor.
            return MunicipalFieldPrecisionOutcome(code, "fallo", error=error.detail)
        except PublishedIndicioFileError as error:
            return MunicipalFieldPrecisionOutcome(code, "fallo", error=str(error))  # motivo fijo
        except (InvalidIndicioError, InvalidCandidateReviewError):
            return MunicipalFieldPrecisionOutcome(
                code, "fallo", error="la referencia de huellas no es válida"
            )
        return MunicipalFieldPrecisionOutcome(code, "medido", precision)

    def _indicio_fingerprints(self, code: str) -> dict[tuple[str, str], str]:
        file = self._published.read(code)
        if file is None or not file.features:
            return {}
        if file.format != PUBLISHED_FORMAT:
            raise _Failure(PUBLISHED_FORMAT_FAILURE)
        return {
            ("indicios", item.tramo_id): indicio_fingerprint(item)
            for item in reviewable_indicios(file)
        }

    def _candidate_fingerprints(self, code: str) -> dict[tuple[str, str], str]:
        report = self._reference_candidates.get_report(code)
        if report is None:
            return {}
        return {
            ("candidatos", candidate_id): sha
            for candidate_id, sha in fingerprints_of(report).entries
        }
