"""Caso de uso de planeamiento por trozo (historia #415), con dobles en memoria."""

from collections.abc import Sequence

import pytest

from parcel_intel.application.assess_planning_stretches import (
    LAYER_EMPTY_REASON,
    LAYER_MISSING_REASON,
    AssessPlanningStretchesUseCase,
)
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.geometry import Line, PolygonPart
from parcel_intel.domain.planning_polygon import (
    PlanningCategory,
)
from parcel_intel.domain.planning_stretch import (
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    PlanningCoverInconsistentError,
    PlanningLayerPolygon,
    PlanningLayerSnapshot,
)
from parcel_intel.ports.errors import (
    InternalReportRequiredError,
    PlanningLayerInvalidError,
    PlanningLayerUnavailableError,
)
from tests.cut_signal_support import ReportSource, base_record, line, rect, report_of
from tests.fixtures.planeamiento_trozos.escenario import IDEM

C = PlanningContextCategory
ID1 = "1111111111111111"
ID2 = "2222222222222222"


class _Layers:
    def __init__(self, snapshot: PlanningLayerSnapshot | Exception) -> None:
        self._snapshot = snapshot

    def read(self, municipality_code: str) -> PlanningLayerSnapshot:
        if isinstance(self._snapshot, Exception):
            raise self._snapshot
        return self._snapshot


class _Cover:
    """Doble del port: devuelve lo que se le diga y guarda las llamadas."""

    def __init__(self, rows: tuple[tuple[float, ...], ...] | None = None) -> None:
        self.rows = rows
        self.calls: list[tuple[list[Line], list[tuple[PolygonPart, ...]]]] = []

    def lengths_inside(
        self, lines: Sequence[Line], zones: Sequence[tuple[PolygonPart, ...]]
    ) -> tuple[tuple[float, ...], ...]:
        self.calls.append((list(lines), list(zones)))
        if self.rows is not None:
            return self.rows
        return tuple(tuple(0.0 for _ in zones) for _ in lines)


class _Intervals:
    """Doble de `LineZoneIntervalsPort` (#706): devuelve lo que se le diga y guarda las
    llamadas."""

    def __init__(self, rows: tuple[tuple[tuple[float, float], ...], ...] | None = None) -> None:
        self.rows = rows
        self.calls: list[frozenset[int]] = []

    def intervals_inside(
        self,
        lines: Sequence[Line],
        zones: Sequence[tuple[PolygonPart, ...]],
        selected: frozenset[int],
    ) -> tuple[tuple[tuple[float, float], ...], ...]:
        self.calls.append(selected)
        if self.rows is not None:
            return self.rows
        return tuple(() for _ in lines)


class _Sink:
    def __init__(self) -> None:
        self.reports: list[MunicipalPlanningStretchReport] = []

    def write(self, report: MunicipalPlanningStretchReport) -> None:
        self.reports.append(report)


def _snapshot(*polygons: PlanningLayerPolygon) -> PlanningLayerSnapshot:
    return PlanningLayerSnapshot("28043", polygons, IDEM, "a" * 64)


def parts(x0: float, y0: float, x1: float, y1: float) -> tuple[PolygonPart, ...]:
    return (PolygonPart(rect(x0, y0, x1, y1).rings[0]),)


BIG = PlanningLayerPolygon(
    "big", PlanningCategory.NO_URBANIZABLE, "Suelo No Urbanizable", "", parts(0, 0, 100, 100)
)
SMALL = PlanningLayerPolygon(
    "small", PlanningCategory.URBANO, "Suelo Urbano", "", parts(10, 10, 20, 20)
)
REPORT = report_of(
    base_record(ID1, line((0.0, 15.0), (50.0, 15.0))),
    base_record(ID2, line((0.0, 50.0), (10.0, 50.0)), kind="catastro_vt"),
)


def _run(
    layers: _Layers,
    cover: _Cover | None = None,
    report: object = REPORT,
    intervals: _Intervals | None = None,
) -> tuple[MunicipalPlanningStretchReport | None, _Sink, _Cover]:
    sink = _Sink()
    cover = cover or _Cover()
    use_case = AssessPlanningStretchesUseCase(
        ReportSource(report),  # type: ignore[arg-type]
        layers,
        cover,
        intervals or _Intervals(),
        sink,
    )
    return use_case.execute("28043"), sink, cover


def test_sin_informe_no_escribe() -> None:
    result, sink, _ = _run(_Layers(_snapshot(BIG)), report=None)
    assert result is None
    assert sink.reports == []


def test_informe_publicable_es_error() -> None:
    with pytest.raises(InternalReportRequiredError):
        _run(_Layers(_snapshot(BIG)), report=redact_for_publication(REPORT))


