"""Historia #437: umbrales de «encaje aproximado» para la 2.ª renovación por puntos de control y
clase de exactitud (`precisa` / `aproximada`) en el veredicto, el `encaje.json` y la huella. Los
docstrings copian el criterio literal.

Fixtures SINTÉTICAS de #307/#384 (`tests/fixtures/catastro_historico_cuadricula/`), escritas con
`generar.py puntos`:
- `99999-2R-PUNTOS_APROX` (nueva): 9 retenidos + 1 descartado en 4 cuadrantes con errores de
  lectura deterministas; medido al ejecutarlo: RMSE 3,06 m, residuo máximo 4,43 m, RMSE LOO
  4,74 m y comprobación 5,75 m (máximo 5,85 m). Aceptable `aproximada`, no aceptable con los
  umbrales de la 3.ª.
- `99999-2R-PUNTOS_COMPROBACION` (regenerada): comprobación a ~7,5 m (rmse 7,60 m, máximo 7,70 m).

`OLD_POINTS_FINGERPRINT` es la huella `huella_encaje_hoja_puntos@1` de `99999-2R-PUNTOS`,
calculada con la función de #384 (código de `main`, 89a1e90) sobre la misma fixture.
"""

import json
import re
import shutil
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.catastro_historico.curated import CuratedSheetFiles
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.fit_files import FittedSheetFiles, SheetFitFiles
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter
from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.cli import main as cli
from parcel_intel.domain import renovation_sheet, renovation_sheet_points
from parcel_intel.domain.georeferencing import AffineTransform, thresholds_m
from parcel_intel.domain.renovation_sheet import (
    ACCURACY_BY_METHOD,
    PixelPoint,
    SheetFitReport,
    accuracy_profile,
)
from parcel_intel.domain.renovation_sheet_points import (
    MarginCheck,
    PointCheck,
    PointFit,
    PointFitReport,
    PointSheetSpec,
    SheetControlPoint,
    check_point_sheet_acceptable,
    point_sheet_fingerprint,
    quadrants_of,
    spread_ratio,
)
from parcel_intel.ports.errors import FittedSheetFormatError, FittedSheetNotFoundError

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "catastro_historico_cuadricula"
CURATED = FIXTURE / "curated"
APROX = "99999-2R-PUNTOS_APROX"
PUNTOS = "99999-2R-PUNTOS"
COMPROBACION = "99999-2R-PUNTOS_COMPROBACION"
RECTA = "99999-2R-RECTA"
GRID_UNITS = ("99999-2R-RECTA", "99999-2R-GIROLEVE", "99999-2R-GIRO180", "99999-3R-DESPLAZADO")
SENTINEL = "valor-secreto-rechazado"
DATUM = PyprojDatumTransform()

# Las de `test_historia_384.py` (sacadas de `main` antes de #384): no cambian con #437.
GRID_FINGERPRINTS = {
    "99999-2R-RECTA": "74ea5d0cd2e7eee135fd15c626615019b02f4a7ee8b3939ccccb073b19991da2",
    "99999-2R-GIROLEVE": "0a418d0a24de833f31663e9be2046387e05b943c284957686eed1b4783ddd26b",
    "99999-2R-GIRO180": "853b65848e858accefcfe8038ccdbcec767d37afaa48068810a69ca8477d4393",
    "99999-3R-DESPLAZADO": "9b6370394858cf7a0e3703d32713d7fd3012bd8e5c334fa08b156111d8467f4b",
}
OLD_POINTS_FINGERPRINT = "0deb5b437da811fd4d9e78d24f8af6443e681d4096ebd493340d724ec3dea0e2"
REAL_CURATED = ROOT / "curated" / "catastro_historico"
REAL_DATA = ROOT / "data" / "raw" / "catastro_historico"


# --- utilidades ---------------------------------------------------------------------------


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli.main()
    finally:
        sys.argv = old
    captured = capsys.readouterr()
    return int(exit_info.value.code or 0), captured.out, captured.err


def _copy(tmp_path: Path, *units: str) -> Path:
    curated = tmp_path / "curated"
    for unit in units:
        shutil.copytree(CURATED / unit, curated / unit)
    return curated


