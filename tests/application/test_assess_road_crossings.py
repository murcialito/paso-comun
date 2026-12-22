"""Caso de uso de isletas y cruces cortos (historia #850), con dobles en memoria."""

from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.assess_road_crossings import AssessRoadCrossingsUseCase
from parcel_intel.domain.geometry import Line, PolygonPart
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.road_crossing import MunicipalRoadCrossingReport, PavedRoadLayerSnapshot
from parcel_intel.ports.errors import InternalReportRequiredError
from tests.cut_signal_support import ReportSource, base_record, line, report_of

SNAP = PavedRoadLayerSnapshot(
    (((0.0, 0.0), (100.0, 0.0)),),
    Provenance("ign", "https://x.invalid", date(2026, 12, 1)),
    "a" * 64,
)
ROUND = PolygonPart(((0, 0), (20, 0), (20, 20), (0, 20), (0, 0)))


class _Layers:
    def __init__(self, snap: PavedRoadLayerSnapshot | None) -> None:
        self.snap = snap

    def read(self, municipality_code: str) -> PavedRoadLayerSnapshot | None:
        return self.snap

    def sha256(self, municipality_code: str) -> str | None:
        return None


class _Faces:
    def enclosed_faces(self, lines: Sequence[Line]) -> tuple[PolygonPart, ...]:
        return (ROUND,)


class _Intervals:
    def __init__(self) -> None:
        self.calls: list[tuple[int, frozenset[int]]] = []

    def intervals_inside(
        self,
        lines: Sequence[Line],
        zones: Sequence[tuple[PolygonPart, ...]],
        selected: frozenset[int],
    ) -> tuple[tuple[tuple[float, float], ...], ...]:
        self.calls.append((len(lines), selected))
        return tuple(((1.0, 3.0),) for _ in lines)


class _Sink:
    def __init__(self) -> None:
        self.reports: list[MunicipalRoadCrossingReport] = []

    def write(self, report: MunicipalRoadCrossingReport) -> None:
        self.reports.append(report)


def _case(
    snap: PavedRoadLayerSnapshot | None, report: object
) -> tuple[AssessRoadCrossingsUseCase, _Sink, _Intervals]:
    sink, intervals = _Sink(), _Intervals()
    use_case = AssessRoadCrossingsUseCase(
        ReportSource(report),  # type: ignore[arg-type]
        _Layers(snap),
        _Faces(),
        intervals,
        sink,
    )
    return use_case, sink, intervals


REPORT = report_of(
    base_record("1" * 16, line((10.0, -5.0), (10.0, 5.0))),
    base_record("2" * 16, line((50.0, 50.0), (60.0, 50.0)), kind="catastro_vt"),
)


def test_una_llamada_con_todas_las_isletas_y_un_trozo_por_indicio() -> None:
    use_case, sink, intervals = _case(SNAP, REPORT)
    result = use_case.execute("28043")
    assert result is not None and sink.reports == [result]
    assert intervals.calls == [(1, frozenset({0}))]
    [stretch] = result.stretches
    assert stretch.island == ((1.0, 3.0),) and stretch.short_crossing
    assert dict(result.islands_by_radius)["0-20"] == 1
    assert result.layer_sha256 == "a" * 64


def test_sin_capa_todo_sin_datos_y_se_escribe() -> None:
    use_case, sink, intervals = _case(None, REPORT)
    result = use_case.execute("28043")
    assert result is not None and len(sink.reports) == 1 and intervals.calls == []
    assert {s.status for s in result.stretches} == {"sin_datos"}
    assert result.layer_sha256 is None


def test_sin_informe_no_escribe_y_publicable_es_error() -> None:
    use_case, sink, _ = _case(SNAP, None)
    assert use_case.execute("28043") is None and sink.reports == []
    from parcel_intel.domain.discrepancy_policy import redact_for_publication

    use_case, _, _ = _case(SNAP, redact_for_publication(REPORT))
    with pytest.raises(InternalReportRequiredError):
        use_case.execute("28043")
