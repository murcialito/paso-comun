"""Caso de uso del encaje de hojas de renovación (historia #308) con dobles en memoria: una
rejilla sintética perfecta, sin PDF ni pyproj."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime

import pytest

from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    CrossMeasurement,
    DatumOperation,
    DeclaredCross,
    DeclaredCrs,
    DetectionParams,
    FitMethod,
    GridAxes,
    PixelPoint,
    SheetApproval,
    SheetFitReport,
    SheetImageInfo,
    SheetSpec,
    pixel_of,
)
from parcel_intel.domain.renovation_sheet_points import (
    MarginReading,
    PointFitReport,
    PointSheetSpec,
    SheetControlPoint,
)
from parcel_intel.ports.errors import CuratedSheetNotFoundError, SheetFitSinkError

TRUTH = AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, -0.635)
WIDTH, HEIGHT = 3200, 2400
NODES = [(467000 + 500 * i, 4436500 + 500 * j) for i in range(4) for j in range(3)]


def _spec(unit_id: str = "99999-2R-A") -> SheetSpec:
    return SheetSpec(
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
        declared_crs="EPSG:25830",
        grid_step_m=500,
        detection=DetectionParams(),
        fitted_by="persona",
        fitted_at=datetime(2026, 11, 29, tzinfo=UTC),
    )


def _anchors() -> tuple[DeclaredCross, ...]:
    a = pixel_of(TRUTH, 467000, 4436500)
    b = pixel_of(TRUTH, 468500, 4437500)
    return (
        DeclaredCross("C01", "ancla", PixelPoint(a.col + 20, a.row - 15), (467000, 4436500)),
        DeclaredCross("C02", "ancla", PixelPoint(b.col - 10, b.row + 25), (468500, 4437500)),
    )


@dataclass
class FakeCurated:
    specs: dict[str, SheetSpec]
    crosses: dict[str, tuple[DeclaredCross, ...]]
    checks: dict[str, tuple[CheckPoint, ...]] = field(default_factory=dict)
    approvals: dict[str, SheetApproval] = field(default_factory=dict)

    def list_units(self) -> tuple[str, ...]:
        return tuple(sorted(self.specs))

    # Métodos de #384 (encaje por puntos): estas unidades son todas por cuadrícula.
    def read_method(self, unit_id: str) -> FitMethod:
        return "cuadricula"

    def read_point_sheet(self, unit_id: str) -> PointSheetSpec:
        raise AssertionError("unidad por cuadrícula")

    def read_control_points(self, unit_id: str) -> tuple[SheetControlPoint, ...]:
        raise AssertionError("unidad por cuadrícula")

    def read_margin_readings(self, unit_id: str) -> tuple[MarginReading, ...]:
        raise AssertionError("unidad por cuadrícula")

    def read_sheet(self, unit_id: str) -> SheetSpec:
        if unit_id not in self.specs:
            raise CuratedSheetNotFoundError(unit_id, "no existe el directorio de la unidad")
        return self.specs[unit_id]

    def read_declared_crosses(self, unit_id: str) -> tuple[DeclaredCross, ...]:
        return self.crosses[unit_id]

    def read_check_points(self, unit_id: str) -> tuple[CheckPoint, ...]:
        return self.checks.get(unit_id, ())

    def read_approval(self, unit_id: str) -> SheetApproval | None:
        return self.approvals.get(unit_id)

    def check_provenance(self, spec: SheetSpec | PointSheetSpec) -> None:
        return None


class PerfectRaster:
    """Encuentra un cruce exactamente en cada nodo de `TRUTH` dentro del radio."""

    def __init__(self, width: int = WIDTH, missing: Sequence[tuple[float, float]] = ()) -> None:
        self._info = SheetImageInfo("a" * 64, "b" * 64, width, HEIGHT, 0, (200.0, 200.0))
        self._missing = set(missing)
        self.radii: list[float] = []

    @property
    def info(self) -> SheetImageInfo:
        return self._info

    def locate_cross(
        self, near: PixelPoint, radius_px: float, arm_px: float, axes: GridAxes
    ) -> CrossMeasurement | None:
        self.radii.append(radius_px)
        for node in NODES:
            if node in self._missing:
                continue
            p = pixel_of(TRUTH, *node)
            if abs(p.col - near.col) <= radius_px and abs(p.row - near.row) <= radius_px:
                return CrossMeasurement(p, 0.9)
        return None


@dataclass
class FakeRasters:
    raster: PerfectRaster
    scores: list[float] = field(default_factory=list)

    def open(self, pdf: str, pdf_sha256: str, image_sha256: str, min_score: float) -> PerfectRaster:
        self.scores.append(min_score)
        return self.raster


class IdentityDatum:
    def to_etrs89(
        self, points: Sequence[tuple[float, float]], crs: DeclaredCrs
    ) -> tuple[tuple[float, float], ...]:
        dx = 0.0 if crs == "EPSG:25830" else -100.0
        return tuple((x + dx, y) for x, y in points)

    def operation(self, crs: DeclaredCrs) -> DatumOperation:
        return DatumOperation(f"op {crs}", 0.0)


@dataclass
class FakeSink:
    written: list[str] = field(default_factory=list)
    fail: bool = False

    def write(self, report: SheetFitReport) -> str:
        if self.fail:
            raise SheetFitSinkError("el fichero pasaría de 200000 bytes")
        self.written.append(report.spec.unit_id)
        return f"salida/{report.spec.unit_id}"

    def write_points(self, report: PointFitReport) -> str:
        raise AssertionError("unidad por cuadrícula")


def _use_case(
    curated: FakeCurated, raster: PerfectRaster | None = None, sink: FakeSink | None = None
) -> tuple[FitRenovationSheets, FakeSink, FakeRasters]:
    rasters = FakeRasters(raster or PerfectRaster())
    sink = sink or FakeSink()
    return FitRenovationSheets(curated, rasters, IdentityDatum(), sink), sink, rasters


def test_rejilla_perfecta_se_escribe_con_el_umbral_de_la_unidad() -> None:
    spec = replace(_spec(), detection=DetectionParams(min_score=0.7))
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: _anchors()})
    use_case, sink, rasters = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "escrito" and sink.written == [spec.unit_id]
    assert rasters.scores == [0.7]
    report = outcome.report
    assert isinstance(report, SheetFitReport) and report.fit is not None
    assert report.predicted == 12 and report.found == 12 and report.fit.n_retained == 12
    assert report.fit.rmse_m == pytest.approx(0, abs=1e-6)
    # Dos llamadas con el radio de ancla y el resto con el de búsqueda.
    assert rasters.raster.radii[:2] == [60.0, 60.0]
    assert set(rasters.raster.radii[2:]) == {25.0}
    # La alternativa es la otra hipótesis: desplazada 100 m al oeste.
    assert report.alternative_fit is not None
    x0, _ = report.fit.transform.apply(1000, 1000)
    x1, _ = report.alternative_fit.transform.apply(1000, 1000)
    assert x1 - x0 == pytest.approx(-100.0)


def test_un_fallo_no_para_el_lote() -> None:
    spec = _spec()
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: _anchors()})
    use_case, sink, _ = _use_case(curated)
    outcomes = use_case.run(["99999-2R-X", spec.unit_id])
    assert [o.status for o in outcomes] == ["fallo", "escrito"]
    assert "no existe el directorio" in (outcomes[0].message or "")


def test_ancla_no_encontrada() -> None:
    spec = _spec()
    first, second = _anchors()
    lost = (replace(first, approx=PixelPoint(first.approx.col + 80, first.approx.row)), second)
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: lost})
    use_case, _, _ = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "fallo" and outcome.message == "ancla C01 no encontrada"


def test_ancho_distinto_del_declarado() -> None:
    spec = _spec()
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: _anchors()})
    use_case, sink, _ = _use_case(curated, PerfectRaster(width=WIDTH + 1))
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "fallo" and sink.written == []
    assert outcome.message == "hoja.json: imagen_ancho_px no coincide con la imagen"


def test_punto_de_comprobacion_fuera_de_la_imagen() -> None:
    spec = _spec()
    check = CheckPoint("K01", PixelPoint(WIDTH + 5, 10), (467000.0, 4437000.0), "PNOA 2023")
    curated = FakeCurated(
        {spec.unit_id: spec}, {spec.unit_id: _anchors()}, checks={spec.unit_id: (check,)}
    )
    use_case, _, _ = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "fallo" and outcome.message == "K01: cae fuera de la imagen"


@pytest.mark.parametrize(
    ("control", "reason"),
    [
        (
            DeclaredCross("C03", "control", PixelPoint(10, 10), (466500, 4436500)),
            "fuera de la imagen",
        ),
        (
            DeclaredCross("C03", "control", PixelPoint(1395, 1403), (467500, 4437000)),
            None,
        ),
    ],
)
def test_controles(control: DeclaredCross, reason: str | None) -> None:
    spec = _spec()
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: _anchors() + (control,)})
    use_case, _, _ = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    report = outcome.report
    assert isinstance(report, SheetFitReport)
    [entry] = [c for c in report.cross_set.crosses if c.cross_id == "C03"]
    if reason is None:
        assert entry.status == "retenido" and entry.source == "control"
    else:
        assert entry.status == "descartado"
        assert entry.discard_reason == (
            f"coordenada declarada inconsistente con la rejilla: el nodo cae {reason}"
        )


def test_control_sin_cruce_en_el_nodo_y_control_fuera_de_rejilla() -> None:
    spec = _spec()
    control = DeclaredCross("C03", "control", PixelPoint(1395, 1403), (467500, 4437000))
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: _anchors() + (control,)})
    use_case, _, _ = _use_case(curated, PerfectRaster(missing=[(467500, 4437000)]))
    report = use_case.assess(spec.unit_id)
    [entry] = [c for c in report.cross_set.crosses if c.cross_id == "C03"]
    assert entry.discard_reason is not None
    assert entry.discard_reason.endswith("no se encontró cruce en el nodo")

    off_grid = replace(control, coordinate=(467510, 4437000))
    curated = FakeCurated({spec.unit_id: spec}, {spec.unit_id: _anchors() + (off_grid,)})
    use_case, _, _ = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "fallo" and "no es un nodo de la rejilla" in (outcome.message or "")


def test_caducada_rechazada_y_error_del_sink() -> None:
    spec = _spec()
    at = datetime(2026, 11, 29, tzinfo=UTC)
    curated = FakeCurated(
        {spec.unit_id: spec},
        {spec.unit_id: _anchors()},
        approvals={spec.unit_id: SheetApproval(spec.unit_id, "aprobado", "c" * 64, "p", at)},
    )
    use_case, sink, _ = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "caducado" and sink.written == []
    assert outcome.report is not None and outcome.report.approved_fingerprint == "c" * 64

    curated.approvals = {}
    use_case, _, _ = _use_case(curated, sink=FakeSink(fail=True))
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "fallo" and "200000 bytes" in (outcome.message or "")


def test_aprobacion_de_otra_unidad() -> None:
    spec = _spec()
    at = datetime(2026, 11, 29, tzinfo=UTC)
    curated = FakeCurated(
        {spec.unit_id: spec},
        {spec.unit_id: _anchors()},
        approvals={spec.unit_id: SheetApproval("99999-2R-OTRA", "aprobado", "c" * 64, "p", at)},
    )
    use_case, _, _ = _use_case(curated)
    [outcome] = use_case.run([spec.unit_id])
    assert outcome.status == "fallo" and "aprobacion.json" in (outcome.message or "")
