"""Caso de uso de la precisión con casos de campo (historia #548, ADR 0142). Fakes de los
tres ports; datos sintéticos."""

import dataclasses

from parcel_intel.application.measure_field_precision import MeasureFieldPrecisionUseCase
from parcel_intel.domain.candidate_evaluation import MATCH_CRITERION_V1
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.field_case import FieldCaseFile, metric_case_geometry
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.ports.errors import FieldCaseFileError, PublishedIndicioFileError
from tests.adapters.cut_candidate_files.support import sample_report
from tests.field_precision_support import INE, caso, escenario_ca9, fichero, medido
from tests.fixtures.indicios_revision import ID_A, fingerprint_of, published_file


class Cases:
    def __init__(self, files: dict[str, FieldCaseFile] | None = None, broken: bool = False):
        self.files = files or {}
        self.broken = broken
        self.reads: list[str] = []

    def read(self, code: str) -> FieldCaseFile | None:
        self.reads.append(code)
        if self.broken:
            raise FieldCaseFileError("28043.json: casos[0].huella_sha256 no válida")
        return self.files.get(code)


class Published:
    def __init__(self, file: PublishedIndicioFile | None = None, broken: bool = False):
        self.file = file
        self.broken = broken
        self.reads: list[str] = []

    def read(self, code: str) -> PublishedIndicioFile | None:
        self.reads.append(code)
        if self.broken:
            raise PublishedIndicioFileError("el fichero publicado no es un FeatureCollection")
        return self.file


class Reference:
    def __init__(self, report: MunicipalCutCandidateReport | None = None):
        self.report = report
        self.reads: list[str] = []

    def get_report(self, code: str) -> MunicipalCutCandidateReport | None:
        self.reads.append(code)
        return self.report


def test_sin_fichero_no_lee_nada_mas() -> None:
    cases, published, reference = Cases(), Published(), Reference()
    result = MeasureFieldPrecisionUseCase(cases, published, reference).execute(
        ["28043", "28001"], [], MATCH_CRITERION_V1
    )
    assert [m.status for m in result.municipalities] == ["sin_fichero", "sin_fichero"]
    assert not result.has_files and not result.failed
    assert published.reads == [] and reference.reads == []
    assert all(total.cases == 0 for _, total in result.total)


def test_solo_lee_la_referencia_de_las_colecciones_con_casos() -> None:
    cases = Cases({INE: fichero([caso(1)])})
    published, reference = Published(), Reference()
    MeasureFieldPrecisionUseCase(cases, published, reference).execute(
        [INE], [medido(1)], MATCH_CRITERION_V1
    )
    assert published.reads == [INE] and reference.reads == []


def test_referencia_ausente_caduca_todos_los_casos() -> None:
    cases = Cases({INE: fichero([caso(1), caso(2, coleccion="candidatos")])})
    result = MeasureFieldPrecisionUseCase(cases, Published(), Reference()).execute(
        [INE], [medido(1), medido(2)], MATCH_CRITERION_V1
    )
    indicios, candidatos = (p for _, p in result.total)
    assert indicios.stale == 1 and candidatos.stale == 1


def test_huella_de_indicios_desde_lo_publicado() -> None:
    vigente = caso(1, huella=fingerprint_of(ID_A))
    vigente = dataclasses.replace(vigente, element_id=ID_A)
    cases = Cases({INE: fichero([vigente])})
    result = MeasureFieldPrecisionUseCase(cases, Published(published_file()), Reference()).execute(
        [INE], [medido(1)], MATCH_CRITERION_V1
    )
    indicios = dict(result.total)["indicios"]
    assert (indicios.stale, indicios.true_positives) == (0, 1)


def _candidate_case(report: MunicipalCutCandidateReport) -> FieldCaseFile:
    candidate = report.candidates[0]
    geometry = metric_case_geometry(candidate.stretch.lines)
    assert geometry is not None
    return fichero(
        [
            dataclasses.replace(
                caso(1, coleccion="candidatos", geometria=geometry),
                element_id=candidate.candidate_id,
                fingerprint=candidate_fingerprint(candidate),
            )
        ],
        ine=report.municipality_code,
    )


def test_ca11_umbrales_nuevos_sin_candidato_cerca_es_ya_no_senalado() -> None:
    report = sample_report(INE)
    cases = Cases({INE: _candidate_case(report)})
    use_case = MeasureFieldPrecisionUseCase(cases, Published(), Reference(report))
    candidates = dict(use_case.execute([INE], [], MATCH_CRITERION_V1).total)["candidatos"]
    assert (candidates.stale, candidates.no_longer_flagged) == (0, 1)


def test_fallo_sin_valores_y_no_frena_el_lote() -> None:
    cases = Cases(broken=True)
    result = MeasureFieldPrecisionUseCase(cases, Published(), Reference()).execute(
        ["28043", "28001"], [], MATCH_CRITERION_V1
    )
    assert result.failed
    assert [m.status for m in result.municipalities] == ["fallo", "fallo"]
    assert all(m.error is not None and "/" not in m.error for m in result.municipalities)


def test_publicado_roto_falla_con_motivo_fijo() -> None:
    cases = Cases({INE: fichero([caso(1)])})
    result = MeasureFieldPrecisionUseCase(cases, Published(broken=True), Reference()).execute(
        [INE], [], MATCH_CRITERION_V1
    )
    (outcome,) = result.municipalities
    assert outcome.status == "fallo"
    assert outcome.error == "el fichero publicado no es un FeatureCollection"


class _ReferenceFromScenario(MeasureFieldPrecisionUseCase):
    """Sustituye la lectura de lo publicado por las huellas del escenario sintético."""

    def __init__(self, cases: Cases, current: dict[tuple[str, str], str]) -> None:
        super().__init__(cases, Published(), Reference())
        self._current = current

    def _indicio_fingerprints(self, code: str) -> dict[tuple[str, str], str]:
        return self._current


def test_total_suma_municipios_con_el_mismo_minimo() -> None:
    """9 evaluables en cada municipio: ninguno cifra, el total (18) sí."""
    file, actual, medidos = escenario_ca9()
    otro = dataclasses.replace(file, municipality_code="28001")
    medidos_otro = [dataclasses.replace(m, municipality_ine="28001") for m in medidos]
    result = _ReferenceFromScenario(Cases({INE: file, "28001": otro}), actual).execute(
        [INE, "28001"], medidos + medidos_otro, MATCH_CRITERION_V1
    )
    for outcome in result.municipalities:
        assert outcome.precision is not None
        assert outcome.precision.collection("indicios").precision is None
    indicios = dict(result.total)["indicios"]
    assert (indicios.cases, indicios.evaluable, indicios.stale) == (24, 18, 2)
    assert indicios.precision == 12 / 18
