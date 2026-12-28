"""Historia #384: encajar las hojas de la 2.ª renovación (sin cuadrícula) por puntos de control
medidos sobre PNOA, con comprobación independiente, veredicto y aprobación (uso interno). Los
docstrings copian el criterio literal.

Las hojas son las SINTÉTICAS de #307 (`hoja_recta.pdf`, `hoja_giro_leve.pdf`; los PDF no se
regeneran) y las unidades por puntos, también sintéticas, las escribe
`generar.py puntos` en `tests/fixtures/catastro_historico_cuadricula/curated/`:
- `99999-2R-PUNTOS` (giro leve): aceptable, margen en ED50 (`confirmada`);
- `99999-2R-PUNTOS_MARGEN25830` (recta): margen generado en EPSG:25830 (`contradicha`);
- `99999-2R-PUNTOS_COMPROBACION` (recta): comprobación fuera de umbral (rmse 7,60 m desde #437;
  antes 3,62 m).
El resto de casos se construye en `tmp_path` desde la aceptable.

Historia #437 (enmienda del ADR 0074): el método por puntos usa los umbrales de «encaje
aproximado» (LOO 6 m, residuo 9 m, comprobación 6,5 m y 9 m, ≥ 8 retenidos) y escribe
`encaje_hoja_puntos@2`; la cuadrícula escribe `encaje_hoja_renovacion@2`. Este fichero se tocó
solo en esas cifras, en los formatos y en `GRID_FILES_SHA256` (CA2, CA3, CA11, CA14 y CA15); el
docstring de CA3 ya admitía «umbrales propios justificados en el ADR».

Notas sobre lo real frente al texto:
- CA16 dice «E y N intercambiados». Intercambiar las coordenadas absolutas las saca del rango
  de EPSG:25830 (el lector las rechaza antes de ajustar), así que se intercambian los
  desplazamientos respecto al centroide: `x' = x̄ + (y − ȳ)`, `y' = ȳ + (x − x̄)`. Es la misma
  simetría (cambia el signo de `b·f − c·e`) dentro del rango.
- CA15: las huellas y los sha256 de los `encaje.json` de las unidades por cuadrícula se sacaron
  de `main` (68f0660) con el mismo comando, en un `git worktree` (lección de #354).
"""

