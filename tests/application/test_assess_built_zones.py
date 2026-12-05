"""Caso de uso de la marca de zona edificada (historia #414), con dobles en memoria."""

from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.assess_built_zones import AssessBuiltZonesUseCase
from parcel_intel.domain.built_zone import (
    ConstructionFootprint,
    ConstructionsInArea,
    MunicipalBuiltZoneReport,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import BBox, MultiLineGeometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.ports.errors import (
    CadastralServiceError,
    InternalReportRequiredError,
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
    TruncatedAreaQueryError,
)
from tests.cut_signal_support import Boundaries, ReportSource, base_record, line, rect

INE = "28043"
ID1 = "1111111111111111"
ID2 = "2222222222222222"
TILE = 900.0
MUNICIPALITY = (0.0, 0.0, 1800.0, 900.0)  # dos teselas: (0..900) y (900..1800)
LEFT: BBox = (0.0, 0.0, 900.0, 900.0)
RIGHT: BBox = (900.0, 0.0, 1800.0, 900.0)
PROVENANCE = Provenance(
    "catastro_wfs_bu_edificios", "https://example.invalid/bu", date(2026, 11, 30)
)


class _Constructions:
    def __init__(
        self,
        footprints: Sequence[ConstructionFootprint] = (),
        failing: dict[BBox, Exception] | None = None,
    ) -> None:
        self._footprints = tuple(footprints)
        self._failing = failing or {}
        self.requests: list[BBox] = []

    def get_constructions_in_bbox(self, bbox: BBox) -> ConstructionsInArea:
        self.requests.append(bbox)
        if bbox in self._failing:
            raise self._failing[bbox]
        return ConstructionsInArea(self._footprints, (PROVENANCE,))


class _Sink:
    def __init__(self) -> None:
        self.written: list[MunicipalBuiltZoneReport] = []

    def write(self, report: MunicipalBuiltZoneReport) -> None:
        self.written.append(report)


class _NoBoundary:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        raise self._error


def _report(*shapes: MultiLineGeometry, redacted: bool = False) -> MunicipalDiscrepancyReport:
    records = tuple(base_record(rid, shape) for rid, shape in zip((ID1, ID2), shapes, strict=False))
    return MunicipalDiscrepancyReport(INE, "discrepancia_trazados@2", (), records, redacted)


def _use_case(
    report: MunicipalDiscrepancyReport | None,
    constructions: _Constructions,
    boundaries: object = None,
) -> tuple[AssessBuiltZonesUseCase, _Sink]:
    sink = _Sink()
    use_case = AssessBuiltZonesUseCase(
        ReportSource(report),
        constructions,
        boundaries if boundaries is not None else Boundaries(MUNICIPALITY),  # type: ignore[arg-type]
        sink,
        TILE,
    )
    return use_case, sink


def test_sin_informe_no_escribe() -> None:
    use_case, sink = _use_case(None, _Constructions())
    assert use_case.execute(INE) is None
    assert sink.written == []


def test_informe_publicable_es_un_error() -> None:
    use_case, sink = _use_case(
        _report(line((10.0, 10.0), (20.0, 10.0)), redacted=True), _Constructions()
    )
    with pytest.raises(InternalReportRequiredError):
        use_case.execute(INE)
    assert sink.written == []


def test_pide_cada_tesela_que_toca_un_trozo_ampliado_una_vez() -> None:
    constructions = _Constructions()
    # Trozo 1 en la tesela izquierda a 5 m del borde: ampliado 25 m toca la derecha.
    # Trozo 2 también en la izquierda: la izquierda no se repite.
    use_case, sink = _use_case(
        _report(line((100.0, 100.0), (895.0, 100.0)), line((100.0, 300.0), (200.0, 300.0))),
        constructions,
    )
    report = use_case.execute(INE)
    assert constructions.requests == [LEFT, RIGHT]
    assert report is not None
    assert report.tiles_requested == 2
    assert report.construction_provenance == (PROVENANCE,)
    assert sink.written == [report]


def test_sin_indicios_no_pide_nada_ni_el_limite() -> None:
    constructions = _Constructions()
    use_case, _sink = _use_case(_report(), constructions, _NoBoundary(AssertionError("no se pide")))
    report = use_case.execute(INE)
    assert report is not None
    assert (report.stretches, report.indicio_count, constructions.requests) == ((), 0, [])


def test_tesela_fallida_deja_sin_datos_solo_los_trozos_que_toca() -> None:
    constructions = _Constructions(
        [ConstructionFootprint("edificio", rect(100.0, 290.0, 300.0, 295.0))],
        failing={RIGHT: TruncatedAreaQueryError(RIGHT, 9, 3)},
    )
    use_case, _sink = _use_case(
        _report(line((100.0, 100.0), (1000.0, 100.0)), line((100.0, 300.0), (300.0, 300.0))),
        constructions,
    )
    report = use_case.execute(INE)
    assert report is not None
    first, second = report.stretches
    assert first.assessment.mark == "sin_datos"
    assert first.assessment.reason is not None
    assert first.assessment.reason.startswith("tesela de Catastro sin datos: ")
    assert second.assessment.mark == "si"
    assert report.tiles_failed == 1


@pytest.mark.parametrize(
    "error",
    [MunicipalBoundaryNotFoundError([INE]), MunicipalBoundaryUnusableError("sin red")],
)
def test_limite_no_disponible_deja_todo_sin_datos_y_se_escribe(error: Exception) -> None:
    constructions = _Constructions()
    use_case, sink = _use_case(
        _report(line((10.0, 10.0), (20.0, 10.0))), constructions, _NoBoundary(error)
    )
    report = use_case.execute(INE)
    assert report is not None
    assert [s.assessment.mark for s in report.stretches] == ["sin_datos"]
    reason = report.stretches[0].assessment.reason or ""
    assert reason.startswith("límite municipal del IGN no disponible: ")
    assert constructions.requests == []
    assert sink.written == [report]


def test_otro_error_de_tesela_se_propaga() -> None:
    constructions = _Constructions(failing={LEFT: RuntimeError("roto")})
    use_case, sink = _use_case(_report(line((10.0, 10.0), (20.0, 10.0))), constructions)
    with pytest.raises(RuntimeError):
        use_case.execute(INE)
    assert sink.written == []


def test_servicio_que_falla_es_tesela_sin_datos() -> None:
    constructions = _Constructions(failing={LEFT: CadastralServiceError("x")})
    use_case, _sink = _use_case(_report(line((10.0, 10.0), (20.0, 10.0))), constructions)
    report = use_case.execute(INE)
    assert report is not None
    assert report.stretches[0].assessment.mark == "sin_datos"


def test_solo_indicios_publicables_y_en_orden() -> None:
    private = base_record("3333333333333333", line((10.0, 50.0), (20.0, 50.0)), kind="catastro_vt")
    public = base_record(ID1, line((10.0, 10.0), (20.0, 10.0)))
    report_in = MunicipalDiscrepancyReport(
        INE, "discrepancia_trazados@2", (), (private, public), False
    )
    use_case, _sink = _use_case(report_in, _Constructions())
    report = use_case.execute(INE)
    assert report is not None
    assert [(s.record_id, s.piece_index) for s in report.stretches] == [(ID1, 0)]
    assert report.indicio_count == 1
    assert report.discrepancy_criterion_id == "discrepancia_trazados@2"
