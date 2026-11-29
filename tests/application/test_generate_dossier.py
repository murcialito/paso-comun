"""Caso de uso `GenerateDossierUseCase` (historia #192) con dobles en memoria."""

import dataclasses
from collections.abc import Mapping
from datetime import UTC, date, datetime

from parcel_intel.application.generate_dossier import DossierBatchResult, GenerateDossierUseCase
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewSet,
    candidate_fingerprint,
)
from parcel_intel.domain.comparison_image import ComparisonImage, ComparisonManifest
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    ComparisonImageUnavailableError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    DossierSinkError,
)
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion

INE = generar.INE
APPROVED = generar.candidates()["aprobado"]
DATE = date(2026, 11, 28)


class _Candidates:
    def __init__(self, report: MunicipalCutCandidateReport | Exception | None) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        if isinstance(self._report, Exception):
            raise self._report
        return self._report


class _Reviews:
    def __init__(self, reviews: tuple[CandidateReview, ...] | Exception) -> None:
        self._reviews = reviews

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        if isinstance(self._reviews, Exception):
            raise self._reviews
        return CandidateReviewSet(self._reviews)


class _Manifests:
    def __init__(self, manifest: ComparisonManifest | Exception | None) -> None:
        self._manifest = manifest

    def get_manifest(self, municipality_code: str) -> ComparisonManifest | None:
        if isinstance(self._manifest, Exception):
            raise self._manifest
        return self._manifest


class _ImageBytes:
    def __init__(
        self, contents: dict[str, bytes], bad: Mapping[str, Exception] | None = None
    ) -> None:
        self._contents = contents
        self._bad = bad or {}
        self.requested: list[str] = []

    def get_bytes(self, image: ComparisonImage) -> bytes:
        url = image.provenance.url
        self.requested.append(url)
        if url in self._bad:
            raise self._bad[url]
        return self._contents[url]


_COMPARISON, _CONTENTS = comparacion.comparison_for(APPROVED)
MANIFEST = comparacion.manifest_of(INE, [_COMPARISON])


class _Sink:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self._error = error

    def write(self, municipality_code: str, candidate_id: str, html: str) -> str:
        if self._error is not None:
            raise self._error
        self.calls.append((municipality_code, candidate_id))
        return "ruta"


def _approval(note: str | None = "Revisado contra la ortofoto.") -> CandidateReview:
    return CandidateReview(
        APPROVED.candidate_id,
        "approved",
        reviewed_by="revisora",
        reviewed_at=datetime(2026, 11, 28, tzinfo=UTC),
        review_note=note,
        candidate_sha256=candidate_fingerprint(APPROVED),
    )


def _run(
    sink: _Sink,
    ids: list[str],
    *,
    reviews: tuple[CandidateReview, ...] | Exception | None = None,
    report: MunicipalCutCandidateReport | Exception | None = None,
    code: str = INE,
    manifest: ComparisonManifest | Exception | None = MANIFEST,
    images: _ImageBytes | None = None,
) -> DossierBatchResult:
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report() if report is None else report),
        _Reviews((_approval(),) if reviews is None else reviews),
        _Manifests(manifest),
        _ImageBytes(_CONTENTS) if images is None else images,
        sink,
    )
    return use_case.execute(code, ids, DATE)


def test_aprobado_se_escribe_y_se_deduplican_ids() -> None:
    sink = _Sink()
    result = _run(sink, [APPROVED.candidate_id, APPROVED.candidate_id])
    assert sink.calls == [(INE, APPROVED.candidate_id)]
    assert len(result.generated) == 1 and not result.failed


def test_nota_provisional_se_niega_sin_citar_la_nota() -> None:
    sink = _Sink()
    result = _run(sink, [APPROVED.candidate_id], reviews=(_approval("Provisional, de prueba"),))
    (outcome,) = result.failed
    assert sink.calls == []
    assert outcome.reason is not None and "provisional" in outcome.reason
    assert "Provisional, de prueba" not in outcome.reason