import hashlib
import json
import math
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.catastro_historico.curated import CuratedSheetFiles
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.fit_files import SheetFitFiles
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter
from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.cli import main as cli
from parcel_intel.domain import renovation_sheet_points
from parcel_intel.domain.affine_fit import PixelTarget, fit_affine_pairs
from parcel_intel.domain.georeferencing import thresholds_m
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.renovation_sheet import accuracy_profile
from parcel_intel.domain.renovation_sheet_points import (
    PointFitReport,
    point_sheet_fingerprint,
    retained_points,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "catastro_historico_cuadricula"
CURATED = FIXTURE / "curated"
PUNTOS = "99999-2R-PUNTOS"
MARGEN25830 = "99999-2R-PUNTOS_MARGEN25830"
COMPROBACION = "99999-2R-PUNTOS_COMPROBACION"
RECTA = "99999-2R-RECTA"
SENTINEL = "valor-secreto-rechazado"
DATUM = PyprojDatumTransform()
CONTROL_HEADER = "punto_id,col,row,x_25830,y_25830,fuente_coordenada,detalle,estado,motivo_descarte"
CHECK_HEADER = "punto_id,col,row,x_25830,y_25830,fuente_coordenada"
MARGIN_HEADER = "lectura_id,eje,col,row,valor"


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


def _use_case(curated: Path, out: Path | None = None) -> FitRenovationSheets:
    return FitRenovationSheets(
        curated=CuratedSheetFiles(curated, FIXTURE),
        rasters=PdfSheetRasterAdapter(FIXTURE),
        datum=DATUM,
        sink=SheetFitFiles(out or curated.parent / "no-se-usa"),
    )


def _assess(curated: Path, unit: str) -> PointFitReport:
    report = _use_case(curated).assess_any(unit)
    assert isinstance(report, PointFitReport)
    return report


def _block(stdout: str, unit: str) -> str:
    match = re.search(rf"^unidad {re.escape(unit)}(?: |$)", stdout, re.M)
    assert match is not None
    return stdout[match.end() :].split("\nunidad ")[0]


def _rows(curated: Path, unit: str, name: str) -> list[str]:
    lines = (curated / unit / name).read_text(encoding="utf-8").splitlines()
    return lines[1:]


def _write(curated: Path, unit: str, name: str, header: str, rows: list[str]) -> None:
    body = "\n".join([header, *rows]) + "\n"
    (curated / unit / name).write_bytes(body.encode("utf-8"))


def _controls(curated: Path, unit: str) -> list[list[str]]:
    return [row.split(",") for row in _rows(curated, unit, "puntos_control.csv")]


def _write_controls(curated: Path, unit: str, rows: list[list[str]]) -> None:
    _write(curated, unit, "puntos_control.csv", CONTROL_HEADER, [",".join(r) for r in rows])


def _write_approval(curated: Path, unit: str, **fields: Any) -> None:
    data = {
        "formato": "aprobacion_encaje@1",
        "unit_id": unit,
        "estado": "aprobado",
        "huella_sha256": "0" * 64,
        "revisado_por": "fixture-sintetica",
        "revisado_en": "2026-11-29T12:00:00+01:00",
    }
    data.update(fields)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    (curated / unit / "aprobacion.json").write_text(text, encoding="utf-8")


def _written(out: Path) -> list[str]:
    return sorted(p.name for p in out.rglob("*") if p.is_file()) if out.exists() else []


def _synthetic_controls(curated: Path, pixels: list[tuple[float, float]]) -> list[list[str]]:
    """Puntos retenidos con la coordenada exacta de la afín ajustada de `99999-2R-PUNTOS`."""
    transform = _assess(curated, PUNTOS).fit
    assert transform is not None
    rows = []
    for k, (col, row) in enumerate(pixels, start=1):
        x, y = transform.transform.apply(col, row)
        rows.append(
            [f"P{k:02d}", f"{col:.2f}", f"{row:.2f}", f"{x:.3f}", f"{y:.3f}", "PNOA 2009"]
            + ["cruce_caminos", "retenido", ""]
        )
    return rows


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_ajuste_con_rmse_maximo_y_loo_de_fit_affine_pairs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado una hoja de 2.ª renovación sin cuadrícula y un fichero de puntos de control
    (píxel, coordenada ETRS89 medida sobre PNOA, descripción del detalle) cuando se ajusta
    entonces se obtiene una transformación afín con RMSE, residuo máximo y error LOO, calculados
    con el mismo código que #308 (`fit_affine_pairs`)."""
    curated = _copy(tmp_path, PUNTOS)
    report = _assess(curated, PUNTOS)
    fit = report.fit
    assert fit is not None and report.fit_issue is None
    pairs = [
        PixelTarget(p.point_id, p.pixel.col, p.pixel.row, p.target_25830)
        for p in retained_points(report.control_points)
    ]
    oracle = fit_affine_pairs(pairs, 6)
    assert fit.transform == oracle.transform
    assert (fit.rmse_m, fit.max_residual_m, fit.loo_rmse_m) == (
        oracle.rmse_m,
        oracle.max_residual_m,
        oracle.loo_rmse_m,
    )
    assert fit.residuals == oracle.residuals
    # El ajuste reproduce la verdad: la comprobación (sin ruido) queda por debajo de 0,5 m.
    assert report.check.rmse_m is not None and report.check.rmse_m < 0.5
    assert report.verdict.ok

    code, stdout, _ = _encaje(curated, tmp_path / "salida", [PUNTOS], capsys)
    assert code == 0
    block = _block(stdout, PUNTOS)
    assert "puntos de control sobre PNOA" in block
    assert (
        f"rmse {fit.rmse_m:.2f} m; residuo máximo {fit.max_residual_m:.2f} m; "
        f"rmse LOO {fit.loo_rmse_m:.2f} m" in block
    )
    assert re.search(r"^punto P01 cruce_caminos píxel \(400\.00, 350\.00\) -> ", block, re.M)
    assert "punto P09 cruce_caminos" in block and "descartado: dudoso_en_pnoa" in block
    document = json.loads((tmp_path / "salida" / "99999" / f"{PUNTOS}.encaje.json").read_text())
    assert document["transformacion"] == {
        "a": fit.transform.a,
        "b": fit.transform.b,
        "c": fit.transform.c,
        "d": fit.transform.d,
        "e": fit.transform.e,
        "f": fit.transform.f,
    }
    assert document["metricas"]["rmse_loo_m"] == round(fit.loo_rmse_m, 4)
    assert {p["detalle"] for p in document["puntos_control"]} >= {"cruce_caminos", "hito"}


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_pocos_puntos_o_mal_repartidos(tmp_path: Path) -> None:
    """CA2. Dado menos puntos de control que el mínimo, o mal repartidos (sin cuadrantes
    suficientes, casi alineados), cuando se ajusta entonces el veredicto es negativo y dice el
    motivo; no se produce transformación utilizable."""
    curated = _copy(tmp_path, PUNTOS)
    rows = _controls(curated, PUNTOS)
    # Cinco retenidos (y el descartado): menos del mínimo.
    _write_controls(curated, PUNTOS, rows[:5] + rows[8:])
    out = tmp_path / "salida"
    [outcome] = _use_case(curated, out).run([PUNTOS])
    report = outcome.report
    assert isinstance(report, PointFitReport)
    assert outcome.status == "rechazado" and report.fit is None
    assert "sin ajuste: menos de 6 puntos retenidos: 5" in report.verdict.reasons
    assert "retenidos 5 < 8" in report.verdict.reasons  # perfil `aproximada` (#437)
    assert _written(out) == []

    # Solo la mitad izquierda de la imagen: dos cuadrantes.
    left = [r for r in rows if float(r[1]) < 1600]
    pixels = [(float(r[1]), float(r[2])) for r in left]
    pixels += [(700.0, 700.0), (1200.0, 1800.0)]
    _write_controls(curated, PUNTOS, _synthetic_controls(_copy(tmp_path / "b", PUNTOS), pixels))
    report = _assess(curated, PUNTOS)
    assert not report.verdict.ok
    assert "cuadrantes ocupados 2 < mínimo 3" in report.verdict.reasons


# --- CA3 ------------------------------------------------------------------------------------


def test_ca3_comprobacion_independiente_con_los_umbrales_de_308(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado puntos de comprobación independientes de los del ajuste, cuando se evalúa
    entonces el veredicto se calcula sobre ellos con los mismos umbrales que #308 (o con umbrales
    propios justificados en el ADR, nunca más laxos sin decirlo) y se imprime cada punto con su
    residuo."""
    curated = _copy(tmp_path, PUNTOS, COMPROBACION)
    code, stdout, _ = _encaje(curated, tmp_path / "salida", [PUNTOS, COMPROBACION], capsys)
    assert code == 1
    loo_limit, max_limit = thresholds_m(5000)
    assert (loo_limit, max_limit) == (3.0, 7.0)  # los de #308 (0,6 mm y 1,4 mm de papel)
    # Desde #437 la comprobación por puntos usa los del «encaje aproximado» (ADR 0074, enmienda),
    # más laxos y dichos en el ADR: 6,5 m y 9 m.
    profile = accuracy_profile("aproximada", 5000)
    assert (profile.check_rmse_m, profile.check_max_m) == (6.5, 9.0)
    good = _assess(curated, PUNTOS)
    block = _block(stdout, PUNTOS)
    for residual in good.check.residuals:
        assert re.search(
            rf"^comprobación {residual.point_id} píxel \([0-9.]+, [0-9.]+\) residuo "
            rf"{residual.residual_m:.2f} m$",
            block,
            re.M,
        )
    assert "comprobación: n=3, rmse " in block and "(umbrales 6.50 m y 9.00 m)" in block
    bad = _block(stdout, COMPROBACION)
    assert "comprobación K01 píxel" in bad and "comprobación K03 píxel" in bad
    assert (
        "veredicto: no aceptable: comprobación rmse 7.60 m > umbral 6.50 m (encaje aproximado)"
        in bad
    )


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_margen_frente_a_pnoa_sin_entrar_en_el_ajuste(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado una coordenada leída del margen y su equivalente medido sobre PNOA, cuando se
    compara entonces el informe da la diferencia y si es compatible con la hipótesis de datum
    ED50 (EPSG:1632) o no; el margen nunca entra como punto de control del ajuste."""
    curated = _copy(tmp_path, PUNTOS)
    code, stdout, _ = _encaje(curated, tmp_path / "salida", [PUNTOS], capsys)
    assert code == 0
    block = _block(stdout, PUNTOS)
    report = _assess(curated, PUNTOS)
    for residual in report.margin.residuals:
        line = re.search(rf"^margen {residual.reading_id} {residual.axis} .*$", block, re.M)
        assert line is not None
        assert f"residuo EPSG:23030 {abs(residual.declared_m):.2f} m" in line.group(0)
        assert f"EPSG:25830 {abs(residual.alternative_m):.2f} m" in line.group(0)
    assert "margen: confirmada EPSG:23030 (tolerancia 50.00 m)" in block
    # La diferencia entre hipótesis es la de EPSG:1632: ~109 m en E y ~208 m en N.
    by_axis = {r.axis: r for r in report.margin.residuals}
    assert abs(by_axis["E"].alternative_m) == pytest.approx(109.4, abs=1.5)
    assert abs(by_axis["N"].alternative_m) == pytest.approx(207.6, abs=1.5)
    document = json.loads((tmp_path / "salida" / "99999" / f"{PUNTOS}.encaje.json").read_text())
    assert document["margen"]["operacion_datum"]["nombre"] == "ED50 to ETRS89 (7) (EPSG:1632)"
    # El margen no es punto de control: quitarlo no cambia la afín.
    (curated / PUNTOS / "margen.csv").unlink()
    assert _assess(curated, PUNTOS).fit == report.fit
    assert {p.point_id for p in report.control_points}.isdisjoint({"M01", "M02"})


# --- CA5 ------------------------------------------------------------------------------------


def test_ca5_la_aprobacion_caduca_si_cambian_puntos_imagen_o_ajuste(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado una aprobación humana con la huella de los puntos de control, cuando cambian
    los puntos, la imagen o el ajuste entonces la aprobación caduca y la hoja no se considera
    encajada (como #308)."""
    curated = _copy(tmp_path, PUNTOS)
    report = _assess(curated, PUNTOS)
    _write_approval(curated, PUNTOS, huella_sha256=report.fingerprint)
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [PUNTOS], capsys)
    assert code == 0 and "aprobación: aprobada" in stdout
    document = json.loads((out / "99999" / f"{PUNTOS}.encaje.json").read_text())
    assert document["aprobacion"] == "aprobado"
    assert document["huella_aprobada"] == report.fingerprint

    # Cambian los puntos: un píxel medio píxel más allá.
    rows = _controls(curated, PUNTOS)
    rows[0][1] = f"{float(rows[0][1]) + 0.5:.2f}"
    _write_controls(curated, PUNTOS, rows)
    out2 = tmp_path / "salida2"
    code, stdout, _ = _encaje(curated, out2, [PUNTOS], capsys)
    assert code == 1
    assert f"aprobación: caducada (aprobada {report.fingerprint})" in stdout
    assert "no escrito: aprobación caducada" in stdout and _written(out2) == []

    # La imagen (otro JPEG u otro PDF) y el cálculo entran en la huella.
    spec, points = report.spec, report.control_points
    checks, readings = report.check_points, report.margin_readings
    base = point_sheet_fingerprint(spec, points, checks, readings, report.datum)
    assert base == report.fingerprint
    other_image = replace(spec, image_sha256="f" * 64)
    assert point_sheet_fingerprint(other_image, points, checks, readings, report.datum) != base
    other_pdf = replace(spec, pdf_sha256="f" * 64)
    assert point_sheet_fingerprint(other_pdf, points, checks, readings, report.datum) != base
    monkeypatch.setattr(renovation_sheet_points, "POINT_FIT_METHOD", "encaje_puntos_control@2")
    assert point_sheet_fingerprint(spec, points, checks, readings, report.datum) != base


# --- CA6 ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "edit"),
    [
        ("puntos_control.csv", "referencia"),
        ("margen.csv", "referencia"),
        ("hoja.json", "clave"),
        ("puntos_control.csv", "columna"),
        ("puntos_control.csv", "detalle"),
    ],
)
def test_ca6_entrada_no_valida_falla_sin_repetir_el_valor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], file: str, edit: str
) -> None:
    """CA6. Dado un fichero de entrada no válido (referencias catastrales, titularidad, claves
    fuera de la lista blanca) cuando se lee entonces falla sin repetir el valor y sin escribir
    nada."""
    curated = _copy(tmp_path, PUNTOS)
    reference = "28043A00900012"
    assert CADASTRAL_REFERENCE_RE.search(reference)
    path = curated / PUNTOS / file
    if edit == "referencia" and file == "puntos_control.csv":
        rows = _controls(curated, PUNTOS)
        rows[2][5] = f"PNOA {reference}"
        _write_controls(curated, PUNTOS, rows)
        secret = reference
    elif edit == "referencia":
        lines = _rows(curated, PUNTOS, "margen.csv")
        lines[0] = lines[0].replace("M01,E", f"M01,{reference}")
        _write(curated, PUNTOS, "margen.csv", MARGIN_HEADER, lines)
        secret = reference
    elif edit == "clave":
        data = json.loads(path.read_text("utf-8"))
        data["titular"] = SENTINEL
        path.write_text(json.dumps(data), encoding="utf-8")
        secret = SENTINEL
    elif edit == "columna":
        lines = _rows(curated, PUNTOS, "puntos_control.csv")
        _write(
            curated,
            PUNTOS,
            file,
            CONTROL_HEADER + ",titular",
            [r + f",{SENTINEL}" for r in lines],
        )
        secret = SENTINEL
    else:
        rows = _controls(curated, PUNTOS)
        rows[0][6] = SENTINEL
        _write_controls(curated, PUNTOS, rows)
        secret = SENTINEL
    out = tmp_path / "salida"
    code, stdout, stderr = _encaje(curated, out, [PUNTOS], capsys)
    assert code == 1
    assert f"fallo: {file}: " in stdout
    if edit == "referencia":
        assert "no puede llevar una referencia catastral" in stdout
    if edit == "clave":
        assert "1 clave(s) desconocida(s)" in stdout
    assert secret not in stdout + stderr
    assert _written(out) == []


