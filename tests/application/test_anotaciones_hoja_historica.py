"""Caso de uso de las anotaciones de hojas históricas (historia #306). Dobles en memoria."""

from pathlib import Path

from parcel_intel.adapters.catastro_historico.annotation_files import CuratedSheetAnnotationFiles
from parcel_intel.adapters.catastro_historico.sheet_evidence import SheetEvidenceFiles
from parcel_intel.application.annotate_historic_sheets import AnnotateHistoricSheetsUseCase
from parcel_intel.domain.historic_sheet_annotation import SheetAnnotation
from parcel_intel.ports.errors import CutCandidateFileError
from tests import historic_sheet_support as s

CAND = s.candidate()


def _case(
    *,
    sheets: tuple = (),  # type: ignore[type-arg]
    annotations: tuple[SheetAnnotation, ...] = (),
    reporter: object | None = None,
    evidence: SheetEvidenceFiles | None = None,
) -> AnnotateHistoricSheetsUseCase:
    return AnnotateHistoricSheetsUseCase(
        candidates=reporter or s.FakeCandidates(s.report(CAND)),  # type: ignore[arg-type]
        sheets=s.FakeSheets(*sheets),
        images=s.FakeImages(),
        annotations=s.FakeAnnotations(*annotations),
        evidence=evidence,
    )


def test_codigo_no_valido_falla_sin_frenar_el_lote() -> None:
    first, second = _case(sheets=(s.sheet(),)).execute(["xx", s.INE], with_evidence=False)
    assert first.outcome == "fallo" and first.failed
    assert second.outcome == "listado"


def test_sin_hojas_cuenta_anotaciones_sin_comprobar() -> None:
    case = _case(sheets=())
    (listing,) = case.execute([s.INE])
    assert listing.outcome == "sin_hojas" and not listing.failed


def test_sin_candidatos() -> None:
    case = _case(sheets=(s.sheet(),), reporter=s.FakeCandidates(None))
    (listing,) = case.execute([s.INE])
    assert listing.outcome == "sin_candidatos" and not listing.failed


def test_fallo_del_lector_de_candidatos() -> None:
    class Broken:
        def get_report(self, municipality_code: str) -> None:
            raise CutCandidateFileError("x", "roto")

    (listing,) = _case(sheets=(s.sheet(),), reporter=Broken()).execute([s.INE])
    assert listing.outcome == "fallo" and "roto" in (listing.error or "")


def test_sin_evidencia_no_escribe(tmp_path: Path) -> None:
    derived = tmp_path / "derived"
    case = _case(sheets=(s.sheet(),), evidence=SheetEvidenceFiles(derived))
    (listing,) = case.execute([s.INE], with_evidence=False)
    assert listing.evidence == () and listing.manifest_path is None
    assert not derived.exists()


def test_falta_la_imagen_de_trabajo_falla_ese_municipio(tmp_path: Path) -> None:
    case = _case(sheets=(s.sheet(),), evidence=SheetEvidenceFiles(tmp_path / "derived"))
    (listing,) = case.execute([s.INE])
    assert listing.outcome == "fallo" and "imagen de trabajo" in (listing.error or "")


def test_halo_y_marca_de_extrapolacion_en_encaje_aproximado(tmp_path: Path) -> None:
    derived = tmp_path / "derived"
    s.write_working_image(derived)
    approx = s.sheet("28043-2R-POL12", product="2R", accuracy="aproximada", loo=5.0)
    outside = s.candidate(line=s.OUTSIDE_HULL)
    case = AnnotateHistoricSheetsUseCase(
        candidates=s.FakeCandidates(s.report(outside)),
        sheets=s.FakeSheets(approx),
        images=s.FakeImages(s.image_ref().image_sha256),
        annotations=CuratedSheetAnnotationFiles(tmp_path / "curated"),
        evidence=SheetEvidenceFiles(derived),
    )
    (listing,) = case.execute([s.INE])
    (record,) = listing.evidence
    assert record.halo_m == 5.0 and record.extrapolated
    assert listing.state is not None and listing.state.pairs[0].extrapolated
