"""Tests del caso de uso `DeriveFieldCasesUseCase` (historia #547) con dobles en memoria."""

from collections.abc import Sequence
from datetime import UTC, datetime

from parcel_intel.application.derive_field_cases import DeriveFieldCasesUseCase
from parcel_intel.domain.candidate_review import CandidateReviewSet
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.field_case import FieldCaseFile
from parcel_intel.domain.field_check import FieldCheck, FieldCheckSet
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.ports.errors import CandidateReviewFileError, FieldCaseSinkError
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import ID_A, INDICIO_AB, INE, fingerprint_of, published_file

AT = datetime(2026, 12, 1, 10, tzinfo=UTC)


class Published:
    def __init__(self) -> None:
        self.calls = 0

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        self.calls += 1
        return published_file()


class Candidates:
    def __init__(self) -> None:
        self.calls = 0

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        self.calls += 1
        return candidatos.report()


class IndicioReviews:
    def __init__(self) -> None:
        self.calls = 0

    def reviews(self, municipality_code: str) -> IndicioReviewSet:
        self.calls += 1
        review = IndicioReview(ID_A, INDICIO_AB, "approved", "rev-x", AT, fingerprint_of(ID_A))
        return IndicioReviewSet((review,))


class CandidateReviews:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        self.calls += 1
        if self.fail:
            raise CandidateReviewFileError("/ruta/privada", "revision.json: formato")
        return CandidateReviewSet(())


class Checks:
    def __init__(self, checks: tuple[FieldCheck, ...]) -> None:
        self._checks = checks

    def checks(self, municipality_code: str) -> FieldCheckSet:
        return FieldCheckSet(self._checks if municipality_code == INE else ())


class Projection:
    def to_metric(self, points: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
        return tuple((460000.0 + lon * 1000, 4436000.0 + lat * 1000) for lon, lat in points)


class Sink:
    def __init__(self, existing: set[str] | None = None, fail: bool = False) -> None:
        self.files: dict[str, FieldCaseFile | None] = dict.fromkeys(existing or set())
        self.fail = fail

    def write(self, file: FieldCaseFile) -> None:
        if self.fail:
            raise FieldCaseSinkError("28043.json: no se pudo escribir")
        self.files[file.municipality_code] = file

    def remove(self, municipality_code: str) -> None:
        self.files.pop(municipality_code, None)

    def matches(self, municipality_code: str, file: FieldCaseFile | None) -> bool:
        if file is None:
            return municipality_code not in self.files
        return self.files.get(municipality_code) == file


CHECK = FieldCheck(
    "indicios",
    ID_A,
    "comprobado_en_campo",
    "2026-12",
    fingerprint_of(ID_A),
    "campo-uno",
    AT,
    "0123456789abcdef",
    INDICIO_AB,
)


def _use_case(
    checks: tuple[FieldCheck, ...] = (CHECK,),
    sink: Sink | None = None,
    candidate_reviews: CandidateReviews | None = None,
) -> tuple[DeriveFieldCasesUseCase, Published, Candidates, IndicioReviews, CandidateReviews, Sink]:
    published, found, indicio_reviews = Published(), Candidates(), IndicioReviews()
    reviews = candidate_reviews or CandidateReviews()
    target = sink or Sink()
    use_case = DeriveFieldCasesUseCase(
        published, found, indicio_reviews, reviews, Checks(checks), Projection(), target
    )
    return use_case, published, found, indicio_reviews, reviews, target


def test_sin_comprobaciones_no_lee_nada_mas_y_retira_el_fichero() -> None:
    use_case, published, found, indicio_reviews, reviews, sink = _use_case((), Sink(existing={INE}))
    (outcome,) = use_case.execute([INE], check_only=True)
    assert outcome.outcome == "difiere" and outcome.failed
    (outcome,) = use_case.execute([INE], check_only=False)
    assert outcome.outcome == "retirado" and INE not in sink.files
    (outcome,) = use_case.execute([INE], check_only=False)
    assert outcome.outcome == "sin_comprobaciones" and not outcome.failed
    assert (published.calls, found.calls, indicio_reviews.calls, reviews.calls) == (0, 0, 0, 0)


def test_con_comprobaciones_escribe_y_luego_coincide() -> None:
    use_case, published, found, _, reviews, sink = _use_case()
    (outcome,) = use_case.execute([INE], check_only=False)
    assert outcome.outcome == "escrito" and outcome.derivation is not None
    (case,) = outcome.derivation.file.cases
    assert (case.element_id, case.label, case.role) == (ID_A, "positivo", "revisora")
    assert (published.calls, found.calls, reviews.calls) == (1, 1, 1)
    (outcome,) = use_case.execute([INE], check_only=True)
    assert outcome.outcome == "coincide"
    assert sink.files[INE] == outcome.derivation.file if outcome.derivation else False


def test_un_municipio_que_falla_no_frena_el_lote_y_no_da_rutas() -> None:
    use_case, *_ = _use_case(candidate_reviews=CandidateReviews(fail=True))
    first, second, third = use_case.execute([INE, "28013", "2801"], check_only=False)
    assert first.outcome == "fallo" and first.error == "revision.json: formato"
    assert "/ruta/privada" not in (first.error or "")
    assert second.outcome == "sin_comprobaciones"
    assert third.outcome == "fallo" and "^[0-9]{5}$" in (third.error or "")


def test_fallo_de_escritura() -> None:
    use_case, *_ = _use_case(sink=Sink(fail=True))
    (outcome,) = use_case.execute([INE], check_only=False)
    assert outcome.outcome == "fallo" and outcome.error == "28043.json: no se pudo escribir"