# --- CA7 ------------------------------------------------------------------------------------


def _snapshot(path: Path) -> list[tuple[str, int, int]]:
    if not path.exists():
        return []
    return sorted(
        (str(p.relative_to(path)), p.stat().st_size, p.stat().st_mtime_ns)
        for p in path.rglob("*")
        if p.is_file()
    )


def test_ca7_salidas_sin_imagen_ni_referencias_ni_titularidad(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado la salida del comando entonces nunca incluye bytes de imagen, referencias
    catastrales ni titularidad y nada va a `site/`."""
    before = (_snapshot(ROOT / "site"), _snapshot(ROOT / "curated"))
    curated = _copy(tmp_path, PUNTOS, MARGEN25830, COMPROBACION)
    fingerprint = _assess(curated, PUNTOS).fingerprint
    _write_approval(curated, PUNTOS, huella_sha256=fingerprint, nota=f"nota {SENTINEL}")
    out = tmp_path / "salida"
    code, stdout, stderr = _encaje(curated, out, [PUNTOS, MARGEN25830, COMPROBACION], capsys)
    assert code == 1
    files = [p for p in out.rglob("*") if p.is_file()]
    assert [p.name for p in files] == [f"{PUNTOS}.encaje.json"]
    texts = [stdout, stderr]
    for path in files:
        raw = path.read_bytes()
        assert len(raw) < 200_000
        assert b"\xff\xd8\xff" not in raw and b"\x89PNG" not in raw
        texts.append(raw.decode("utf-8"))
        document = json.loads(raw)
        assert "nota" not in json.dumps(document) and "encajado_por" not in document
        assert document["procedencia"]["publicable"] is False
    for text in texts:
        assert SENTINEL not in text
        assert CADASTRAL_REFERENCE_RE.search(text) is None
        assert "titular" not in text and "propietari" not in text
        assert "base64" not in text and "data:image" not in text
        assert "hoja_giro_leve.pdf" not in text and "hoja_recta.pdf" not in text
    assert (_snapshot(ROOT / "site"), _snapshot(ROOT / "curated")) == before


# --- CA8 ------------------------------------------------------------------------------------

REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"


def test_ca8_registry_anota_el_metodo_de_la_segunda_renovacion() -> None:
    """CA8. En REGISTRY.md, sección de #308, la línea de la 2.ª renovación pasa de «no
    aplicable» a la hipótesis de datum, el método de encaje por puntos de control y el estado
    de comprobación (confirmada / no confirmada / pendiente-local con las hojas reales).

    La fila «no aplicable» por cuadrícula la exige tal cual `test_historia_308.py::test_ca8`,
    que CA15 obliga a no tocar: se mantiene para el método por cuadrícula y debajo va la fila del
    método por puntos de control."""
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("### Encaje de las hojas de renovación de Colmenar (historia #308)")
    end = text.find("\n### ", start + 1)
    section = text[start:end]
    row = re.search(r"^\| 2R \(puntos de control sobre PNOA, #384\) \|.*$", section, re.M)
    assert row is not None
    cells = [c.strip() for c in row.group(0).strip("|").split("|")]
    hypothesis = r"EPSG:23030 \((por comprobar|confirmada|contradicha) con el margen\)"
    assert re.fullmatch(hypothesis, cells[1])
    assert re.fullmatch(r"2026-\d\d-\d\d", cells[2])
    # Estado de la comprobación: pendiente-local hasta la primera hoja real, luego confirmada o no.
    assert re.search(r"pendiente-local|no confirmada|\*\*confirmada\*\*", row.group(0))
    assert "encaje_hoja_puntos@1" in section


# --- CA9 ------------------------------------------------------------------------------------


def test_ca9_puntos_casi_alineados_o_colineales(tmp_path: Path) -> None:
    """CA9. Dado puntos de control en 3 cuadrantes pero casi alineados (por ejemplo, 6 puntos a
    lo largo de la diagonal de la imagen con una desviación de pocos píxeles), cuando se ajusta,
    entonces el veredicto es negativo con el motivo `puntos casi alineados: reparto <r> < mínimo
    0.20`, aunque `fit_affine_pairs` no lance `DegenerateAffineError`. Con puntos exactamente
    colineales o repetidos, el veredicto es negativo con `sin ajuste: <motivo de
    DegenerateAffineError>`, nunca un `fallo` ni una excepción sin capturar."""
    reference = _copy(tmp_path / "ref", PUNTOS)
    curated = _copy(tmp_path, PUNTOS)
    (curated / PUNTOS / "margen.csv").unlink()
    deviations = [3.0, -3.0, 3.0, -7.75, -3.0, 3.0]
    cols = [300.0, 800.0, 1300.0, 1605.0, 2300.0, 2900.0]
    pixels = [(c, 0.75 * c + d) for c, d in zip(cols, deviations, strict=True)]
    _write_controls(curated, PUNTOS, _synthetic_controls(reference, pixels))
    [outcome] = _use_case(curated).run([PUNTOS])
    report = outcome.report
    assert isinstance(report, PointFitReport)
    assert outcome.status == "rechazado" and report.fit is not None and report.fit_issue is None
    assert report.quadrants == 3
    [reason] = [r for r in report.verdict.reasons if r.startswith("puntos casi alineados")]
    assert re.fullmatch(r"puntos casi alineados: reparto 0\.\d\d < mínimo 0\.20", reason)

    exact = [(c, 0.75 * c) for c in cols]
    _write_controls(curated, PUNTOS, _synthetic_controls(reference, exact))
    [outcome] = _use_case(curated).run([PUNTOS])
    report = outcome.report
    assert isinstance(report, PointFitReport)
    assert outcome.status == "rechazado" and report.fit is None
    assert report.verdict.reasons[0] == (
        "sin ajuste: puntos colineales o repetidos: no determinan una afín"
    )
    repeated = [(400.0, 350.0)] * 3 + [(1600.0, 300.0)] * 3
    _write_controls(curated, PUNTOS, _synthetic_controls(reference, repeated))
    [outcome] = _use_case(curated).run([PUNTOS])
    report = outcome.report
    assert isinstance(report, PointFitReport) and outcome.status == "rechazado"
    assert report.verdict.reasons[0].startswith("sin ajuste: puntos repetidos")


# --- CA10 -----------------------------------------------------------------------------------


def test_ca10_comprobacion_no_independiente_o_insuficiente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. Dado un punto de comprobación a menos de 1 mm de papel (5 m a 1:5000) de un punto
    de control, retenido o descartado, medido sobre su coordenada EPSG:25830, cuando se lee la
    unidad, entonces la unidad sale como `fallo` con un mensaje que nombra los dos
    identificadores (`K02`, `P05`) y ninguna coordenada; con menos de 3 puntos de comprobación el
    veredicto es negativo (`comprobación insuficiente: <n> puntos < 3`)."""
    curated = _copy(tmp_path, PUNTOS, RECTA)
    checks = [r.split(",") for r in _rows(curated, PUNTOS, "comprobacion.csv")]
    controls = {r[0]: r for r in _controls(curated, PUNTOS)}
    for control_id in ("P05", "P09"):  # retenido y descartado
        moved = [list(r) for r in checks]
        x, y = float(controls[control_id][3]), float(controls[control_id][4])
        moved[1][3], moved[1][4] = f"{x + 3.0:.3f}", f"{y - 3.0:.3f}"  # 4,24 m
        _write(curated, PUNTOS, "comprobacion.csv", CHECK_HEADER, [",".join(r) for r in moved])
        out = tmp_path / f"salida{control_id}"
        code, stdout, _ = _encaje(curated, out, [PUNTOS, RECTA], capsys)
        assert code == 1
        message = f"K02: no es independiente de {control_id} (a menos de 1 mm de papel)"
        assert f"fallo: {message}" in stdout
        assert moved[1][3] not in stdout and f"{x + 3.0:.2f}" not in stdout.split(message)[0]
        assert _written(out) == [f"{RECTA}.encaje.json"]  # el lote sigue

    # A 5,5 m ya es independiente.
    moved = [list(r) for r in checks]
    x, y = float(controls["P05"][3]), float(controls["P05"][4])
    moved[1][3] = f"{x + 5.5:.3f}"
    moved[1][4] = f"{y:.3f}"
    _write(curated, PUNTOS, "comprobacion.csv", CHECK_HEADER, [",".join(r) for r in moved])
    [outcome] = _use_case(curated).run([PUNTOS])
    assert outcome.status != "fallo"

    _write(curated, PUNTOS, "comprobacion.csv", CHECK_HEADER, [",".join(r) for r in checks[:2]])
    report = _assess(curated, PUNTOS)
    assert "comprobación insuficiente: 2 puntos < 3" in report.verdict.reasons
    (curated / PUNTOS / "comprobacion.csv").unlink()
    report = _assess(curated, PUNTOS)
    assert report.verdict.reasons == ("comprobación insuficiente: 0 puntos < 3",)


# --- CA11 -----------------------------------------------------------------------------------


def test_ca11_comprobacion_fuera_de_umbral(tmp_path: Path) -> None:
    """CA11. Dado una hoja sintética cuyos puntos de comprobación dan un RMSE por encima de
    0,6 mm × escala (3 m a 1:5000) o un máximo por encima de 1,4 mm × escala (7 m), aunque el
    ajuste de los puntos de control esté dentro de los umbrales, cuando se ajusta, entonces el
    veredicto es negativo con `comprobación rmse <x> m > umbral 3.00 m (1:5000)` o `comprobación
    máximo <x> m > umbral 7.00 m (1:5000)`.

    Desde #437 los umbrales del método por puntos son los del «encaje aproximado» (6,5 m y 9 m):
    la fixture se regeneró con la comprobación a ~7,5 m y aquí se desplaza 12 m (antes 8)."""
    curated = _copy(tmp_path, COMPROBACION, PUNTOS)
    report = _assess(curated, COMPROBACION)
    assert report.fit is not None and report.fit.loo_rmse_m < 3.0
    assert report.fit.max_residual_m < 7.0
    assert report.verdict.reasons == (
        "comprobación rmse 7.60 m > umbral 6.50 m (encaje aproximado)",
    )

    checks = [r.split(",") for r in _rows(curated, PUNTOS, "comprobacion.csv")]
    checks[0][3] = f"{float(checks[0][3]) + 12.0:.3f}"
    _write(curated, PUNTOS, "comprobacion.csv", CHECK_HEADER, [",".join(r) for r in checks])
    report = _assess(curated, PUNTOS)
    assert report.check.max_m is not None and report.check.max_m > 9.0
    assert any(
        re.fullmatch(r"comprobación máximo \d+\.\d\d m > umbral 9\.00 m \(encaje aproximado\)", r)
        for r in report.verdict.reasons
    )
    assert any(r.startswith("comprobación rmse ") for r in report.verdict.reasons)


# --- CA12 -----------------------------------------------------------------------------------


def test_ca12_estados_del_margen(tmp_path: Path) -> None:
    """CA12. Dado lecturas del margen en los dos ejes generadas con la afín verdadera en
    EPSG:23030 (ED50), cuando se ajusta con `crs_declarado` EPSG:23030, el estado del margen es
    `confirmada`; generadas en EPSG:25830, `contradicha` y el veredicto es negativo (`el margen
    contradice EPSG:23030: compatible con EPSG:25830`); con un error de 300 m en una lectura,
    `incompatible` y veredicto negativo; sin `margen.csv` o con un solo eje, `no_comprobada` con
    su motivo, y el veredicto no cambia. Cambiar o quitar una lectura del margen no cambia ni un
    bit de la transformación, el RMSE, el LOO ni la comprobación (solo el estado del margen y la
    huella)."""
    curated = _copy(tmp_path, PUNTOS, MARGEN25830)
    base = _assess(curated, PUNTOS)
    assert base.margin.state == "confirmada" and base.verdict.ok

    contradicted = _assess(curated, MARGEN25830)
    assert contradicted.margin.state == "contradicha"
    assert contradicted.verdict.reasons == (
        "el margen contradice EPSG:23030: compatible con EPSG:25830",
    )

    margin = _rows(curated, PUNTOS, "margen.csv")
    fields = margin[0].split(",")
    fields[4] = f"{float(fields[4]) + 300:.0f}"
    _write(curated, PUNTOS, "margen.csv", MARGIN_HEADER, [",".join(fields), margin[1]])
    wrong = _assess(curated, PUNTOS)
    assert wrong.margin.state == "incompatible"
    assert wrong.verdict.reasons == (
        "las lecturas del margen no casan con el ajuste con ninguna hipótesis "
        "(tolerancia 50.00 m): M01",
    )

    _write(curated, PUNTOS, "margen.csv", MARGIN_HEADER, [margin[0]])
    one_axis = _assess(curated, PUNTOS)
    assert one_axis.margin.state == "no_comprobada"
    assert one_axis.margin.reason == "falta una lectura del eje N"
    assert one_axis.verdict == base.verdict

    (curated / PUNTOS / "margen.csv").unlink()
    without = _assess(curated, PUNTOS)
    assert without.margin.state == "no_comprobada"
    assert without.margin.reason == "sin lecturas del margen"
    assert without.verdict == base.verdict

    for other in (wrong, one_axis, without):
        assert other.fit == base.fit  # transformación, RMSE, máximo, LOO y residuos
        assert other.check == base.check
        assert other.fingerprint != base.fingerprint
    assert len({wrong.fingerprint, one_axis.fingerprint, without.fingerprint}) == 3


# --- CA13 -----------------------------------------------------------------------------------


def test_ca13_ficheros_del_otro_metodo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA13. Dado una unidad con `hoja_renovacion_puntos@1` y un `cruces.csv`, o una unidad
    `hoja_renovacion@1` con `puntos_control.csv` o `margen.csv`, cuando se lee, entonces la
    unidad sale como `fallo` («<fichero> no corresponde al método de la unidad») sin escribir
    nada y el lote sigue."""
    curated = _copy(tmp_path, PUNTOS, RECTA, MARGEN25830)
    shutil.copy(CURATED / RECTA / "cruces.csv", curated / PUNTOS / "cruces.csv")
    shutil.copy(CURATED / PUNTOS / "margen.csv", curated / RECTA / "margen.csv")
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [PUNTOS, RECTA, MARGEN25830], capsys)
    assert code == 1
    assert "fallo: cruces.csv: no corresponde al método de la unidad" in _block(stdout, PUNTOS)
    assert "fallo: margen.csv: no corresponde al método de la unidad" in _block(stdout, RECTA)
    assert "resumen: escritas 0, rechazadas 1, caducadas 0, fallos 2" in stdout
    (curated / RECTA / "margen.csv").unlink()
    shutil.copy(CURATED / PUNTOS / "puntos_control.csv", curated / RECTA / "puntos_control.csv")
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 1 and "fallo: puntos_control.csv: no corresponde al método" in stdout
    assert _written(out) == []


# --- CA14 -----------------------------------------------------------------------------------


def test_ca14_todas_con_los_dos_metodos(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA14. Dado `catastro-historico encaje --todas` sobre un directorio con unidades de los dos
    métodos, cuando se ejecuta, entonces cada una se encaja por su método, el resumen cuenta las
    dos y el `encaje.json` de la de puntos lleva `formato: encaje_hoja_puntos@1`, `metodo:
    puntos_control_pnoa` y las claves comunes con #308 (`unit_id`, `municipio_ine`, `hoja`,
    `producto`, `poligono`, `periodo`, `transformacion`, `huella`, `huella_aprobada`,
    `aprobacion`, `veredicto`, `procedencia`) con el mismo significado."""
    curated = _copy(tmp_path, PUNTOS, RECTA)
    out = tmp_path / "salida"
    argv = ["catastro-historico", "encaje", "--todas", "--curated", str(curated)]
    argv += ["--datos", str(FIXTURE), "--salida", str(out)]
    code, stdout, _ = _run(argv, capsys)
    assert code == 0
    assert "resumen: escritas 2, rechazadas 0, caducadas 0, fallos 0" in stdout
    assert "puntos de control sobre PNOA" in _block(stdout, PUNTOS)
    assert "cruces: previstos 12" in _block(stdout, RECTA)
    points = json.loads((out / "99999" / f"{PUNTOS}.encaje.json").read_text())
    grid = json.loads((out / "99999" / f"{RECTA}.encaje.json").read_text())
    # `@2` desde #437 (bloque `exactitud`).
    assert points["formato"] == "encaje_hoja_puntos@2"
    assert points["metodo"] == "puntos_control_pnoa"
    assert grid["formato"] == "encaje_hoja_renovacion@2"
    common = {
        "unit_id",
        "municipio_ine",
        "hoja",
        "producto",
        "poligono",
        "periodo",
        "transformacion",
        "huella",
        "huella_aprobada",
        "aprobacion",
        "veredicto",
        "procedencia",
    }
    assert common <= set(points) and common <= set(grid)
    for key in ("municipio_ine", "producto", "poligono", "periodo", "aprobacion"):
        assert points[key] == grid[key]
    assert points["unit_id"] == PUNTOS and points["hoja"] == "PUNTOS"
    assert set(points["transformacion"]) == set(grid["transformacion"]) == set("abcdef")
    # Misma convención: píxel continuo -> EPSG:25830 (los dos ajustes de la misma zona).
    assert points["transformacion"]["a"] == pytest.approx(grid["transformacion"]["a"], abs=200)
    assert set(points["veredicto"]) == set(grid["veredicto"]) == {"aceptable", "motivos"}
    assert set(grid["procedencia"]) <= set(points["procedencia"])
    for key in grid["procedencia"]:
        if key != "fecha_acceso":
            assert points["procedencia"][key] == grid["procedencia"][key]
    assert points["procedencia"]["fuentes_coordenadas"] == ["PNOA 2009", "PNOA 2023"]
    assert points["procedencia"]["referencia_coordenadas"] == "PNOA, CC BY 4.0 (scne.es)"
    assert points["huella"] == _assess(curated, PUNTOS).fingerprint
    assert len(points["envolvente_px"]) >= 3


# --- CA15 -----------------------------------------------------------------------------------

# Sacados de `main` (68f0660) con el mismo comando (ver el docstring del módulo).
GRID_FINGERPRINTS = {
    "99999-2R-RECTA": "74ea5d0cd2e7eee135fd15c626615019b02f4a7ee8b3939ccccb073b19991da2",
    "99999-2R-GIROLEVE": "0a418d0a24de833f31663e9be2046387e05b943c284957686eed1b4783ddd26b",
    "99999-2R-GIRO180": "853b65848e858accefcfe8038ccdbcec767d37afaa48068810a69ca8477d4393",
    "99999-3R-DESPLAZADO": "9b6370394858cf7a0e3703d32713d7fd3012bd8e5c334fa08b156111d8467f4b",
}
# Historia #437: el `encaje.json` de cuadrícula pasa a `encaje_hoja_renovacion@2` con el bloque
# `exactitud`, así que su sha256 cambia (no su huella: `GRID_FINGERPRINTS` sigue igual). Sacados
# con el mismo comando tras #437.
GRID_FILES_SHA256 = {
    "99999-2R-RECTA": "7a52ea132cc52feb2d7a84573aa000dcec08345290257948827fa55d7072c570",
    "99999-2R-GIROLEVE": "bbb5ecc2c1e71c7f75e1759e0532cf11af48ebe96b832d71f6558004e4e4f72b",
    "99999-2R-GIRO180": "75aafcd7877b41d2521058ba182c6c1c96f3d7c38dccc05b9c8958c6533a962a",
    "99999-3R-DESPLAZADO": "be5f53d742f4d688a18ff5282e1f4111ed64bca7340f3a36c59e60b06b679610",
}
REAL_CURATED = ROOT / "curated" / "catastro_historico"


def test_ca15_las_unidades_por_cuadricula_no_cambian(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA15. Dado las unidades por cuadrícula ya existentes (fixtures de #307/#308 y
    `curated/catastro_historico/28043-3R-*`), cuando se ejecuta el encaje tras esta historia,
    entonces su huella, su salida y su `encaje.json` no cambian byte a byte (las aprobaciones de
    la 3.ª siguen vigentes) y `test_historia_308.py` pasa sin tocarlo.

    Enmienda del fundador (2026-11-30): se admite un cambio mínimo en
    `test_historia_308.py::test_ca8`, que pasa a `encaje` solo las unidades del método por
    cuadrícula (`read_method(u) == "cuadricula"`) en lugar de `--todas`."""
    units = sorted(GRID_FINGERPRINTS)
    curated = _copy(tmp_path, *units)
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, units, capsys)
    assert code == 0
    for unit in units:
        assert f"huella: {GRID_FINGERPRINTS[unit]}" in _block(stdout, unit)
        raw = (out / "99999" / f"{unit}.encaje.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == GRID_FILES_SHA256[unit]
        # El camino nuevo (`assess_any` con `read_method`) da el mismo informe que `assess`.
        assert _use_case(curated).assess_any(unit) == _use_case(curated).assess(unit)
    # Las unidades reales de la 3.ª siguen siendo de cuadrícula y se leen igual.
    files = CuratedSheetFiles(REAL_CURATED, ROOT / "data" / "raw" / "catastro_historico")
    real = [u for u in files.list_units() if "-3R-" in u]
    assert real, "faltan las unidades reales de la 3.ª en curated/catastro_historico"
    for unit in real:
        assert files.read_method(unit) == "cuadricula"
        assert files.read_sheet(unit).unit_id == unit


# --- CA16 -----------------------------------------------------------------------------------


def test_ca16_puntos_con_e_y_n_intercambiados(tmp_path: Path) -> None:
    """CA16. Dado puntos de control con E y N intercambiados (la afín sale reflejada, `b·f −
    c·e > 0`), cuando se ajusta, entonces el veredicto es negativo con `hoja reflejada: revisa
    los puntos`."""
    curated = _copy(tmp_path, PUNTOS)
    (curated / PUNTOS / "margen.csv").unlink()
    rows = _controls(curated, PUNTOS)
    xs = [float(r[3]) for r in rows]
    ys = [float(r[4]) for r in rows]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    for row, x, y in zip(rows, xs, ys, strict=True):
        row[3], row[4] = f"{mx + (y - my):.3f}", f"{my + (x - mx):.3f}"
    _write_controls(curated, PUNTOS, rows)
    report = _assess(curated, PUNTOS)
    assert report.fit is not None
    t = report.fit.transform
    assert t.b * t.f - t.c * t.e > 0
    assert "hoja reflejada: revisa los puntos" in report.verdict.reasons
    assert not math.isnan(report.fit.rmse_m)