def _encaje(
    curated: Path, out: Path, units: list[str], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    argv = ["catastro-historico", "encaje", *units, "--curated", str(curated)]
    argv += ["--datos", str(FIXTURE), "--salida", str(out)]
    return _run(argv, capsys)


def _use_case(curated: Path, out: Path | None = None, data: Path = FIXTURE) -> FitRenovationSheets:
    return FitRenovationSheets(
        curated=CuratedSheetFiles(curated, data),
        rasters=PdfSheetRasterAdapter(data),
        datum=DATUM,
        sink=SheetFitFiles(out or curated.parent / "no-se-usa"),
    )


def _points_report(curated: Path, unit: str) -> PointFitReport:
    report = _use_case(curated).assess_any(unit)
    assert isinstance(report, PointFitReport)
    return report


def _block(stdout: str, unit: str) -> str:
    match = re.search(rf"^unidad {re.escape(unit)}(?: |$)", stdout, re.M)
    assert match is not None
    return stdout[match.end() :].split("\nunidad ")[0]


def _write_approval(curated: Path, unit: str, fingerprint: str) -> None:
    data = {
        "formato": "aprobacion_encaje@1",
        "unit_id": unit,
        "estado": "aprobado",
        "huella_sha256": fingerprint,
        "revisado_por": "fixture-sintetica",
        "revisado_en": "2026-11-30T12:00:00+01:00",
    }
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    (curated / unit / "aprobacion.json").write_text(text, encoding="utf-8")


def _written(out: Path) -> list[str]:
    return sorted(p.name for p in out.rglob("*") if p.is_file()) if out.exists() else []


# Dominio: una hoja «como la del polígono 12» con las cifras exactas de la issue (sin ficheros).
_RETAINED_3Q = [
    (400.0, 350.0),
    (1200.0, 300.0),
    (300.0, 1000.0),
    (1000.0, 900.0),
    (2000.0, 300.0),
    (2900.0, 400.0),
    (2500.0, 1000.0),
    (300.0, 2100.0),
    (1200.0, 2000.0),
]
# Siete retenidos en la mitad izquierda: dos cuadrantes, bien repartidos.
_LEFT_HALF = [
    (300.0, 300.0),
    (1400.0, 300.0),
    (300.0, 2100.0),
    (1400.0, 2100.0),
    (800.0, 1200.0),
    (500.0, 800.0),
    (1200.0, 1700.0),
]
_TRUTH = AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, -0.635)
_SPEC = PointSheetSpec(
    unit_id="99999-2R-A",
    municipality_code="99999",
    product="2R",
    polygon=12,
    sheet_label="A",
    pdf="h.pdf",
    pdf_sha256="a" * 64,
    image_sha256="b" * 64,
    image_width_px=3200,
    image_height_px=2400,
    provenance_file="p.json",
    accessed_at=date(2026, 11, 30),
    scale_denominator=5000,
    declared_crs="EPSG:23030",
    fitted_by="persona",
    fitted_at=datetime(2026, 11, 30, tzinfo=UTC),
)


def _domain_case(
    *,
    retained: list[tuple[float, float]] = _RETAINED_3Q,
    loo: float = 5.01,
    max_residual: float = 4.47,
    check_rmse: float = 6.06,
    check_max: float = 7.82,
) -> tuple[Any, ...]:
    points = [
        SheetControlPoint(
            point_id=f"P{k:02d}",
            pixel=PixelPoint(col, row),
            target_25830=_TRUTH.apply(col, row),
            coordinate_source="PNOA 2006",
            detail="vertice_parcela",
            status="retenido",
            discard_reason=None,
        )
        for k, (col, row) in enumerate(retained, start=1)
    ]
    points.append(
        SheetControlPoint(
            point_id="P90",
            pixel=PixelPoint(2800.0, 2000.0),
            target_25830=_TRUTH.apply(2800.0, 2000.0),
            coordinate_source="PNOA 2006",
            detail="otro",
            status="descartado",
            discard_reason="detalle_cambiado",
        )
    )
    pixels = [PixelPoint(c, r) for c, r in retained]
    fit = PointFit(
        transform=_TRUTH,
        n_retained=len(retained),
        quadrants=quadrants_of(pixels, 3200, 2400),
        spread=spread_ratio(pixels),
        rmse_m=3.11,
        max_residual_m=max_residual,
        loo_rmse_m=loo,
        rotation_deg=0.0,
        resolution_m_px=(0.6363, 0.635),
        residuals=(),
    )
    check = PointCheck(n=3, rmse_m=check_rmse, max_m=check_max, residuals=())
    margin = MarginCheck("EPSG:23030", "confirmada", None, 50.0, ())
    return _SPEC, tuple(points), fit, check, margin