def test_una_sola_llamada_con_las_zonas_en_orden_de_menor_area() -> None:
    cover = _Cover(rows=((10.0, 40.0),))
    result, sink, _ = _run(_Layers(_snapshot(BIG, SMALL)), cover)
    assert result is not None and sink.reports == [result]
    [(lines, zones)] = cover.calls
    assert len(lines) == 1  # el indicio de Catastro no se evalúa
    assert zones == [SMALL.parts, BIG.parts]
    [item] = result.stretches
    assert item.metres_of(C.SUELO_URBANO) == 10.0
    assert item.metres_of(C.NO_URBANIZABLE) == 40.0
    assert item.predominant is C.NO_URBANIZABLE
    assert result.indicio_count == 1
    assert result.layer_status == "disponible"
    assert result.layer_polygon_count == 2
    assert result.layer_sha256 == "a" * 64


def test_capa_ausente_y_capa_vacia_dan_sin_datos() -> None:
    missing, _, cover = _run(_Layers(PlanningLayerUnavailableError("28043", "sin fichero")))
    assert missing is not None
    assert cover.calls == []
    assert [s.reason for s in missing.stretches] == [LAYER_MISSING_REASON]
    assert (missing.layer_status, missing.layer_sha256) == ("sin_datos", None)
    empty, _, _ = _run(_Layers(_snapshot()))
    assert empty is not None
    assert [s.reason for s in empty.stretches] == [LAYER_EMPTY_REASON]
    assert empty.layer_sha256 == "a" * 64


def test_clasificacion_desconocida_no_aborta_ni_se_asigna_a_una_clase() -> None:
    odd = PlanningLayerPolygon(
        "odd", PlanningCategory.URBANIZABLE, "Urbanizable Raro", "", parts(10, 10, 20, 20)
    )
    cover = _Cover(rows=((30.0, 5.0),))  # zonas en orden de menor área: odd, big
    result, sink, _ = _run(_Layers(_snapshot(BIG, odd)), cover)
    assert result is not None and sink.reports == [result]
    [item] = result.stretches
    assert result.layer_unclassifiable_polygon_count == 1
    assert item.metres_of(C.NO_URBANIZABLE) == 5.0
    assert all(item.metres_of(c) == 0.0 for c in C if c not in (C.NO_URBANIZABLE, C.SIN_CLASIFICAR))
    assert item.metres_of(C.SIN_CLASIFICAR) == pytest.approx(45.0)  # el resto, no 30 + 15


@pytest.mark.parametrize(
    "error",
    [
        PlanningLayerInvalidError("28043", "id repetido"),
    ],
)
def test_errores_que_se_propagan_sin_escribir(error: Exception) -> None:
    layers = _Layers(error)
    sink = _Sink()
    use_case = AssessPlanningStretchesUseCase(
        ReportSource(REPORT), layers, _Cover(), _Intervals(), sink
    )
    with pytest.raises(type(error)):
        use_case.execute("28043")
    assert sink.reports == []


def test_cruce_incoherente_falla() -> None:
    with pytest.raises(PlanningCoverInconsistentError):
        _run(_Layers(_snapshot(BIG)), _Cover(rows=((60.0,),)))
    with pytest.raises(ValueError, match="forma"):
        _run(_Layers(_snapshot(BIG)), _Cover(rows=()))


def test_sin_indicios_publicables_no_llama_al_port() -> None:
    only_private = report_of(base_record(ID2, line((0.0, 1.0), (5.0, 1.0)), kind="catastro_vt"))
    result, _, cover = _run(_Layers(_snapshot(BIG)), report=only_private)
    assert result is not None
    assert result.stretches == ()
    assert cover.calls == []


INFRA = PlanningLayerPolygon(
    "infra",
    PlanningCategory.NO_URBANIZABLE,
    "Suelo No Urbanizable Protegido",
    "Suelo No Urbanizable Protegido. Infraestructuras",
    parts(30, 0, 40, 100),
)


def test_sin_poligonos_de_infraestructuras_no_llama_al_port() -> None:
    intervals = _Intervals()
    result, _, _ = _run(_Layers(_snapshot(BIG, SMALL)), intervals=intervals)
    assert intervals.calls == []
    assert result is not None
    assert [s.infrastructure for s in result.stretches] == [()]
    assert result.layer_infrastructure_polygon_count == 0


def test_con_infraestructuras_pasa_los_indices_y_guarda_los_intervalos() -> None:
    intervals = _Intervals(rows=(((30.0, 40.0),),))
    cover = _Cover(rows=((10.0, 40.0),))  # INFRA (menor) y BIG
    result, _, _ = _run(_Layers(_snapshot(BIG, INFRA)), cover, intervals=intervals)
    assert intervals.calls == [frozenset({0})]
    assert result is not None
    [item] = result.stretches
    assert item.infrastructure == ((30.0, 40.0),)
    assert item.metres_of(C.NO_URBANIZABLE) == 50.0  # sigue siendo no_urbanizable
    assert result.layer_infrastructure_polygon_count == 1


def test_infraestructura_por_encima_del_no_urbanizable_falla() -> None:
    intervals = _Intervals(rows=(((0.0, 45.0),),))
    cover = _Cover(rows=((10.0, 0.0),))
    with pytest.raises(PlanningCoverInconsistentError):
        _run(_Layers(_snapshot(BIG, INFRA)), cover, intervals=intervals)
