"""Caso de uso `GenerateDossierUseCase` (historia #192) con dobles en memoria."""

import dataclasses
import tempfile
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.application.compute_inventory_official_width import (
    ComputeInventoryOfficialWidthUseCase,
)
from parcel_intel.application.generate_dossier import DossierBatchResult, GenerateDossierUseCase
from parcel_intel.domain.candidate_inventory import InventoryCode
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewSet,
    candidate_fingerprint,
)
from parcel_intel.domain.comparison_image import ComparisonImage, ComparisonManifest
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.dossier_frames import FRAMES_TEXTS_NOT_APPROVED, DossierHistoricFrames
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.ports.errors import (
    CandidateInventoryFileError,
    CandidateReviewFileError,
    ComparisonImageUnavailableError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    DossierSinkError,
    HistoricFrameEvidenceError,
)
from tests.domain.test_dossier_frames import make_frames
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion, ficha
from tests.fixtures.fotogramas_encaje.dossier_montaje import approved_mark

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


class _Inventory:
    def __init__(self, codes: tuple[InventoryCode, ...] | Exception) -> None:
        self._codes = codes

    def codes(self, municipality_code: str) -> tuple[InventoryCode, ...]:
        if isinstance(self._codes, Exception):
            raise self._codes
        return self._codes


_BASE = Path(tempfile.mkdtemp(prefix="dossier-ficha-"))
ficha.write_ficha_inputs(_BASE, with_code=False)
_CODE = (InventoryCode(APPROVED.candidate_id, "COL", 1),)


def _connections(base: Path = _BASE) -> ComputeInventoryConnectionsUseCase:
    return ComputeInventoryConnectionsUseCase(PublishedTrailGeometrySource(base / "publicado"))


def _width(base: Path = _BASE) -> ComputeInventoryOfficialWidthUseCase:
    return ComputeInventoryOfficialWidthUseCase(
        CuratedLegalWidthCatalog(base / "anchuras"),
        CuratedNormativeCatalogFile(ficha.NORMATIVE_DIR),
    )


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
    codes: tuple[InventoryCode, ...] | Exception | None = None,
) -> DossierBatchResult:
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report() if report is None else report),
        _Reviews((_approval(),) if reviews is None else reviews),
        _Manifests(manifest),
        _ImageBytes(_CONTENTS) if images is None else images,
        sink,
        _Inventory(_CODE if codes is None else codes),
        _connections(),
        _width(),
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
            _Inventory(()),
            _connections(),
            _width(),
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


class _CapturingSink(_Sink):
    def __init__(self) -> None:
        super().__init__()
        self.html = ""

    def write(self, municipality_code: str, candidate_id: str, html: str) -> str:
        self.html = html
        return super().write(municipality_code, candidate_id, html)


def test_la_ficha_lleva_codigo_conexiones_y_anchura() -> None:
    sink = _CapturingSink()
    result = _run(sink, [APPROVED.candidate_id])
    assert result.generated and not result.failed
    assert "Ficha de inventario" in sink.html
    assert "COL-001" in sink.html and ficha.TRAIL_NAME.upper() not in sink.html
    assert "Anchura oficial" in sink.html
    assert APPROVED.candidate_id not in sink.html


def test_sin_codigo_sale_sin_dato() -> None:
    sink = _CapturingSink()
    assert _run(sink, [APPROVED.candidate_id], codes=()).generated
    assert "COL-001" not in sink.html and "sin dato en las fuentes consultadas" in sink.html


def test_inventario_roto_falla_el_tramo_sin_el_valor() -> None:
    sink = _Sink()
    error = CandidateInventoryFileError("x", "campo codigo no válido")
    (outcome,) = _run(sink, [APPROVED.candidate_id], codes=error).failed
    assert sink.calls == []
    assert outcome.reason is not None and "campo codigo" in outcome.reason


def test_capa_que_falta_se_avisa_y_se_genera() -> None:
    base = Path(tempfile.mkdtemp(prefix="dossier-ficha-"))
    ficha.write_ficha_inputs(base, layers=("vias_pecuarias",), with_code=False)
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report()),
        _Reviews((_approval(),)),
        _Manifests(MANIFEST),
        _ImageBytes(_CONTENTS),
        _Sink(),
        _Inventory(_CODE),
        _connections(base),
        _width(base),
    )
    (outcome,) = use_case.execute(INE, [APPROVED.candidate_id], DATE).generated
    assert outcome.notes == ("capas no publicadas: camino_actual",)