def _verdict(spec: Any, points: Any, fit: Any, check: Any, margin: Any) -> Any:
    return check_point_sheet_acceptable(spec, points, fit, None, check, margin)


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_hoja_de_la_segunda_con_5_m_es_aceptable_aproximada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un conjunto de puntos de control de una hoja de la 2.ª (fixture sintética) con
    RMSE LOO 5,01 m, residuo máximo 4,47 m, comprobación 6,06 m / 7,82 m y 9 puntos en ≥ 3
    cuadrantes, cuando se calcula el veredicto, entonces es aceptable con clase `aproximada`."""
    spec, points, fit, check, margin = _domain_case()
    assert sum(1 for p in points if p.status == "retenido") == 9
    verdict = _verdict(spec, points, fit, check, margin)
    assert verdict.ok and verdict.reasons == ()
    assert ACCURACY_BY_METHOD["puntos_control_pnoa"] == "aproximada"

    # De punta a punta, con la fixture sintética de errores de lectura de 3-5 m.
    curated = _copy(tmp_path, APROX)
    report = _points_report(curated, APROX)
    assert report.verdict.ok and report.accuracy == "aproximada"
    assert report.fit is not None and len(report.retained) == 9 and report.discarded == 1
    assert report.quadrants >= 3
    # No sería aceptable con los umbrales de la 3.ª (3 m): la clase importa.
    loo_precise, _ = thresholds_m(5000)
    assert 3.0 < report.fit.loo_rmse_m <= 6.0 and report.fit.loo_rmse_m > loo_precise
    assert report.check.rmse_m is not None and 3.0 < report.check.rmse_m <= 6.5
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [APROX], capsys)
    assert code == 0 and "veredicto: aceptable" in _block(stdout, APROX)
    document = json.loads((out / "99999" / f"{APROX}.encaje.json").read_text("utf-8"))
    assert document["exactitud"]["clase"] == "aproximada"


# --- CA2 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ({"loo": 6.01}, "rmse_loo 6.01 m > umbral 6.00 m (encaje aproximado)"),
        ({"max_residual": 9.01}, "residuo_max 9.01 m > umbral 9.00 m (encaje aproximado)"),
        ({"check_rmse": 6.51}, "comprobación rmse 6.51 m > umbral 6.50 m (encaje aproximado)"),
        ({"check_max": 9.01}, "comprobación máximo 9.01 m > umbral 9.00 m (encaje aproximado)"),
        ({"retained": [*_RETAINED_3Q[:6], (300.0, 2100.0)]}, "retenidos 7 < 8"),
        # Dos cuadrantes con 8 retenidos: el de «retenidos» no salta y solo queda este motivo.
        ({"retained": [*_LEFT_HALF, (900.0, 400.0)]}, "cuadrantes ocupados 2 < mínimo 3"),
    ],
)
def test_ca2_cada_umbral_por_separado(case: dict[str, Any], expected: str) -> None:
    """CA2. Dado un conjunto de la 2.ª que incumple cada umbral por separado (LOO > 6 m, residuo
    > 9 m, comprobación RMSE > 6,5 m, comprobación máximo > 9 m, < 8 retenidos, < 3 cuadrantes),
    cuando se calcula el veredicto, entonces es negativo y nombra cada motivo incumplido (no solo
    el primero), sin repetir valores de entrada que no sean medidas."""
    spec, points, fit, check, margin = _domain_case(**case)
    verdict = _verdict(spec, points, fit, check, margin)
    assert not verdict.ok
    assert verdict.reasons == (expected,)
    _no_input_values(verdict.reasons, points)


def test_ca2_todos_los_motivos_a_la_vez() -> None:
    """CA2 (los seis a la vez): todos los motivos, en el orden del diseño."""
    spec, points, fit, check, margin = _domain_case(
        retained=_LEFT_HALF, loo=6.2, max_residual=9.2, check_rmse=6.6, check_max=9.1
    )
    verdict = _verdict(spec, points, fit, check, margin)
    assert verdict.reasons == (
        "retenidos 7 < 8",
        "cuadrantes ocupados 2 < mínimo 3",
        "rmse_loo 6.20 m > umbral 6.00 m (encaje aproximado)",
        "residuo_max 9.20 m > umbral 9.00 m (encaje aproximado)",
        "comprobación rmse 6.60 m > umbral 6.50 m (encaje aproximado)",
        "comprobación máximo 9.10 m > umbral 9.00 m (encaje aproximado)",
    )
    _no_input_values(verdict.reasons, points)


def _no_input_values(reasons: tuple[str, ...], points: tuple[SheetControlPoint, ...]) -> None:
    text = " ".join(reasons)
    for point in points:
        for value in (*point.target_25830, point.pixel.col, point.pixel.row):
            assert f"{value:.2f}" not in text and f"{value:.0f} " not in text
        assert point.point_id not in text and point.coordinate_source not in text


# --- CA3 ------------------------------------------------------------------------------------


def test_ca3_la_tercera_por_cuadricula_no_cambia_y_es_precisa(tmp_path: Path) -> None:
    """CA3. Dado una hoja de la 3.ª por cuadrícula impresa (fixtures de #308), cuando se calcula
    el veredicto, entonces los umbrales y el resultado son idénticos a los de antes y la clase es
    `precisa`; las pruebas de #308 siguen pasando sin tocar sus expectativas de umbral.

    `test_historia_308.py` no se toca en esta historia (se pasa entero en CI). Aquí: el perfil
    `precisa` da exactamente `thresholds_m` y el mínimo de cruces de #308, y los veredictos y
    huellas de las unidades por cuadrícula son los de `main` antes de #437."""
    profile = accuracy_profile("precisa", 5000)
    assert (profile.loo_m, profile.max_residual_m) == thresholds_m(5000) == (3.0, 7.0)
    assert (profile.check_rmse_m, profile.check_max_m) == (None, None)
    assert (profile.min_retained, profile.min_quadrants, profile.label) == (4, 3, "1:5000")
    assert accuracy_profile("precisa", 25000).loo_m == thresholds_m(25000)[0]
    curated = _copy(tmp_path, *GRID_UNITS)
    for unit in GRID_UNITS:
        report = _use_case(curated).assess_any(unit)
        assert isinstance(report, SheetFitReport)
        assert report.accuracy == "precisa"
        assert report.verdict.ok and report.verdict.reasons == ()  # como en `main`
        assert report.fingerprint == GRID_FINGERPRINTS[unit]
    assert "-3R-" in GRID_UNITS[3]


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_el_encaje_json_lleva_la_clase_y_el_loo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un veredicto aceptable, cuando se escribe el `encaje.json`, entonces contiene la
    clase de exactitud y, para `aproximada`, el RMSE LOO medido; el formato se versiona
    (`encaje_hoja_renovacion@2` o campo nuevo con compatibilidad, lo fija el arquitecto) y un
    fichero sin clase o con una clase fuera del conjunto cerrado se rechaza con mensaje claro."""
    curated = _copy(tmp_path, APROX, RECTA)
    out = tmp_path / "salida"
    code, _, _ = _encaje(curated, out, [APROX, RECTA], capsys)
    assert code == 0
    points_doc = json.loads((out / "99999" / f"{APROX}.encaje.json").read_text("utf-8"))
    grid_doc = json.loads((out / "99999" / f"{RECTA}.encaje.json").read_text("utf-8"))
    report = _points_report(curated, APROX)
    assert report.fit is not None
    assert points_doc["formato"] == "encaje_hoja_puntos@2"
    assert points_doc["exactitud"] == {
        "clase": "aproximada",
        "perfil": "aproximada@1",
        "rmse_loo_m": round(report.fit.loo_rmse_m, 4),
    }
    assert grid_doc["formato"] == "encaje_hoja_renovacion@2"
    assert grid_doc["exactitud"]["clase"] == "precisa"
    assert grid_doc["exactitud"]["perfil"] == "precisa@1"
    assert grid_doc["exactitud"]["rmse_loo_m"] == grid_doc["metricas"]["declarada"]["rmse_loo_m"]

    reader = FittedSheetFiles(out)
    path = out / "99999" / f"{APROX}.encaje.json"
    for edit, detail in (
        ("sin", "exactitud falta o no es un objeto"),
        ("fuera", "exactitud.clase falta o no es precisa ni aproximada"),
    ):
        document = json.loads(json.dumps(points_doc))
        if edit == "sin":
            del document["exactitud"]
        else:
            document["exactitud"]["clase"] = SENTINEL
        path.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(FittedSheetFormatError) as error:
            reader.read("99999", APROX)
        assert str(error.value) == f"{APROX}.encaje.json: {detail}"
        assert SENTINEL not in str(error.value)


# --- CA5 ------------------------------------------------------------------------------------


def test_ca5_la_clase_entra_en_la_huella_y_caduca_las_aprobaciones(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado una hoja ya aprobada con `aprobacion.json` de antes de esta historia, cuando se
    calcula la huella, entonces la clase de exactitud forma parte de ella y la aprobación consta
    como **caducada** (como en #308) hasta que una persona la renueve; cambiar a mano la clase en
    el `encaje.json` no deja una aprobación vigente."""
    curated = _copy(tmp_path, PUNTOS)
    _write_approval(curated, PUNTOS, OLD_POINTS_FINGERPRINT)
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [PUNTOS], capsys)
    assert code == 1
    assert f"aprobación: caducada (aprobada {OLD_POINTS_FINGERPRINT})" in stdout
    assert "no escrito: aprobación caducada" in stdout and _written(out) == []

    # La clase y el perfil entran en la huella.
    report = _points_report(curated, PUNTOS)
    args = (
        report.spec,
        report.control_points,
        report.check_points,
        report.margin_readings,
        report.datum,
    )
    base = point_sheet_fingerprint(*args)
    assert base == report.fingerprint != OLD_POINTS_FINGERPRINT
    monkeypatch.setattr(renovation_sheet, "APPROXIMATE_PROFILE_ID", "aproximada@2")
    assert point_sheet_fingerprint(*args) != base
    monkeypatch.undo()
    monkeypatch.setattr(
        renovation_sheet_points,
        "ACCURACY_BY_METHOD",
        {"cuadricula": "precisa", "puntos_control_pnoa": "precisa"},
    )
    assert point_sheet_fingerprint(*args) != base
    monkeypatch.undo()

    # Renovada a mano con la huella nueva, vigente; editar la clase del `encaje.json` no la deja
    # vigente para #306: el lector lo rechaza.
    _write_approval(curated, PUNTOS, base)
    code, stdout, _ = _encaje(curated, out, [PUNTOS], capsys)
    assert code == 0 and "aprobación: aprobada" in stdout
    path = out / "99999" / f"{PUNTOS}.encaje.json"
    reader = FittedSheetFiles(out)
    assert reader.read("99999", PUNTOS).approval == "aprobado"
    document = json.loads(path.read_text("utf-8"))
    document["exactitud"]["clase"] = "precisa"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(FittedSheetFormatError, match="exactitud.clase no corresponde al método"):
        reader.read("99999", PUNTOS)


