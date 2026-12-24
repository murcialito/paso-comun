"""Caso de uso de la importación de decisiones del backoffice (historia #418, Diseño §4)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import pytest

from parcel_intel.application.import_backoffice_decisions import (
    FailedEntry,
    FailedMunicipality,
    ImportBackofficeDecisionsUseCase,
    ImportCounts,
)
from parcel_intel.domain.backoffice_export import (
    NOT_EXPORTED_REASONS,
    BackofficeExport,
    ExportedDecision,
    ExportSummary,
    ReviewerFile,
)
from parcel_intel.domain.candidate_review import (
    CandidateFingerprints,
    CandidateReview,
    CandidateReviewSet,
    ReviewerRoster,
    candidate_fingerprint,
    fingerprints_of,
)
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.review_transfer import ReviewTransfer
from parcel_intel.ports.errors import (
    BackofficeExportFileError,
    CandidateFingerprintFileError,
    CandidateReviewFileError,
    CandidateReviewSinkError,
)
from tests.fixtures.candidatos_revision import generar as revision

INE = revision.INE
A, B = "revisora-sintetica-a", "revisora-sintetica-b"
T9 = datetime(2026, 12, 1, 9, tzinfo=UTC)
T10 = datetime(2026, 12, 1, 10, tzinfo=UTC)
EXPORTED = datetime(2026, 12, 1, 12, tzinfo=UTC)


def _decision(role: str, reviewer: str, at: datetime, value: str = "aprobado") -> ExportedDecision:
    candidate = revision.candidates()[role]
    return ExportedDecision(
        candidate.candidate_id,
        candidate_fingerprint(candidate),
        value,  # type: ignore[arg-type]
        reviewer,
        at,
        "d00000000000000" + str(len(reviewer) % 10),
        "doble",
    )


def _export(*decisions: ExportedDecision, code: str = INE) -> BackofficeExport:
    candidates = len({d.candidate_id for d in decisions})
    return BackofficeExport(
        code,
        EXPORTED,
        "doble",
        decisions,
        ExportSummary(
            candidates, candidates, len(decisions), tuple((r, 0) for r in NOT_EXPORTED_REASONS)
        ),
    )


DOUBLE = _export(_decision("aprobado", A, T9), _decision("aprobado", B, T10))


class Exports:
    def __init__(self, by_entry: dict[str, BackofficeExport | Exception]) -> None:
        self.by_entry = by_entry

    def read(self, entry: str) -> BackofficeExport:
        value = self.by_entry[entry]
        if isinstance(value, Exception):
            raise value
        return value


class Candidates:
    def __init__(self, reports: dict[str, MunicipalCutCandidateReport | Exception]) -> None:
        self.reports = reports
        self.calls: list[str] = []

    def fingerprints(self, municipality_code: str) -> CandidateFingerprints | None:
        self.calls.append(municipality_code)
        value = self.reports.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return None if value is None else fingerprints_of(value)


class Reviews:
    def __init__(self, sets: dict[str, CandidateReviewSet | Exception] | None = None) -> None:
        self.sets = sets or {}
        self.calls: list[str] = []

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        self.calls.append(municipality_code)
        value = self.sets.get(municipality_code, CandidateReviewSet(roster=ReviewerRoster((A, B))))
        if isinstance(value, Exception):
            raise value
        return value


class Sink:
    def __init__(self, error: Exception | None = None) -> None:
        self.written: list[tuple[str, tuple[ReviewerFile, ...]]] = []
        self.error = error

    def write_reviewer_files(self, municipality_code: str, files: Sequence[ReviewerFile]) -> None:
        if self.error is not None:
            raise self.error
        self.written.append((municipality_code, tuple(files)))


def _use_case(
    exports: Exports,
    candidates: Candidates | None = None,
    reviews: Reviews | None = None,
    sink: Sink | None = None,
) -> tuple[ImportBackofficeDecisionsUseCase, Candidates, Reviews, Sink]:
    candidates = candidates or Candidates({INE: revision.report()})
    reviews = reviews or Reviews()
    sink = sink or Sink()
    return (
        ImportBackofficeDecisionsUseCase(exports, candidates, reviews, sink),
        candidates,
        reviews,
        sink,
    )


def test_importa_y_cuenta() -> None:
    use_case, _, _, sink = _use_case(Exports({"e": DOUBLE}))
    result = use_case.execute([INE], ["e"])
    assert result.ok()
    (item,) = result.imported
    assert (item.decisions, item.files_written, item.warnings) == (2, 2, ())
    assert item.counts == ImportCounts(new=2)
    (written,) = sink.written
    assert written[0] == INE
    assert [f.reviewer for f in written[1]] == [A, B]


def test_un_fallo_de_entrada_no_lee_candidatos() -> None:
    error = BackofficeExportFileError("ruta", "no es UTF-8")
    use_case, candidates, reviews, sink = _use_case(Exports({"e": error}))
    result = use_case.execute([INE], ["e"])
    assert result.failed_entries == (FailedEntry(1, "no es UTF-8"),)
    assert result.failed_municipalities == (FailedMunicipality(INE, "sin exportación válida"),)
    assert candidates.calls == reviews.calls == []
    assert sink.written == []


def test_municipio_que_no_se_pidio_y_dos_exportaciones() -> None:
    other = _export(code="28044")
    use_case, candidates, _, _ = _use_case(Exports({"a": DOUBLE, "b": DOUBLE, "c": other}))
    result = use_case.execute([INE, INE], ["a", "b", "c"])
    assert result.failed_entries == (FailedEntry(3, "municipio no coincide con --municipio"),)
    assert result.failed_municipalities == (
        FailedMunicipality(INE, "más de una exportación del municipio"),
    )
    assert candidates.calls == []


def test_lote_con_un_municipio_que_falla_y_otro_que_se_importa() -> None:
    other = _export(code="28044")
    candidates = Candidates(
        {INE: revision.report(), "28044": CandidateFingerprintFileError("p", "roto")}
    )
    use_case, _, reviews, sink = _use_case(Exports({"a": other, "b": DOUBLE}), candidates)
    result = use_case.execute(["28044", INE], ["a", "b"])
    assert result.failed_municipalities == (
        FailedMunicipality("28044", "huellas de candidatos no válidas: roto"),
    )
    assert [i.municipality_code for i in result.imported] == [INE]
    assert reviews.calls == [INE]
    assert [w[0] for w in sink.written] == [INE]
    assert not result.ok()


def test_sin_informe_y_huellas_no_se_leen_revisiones() -> None:
    use_case, _, reviews, _ = _use_case(Exports({"e": DOUBLE}), Candidates({}))
    result = use_case.execute([INE], ["e"])
    assert result.failed_municipalities == (FailedMunicipality(INE, "sin huellas de candidatos"),)
    assert reviews.calls == []


def test_revisiones_existentes_no_validas() -> None:
    reviews = Reviews({INE: CandidateReviewFileError("ruta", "1 claves desconocidas")})
    use_case, _, _, sink = _use_case(Exports({"e": DOUBLE}), reviews=reviews)
    result = use_case.execute([INE], ["e"])
    assert result.failed_municipalities == (
        FailedMunicipality(INE, "fichero de revisión no válido: 1 claves desconocidas"),
    )
    assert sink.written == []


def test_fallo_del_sink() -> None:
    sink = Sink(CandidateReviewSinkError("no se pudo escribir revisiones/ (OSError)"))
    use_case, _, _, _ = _use_case(Exports({"e": DOUBLE}), sink=sink)
    result = use_case.execute([INE], ["e"])
    assert result.failed_municipalities == (
        FailedMunicipality(INE, "no se pudo escribir revisiones/ (OSError)"),
    )


def test_sin_cambios_no_llama_al_sink() -> None:
    existing = tuple(
        CandidateReview(
            d.candidate_id,
            "approved",
            reviewed_by=d.reviewer,
            reviewed_at=d.decided_at,
            candidate_sha256=d.candidate_sha256,
            origin="por_revisora",
        )
        for d in DOUBLE.decisions
    )
    reviews = Reviews({INE: CandidateReviewSet(existing, ReviewerRoster((A, B)))})
    use_case, _, _, sink = _use_case(Exports({"e": DOUBLE}), reviews=reviews)
    result = use_case.execute([INE], ["e"])
    (item,) = result.imported
    assert (item.files_written, item.counts) == (0, ImportCounts(unchanged=2))
    assert sink.written == []


@pytest.mark.parametrize("second", [A.upper(), "Revisora-Sintetica-A"])
def test_dos_alias_que_solo_cambian_en_mayusculas(second: str) -> None:
    export = _export(
        _decision("aprobado", A, T9),
        _decision("aprobado", B, T10),
        _decision("propuesto", second, T9),
        _decision("propuesto", B, T10),
    )
    use_case, _, _, sink = _use_case(Exports({"e": export}))
    result = use_case.execute([INE], ["e"])
    assert result.failed_municipalities == (
        FailedMunicipality(
            INE, "dos alias de la exportación solo se distinguen por las mayúsculas"
        ),
    )
    assert sink.written == []


# --- Decisiones trasladadas (#944, ADR 0164) ------------------------------------------------------

ORIGIN = "a0000000000000c1"  # id viejo (otro criterio), ya no está entre los candidatos
SHA_OLD = "1" * 64


def _carried_set(who: str = A, status: str = "approved") -> CandidateReviewSet:
    """`who` aprobó el candidato viejo con su huella vigente; un traslado lo lleva al candidato
    «aprobado» de la fixture."""
    target = revision.candidates()["aprobado"]
    review = CandidateReview(
        candidate_id=ORIGIN,
        status=status,  # type: ignore[arg-type]
        reviewed_by=who,
        reviewed_at=T9,
        review_note=None if status == "approved" else "Nota de la revisora.",
        candidate_sha256=SHA_OLD,
        origin="por_revisora",
    )
    transfer = ReviewTransfer(
        "candidatos", ORIGIN, None, SHA_OLD, target.candidate_id, None,
        candidate_fingerprint(target), 0.9,
    )  # fmt: skip
    return CandidateReviewSet((review,), ReviewerRoster((A, B)), transfers=(transfer,))


def _partial(who: str, mode: str = "doble") -> BackofficeExport:
    candidate = revision.candidates()["aprobado"]
    decision = ExportedDecision(
        candidate.candidate_id,
        candidate_fingerprint(candidate),
        "aprobado",
        who,
        T10,
        "d000000000000001",
        mode,  # type: ignore[arg-type]
    )
    return _export(decision)


def test_traslado_completa_la_modalidad_doble_y_solo_se_escribe_la_exportada() -> None:
    reviews = Reviews({INE: _carried_set()})
    use_case, _, _, sink = _use_case(Exports({"e": _partial(B)}), reviews=reviews)
    result = use_case.execute([INE], ["e"])
    assert result.ok(), result.failed_municipalities
    (item,) = result.imported
    assert (item.decisions, item.files_written, item.warnings) == (1, 1, ())
    ((_, files),) = sink.written
    assert [f.reviewer for f in files] == [B]  # la copia ya está en curated/ por el traslado


def test_sin_copia_el_grupo_menor_se_rechaza_con_el_mensaje_de_hoy() -> None:
    use_case, _, _, sink = _use_case(Exports({"e": _partial(B)}))
    result = use_case.execute([INE], ["e"])
    (failure,) = result.failed_municipalities
    assert "doble sin exactamente dos decisiones" in failure.reason
    assert sink.written == []


def test_por_persona_gana_la_exportada_y_no_completa_el_grupo() -> None:
    """La copia de A y la exportada de A son la misma persona: el grupo sigue incompleto."""
    reviews = Reviews({INE: _carried_set(A)})
    use_case, _, _, sink = _use_case(Exports({"e": _partial(A)}), reviews=reviews)
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble sin exactamente dos decisiones" in failure.reason
    assert sink.written == []


def test_copia_de_huella_caducada_no_completa_el_grupo() -> None:
    review_set = _carried_set()
    stale = ReviewTransfer(
        "candidatos", ORIGIN, None, SHA_OLD,
        revision.candidates()["aprobado"].candidate_id, None, "9" * 64, 0.9,
    )  # fmt: skip
    use_case, _, _, _ = _use_case(
        Exports({"e": _partial(B)}),
        reviews=Reviews(
            {INE: CandidateReviewSet(review_set.reviews, review_set.roster, transfers=(stale,))}
        ),
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble sin exactamente dos decisiones" in failure.reason


def test_copia_que_contradice_la_modalidad_se_rechaza() -> None:
    """X rechazó y la exportada aprueba como «doble»: la tabla aplicada a la unión lo rechaza."""
    reviews = Reviews({INE: _carried_set(A, "rejected")})
    use_case, _, _, _ = _use_case(Exports({"e": _partial(B)}), reviews=reviews)
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble con decisiones distintas" in failure.reason