def test_sin_ninguna_capa_falla_el_tramo() -> None:
    base = Path(tempfile.mkdtemp(prefix="dossier-ficha-"))
    ficha.write_ficha_inputs(base, layers=(), with_code=False)
    sink = _Sink()
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report()),
        _Reviews((_approval(),)),
        _Manifests(MANIFEST),
        _ImageBytes(_CONTENTS),
        sink,
        _Inventory(_CODE),
        _connections(base),
        _width(base),
    )
    (outcome,) = use_case.execute(INE, [APPROVED.candidate_id], DATE).failed
    assert sink.calls == []
    assert outcome.reason is not None and "ninguna capa publicada" in outcome.reason


class _Frames:
    def __init__(self, result: DossierHistoricFrames | Exception) -> None:
        self._result = result
        self.calls: list[tuple[str, str, str]] = []

    def frames_for(
        self, municipality_code: str, candidate_id: str, candidate_sha256: str
    ) -> DossierHistoricFrames:
        self.calls.append((municipality_code, candidate_id, candidate_sha256))
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _run_frames(
    sink: _Sink, frames: _Frames | None, validation: TextValidation | None
) -> DossierBatchResult:
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report()),
        _Reviews((_approval(),)),
        _Manifests(MANIFEST),
        _ImageBytes(_CONTENTS),
        sink,
        _Inventory(_CODE),
        _connections(),
        _width(),
        frames=frames,
        frame_texts_validation=validation,
    )
    return use_case.execute(INE, [APPROVED.candidate_id], DATE)


def test_sin_fuente_de_fotogramas_no_hay_seccion_ni_aviso() -> None:
    sink = _CapturingSink()
    result = _run_frames(sink, None, approved_mark())
    assert result.generated[0].notes == () and 'id="fotogramas"' not in sink.html


def test_con_fuente_pero_sin_marca_valida_se_omite_con_aviso_y_no_se_lee() -> None:
    frames = _Frames(make_frames())
    wrong = TextValidation(DATE, "https://example.invalid/x", "0" * 64)
    for validation in (None, wrong):
        sink = _CapturingSink()
        result = _run_frames(sink, frames, validation)
        assert FRAMES_TEXTS_NOT_APPROVED in result.generated[0].notes
        assert 'id="fotogramas"' not in sink.html
    assert frames.calls == []


def test_con_marca_valida_se_pide_con_la_huella_del_candidato_y_sale_la_seccion() -> None:
    frames = _Frames(make_frames())
    sink = _CapturingSink()
    result = _run_frames(sink, frames, approved_mark())
    assert result.generated and FRAMES_TEXTS_NOT_APPROVED not in result.generated[0].notes
    assert frames.calls == [(INE, APPROVED.candidate_id, candidate_fingerprint(APPROVED))]
    assert 'id="fotogramas"' in sink.html and sink.html.count("data:image/jpeg;base64,") >= 2


def test_incoherencia_de_fotogramas_falla_el_tramo_sin_escribir() -> None:
    sink = _CapturingSink()
    error = HistoricFrameEvidenceError(
        "fotograma del vuelo Nacional: x; ejecuta fotogramas-candidatos encaje"
    )
    result = _run_frames(sink, _Frames(error), approved_mark())
    assert result.failed and result.failed[0].reason == str(error)
    assert sink.calls == []


def test_prepare_no_escribe_y_execute_escribe_lo_mismo() -> None:
    """#571: `prepare` da el dossier y su HTML comprobado sin tocar el sink; `execute` escribe
    exactamente ese HTML."""
    sink = _Sink()
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report()),
        _Reviews((_approval(),)),
        _Manifests(MANIFEST),
        _ImageBytes(_CONTENTS),
        sink,
        _Inventory(_CODE),
        _connections(),
        _width(),
    )
    (prepared,) = use_case.prepare(INE, [APPROVED.candidate_id, APPROVED.candidate_id], DATE)
    assert sink.calls == []
    assert prepared.dossier is not None and prepared.html is not None and prepared.reason is None
    assert prepared.dossier.generated_on == DATE
    written: list[str] = []

    class _Capture(_Sink):
        def write(self, municipality_code: str, candidate_id: str, html: str) -> str:
            written.append(html)
            return "ruta"

    capture = _Capture()
    use_case._sink = capture
    assert use_case.execute(INE, [APPROVED.candidate_id], DATE).outcomes[0].path == "ruta"
    assert written == [prepared.html]


def test_prepare_con_nota_provisional_da_el_motivo() -> None:
    use_case = GenerateDossierUseCase(
        _Candidates(generar.report()),
        _Reviews((_approval("de prueba"),)),
        _Manifests(MANIFEST),
        _ImageBytes(_CONTENTS),
        _Sink(),
        _Inventory(_CODE),
        _connections(),
        _width(),
    )
    (prepared,) = use_case.prepare(INE, [APPROVED.candidate_id], DATE)
    assert prepared.html is None and prepared.dossier is None
    assert prepared.reason is not None and "provisional" in prepared.reason