# --- CA6 ------------------------------------------------------------------------------------


def test_ca6_el_listado_imprime_la_clase_y_los_umbrales(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado el listado de `catastro-historico encaje` (o el comando de #384), cuando se
    ejecuta sobre una hoja de la 2.ª, entonces imprime la clase y los umbrales aplicados junto a
    las medidas, y el resumen distingue «precisa» y «aproximada»."""
    curated = _copy(tmp_path, APROX, RECTA, COMPROBACION)
    code, stdout, _ = _encaje(curated, tmp_path / "salida", [APROX, RECTA, COMPROBACION], capsys)
    assert code == 1
    report = _points_report(curated, APROX)
    assert report.fit is not None and report.check.rmse_m is not None
    assert report.check.max_m is not None
    block = _block(stdout, APROX)
    fit = report.fit
    assert (
        f"rmse {fit.rmse_m:.2f} m; residuo máximo {fit.max_residual_m:.2f} m; rmse LOO "
        f"{fit.loo_rmse_m:.2f} m; umbrales LOO 6.00 m y residuo 9.00 m (encaje aproximado)" in block
    )
    assert (
        f"exactitud: aproximada (±{fit.loo_rmse_m:.2f} m; umbrales: LOO 6.00 m, residuo 9.00 m, "
        "comprobación rmse 6.50 m y máximo 9.00 m, mínimo 8 retenidos en 3 cuadrantes)" in block
    )
    assert (
        f"comprobación: n=3, rmse {report.check.rmse_m:.2f} m, máximo "
        f"{report.check.max_m:.2f} m (umbrales 6.50 m y 9.00 m)" in block
    )
    assert re.search(r"^exactitud: precisa$", _block(stdout, RECTA), re.M)
    assert "exactitud: aproximada (±" in _block(stdout, COMPROBACION)
    assert (
        "resumen: escritas 2, rechazadas 1, caducadas 0, fallos 0; escritas por exactitud: "
        "precisa 1, aproximada 1" in stdout
    )


def test_ca6_sin_ajuste_tambien_dice_la_clase(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6 (sin ajuste): con menos de 6 puntos, la clase y los umbrales también salen."""
    curated = _copy(tmp_path, APROX)
    path = curated / APROX / "puntos_control.csv"
    lines = path.read_text("utf-8").splitlines()
    path.write_text("\n".join(lines[:6]) + "\n", encoding="utf-8")
    code, stdout, _ = _encaje(curated, tmp_path / "salida", [APROX], capsys)
    assert code == 1
    assert "exactitud: aproximada (sin ajuste; umbrales: LOO 6.00 m" in _block(stdout, APROX)


# --- CA7 ------------------------------------------------------------------------------------


def _snapshot(path: Path) -> list[tuple[str, int, int]]:
    if not path.exists():
        return []
    return sorted(
        (str(p.relative_to(path)), p.stat().st_size, p.stat().st_mtime_ns)
        for p in path.rglob("*")
        if p.is_file()
    )


def test_ca7_el_lector_expone_clase_y_loo_y_nada_se_publica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado un `encaje.json` aceptable, cuando se lee desde el puerto de lectura que usa
    #306, entonces la entidad expone la clase y el RMSE LOO para que #306 los muestre; nada de
    esto se escribe en `site/` ni en ningún fichero publicable (se comprueba con el test de «nada
    de Catastro histórico fuera de `data/derived/` y `curated/`»)."""
    before = (_snapshot(ROOT / "site"), _snapshot(ROOT / "curated"))
    curated = _copy(tmp_path, APROX, RECTA)
    out = tmp_path / "data" / "derived" / "catastro_historico"
    code, _, _ = _encaje(curated, out, [APROX, RECTA], capsys)
    assert code == 0
    reader = FittedSheetFiles(out)
    assert reader.list_units("99999") == (APROX, RECTA)
    sheet = reader.read("99999", APROX)
    report = _points_report(curated, APROX)
    assert report.fit is not None
    assert sheet.accuracy == "aproximada" and sheet.method == "puntos_control_pnoa"
    assert sheet.loo_rmse_m == round(report.fit.loo_rmse_m, 4)
    assert sheet.transform == report.fit.transform
    assert sheet.hull_px == report.hull_px and sheet.fingerprint == report.fingerprint
    assert (sheet.product, sheet.period, sheet.approval) == ("2R", (1994, 2005), "pendiente")
    grid = reader.read("99999", RECTA)
    assert grid.accuracy == "precisa" and grid.method == "cuadricula" and grid.hull_px == ()
    assert (_snapshot(ROOT / "site"), _snapshot(ROOT / "curated")) == before
    # Nada del encaje en `site/` (claves y formatos; «aproximada» sola es palabra común).
    for path in (ROOT / "site").rglob("*"):
        if path.is_file() and path.suffix in {".json", ".geojson", ".html", ".js", ".gpx", ".kml"}:
            text = path.read_text("utf-8", errors="ignore")
            for marker in ("encaje_hoja", "aproximada@1", "precisa@1", '"exactitud"'):
                assert marker not in text, path


# --- CA8 ------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_la_hoja_real_del_poligono_12_es_aproximada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. [local] Dado la hoja real del polígono 12, cuando el fundador ejecuta el encaje,
    entonces sale aceptable con clase `aproximada`; la PR lleva `pendiente-local` hasta que se
    anote el resultado en `REGISTRY.md`.

    Necesita los PDF de `data/raw/catastro_historico/` (repo privado, fuera de git): se pasa en
    local con `uv run pytest -m "acceptance and integration"` sobre este fichero."""
    unit = "28043-2R-POL12"
    if not REAL_DATA.exists():
        pytest.skip("faltan los PDF de data/raw/catastro_historico (se pasa en local)")
    files = CuratedSheetFiles(REAL_CURATED, REAL_DATA)
    assert files.read_method(unit) == "puntos_control_pnoa"
    report = _use_case(REAL_CURATED, tmp_path / "salida", REAL_DATA).assess_any(unit)
    assert isinstance(report, PointFitReport)
    assert report.accuracy == "aproximada"
    assert report.verdict.ok, report.verdict.reasons


# --- CA9 ------------------------------------------------------------------------------------

ADR_0074 = (
    ROOT
    / "docs"
    / "adr"
    / "0074-encaje-de-hojas-de-renovacion-del-catastro-por-la-cuadricula-utm-impresa-uso-interno.md"
)


def test_ca9_la_enmienda_del_adr_0074_recoge_cifras_motivo_y_regla() -> None:
    """CA9. Dado el ADR 0074, cuando se lee, entonces su enmienda recoge las cifras, el motivo
    (error de lectura ~3-4 m), que son más laxos que los de la 3.ª, la clase de exactitud y la
    regla de uso de #306."""
    text = ADR_0074.read_text(encoding="utf-8")
    start = text.index("## Enmienda (2026-11-30, historia #437)")
    amendment = " ".join(text[start:].split())
    for figure in ("RMSE LOO ≤ 6 m", "residuo máximo ≤ 9 m", "RMSE ≤ 6,5 m", "máximo ≤ 9 m"):
        assert figure in amendment, figure
    assert re.search(r"al menos 8 puntos retenidos, en 3 o más cuadrantes", amendment)
    assert "3-4 m" in amendment and re.search(r"error (es )?de (la )?lectura", amendment)
    assert "más laxos que los de la 3.ª" in amendment
    assert "`precisa`" in amendment and "`aproximada`" in amendment
    assert "la fija el método, no el producto" in amendment.lower()
    assert "#306" in amendment and "no concluyente" in amendment
    assert "doble del RMSE LOO" in amendment and "halo" in amendment
    assert "site/" in amendment


# --- CA10 -----------------------------------------------------------------------------------


def test_ca10_la_clase_la_fija_el_metodo_no_el_producto(tmp_path: Path) -> None:
    """CA10. Dado las unidades sintéticas por cuadrícula de producto `2R` (`99999-2R-RECTA`,
    `-GIROLEVE`, `-GIRO180`) y una unidad por puntos con `producto: 3R` construida en `tmp_path`
    desde `99999-2R-PUNTOS`, cuando se encajan, entonces la clase la fija el **método**, no el
    producto: las de cuadrícula salen `precisa` y la de puntos `aproximada`, con los umbrales de
    su clase."""
    curated = _copy(tmp_path, *GRID_UNITS[:3])
    unit3r = "99999-3R-PUNTOS"
    shutil.copytree(CURATED / PUNTOS, curated / unit3r)
    hoja = curated / unit3r / "hoja.json"
    data = json.loads(hoja.read_text("utf-8"))
    data.update(unit_id=unit3r, producto="3R")
    hoja.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for unit in GRID_UNITS[:3]:
        assert "-2R-" in unit
        report = _use_case(curated).assess_any(unit)
        assert isinstance(report, SheetFitReport) and report.accuracy == "precisa"
    report3r = _points_report(curated, unit3r)
    assert report3r.spec.product == "3R" and report3r.accuracy == "aproximada"
    assert report3r.verdict.ok
    # Umbrales de su clase: con 7 retenidos sale «retenidos 7 < 8», no el mínimo de 4 de #308.
    path = curated / unit3r / "puntos_control.csv"
    lines = path.read_text("utf-8").splitlines()
    path.write_text("\n".join(lines[:8]) + "\n", encoding="utf-8")  # cabecera + P01..P07
    assert "retenidos 7 < 8" in _points_report(curated, unit3r).verdict.reasons


# --- CA11 -----------------------------------------------------------------------------------


def test_ca11_huellas_de_cuadricula_iguales_y_de_puntos_nuevas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA11. Dado las huellas de las unidades por cuadrícula (constantes `GRID_FINGERPRINTS` de
    `test_historia_384.py`) y las de las unidades reales `curated/catastro_historico/28043-3R-*`
    (con su `aprobacion.json`), cuando se calcula la huella tras esta historia, entonces es **la
    misma byte a byte** (`huella_encaje_hoja@1` no cambia: las aprobaciones de la 3.ª siguen
    vigentes); y la de una unidad por puntos cambia (`huella_encaje_hoja_puntos@2`), de modo que
    una `aprobacion.json` con la huella de antes (calculada con la función de #384 sobre
    `99999-2R-PUNTOS`, fijada como constante en el test) sale `caducada` y no se escribe el
    `encaje.json`."""
    from tests.acceptance import test_historia_384

    assert test_historia_384.GRID_FINGERPRINTS == GRID_FINGERPRINTS
    assert renovation_sheet.FINGERPRINT_FORMAT == "huella_encaje_hoja@1"
    assert renovation_sheet_points.POINT_FINGERPRINT_FORMAT == "huella_encaje_hoja_puntos@2"
    curated = _copy(tmp_path, *GRID_UNITS, PUNTOS)
    for unit in GRID_UNITS:
        assert _use_case(curated).assess_any(unit).fingerprint == GRID_FINGERPRINTS[unit]
    # La de cuadrícula no depende del perfil: cambiarlo no la mueve.
    monkeypatch.setattr(renovation_sheet, "PRECISE_PROFILE_ID", "precisa@2")
    assert _use_case(curated).assess_any(RECTA).fingerprint == GRID_FINGERPRINTS[RECTA]
    monkeypatch.undo()

    _write_approval(curated, PUNTOS, OLD_POINTS_FINGERPRINT)
    out = tmp_path / "salida"
    [outcome] = _use_case(curated, out).run([PUNTOS])
    assert outcome.status == "caducado" and outcome.report is not None
    assert outcome.report.approval == "caducada"
    assert outcome.report.fingerprint != OLD_POINTS_FINGERPRINT
    assert _written(out) == []

    # Unidades reales de la 3.ª: necesitan los PDF de data/raw (no están en CI).
    if not REAL_DATA.exists():
        pytest.skip(
            "faltan los PDF de data/raw/catastro_historico: solo se comprueban las sintéticas"
        )
    files = CuratedSheetFiles(REAL_CURATED, REAL_DATA)
    for unit in (u for u in files.list_units() if "-3R-" in u):
        approval = json.loads((REAL_CURATED / unit / "aprobacion.json").read_text("utf-8"))
        report = _use_case(REAL_CURATED, tmp_path / "real", REAL_DATA).assess_any(unit)
        assert report.fingerprint == approval["huella_sha256"], unit


# --- CA12 -----------------------------------------------------------------------------------


def _edit_legacy(document: dict[str, Any]) -> str:
    document["formato"] = (
        "encaje_hoja_puntos@1" if "metodo" in document else "encaje_hoja_renovacion@1"
    )
    del document["exactitud"]
    return "formato antiguo sin clase de exactitud: vuelve a ejecutar catastro-historico encaje"


def _edit_without(document: dict[str, Any]) -> str:
    del document["exactitud"]
    return "exactitud falta o no es un objeto"


def _edit_outside(document: dict[str, Any]) -> str:
    document["exactitud"]["clase"] = SENTINEL
    return "exactitud.clase falta o no es precisa ni aproximada"


def _edit_wrong_method(document: dict[str, Any]) -> str:
    document["exactitud"]["clase"] = "precisa" if "metodo" in document else "aproximada"
    return "exactitud.clase no corresponde al método"


def _edit_not_acceptable(document: dict[str, Any]) -> str:
    document["veredicto"]["aceptable"] = False
    document["veredicto"]["motivos"] = [SENTINEL]
    return "veredicto.aceptable debe ser true"


def _edit_publishable(document: dict[str, Any]) -> str:
    document["procedencia"]["publicable"] = SENTINEL
    return "procedencia.publicable debe ser false"


@pytest.mark.parametrize("unit", [APROX, RECTA])
@pytest.mark.parametrize(
    "edit",
    [
        _edit_legacy,
        _edit_without,
        _edit_outside,
        _edit_wrong_method,
        _edit_not_acceptable,
        _edit_publishable,
    ],
)
def test_ca12_el_lector_rechaza_formatos_y_clases_no_validos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], unit: str, edit: Any
) -> None:
    """CA12. Dado un `encaje.json` de formato antiguo (`encaje_hoja_renovacion@1` o
    `encaje_hoja_puntos@1`), uno sin bloque `exactitud`, uno con `exactitud.clase` fuera de
    `precisa`/`aproximada`, uno cuya clase no corresponde a su método (p. ej.
    `encaje_hoja_puntos@2` con `precisa`), uno con `veredicto.aceptable` falso o uno con
    `procedencia.publicable` distinto de `false`, cuando lo lee el lector de CA7, entonces falla
    con `FittedSheetFormatError` que nombra el fichero (`<unit_id>.encaje.json`) y el campo,
    nunca el valor; para el formato antiguo el mensaje pide volver a ejecutar
    `catastro-historico encaje`."""
    curated = _copy(tmp_path, unit)
    out = tmp_path / "salida"
    code, _, _ = _encaje(curated, out, [unit], capsys)
    assert code == 0
    path = out / "99999" / f"{unit}.encaje.json"
    document = json.loads(path.read_text("utf-8"))
    detail = edit(document)
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(FittedSheetFormatError) as error:
        FittedSheetFiles(out).read("99999", unit)
    assert error.value.path == f"{unit}.encaje.json"
    assert error.value.detail == detail
    assert str(error.value) == f"{unit}.encaje.json: {detail}"
    assert SENTINEL not in str(error.value)


def test_ca12_sin_fichero_no_es_formato(tmp_path: Path) -> None:
    """CA12 (complemento): una unidad sin `encaje.json` es `FittedSheetNotFoundError`."""
    with pytest.raises(FittedSheetNotFoundError):
        FittedSheetFiles(tmp_path).read("99999", APROX)
    assert FittedSheetFiles(tmp_path).list_units("99999") == ()


# --- CA13 -----------------------------------------------------------------------------------


def test_ca13_la_comprobacion_fuera_de_umbral_sigue_siendo_el_unico_motivo(
    tmp_path: Path,
) -> None:
    """CA13. Dado la fixture `99999-2R-PUNTOS_COMPROBACION` regenerada, cuando se encaja,
    entonces sigue siendo negativa **solo** por la comprobación con los umbrales nuevos
    (`comprobación rmse <x> m > umbral 6.50 m (encaje aproximado)`), de modo que CA11 de #384
    sigue probando lo mismo con las cifras de esta historia."""
    curated = _copy(tmp_path, COMPROBACION)
    report = _points_report(curated, COMPROBACION)
    assert report.fit is not None and report.fit.loo_rmse_m < 6.0
    assert report.fit.max_residual_m < 9.0 and len(report.retained) >= 8
    assert report.check.rmse_m is not None and 6.5 < report.check.rmse_m < 9.0
    assert report.check.max_m is not None and report.check.max_m < 9.0
    [reason] = report.verdict.reasons
    assert re.fullmatch(
        r"comprobación rmse \d+\.\d\d m > umbral 6\.50 m \(encaje aproximado\)", reason
    )
    assert reason == "comprobación rmse 7.60 m > umbral 6.50 m (encaje aproximado)"
