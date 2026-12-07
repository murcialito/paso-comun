"""Caso de uso de la señal `barrera_osm` (historia #644) con dobles: sin ficheros ni red."""

from collections.abc import Sequence

import pytest

from parcel_intel.application.barrier_signal import ComputeBarrierSignalUseCase
from parcel_intel.domain.barrier_signal import BARRIER_SIGNAL_METHOD, MunicipalBarrierReport
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.physical_barrier import BarrierDownload, BarrierKind, PhysicalBarrier
from parcel_intel.ports.errors import CutCandidateFileError, MunicipalBoundaryUnusableError
from parcel_intel.ports.physical_barrier import BarrierDataUnavailableError
from tests import barrier_signal_support as s
from tests import cut_signal_support as cs

STRETCH = s.line((1000.0, 0.0), (1200.0, 0.0))


class _Candidates:
    def __init__(self, report: MunicipalCutCandidateReport | None, broken: bool = False) -> None:
        self._report = report
        self._broken = broken

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        if self._broken:
            raise CutCandidateFileError("x.geojson", "roto")
        return self._report


class _Barriers:
    def __init__(
        self, barriers: Sequence[PhysicalBarrier] = (), missing: Sequence[BarrierKind] = ()
    ):
        self._downloads = s.downloads(barriers, missing=missing)
        self._missing = tuple(missing)
        self.requests: list[tuple[BBox, BarrierKind]] = []

    def get_barriers_in_bbox(self, bbox: BBox, kind: BarrierKind) -> BarrierDownload:
        self.requests.append((bbox, kind))
        if kind in self._missing:
            raise BarrierDataUnavailableError("sin caché de OSM; ejecuta osm-barreras-municipios")
        return self._downloads[kind]


class _Boundaries:
    def __init__(self, unusable: bool = False) -> None:
        self._unusable = unusable

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        if self._unusable:
            raise MunicipalBoundaryUnusableError("límite no cacheado y sin red")
        return [MunicipalBoundary(c, "Sintético", cs.rect(*s.BOX), cs.CADASTRE) for c in ine_codes]


class _Sink:
    def __init__(self) -> None:
        self.written: list[MunicipalBarrierReport] = []

    def write(self, report: MunicipalBarrierReport) -> None:
        self.written.append(report)


def _report(*candidates: CutCandidate) -> MunicipalCutCandidateReport:
    return MunicipalCutCandidateReport(
        municipality_code=s.CODE,
        method=CUT_METHOD,
        discrepancy_criterion_id="x",
        base_record_ids=("r1",),
        signals=(),
        candidates=tuple(candidates),
    )


def _use_case(
    candidates: _Candidates,
    barriers: _Barriers | None = None,
    discrepancies: cs.ReportSource | None = None,
    boundaries: _Boundaries | None = None,
) -> tuple[ComputeBarrierSignalUseCase, _Sink, _Barriers]:
    sink = _Sink()
    barriers = barriers or _Barriers([s.barrier("gate", (1100.0, 4.0))])
    discrepancies = discrepancies or cs.ReportSource(cs.report_of(cs.base_record("r1", STRETCH)))
    use_case = ComputeBarrierSignalUseCase(
        candidates=candidates,
        discrepancies=discrepancies,
        boundaries=boundaries or _Boundaries(),
        barriers=barriers,
        sink=sink,
    )
    return use_case, sink, barriers


def test_sin_fichero_de_candidatos_devuelve_none_y_no_escribe() -> None:
    use_case, sink, barriers = _use_case(_Candidates(None))
    assert use_case.execute(s.CODE) is None
    assert sink.written == [] and barriers.requests == []


def test_fichero_de_candidatos_roto_se_propaga() -> None:
    use_case, sink, _ = _use_case(_Candidates(None, broken=True))
    with pytest.raises(CutCandidateFileError):
        use_case.execute(s.CODE)
    assert sink.written == []


