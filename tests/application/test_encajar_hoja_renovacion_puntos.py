"""Caso de uso del encaje por puntos de control (historia #384) con dobles en memoria: una afín
sintética exacta, sin PDF ni pyproj. También el despacho por método de `FitRenovationSheets`."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime

import pytest

from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.application.fit_renovation_sheet_points import FitRenovationSheetByPoints
from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    CrossMeasurement,
    DatumOperation,
    DeclaredCross,
    DeclaredCrs,
    FitMethod,
    GridAxes,
    PixelPoint,
    SheetApproval,
    SheetFitReport,
    SheetImageInfo,
    SheetSpec,
)
from parcel_intel.domain.renovation_sheet_points import (
    MarginReading,
    PointFitReport,
    PointSheetSpec,
    SheetControlPoint,
)
from parcel_intel.ports.errors import CuratedSheetFormatError, SheetFitSinkError

TRUTH = AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, -0.635)
WIDTH, HEIGHT = 3200, 2400
SHIFT = (-109.4, -207.6)  # el doble de datum: ED50 -> ETRS89 es una traslación
UNIT = "99999-2R-A"
PIXELS = [
    (400.0, 350.0),
    (1600.0, 300.0),
    (2850.0, 420.0),
    (300.0, 1250.0),
    (1650.0, 1150.0),
    (2950.0, 1300.0),
    (450.0, 2100.0),
    (1500.0, 2150.0),
]


def _spec(unit_id: str = UNIT) -> PointSheetSpec:
    return PointSheetSpec(
        unit_id=unit_id,
        municipality_code="99999",
        product="2R",
        polygon=1,
        sheet_label=unit_id.split("-")[-1],
        pdf="h.pdf",
        pdf_sha256="a" * 64,
        image_sha256="b" * 64,
        image_width_px=WIDTH,
        image_height_px=HEIGHT,
        provenance_file="p.json",
        accessed_at=date(2026, 11, 29),
        scale_denominator=5000,
        declared_crs="EPSG:23030",
        fitted_by="persona",
        fitted_at=datetime(2026, 11, 29, tzinfo=UTC),
    )


def _points() -> tuple[SheetControlPoint, ...]:
    return tuple(
        SheetControlPoint(
            f"P{k:02d}",
            PixelPoint(col, row),
            TRUTH.apply(col, row),
            "PNOA 2009",
            "cruce_caminos",
            "retenido",
            None,
        )
        for k, (col, row) in enumerate(PIXELS, start=1)
    )


def _checks() -> tuple[CheckPoint, ...]:
    return tuple(
        CheckPoint(f"K{k:02d}", PixelPoint(c, r), TRUTH.apply(c, r), "PNOA 2023")
        for k, (c, r) in enumerate([(1000.0, 800.0), (2300.0, 1700.0), (900.0, 1750.0)], 1)
    )


def _readings() -> tuple[MarginReading, ...]:
    """Lecturas en ED50: la coordenada ETRS89 menos el desplazamiento del doble de datum."""
    e = TRUTH.apply(600.0, 0.0)[0] - SHIFT[0]
    n = TRUTH.apply(0.0, 600.0)[1] - SHIFT[1]
    return (
        MarginReading("M01", "E", PixelPoint(600.0, 0.0), e),
        MarginReading("M02", "N", PixelPoint(0.0, 600.0), n),
    )


@dataclass
class FakeCurated:
    specs: dict[str, PointSheetSpec]
    points: dict[str, tuple[SheetControlPoint, ...]]
    checks: dict[str, tuple[CheckPoint, ...]] = field(default_factory=dict)
    readings: dict[str, tuple[MarginReading, ...]] = field(default_factory=dict)
    approvals: dict[str, SheetApproval] = field(default_factory=dict)
    provenance: list[str] = field(default_factory=list)

    def list_units(self) -> tuple[str, ...]:
        return tuple(sorted(self.specs))

    def read_method(self, unit_id: str) -> FitMethod:
        return "puntos_control_pnoa"

    def read_sheet(self, unit_id: str) -> SheetSpec:
        raise AssertionError("unidad por puntos")

    def read_declared_crosses(self, unit_id: str) -> tuple[DeclaredCross, ...]:
        raise AssertionError("unidad por puntos")

    def read_point_sheet(self, unit_id: str) -> PointSheetSpec:
        return self.specs[unit_id]

    def read_control_points(self, unit_id: str) -> tuple[SheetControlPoint, ...]:
        return self.points[unit_id]

    def read_check_points(self, unit_id: str) -> tuple[CheckPoint, ...]:
        return self.checks.get(unit_id, ())

    def read_margin_readings(self, unit_id: str) -> tuple[MarginReading, ...]:
        return self.readings.get(unit_id, ())

    def read_approval(self, unit_id: str) -> SheetApproval | None:
        return self.approvals.get(unit_id)

    def check_provenance(self, spec: SheetSpec | PointSheetSpec) -> None:
        self.provenance.append(spec.unit_id)


class NoCrossRaster:
    """Solo da `info`: el método por puntos nunca busca cruces."""

    def __init__(self, width: int = WIDTH) -> None:
        self._info = SheetImageInfo("a" * 64, "b" * 64, width, HEIGHT, 0, (200.0, 200.0))

    @property
    def info(self) -> SheetImageInfo:
        return self._info

    def locate_cross(
        self, near: PixelPoint, radius_px: float, arm_px: float, axes: GridAxes
    ) -> CrossMeasurement | None:
        raise AssertionError("el método por puntos no busca cruces")


@dataclass
class FakeRasters:
    raster: NoCrossRaster = field(default_factory=NoCrossRaster)
    opened: list[tuple[str, str, str, float]] = field(default_factory=list)

    def open(self, pdf: str, pdf_sha256: str, image_sha256: str, min_score: float) -> NoCrossRaster:
        self.opened.append((pdf, pdf_sha256, image_sha256, min_score))
        return self.raster


class ShiftDatum:
    def __init__(self) -> None:
        self.calls: list[DeclaredCrs] = []

    def to_etrs89(
        self, points: Sequence[tuple[float, float]], crs: DeclaredCrs
    ) -> tuple[tuple[float, float], ...]:
        self.calls.append(crs)
        if crs == "EPSG:25830":
            return tuple((x, y) for x, y in points)
        return tuple((x + SHIFT[0], y + SHIFT[1]) for x, y in points)

    def operation(self, crs: DeclaredCrs) -> DatumOperation:
        return DatumOperation(f"op {crs}", 1.5)


@dataclass
class FakeSink:
    written: list[str] = field(default_factory=list)
    fail: bool = False

    def write(self, report: SheetFitReport) -> str:
        raise AssertionError("unidad por puntos")

    def write_points(self, report: PointFitReport) -> str:
        if self.fail:
            raise SheetFitSinkError("el fichero pasaría de 200000 bytes")
        self.written.append(report.spec.unit_id)
        return f"salida/{report.spec.unit_id}"


def _curated(**changes: object) -> FakeCurated:
    curated = FakeCurated(
        specs={UNIT: _spec()},
        points={UNIT: _points()},
        checks={UNIT: _checks()},
        readings={UNIT: _readings()},
    )
    for key, value in changes.items():
        setattr(curated, key, value)
    return curated


def _run(
    curated: FakeCurated, rasters: FakeRasters | None = None, sink: FakeSink | None = None
) -> tuple[FitRenovationSheets, FakeSink, FakeRasters, ShiftDatum]:
    rasters = rasters or FakeRasters()
    sink = sink or FakeSink()
    datum = ShiftDatum()
    return FitRenovationSheets(curated, rasters, datum, sink), sink, rasters, datum


def test_unidad_aceptable_se_escribe_por_write_points() -> None:
    curated = _curated()
    use_case, sink, rasters, datum = _run(curated)
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "escrito" and sink.written == [UNIT]
    assert outcome.written == f"salida/{UNIT}"
    assert curated.provenance == [UNIT]
    assert rasters.opened == [("h.pdf", "a" * 64, "b" * 64, 0.5)]
    report = outcome.report
    assert isinstance(report, PointFitReport) and report.fit is not None
    assert report.fit.rmse_m == pytest.approx(0.0, abs=1e-6)
    assert report.check.rmse_m == pytest.approx(0.0, abs=1e-6)
    assert report.margin.state == "confirmada"
    assert sorted(datum.calls) == ["EPSG:23030", "EPSG:25830"]
    assert report.datum == DatumOperation("op EPSG:23030", 1.5)
    assert len(report.hull_px) == 7 and report.approval == "pendiente"


def test_sin_ajuste_no_se_llama_al_datum() -> None:
    curated = _curated(points={UNIT: _points()[:4]})
    use_case, sink, _, datum = _run(curated)
    [outcome] = use_case.run([UNIT])
    report = outcome.report
    assert isinstance(report, PointFitReport)
    assert outcome.status == "rechazado" and report.fit is None and sink.written == []
    assert report.margin.state == "no_comprobada" and report.margin.reason == "sin ajuste"
    assert datum.calls == []


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {
                "points": {
                    UNIT: (replace(_points()[0], pixel=PixelPoint(3300.0, 1.0)),) + _points()[1:]
                }
            },
            "P01: cae fuera de la imagen",
        ),
        (
            {"checks": {UNIT: (replace(_checks()[0], pixel=PixelPoint(1.0, 2500.0)),)}},
            "K01: cae fuera de la imagen",
        ),
        (
            {"readings": {UNIT: (replace(_readings()[0], pixel=PixelPoint(3201.0, 0.0)),)}},
            "M01: cae fuera de la imagen",
        ),
    ],
)
def test_puntos_fuera_de_la_imagen(changes: dict[str, object], message: str) -> None:
    use_case, sink, _, _ = _run(_curated(**changes))
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "fallo" and outcome.message == message and sink.written == []


def test_ancho_distinto_y_aprobacion_de_otra_unidad() -> None:
    use_case, _, _, _ = _run(_curated(), rasters=FakeRasters(NoCrossRaster(width=3000)))
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "fallo" and "imagen_ancho_px no coincide" in (outcome.message or "")
    approval = SheetApproval(
        "99999-2R-B", "aprobado", "c" * 64, "persona", datetime(2026, 11, 29, tzinfo=UTC)
    )
    use_case, _, _, _ = _run(_curated(approvals={UNIT: approval}))
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "fallo" and outcome.message == (
        "aprobacion.json: unit_id no es el de la unidad"
    )


def test_aprobacion_vigente_y_caducada() -> None:
    curated = _curated()
    report = FitRenovationSheetByPoints(curated, FakeRasters(), ShiftDatum(), FakeSink()).assess(
        UNIT
    )
    approval = SheetApproval(
        UNIT, "aprobado", report.fingerprint, "persona", datetime(2026, 11, 29, tzinfo=UTC)
    )
    use_case, sink, _, _ = _run(_curated(approvals={UNIT: approval}))
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "escrito" and isinstance(outcome.report, PointFitReport)
    assert outcome.report.approval == "aprobada"
    stale = replace(approval, fingerprint_sha256="c" * 64)
    use_case, sink, _, _ = _run(_curated(approvals={UNIT: stale}))
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "caducado" and sink.written == []


def test_fallo_del_sink_y_lote() -> None:
    use_case, _, _, _ = _run(_curated(), sink=FakeSink(fail=True))
    [outcome] = use_case.run([UNIT])
    assert outcome.status == "fallo" and "200000 bytes" in (outcome.message or "")


def test_fallo_del_metodo_no_para_el_lote() -> None:
    class MixedCurated(FakeCurated):
        def read_method(self, unit_id: str) -> FitMethod:
            if unit_id == "99999-2R-B":
                raise CuratedSheetFormatError("cruces.csv", "no corresponde al método de la unidad")
            return "puntos_control_pnoa"

    curated = MixedCurated(
        specs={UNIT: _spec()}, points={UNIT: _points()}, checks={UNIT: _checks()}
    )
    use_case, sink, _, _ = _run(curated)
    outcomes = use_case.run(["99999-2R-B", UNIT])
    assert [o.status for o in outcomes] == ["fallo", "escrito"]
    assert outcomes[0].message == "cruces.csv: no corresponde al método de la unidad"
    assert isinstance(use_case.assess_any(UNIT), PointFitReport)
