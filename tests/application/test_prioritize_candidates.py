"""Caso de uso de la prioridad de red (historia #212) con dobles: sin ficheros ni red."""

from collections.abc import Sequence

import pytest

from parcel_intel.application.prioritize_candidates import PrioritizeCandidatesUseCase
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.network_priority import NETWORK_PRIORITY_METHOD
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.ports.errors import (
    CutCandidateFileError,
    MunicipalBoundaryUnusableError,
    TrailLayerUnavailableError,
)
from tests import network_priority_support as s
from tests.trail_factories import make_provenance


class _Candidates:
    def __init__(self, report: MunicipalCutCandidateReport | None = None, error: bool = False):
        self._report = report
        self._error = error

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        if self._error:
            raise CutCandidateFileError("x.geojson", "roto")
        return self._report


class _Layers:
    def __init__(
        self,
        trails: Sequence[Trail],
        missing: Sequence[SourceKind] = (),
        broken: Sequence[SourceKind] = (),
    ) -> None:
        self._trails = list(trails)
        self._missing = tuple(missing)
        self._broken = tuple(broken)

    def get_layer(self, source: SourceKind, municipality_code: str) -> TrailLayer:
        if source in self._missing:
            raise TrailLayerUnavailableError(source, municipality_code, "sin fichero derivado")
        if source in self._broken:
            raise RuntimeError("fichero de capa corrupto")
        return TrailLayer(
            source=source,
            municipality_code=municipality_code,
            provenance=make_provenance(source),
            trails=tuple(t for t in self._trails if t.source == source),
        )


class _UnusableBoundaries:
    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        raise MunicipalBoundaryUnusableError("límite no cacheado y sin red")


def _use_case(
    candidates: _Candidates,
    layers: _Layers,
    boundaries: object | None = None,
    sink: s.MemorySink | None = None,
) -> tuple[PrioritizeCandidatesUseCase, s.MemorySink]:
    sink = sink or s.MemorySink()
    use_case = PrioritizeCandidatesUseCase(
        candidates=candidates,
        layers=layers,
        boundaries=boundaries or s.Boundaries(),  # type: ignore[arg-type]
        sink=sink,
    )
    return use_case, sink


def test_sin_fichero_de_candidatos_devuelve_none_y_no_escribe() -> None:
    use_case, sink = _use_case(_Candidates(None), _Layers(s.e1_trails()))
    assert use_case.execute(s.CODE) is None
    assert sink.written == []


def test_calcula_y_escribe_una_prioridad_por_candidato_ordenada() -> None:
    first = s.candidate(s.vp1_stretch(), candidate_id="ffffffffffffffff")
    second = s.candidate(s.vp1_stretch(), candidate_id="0000000000000000")
    candidates = _Candidates(s.candidate_report([first, second]))
    use_case, sink = _use_case(candidates, _Layers(s.e1_trails()))
    report = use_case.execute(s.CODE)
    assert report is not None
    assert sink.written == [report]
    assert report.status == "calculada"
    assert report.method == NETWORK_PRIORITY_METHOD
    assert report.boundary_provenance == s.BOUNDARY_PROVENANCE
    assert [p.candidate_id for p in report.priorities] == [
        "0000000000000000",
        "ffffffffffffffff",
    ]
    assert all(p.outcome == "une_partes" and p.score == 2 for p in report.priorities)
    assert [(layer.source, layer.trail_count) for layer in report.layers] == [
        (s.IGN, 2),
        (s.VIA, 1),
    ]


@pytest.mark.parametrize(
    ("missing", "label"),
    [(s.IGN, "sin capa de camino actual"), (s.VIA, "sin capa de vías pecuarias")],
)
def test_capa_ausente_deja_el_informe_sin_datos(missing: SourceKind, label: str) -> None:
    candidates = _Candidates(s.candidate_report([s.candidate(s.vp1_stretch())]))
    boundaries = s.Boundaries()
    use_case, sink = _use_case(candidates, _Layers(s.e1_trails(), missing=[missing]), boundaries)
    report = use_case.execute(s.CODE)
    assert report is not None and sink.written == [report]
    assert report.status == "sin_datos"
    assert report.reason is not None and report.reason.startswith(label)
    assert report.boundary_provenance is None
    assert [layer.source for layer in report.layers] == [
        src for src in (s.IGN, s.VIA) if src != missing
    ]
    (priority,) = report.priorities
    assert priority.status == "sin_datos" and priority.score is None
    assert priority.reason == report.reason
    assert boundaries.calls == []  # sin capa no se pide el límite


def test_limite_no_utilizable_deja_el_informe_sin_datos() -> None:
    candidates = _Candidates(s.candidate_report([s.candidate(s.vp1_stretch())]))
    use_case, _ = _use_case(candidates, _Layers(s.e1_trails()), _UnusableBoundaries())
    report = use_case.execute(s.CODE)
    assert report is not None and report.status == "sin_datos"
    assert report.reason is not None and report.reason.startswith("sin límite municipal: ")
    assert report.priorities[0].score is None


def test_limite_inexistente_deja_el_informe_sin_datos() -> None:
    candidates = _Candidates(s.candidate_report([s.candidate(s.vp1_stretch())]))
    use_case, _ = _use_case(candidates, _Layers(s.e1_trails()), s.Boundaries(missing=[s.CODE]))
    report = use_case.execute(s.CODE)
    assert report is not None and report.status == "sin_datos"
    assert report.reason is not None and report.reason.startswith("sin límite municipal")


def test_capa_vacia_esta_disponible() -> None:
    candidates = _Candidates(s.candidate_report([s.e5_candidate()]))
    use_case, _ = _use_case(candidates, _Layers(s.e5_trails()))
    report = use_case.execute(s.CODE)
    assert report is not None and report.status == "calculada"
    assert (s.VIA, 0) in [(layer.source, layer.trail_count) for layer in report.layers]
    assert report.priorities[0].outcome == "une_partes"


def test_otro_error_de_capa_se_propaga_y_no_escribe() -> None:
    candidates = _Candidates(s.candidate_report([s.candidate(s.vp1_stretch())]))
    use_case, sink = _use_case(candidates, _Layers(s.e1_trails(), broken=[s.VIA]))
    with pytest.raises(RuntimeError):
        use_case.execute(s.CODE)
    assert sink.written == []


def test_fichero_de_candidatos_roto_se_propaga() -> None:
    use_case, sink = _use_case(_Candidates(error=True), _Layers(s.e1_trails()))
    with pytest.raises(CutCandidateFileError):
        use_case.execute(s.CODE)
    assert sink.written == []


def test_candidato_de_otro_municipio_es_error() -> None:
    other = s.candidate(s.vp1_stretch(), code="28019")
    report = s.candidate_report([other], code=s.CODE)
    use_case, sink = _use_case(_Candidates(report), _Layers(s.e1_trails()))
    with pytest.raises(ValueError, match="otro municipio"):
        use_case.execute(s.CODE)
    assert sink.written == []


def test_informe_de_otro_municipio_es_error() -> None:
    report = s.candidate_report([], code="28019")
    use_case, _ = _use_case(_Candidates(report), _Layers(s.e1_trails()))
    with pytest.raises(ValueError, match="otro municipio"):
        use_case.execute(s.CODE)


def test_municipio_sin_candidatos_escribe_informe_vacio() -> None:
    use_case, sink = _use_case(_Candidates(s.candidate_report([])), _Layers(s.e1_trails()))
    report = use_case.execute(s.CODE)
    assert report is not None and report.priorities == ()
    assert sink.written == [report]