def test_una_lectura_por_candidato_en_el_orden_del_fichero_y_procedencias() -> None:
    first = s.candidate(STRETCH, candidate_id="ffffffffffffffff")
    second = s.candidate(STRETCH, candidate_id="0000000000000000")
    use_case, sink, barriers = _use_case(_Candidates(_report(first, second)))
    result = use_case.execute(s.CODE)
    assert result is not None and sink.written == [result]
    assert [r.candidate_id for r in result.readings] == ["ffffffffffffffff", "0000000000000000"]
    assert all(r.status == "con_barrera" and r.review_confidence == 0.498 for r in result.readings)
    assert result.method == BARRIER_SIGNAL_METHOD
    assert [p.url.rsplit("=", 1)[1] for p in result.provenance] == [
        "gate",
        "fence",
        "access_private",
        "access_no",
    ]
    assert [kind for _, kind in barriers.requests] == [
        "gate",
        "fence",
        "access_private",
        "access_no",
    ]


def test_sin_cache_de_un_tipo_todos_sin_datos_con_el_motivo_literal() -> None:
    use_case, sink, _ = _use_case(
        _Candidates(_report(s.candidate(STRETCH))), _Barriers(missing=["fence"])
    )
    result = use_case.execute(s.CODE)
    assert result is not None and sink.written == [result]
    assert [r.status for r in result.readings] == ["sin_datos"]
    assert result.readings[0].reason == (
        "sin caché de OSM de fence; ejecuta osm-barreras-municipios en local"
    )
    assert result.readings[0].review_confidence == result.readings[0].confidence
    assert result.provenance == ()


def test_sin_limite_municipal_es_sin_datos() -> None:
    use_case, _, barriers = _use_case(
        _Candidates(_report(s.candidate(STRETCH))), boundaries=_Boundaries(unusable=True)
    )
    result = use_case.execute(s.CODE)
    assert result is not None
    assert result.readings[0].status == "sin_datos"
    assert (result.readings[0].reason or "").startswith("sin límite municipal")
    assert barriers.requests == []


def test_registro_base_ausente_solo_afecta_a_su_candidato() -> None:
    good = s.candidate(STRETCH, candidate_id="aaaaaaaaaaaaaaaa")
    orphan = s.candidate(STRETCH, candidate_id="bbbbbbbbbbbbbbbb", discrepancy_id="r9")
    use_case, _, _ = _use_case(_Candidates(_report(good, orphan)))
    result = use_case.execute(s.CODE)
    assert result is not None
    assert [r.status for r in result.readings] == ["con_barrera", "sin_datos"]
    assert "registro de discrepancia base" in (result.readings[1].reason or "")


def test_sin_informe_de_discrepancias_todos_sin_datos() -> None:
    use_case, _, _ = _use_case(
        _Candidates(_report(s.candidate(STRETCH))), discrepancies=cs.ReportSource(None)
    )
    result = use_case.execute(s.CODE)
    assert result is not None
    assert result.readings[0].status == "sin_datos"
    assert "discrepancias" in (result.readings[0].reason or "")


def test_la_semianchura_sale_de_la_geometria_del_sujeto() -> None:
    strip = cs.rect(0.0, 0.0, 400.0, 40.0)  # h = 16000 / 880 ≈ 18,18
    record = cs.base_record("r1", STRETCH)
    from dataclasses import replace

    evidence = replace(record.trails[0], geometry=strip)
    record = replace(record, trails=(evidence,))
    use_case, _, _ = _use_case(
        _Candidates(_report(s.candidate(s.line((100.0, 20.0), (300.0, 20.0))))),
        _Barriers([s.barrier("gate", (200.0, 40.0))]),
        cs.ReportSource(cs.report_of(record)),
    )
    result = use_case.execute(s.CODE)
    assert result is not None
    # el tramo es el pseudo-eje (y=20); la cancela en el borde (y=40) queda a 20 - 18,18
    assert result.readings[0].barriers[0].distance_m == pytest.approx(20.0 - 16000 / 880, abs=0.01)