def test_en_disputa_o_doble_con_una_nota_de_prueba_no_genera() -> None:
    """Historia #237: un tramo en disputa no está aprobado; en una doble aprobación basta
    que una de las dos notas sea de prueba para negarse."""
    second = dataclasses.replace(_approval(None), reviewed_by="otra", origin="por_revisora")
    rejection = dataclasses.replace(
        second, status="rejected", candidate_sha256=None, review_note="Se ve."
    )
    disputed = _run(_Sink(), [APPROVED.candidate_id], reviews=(_approval(None), rejection))
    (outcome,) = disputed.failed
    assert outcome.reason is not None and "en disputa" in outcome.reason
    double = (_approval("Provisional, de prueba"), second)
    (outcome,) = _run(_Sink(), [APPROVED.candidate_id], reviews=double).failed
    assert outcome.reason is not None and "provisional" in outcome.reason
    assert _run(_Sink(), [APPROVED.candidate_id], reviews=(_approval(None), second)).generated


def test_sin_nota_no_es_provisional() -> None:
    assert _run(_Sink(), [APPROVED.candidate_id], reviews=(_approval(None),)).generated


def test_identificador_no_valido_no_se_repite() -> None:
    result = _run(_Sink(), ["../../etc"])
    (outcome,) = result.failed
    assert "etc" not in outcome.candidate_id and "etc" not in (outcome.reason or "")


def test_municipio_no_verificado_falla_todo() -> None:
    sink = _Sink()
    result = _run(sink, [APPROVED.candidate_id], code="28999")
    assert len(result.failed) == 1 and sink.calls == []


def test_sin_fichero_de_candidatos_o_ficheros_rotos() -> None:
    sink = _Sink()
    report = generar.report()
    cases: list[tuple[MunicipalCutCandidateReport | Exception | None, tuple[()] | Exception]] = [
        (None, ()),
        (CutCandidateFileError("x", "roto"), ()),
        (report, CandidateReviewFileError("x", "roto")),
        (dataclasses.replace(report, municipality_code="28999"), ()),
    ]
    for found, reviews in cases:
        use_case = GenerateDossierUseCase(
            _Candidates(found),
            _Reviews(reviews),
            _Manifests(MANIFEST),
            _ImageBytes(_CONTENTS),
            sink,
        )
        result = use_case.execute(INE, [APPROVED.candidate_id], DATE)
        assert len(result.failed) == 1
    assert sink.calls == []


def test_fallo_del_sink_es_fallo_del_tramo() -> None:
    result = _run(_Sink(DossierSinkError("disco lleno")), [APPROVED.candidate_id])
    (outcome,) = result.failed
    assert outcome.reason is not None and "disco lleno" in outcome.reason


def test_manifiesto_ausente_o_ilegible_falla_el_tramo() -> None:
    for manifest in (None, ComparisonManifestFileError("x", "roto")):
        sink = _Sink()
        (outcome,) = _run(sink, [APPROVED.candidate_id], manifest=manifest).failed
        assert outcome.reason is not None and "anifiesto" in outcome.reason
        assert sink.calls == []


def test_imagen_no_disponible_falla_sin_escribir_y_nombra_la_franja() -> None:
    url = next(iter(_CONTENTS))
    bad = {url: ComparisonImageUnavailableError("2006-2011", "no está en la caché")}
    sink = _Sink()
    (outcome,) = _run(sink, [APPROVED.candidate_id], images=_ImageBytes(_CONTENTS, bad)).failed
    assert outcome.reason is not None and "2006-2011" in outcome.reason
    assert sink.calls == []


def test_manifiesto_sin_el_tramo_falla_sin_pedir_imagenes() -> None:
    images = _ImageBytes(_CONTENTS)
    empty = comparacion.manifest_of(INE, [])
    (outcome,) = _run(_Sink(), [APPROVED.candidate_id], manifest=empty, images=images).failed
    assert outcome.reason is not None and "imágenes no publicables" in outcome.reason
    assert images.requested == []
