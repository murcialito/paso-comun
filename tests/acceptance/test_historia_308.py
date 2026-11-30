"""Historia #308: encajar las hojas de 2.ª y 3.ª renovación de Colmenar por la cuadrícula UTM,
con veredicto y aprobación (uso interno). Los docstrings copian el criterio literal.

Las hojas son las SINTÉTICAS de #307 (`tests/fixtures/catastro_historico_cuadricula/`) y las
unidades curadas, también sintéticas, viven en su `curated/` (municipio 99999, sin nada del
Catastro). Los tests copian esas unidades a `tmp_path` y escriben allí sus variantes.

Notas sobre lo real frente al texto:
- Las anclas de las fixtures son C01 = nodo (467000, 4436500) y C02 = nodo (468500, 4437500),
  con el píxel de `verdad.json` desplazado entre 15 y 25 px.
- `verdad.json` guarda la afín como `[b, c, a, e, f, d]` en nombres de `AffineTransform`:
  `E = v[0]·col + v[1]·fila + v[2]`, `N = v[3]·col + v[4]·fila + v[5]` (D2 del diseño).
- CA5 y el cruce retenido de CA7 envuelven el ráster real con un doble que oculta o mueve
  cruces: así se prueban por el comando las hojas «con pocos cruces» o «con ruido» sin
  fabricar PDF nuevos (el sha256 del JPEG depende de libjpeg).
"""

import json
import math
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.catastro_historico.curated import CuratedSheetFiles
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.fit_files import SheetFitFiles
from parcel_intel.adapters.catastro_historico.raster import (
    NumpySheetRaster,
    PdfSheetRasterAdapter,
)
from parcel_intel.adapters.curated_historic import CuratedHistoricFiles
from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.cli import main as cli
from parcel_intel.domain.affine_fit import PixelTarget, fit_affine_pairs
from parcel_intel.domain.georeferencing import AffineTransform, fit_affine
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.renovation_sheet import (
    CrossMeasurement,
    GridAxes,
    PixelPoint,
    ReflectedSheetError,
    SheetFitReport,
    SheetImageInfo,
    fit_and_discard,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "catastro_historico_cuadricula"
CURATED = FIXTURE / "curated"
TRUTH: dict[str, Any] = json.loads((FIXTURE / "verdad.json").read_text(encoding="utf-8"))
WIDTH, HEIGHT = TRUTH["ancho_px"], TRUTH["alto_px"]
RECTA = "99999-2R-RECTA"
GIRO180 = "99999-2R-GIRO180"
GIROLEVE = "99999-2R-GIROLEVE"
DESPLAZADO = "99999-3R-DESPLAZADO"
SENTINEL = "valor-secreto-rechazado"
DATUM = PyprojDatumTransform()
PIXELS = [(0.0, 0.0), (WIDTH, 0.0), (0.0, HEIGHT), (WIDTH, HEIGHT), (WIDTH / 2, HEIGHT / 2)]
ED50_OFFSET = (-109.44, -207.56)  # oráculo de #307 (REGISTRY.md) en (468000, 4437000)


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


def _use_case(curated: Path, out: Path, raster: Any = None) -> FitRenovationSheets:
    return FitRenovationSheets(
        curated=CuratedSheetFiles(curated, FIXTURE),
        rasters=raster or PdfSheetRasterAdapter(FIXTURE),
        datum=DATUM,
        sink=SheetFitFiles(out),
    )


def _assess(curated: Path, unit: str) -> SheetFitReport:
    return _use_case(curated, curated.parent / "no-se-usa").assess(unit)


def _sheet(curated: Path, unit: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((curated / unit / "hoja.json").read_text("utf-8"))
    return data


def _write_sheet(curated: Path, unit: str, data: dict[str, Any]) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    (curated / unit / "hoja.json").write_text(text, encoding="utf-8")


def _write_crosses(curated: Path, unit: str, rows: list[str]) -> None:
    body = "\n".join(["cruce_id,tipo,col,row,x,y", *rows]) + "\n"
    (curated / unit / "cruces.csv").write_bytes(body.encode("utf-8"))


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


def _truth_ed50(name: str, col: float, row: float) -> tuple[float, float]:
    v = TRUTH["hojas"][name]["afin_pixel_a_ed50"]
    return (v[0] * col + v[1] * row + v[2], v[3] * col + v[4] * row + v[5])


def _truth_etrs89(name: str, col: float, row: float) -> tuple[float, float]:
    return DATUM.to_etrs89([_truth_ed50(name, col, row)], "EPSG:23030")[0]


def _node_pixel(name: str, east: float, north: float) -> tuple[float, float]:
    for node in TRUTH["hojas"][name]["nodos"]:
        if node["E"] == east and node["N"] == north:
            return node["col"], node["row"]
    raise AssertionError("nodo no encontrado")


def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _written(out: Path) -> list[str]:
    return sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())


def _fingerprint(stdout: str, unit: str) -> str:
    block = stdout.split(f"unidad {unit}")[1]
    match = re.search(r"^huella: ([0-9a-f]{64})$", block, re.M)
    assert match is not None
    return match.group(1)


class _WrappedRaster:
    """Ráster real con un filtro sobre lo que devuelve el localizador. Las dos primeras
    llamadas (las anclas) pasan tal cual."""

    def __init__(
        self,
        inner: NumpySheetRaster,
        change: Callable[[int, PixelPoint, CrossMeasurement], CrossMeasurement | None],
    ) -> None:
        self._inner = inner
        self._change = change
        self._calls = 0

    @property
    def info(self) -> SheetImageInfo:
        return self._inner.info

    def locate_cross(
        self, near: PixelPoint, radius_px: float, arm_px: float, axes: GridAxes
    ) -> CrossMeasurement | None:
        found = self._inner.locate_cross(near, radius_px, arm_px, axes)
        self._calls += 1
        if found is None or self._calls <= 2:
            return found
        return self._change(self._calls, near, found)


class _WrappedAdapter:
    def __init__(
        self, change: Callable[[int, PixelPoint, CrossMeasurement], CrossMeasurement | None]
    ) -> None:
        self._inner = PdfSheetRasterAdapter(FIXTURE)
        self._change = change

    def open(
        self, pdf: str, pdf_sha256: str, image_sha256: str, min_score: float
    ) -> _WrappedRaster:
        return _WrappedRaster(
            self._inner.open(pdf, pdf_sha256, image_sha256, min_score), self._change
        )


def _patch_raster(
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[int, PixelPoint, CrossMeasurement], CrossMeasurement | None],
) -> None:
    def build(args: Any) -> FitRenovationSheets:
        return FitRenovationSheets(
            curated=CuratedSheetFiles(args.curated, args.datos),
            rasters=_WrappedAdapter(change),
            datum=DATUM,
            sink=SheetFitFiles(args.salida),
        )

    monkeypatch.setattr(cli, "_renovation_sheet_use_case", build)


def _moved(found: CrossMeasurement, dc: float, dr: float) -> CrossMeasurement:
    position = PixelPoint(col=found.position.col + dc, row=found.position.row + dr)
    return CrossMeasurement(position=position, score=found.score)


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_hoja_recta_encaja_con_metricas_y_a_menos_de_medio_metro(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dada la hoja sintética recta de 1:5000 (`hoja_recta.pdf`, declarada `EPSG:23030`
    como su `verdad.json`) con sus cruces en posiciones conocidas, cuando se encaja, entonces el
    ajuste devuelve la transformación píxel → EPSG:25830, el RMSE, el residuo máximo y el RMSE
    LOO sobre los cruces retenidos (12 retenidos, 4 cuadrantes), y un píxel cualquiera de la
    imagen (se prueban las cuatro esquinas y el centro) cae a menos de 0,5 m de su coordenada
    conocida (`to_etrs89(afín de verdad(píxel), "EPSG:23030")`)."""
    curated = _copy(tmp_path, RECTA)
    report = _assess(curated, RECTA)
    fit = report.fit
    assert fit is not None and report.verdict.ok
    assert fit.n_retained == 12 and fit.quadrants == 4
    assert fit.rmse_m < 0.5 and fit.max_residual_m < 0.5 and fit.loo_rmse_m < 0.5
    for col, row in PIXELS:
        assert _distance(fit.transform.apply(col, row), _truth_etrs89("recta", col, row)) < 0.5

    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 0
    assert "cruces: previstos 12, encontrados 12, retenidos 12, descartados 0, cuadrantes 4" in (
        stdout
    )
    assert re.search(
        r"^rmse \d+\.\d\d m; residuo máximo \d+\.\d\d m; rmse LOO \d+\.\d\d m", stdout, re.M
    )
    document = json.loads((out / "99999" / f"{RECTA}.encaje.json").read_text("utf-8"))
    assert set(document["transformacion"]) == {"a", "b", "c", "d", "e", "f"}
    assert document["metricas"]["declarada"]["n"] == 12


# --- CA2 ------------------------------------------------------------------------------------


def _angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def test_ca2_giro_detectado_y_reflexion_vigilada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dadas la hoja girada 180° y la de giro leve (1,5°), cuando se encajan con sus dos
    anclas, entonces el sistema detecta el giro y lo informa (`giro` ≈ 180° y ≈ 1,5° con
    ±0,1°, comparando módulo 360°) sin que se declare, y el píxel equivalente de la hoja girada
    180° (`ancho − col`, `alto − fila`) cae a menos de 0,5 m del de la hoja recta.
    **Reflexión** (precisado por el arquitecto): dos anclas siempre admiten una semejanza sin
    reflexión, así que la reflexión no se puede ver en las anclas; se vigila en la afín final.
    (a) Test de dominio: `fit_and_discard` con los cruces de la hoja recta y los píxeles
    reflejados (`col → ancho − col`) lanza `ReflectedSheetError` con «hoja reflejada: revisa las
    anclas» (determinante `b·f − c·e > 0`). (b) Extremo a extremo: la hoja recta con las anclas
    declaradas con las N intercambiadas (coordenadas que implican una reflexión) nunca sale
    `escrito`: queda `rechazado` o `fallo` y el comando sale con 1."""
    curated = _copy(tmp_path, RECTA, GIRO180, GIROLEVE)
    recta = _assess(curated, RECTA)
    giro = _assess(curated, GIRO180)
    leve = _assess(curated, GIROLEVE)
    assert recta.fit is not None and giro.fit is not None and leve.fit is not None
    assert _angle_diff(giro.fit.rotation_deg, 180.0) <= 0.1
    assert _angle_diff(leve.fit.rotation_deg, 1.5) <= 0.1
    assert giro.verdict.ok and leve.verdict.ok
    for col, row in PIXELS + [(609.3, 2190.1), (2000.0, 700.0)]:
        straight = recta.fit.transform.apply(col, row)
        turned = giro.fit.transform.apply(WIDTH - col, HEIGHT - row)
        assert _distance(straight, turned) < 0.5
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [GIRO180, GIROLEVE], capsys)
    assert code == 0
    assert re.search(r"giro (180\.00|-180\.00|179\.9\d)°", stdout)
    assert "giro 1.50°" in stdout or "giro 1.49°" in stdout

    # (a) Dominio: los mismos cruces con los píxeles reflejados.
    reflected = []
    for cross in recta.cross_set.crosses:
        assert cross.measurement is not None
        position = cross.measurement.position
        mirrored = PixelPoint(col=WIDTH - position.col, row=position.row)
        reflected.append(
            type(cross)(
                node=cross.node,
                source=cross.source,
                cross_id=cross.cross_id,
                measurement=CrossMeasurement(position=mirrored, score=cross.measurement.score),
                status=cross.status,
            )
        )
    nodes = [(c.node.i, c.node.j) for c in reflected]
    targets = dict(
        zip(nodes, DATUM.to_etrs89([c.node.declared for c in reflected], "EPSG:23030"), strict=True)
    )
    with pytest.raises(ReflectedSheetError, match="hoja reflejada: revisa las anclas"):
        fit_and_discard(reflected, targets, DATUM.operation("EPSG:23030"), WIDTH, HEIGHT, 5000)

    # (b) Extremo a extremo: N intercambiadas en las anclas.
    swapped = _copy(tmp_path / "swapped", RECTA)
    _write_crosses(
        swapped,
        RECTA,
        ["C01,ancla,630.0,2175.0,467000,4437500", "C02,ancla,2950.0,640.0,468500,4436500"],
    )
    out_swapped = tmp_path / "salida-n"
    code, stdout, _ = _encaje(swapped, out_swapped, [RECTA], capsys)
    assert code == 1
    assert "escrito:" not in stdout
    assert "no escrito:" in stdout or "fallo:" in stdout
    assert _written(out_swapped) == []


# --- CA3 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["ausente", None, "EPSG:4326"])
def test_ca3_sin_crs_declarado_no_se_asume_ninguno(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], value: str | None
) -> None:
    """CA3. Dada una unidad sin `crs_declarado`, con `null` o con un valor fuera de
    `EPSG:23030` y `EPSG:25830`, cuando se pide el encaje, entonces falla con un mensaje que dice
    que el sistema no asume ningún sistema de referencia, sale con 1 y no escribe nada."""
    curated = _copy(tmp_path, RECTA)
    data = _sheet(curated, RECTA)
    if value == "ausente":
        del data["crs_declarado"]
    else:
        data["crs_declarado"] = value
    _write_sheet(curated, RECTA, data)
    out = tmp_path / "salida"
    code, stdout, stderr = _encaje(curated, out, [RECTA], capsys)
    assert code == 1
    assert "el sistema no asume ningún sistema de referencia" in stdout
    assert "EPSG:4326" not in stdout + stderr
    assert not out.exists() or _written(out) == []


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_ed50_se_transforma_con_epsg_1632_y_olvidarlo_rompe(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada la hoja sintética rotulada en ED50 y declarada `EPSG:23030`, cuando se encaja,
    entonces las coordenadas resultantes son las de EPSG:1632 (≤ 0,5 m frente a transformar la
    verdad de la fixture), y un test fija el desplazamiento frente a declararla `EPSG:25830` en
    el píxel del nodo (468000, 4437000): (−109,44 m; −207,56 m) ± 0,5 m, el oráculo de #307
    (REGISTRY.md), de modo que olvidar la transformación rompe un test. La salida nombra la
    operación usada (`ED50 to ETRS89 (7) (EPSG:1632)`)."""
    curated = _copy(tmp_path, RECTA)
    ed50 = _assess(curated, RECTA)
    assert ed50.fit is not None
    assert ed50.fit.datum.name == "ED50 to ETRS89 (7) (EPSG:1632)"
    for node in TRUTH["hojas"]["recta"]["nodos"]:
        got = ed50.fit.transform.apply(node["col"], node["row"])
        expected = DATUM.to_etrs89([(node["E"], node["N"])], "EPSG:23030")[0]
        assert _distance(got, expected) <= 0.5

    data = _sheet(curated, RECTA)
    data["crs_declarado"] = "EPSG:25830"
    _write_sheet(curated, RECTA, data)
    etrs = _assess(curated, RECTA)
    assert etrs.fit is not None
    col, row = _node_pixel("recta", 468000.0, 4437000.0)
    a = ed50.fit.transform.apply(col, row)
    b = etrs.fit.transform.apply(col, row)
    assert a[0] - b[0] == pytest.approx(ED50_OFFSET[0], abs=0.5)
    assert a[1] - b[1] == pytest.approx(ED50_OFFSET[1], abs=0.5)
    # La alternativa de la declarada en ED50 es la de declararla ETRS89, y al revés.
    assert ed50.alternative_fit is not None
    assert _distance(ed50.alternative_fit.transform.apply(col, row), b) < 0.01

    code, stdout, _ = _encaje(_copy(tmp_path / "otra", RECTA), tmp_path / "s", [RECTA], capsys)
    assert code == 0
    assert "por ED50 to ETRS89 (7) (EPSG:1632) (±1.50 m)" in stdout


# --- CA5 ------------------------------------------------------------------------------------


def _only_near(
    cols: tuple[float, float], rows: tuple[float, float]
) -> Callable[[int, PixelPoint, CrossMeasurement], CrossMeasurement | None]:
    def change(_: int, near: PixelPoint, found: CrossMeasurement) -> CrossMeasurement | None:
        inside = cols[0] <= near.col <= cols[1] and rows[0] <= near.row <= rows[1]
        return found if inside else None

    return change


def _shifted(
    moves: dict[tuple[float, float], tuple[float, float]],
) -> Callable[[int, PixelPoint, CrossMeasurement], CrossMeasurement]:
    """Mueve el cruce medido cerca de cada píxel `(col, fila)` de la hoja recta."""

    def change(_: int, near: PixelPoint, found: CrossMeasurement) -> CrossMeasurement:
        for (col, row), (dc, dr) in moves.items():
            if abs(found.position.col - col) < 3 and abs(found.position.row - row) < 3:
                return _moved(found, dc, dr)
        return found

    return change


# Cuatro cruces movidos 20 px a lo largo de la rejilla: el ajuste los absorbe a medias y ninguno
# supera el umbral de descarte (3 × la mediana), así que suben el RMSE LOO y el residuo máximo.
_SPREAD = _shifted(
    {
        (1395.1, 1402.7): (20, 0),
        (2180.9, 2190.1): (20, 0),
        (2966.7, 1402.7): (20, 0),
        (609.3, 615.3): (20, 0),
    }
)
# Cuatro cruces agrupados, movidos 20 px en direcciones distintas: se descartan los cuatro.
_CLUSTER = _shifted(
    {
        (609.3, 1402.7): (20, 0),
        (609.3, 615.3): (0, 20),
        (1395.1, 1402.7): (-20, 0),
        (2180.9, 2190.1): (0, -20),
    }
)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            _only_near((0.0, 1.0), (0.0, 1.0)),
            [re.escape("sin ajuste (menos de 4 cruces)"), "retenidos 2 < 4"],
        ),
        (
            _only_near((0.0, 1600.0), (1200.0, 2400.0)),
            ["cuadrantes ocupados 2 < mínimo 3"],
        ),
        (
            _SPREAD,
            [
                r"rmse_loo \d+\.\d\d m > umbral 3\.00 m \(1:5000\)",
                r"residuo_max \d+\.\d\d m > umbral 7\.00 m \(1:5000\)",
            ],
        ),
        (_CLUSTER, [r"descartados 33\.33 % > umbral 25\.00 %"]),
    ],
    ids=["pocos-cruces", "cuadrantes", "loo-y-residuo", "descartes"],
)
def test_ca5_veredicto_negativo_con_todos_sus_motivos(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[int, PixelPoint, CrossMeasurement], CrossMeasurement | None],
    expected: list[str],
) -> None:
    """CA5. Dada una hoja con menos de 4 cruces retenidos, o con retenidos en menos de 3
    cuadrantes, o con el RMSE LOO o el residuo máximo por encima del umbral de su escala, o con
    más del 25 % de descartes, cuando se encaja, entonces el veredicto es negativo con todos sus
    motivos (valor y umbral), el comando sale con 1 y no se escribe `encaje.json`. Con menos de
    4 cruces encontrados no hay afín: el informe dice `sin ajuste (menos de 4 cruces)` en lugar
    de las métricas y el veredicto lleva `retenidos N < 4`."""
    _patch_raster(monkeypatch, change)
    curated = _copy(tmp_path, RECTA)
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 1
    verdict = next(line for line in stdout.splitlines() if line.startswith("veredicto:"))
    assert verdict.startswith("veredicto: no aceptable: ")
    for pattern in expected:
        assert re.search(pattern, verdict), (pattern, verdict)
    if "sin ajuste" in verdict:
        assert "rmse: sin ajuste (menos de 4 cruces)" in stdout
        assert "rmse LOO" not in stdout
    assert "no escrito:" in stdout
    assert not out.exists() or _written(out) == []


# --- CA6 ------------------------------------------------------------------------------------


def _measured_pairs(
    report: SheetFitReport, skip: tuple[float, float] | None = None
) -> list[PixelTarget]:
    points = []
    for cross in report.cross_set.retained:
        if skip is not None and cross.node.declared == skip:
            continue
        assert cross.measurement is not None
        target = DATUM.to_etrs89([cross.node.declared], "EPSG:23030")[0]
        position = cross.measurement.position
        points.append(PixelTarget(cross.label, position.col, position.row, target))
    return points


def _same_transform(a: AffineTransform, b: AffineTransform, tolerance_m: float) -> None:
    for col, row in PIXELS:
        assert _distance(a.apply(col, row), b.apply(col, row)) <= tolerance_m


def test_ca6_cruces_inconsistentes_se_descartan_con_su_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dada la hoja sintética con un cruce desplazado 20 px de su nodo, y dada la hoja
    recta con un tercer cruce `control` declarado en el píxel de un nodo y con la coordenada de
    otro nodo, cuando se encaja, entonces cada uno se descarta con su motivo (`inconsistente con
    la rejilla: residuo LOO … > …` y `coordenada declarada inconsistente con la rejilla: …`) y el
    ajuste se calcula sin ellos. Con el control inconsistente, transformación y métricas
    coinciden (±1e-6) con las de la hoja recta sin control. Con el cruce desplazado, quedan 11
    retenidos, y transformación y métricas coinciden (±0,01 m) con las de `fit_affine_pairs`
    sobre los 11 cruces medidos de la hoja recta sin ese nodo. Si el inconsistente es un ancla
    (la hoja desplazada con el ancla C02 en el nodo desplazado), el veredicto es negativo con
    `ancla C02 inconsistente con la rejilla`."""
    curated = _copy(tmp_path, RECTA, DESPLAZADO)
    recta = _assess(curated, RECTA)
    assert recta.fit is not None

    # Cruce desplazado.
    shifted = _assess(curated, DESPLAZADO)
    assert shifted.fit is not None and shifted.fit.n_retained == 11
    discarded = [c for c in shifted.cross_set.crosses if c.status == "descartado"]
    assert len(discarded) == 1
    assert discarded[0].node.declared == (468000.0, 4437000.0)
    assert re.fullmatch(
        r"inconsistente con la rejilla: residuo LOO \d+\.\d\d m > \d+\.\d\d m",
        discarded[0].discard_reason or "",
    )
    oracle = fit_affine_pairs(_measured_pairs(recta, skip=(468000.0, 4437000.0)), 4)
    _same_transform(shifted.fit.transform, oracle.transform, 0.01)
    assert shifted.fit.rmse_m == pytest.approx(oracle.rmse_m, abs=0.01)
    assert shifted.fit.max_residual_m == pytest.approx(oracle.max_residual_m, abs=0.01)
    assert shifted.fit.loo_rmse_m == pytest.approx(oracle.loo_rmse_m, abs=0.01)
    assert shifted.verdict.ok

    # Control en el píxel de (467500, 4437000) con la coordenada de (468000, 4436500).
    control = _copy(tmp_path / "control", RECTA)
    col, row = _node_pixel("recta", 467500.0, 4437000.0)
    _write_crosses(
        control,
        RECTA,
        [
            "C01,ancla,630.0,2175.0,467000,4436500",
            "C02,ancla,2950.0,640.0,468500,4437500",
            f"C03,control,{col:.2f},{row:.2f},468000,4436500",
        ],
    )
    with_control = _assess(control, RECTA)
    assert with_control.fit is not None
    entry = next(c for c in with_control.cross_set.crosses if c.cross_id == "C03")
    assert entry.status == "descartado" and entry.measurement is None
    assert (entry.discard_reason or "").startswith(
        "coordenada declarada inconsistente con la rejilla: el cruce del nodo está a "
    )
    for name in ("a", "b", "c", "d", "e", "f"):
        assert getattr(with_control.fit.transform, name) == pytest.approx(
            getattr(recta.fit.transform, name), abs=1e-6
        )
    for name in ("rmse_m", "max_residual_m", "loo_rmse_m"):
        assert getattr(with_control.fit, name) == pytest.approx(getattr(recta.fit, name), abs=1e-6)
    assert with_control.fit.n_retained == 12

    # Un control que sí casa toma el nodo con su id y no crea otra entrada.
    good = _copy(tmp_path / "bueno", RECTA)
    col, row = _node_pixel("recta", 468000.0, 4436500.0)
    _write_crosses(
        good,
        RECTA,
        [
            "C01,ancla,630.0,2175.0,467000,4436500",
            "C02,ancla,2950.0,640.0,468500,4437500",
            f"C03,control,{col + 5:.2f},{row - 5:.2f},468000,4436500",
        ],
    )
    matched = _assess(good, RECTA)
    c03 = [c for c in matched.cross_set.crosses if c.cross_id == "C03"]
    assert len(c03) == 1 and c03[0].source == "control" and c03[0].status == "retenido"
    assert len(matched.cross_set.crosses) == 12

    # Ancla C02 en el nodo desplazado.
    anchor = _copy(tmp_path / "ancla", DESPLAZADO)
    _write_crosses(
        anchor,
        DESPLAZADO,
        ["C01,ancla,630.0,2175.0,467000,4436500", "C02,ancla,2215.0,1390.0,468000,4437000"],
    )
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(anchor, out, [DESPLAZADO], capsys)
    assert code == 1
    verdict = next(line for line in stdout.splitlines() if line.startswith("veredicto:"))
    assert "ancla C02 inconsistente con la rejilla" in verdict
    assert not out.exists() or _written(out) == []


# --- CA7 ------------------------------------------------------------------------------------


def _change_cross(curated: Path) -> None:
    _write_crosses(
        curated,
        RECTA,
        ["C01,ancla,631.0,2175.0,467000,4436500", "C02,ancla,2950.0,640.0,468500,4437500"],
    )


def _set(key: str, value: Any) -> Callable[[Path], None]:
    def change(curated: Path) -> None:
        data = _sheet(curated, RECTA)
        data[key] = value
        _write_sheet(curated, RECTA, data)

    return change


def _set_detection(curated: Path) -> None:
    data = _sheet(curated, RECTA)
    data["deteccion"]["puntuacion_minima"] = 0.6
    _write_sheet(curated, RECTA, data)


def _change_checks(curated: Path) -> None:
    path = curated / RECTA / "comprobacion.csv"
    path.write_bytes(path.read_bytes().replace(b"PNOA 2023", b"PNOA 2022"))


@pytest.mark.parametrize(
    "change",
    [
        _change_cross,
        _set("crs_declarado", "EPSG:25830"),
        _set("paso_rejilla_m", 250),
        _set("escala", 4000),
        _set_detection,
    ],
    ids=["cruce-declarado", "crs", "paso", "escala", "deteccion"],
)
def test_ca7_aprobacion_con_huella_que_caduca(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Callable[[Path], None]
) -> None:
    """CA7. Dada una unidad encajada, cuando `aprobacion.json` lleva `estado: aprobado` con la
    huella impresa, entonces el informe dice `aprobación: aprobada` y `encaje.json` lleva
    `aprobacion: aprobado`. Cuando cambia cualquier cruce declarado, el `crs_declarado`, el
    paso, la escala, los parámetros de detección o un cruce retenido, la huella cambia, el
    informe dice `aprobación: caducada` con las dos huellas, sale con 1 y no escribe. Sin
    `aprobacion.json`, `pendiente`; con `rechazado` (y `nota`), `rechazada`. Cambiar solo
    `comprobacion.csv`, `encajado_por` o `encajado_en` **no** cambia la huella."""
    curated = _copy(tmp_path, RECTA)
    code, stdout, _ = _encaje(curated, tmp_path / "s0", [RECTA], capsys)
    assert code == 0 and "aprobación: pendiente" in stdout
    fingerprint = _fingerprint(stdout, RECTA)

    _write_approval(curated, RECTA, huella_sha256=fingerprint)
    out = tmp_path / "s1"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 0 and "aprobación: aprobada" in stdout
    document = json.loads((out / "99999" / f"{RECTA}.encaje.json").read_text("utf-8"))
    assert document["aprobacion"] == "aprobado"
    assert document["huella"] == fingerprint == document["huella_aprobada"]

    # Lo que no entra en la huella.
    _change_checks(curated)
    _set("encajado_por", "otra-persona")(curated)
    _set("encajado_en", "2026-11-30T09:00:00+01:00")(curated)
    code, stdout, _ = _encaje(curated, tmp_path / "s2", [RECTA], capsys)
    assert code == 0 and "aprobación: aprobada" in stdout
    assert _fingerprint(stdout, RECTA) == fingerprint

    change(curated)
    out = tmp_path / "s3"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 1
    new = _fingerprint(stdout, RECTA)
    assert new != fingerprint
    assert f"aprobación: caducada (aprobada {fingerprint})" in stdout
    assert not out.exists() or _written(out) == []


def test_ca7_cruce_retenido_rechazada_y_pendiente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7 (cruce retenido, `rechazado` y `pendiente`). Un cruce retenido medido en otro
    sitio cambia la huella; con `rechazado` y `nota`, `rechazada` (y la nota no sale)."""
    curated = _copy(tmp_path, RECTA)
    code, stdout, _ = _encaje(curated, tmp_path / "s0", [RECTA], capsys)
    fingerprint = _fingerprint(stdout, RECTA)
    _write_approval(curated, RECTA, estado="rechazado", huella_sha256=fingerprint, nota=SENTINEL)
    out = tmp_path / "s1"
    code, stdout, stderr = _encaje(curated, out, [RECTA], capsys)
    assert code == 0 and "aprobación: rechazada" in stdout
    document_text = (out / "99999" / f"{RECTA}.encaje.json").read_text("utf-8")
    assert json.loads(document_text)["aprobacion"] == "rechazado"
    assert SENTINEL not in stdout + stderr + document_text

    _write_approval(curated, RECTA, huella_sha256=fingerprint)

    def nudge(_: int, near: PixelPoint, found: CrossMeasurement) -> CrossMeasurement:
        if abs(found.position.col - 1395.0) < 3 and abs(found.position.row - 2190.0) < 3:
            return _moved(found, 0.3, 0.0)
        return found

    _patch_raster(monkeypatch, nudge)
    out = tmp_path / "s2"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 1
    assert _fingerprint(stdout, RECTA) != fingerprint
    assert f"aprobación: caducada (aprobada {fingerprint})" in stdout
    assert not out.exists() or _written(out) == []


# --- CA8 (local) ----------------------------------------------------------------------------

REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
REAL_CURATED = ROOT / "curated" / "catastro_historico"
REAL_DATA = ROOT / "data" / "raw" / "catastro_historico"


def _registry_section() -> str:
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("### Encaje de las hojas de renovación de Colmenar (historia #308)")
    ends = [e for e in (text.find("\n### ", start + 1), text.find("\n## ", start + 1)) if e != -1]
    return text[start : min(ends) if ends else len(text)]


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_hojas_reales_con_las_dos_hipotesis_anotadas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. [local] Dadas las hojas reales de 2R y 3R de Colmenar en
    `data/raw/catastro_historico/28043/` (como mínimo dos hojas de cada producto para fijar la
    hipótesis; las que cruzan los candidatos se encajan con el mismo comando), cuando se ejecuta
    `catastro-historico encaje`, entonces informa para cada hoja los cruces usados, el RMSE y,
    **para el sistema declarado y para la hipótesis alternativa**, el residuo contra al menos
    tres puntos de comprobación independientes (`comprobacion.csv`: cruces de caminos visibles
    en la hoja y en la ortofoto PNOA actual). La hipótesis elegida es la de menor residuo y
    queda anotada en `REGISTRY.md` con la fecha, por producto; también se anota qué trae de
    verdad cada PDF (riesgo R1 de #307). Lo ejecuta el fundador o un agente local; mientras no
    se haga, la PR lleva `pendiente-local`.

    Enmienda del fundador (2026-11-29): las hojas de 2R no llevan la cuadrícula impresa, así que
    CA8 se cumple con la 3R (al menos dos hojas) y la fila de 2R queda «no aplicable» en
    `REGISTRY.md`. Su encaje, con puntos de control, es la historia #384.

    Enmienda del fundador a CA15 de #384 (2026-11-30): a `encaje` solo se le pasan las unidades
    del método por cuadrícula, en lugar de `--todas`; las de puntos de control (#384) tienen su
    propia salida y las vigila `test_historia_384.py`."""
    files = CuratedSheetFiles(REAL_CURATED, REAL_DATA)
    if not (REAL_DATA / "28043").is_dir() or not files.list_units():
        pytest.skip("sin hojas reales ni unidades curadas: se pasa en local (pendiente-local)")
    units = tuple(u for u in files.list_units() if files.read_method(u) == "cuadricula")
    assert len([u for u in units if "-3R-" in u]) >= 2
    argv = ["catastro-historico", "encaje", *units, "--curated", str(REAL_CURATED)]
    argv += ["--datos", str(REAL_DATA), "--salida", str(tmp_path / "salida")]
    _, stdout, _ = _run(argv, capsys)
    for unit in units:
        block = stdout.split(f"unidad {unit}")[1].split("\nunidad ")[0]
        assert "cruces: previstos" in block and re.search(r"^rmse \d", block, re.M)
        lines = [line for line in block.splitlines() if line.startswith("comprobación EPSG")]
        assert len(lines) == 2
        assert all(
            re.search(r"n=(\d+)", line) and int(re.findall(r"n=(\d+)", line)[0]) >= 3
            for line in lines
        )
    section = _registry_section()
    assert re.search(r"\| 3R \| EPSG:(23030|25830) \| 2026-\d\d-\d\d \|", section)
    assert re.search(
        r"\| 2R \| no aplicable \(sin cuadrícula impresa; #384\) \| 2026-\d\d-\d\d \|", section
    )
    assert "pendiente de la ejecución local" not in section


# --- CA9 ------------------------------------------------------------------------------------


def _snapshot(path: Path) -> list[tuple[str, int, int]]:
    if not path.exists():
        return []
    return sorted(
        (str(p.relative_to(path)), p.stat().st_size, p.stat().st_mtime_ns)
        for p in path.rglob("*")
        if p.is_file()
    )


def test_ca9_salidas_sin_imagen_ni_referencias_ni_texto_libre(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado cualquier salida del comando (stdout, stderr y `encaje.json`), cuando se
    inspecciona, entonces no contiene bytes de imagen, recortes, `CADASTRAL_REFERENCE_RE` ni
    texto libre de la entrada (la `nota` de `aprobacion.json` no sale nunca). `encaje.json`
    pesa menos de 200 000 bytes, y no se escribe nada en `site/` ni en `curated/`."""
    before = (_snapshot(ROOT / "site"), _snapshot(ROOT / "curated"))
    curated = _copy(tmp_path, RECTA, DESPLAZADO)
    fingerprint = _fingerprint(_encaje(curated, tmp_path / "s0", [RECTA], capsys)[1], RECTA)
    _write_approval(
        curated, RECTA, estado="rechazado", huella_sha256=fingerprint, nota=f"nota {SENTINEL}"
    )
    out = tmp_path / "salida"
    code, stdout, stderr = _encaje(curated, out, [RECTA, DESPLAZADO], capsys)
    assert code == 0
    files = [p for p in out.rglob("*") if p.is_file()]
    assert sorted(p.name for p in files) == [f"{RECTA}.encaje.json", f"{DESPLAZADO}.encaje.json"]
    texts = [stdout, stderr]
    for path in files:
        raw = path.read_bytes()
        assert len(raw) < 200_000
        assert b"\xff\xd8\xff" not in raw and b"\x89PNG" not in raw
        texts.append(raw.decode("utf-8"))
    for text in texts:
        assert SENTINEL not in text
        assert CADASTRAL_REFERENCE_RE.search(text) is None
        assert "base64" not in text and "data:image" not in text
        assert "hoja_recta.pdf" not in text  # ni rutas de la entrada
    assert (_snapshot(ROOT / "site"), _snapshot(ROOT / "curated")) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["curated", "s0", "salida"]


# --- CA10 -----------------------------------------------------------------------------------


def _unknown_key(curated: Path) -> None:
    _set("clave_nueva", SENTINEL)(curated)


def _wrong_type(curated: Path) -> None:
    _set("poligono", SENTINEL)(curated)


def _absolute(curated: Path) -> None:
    _set("pdf", f"/{SENTINEL}.pdf")(curated)


def _dotdot(curated: Path) -> None:
    _set("pdf", f"../{SENTINEL}.pdf")(curated)


def _not_pnoa(curated: Path) -> None:
    path = curated / RECTA / "comprobacion.csv"
    path.write_bytes(path.read_bytes().replace(b"PNOA 2023", f"Catastro {SENTINEL}".encode(), 1))


def _bad_reviewer(curated: Path) -> None:
    _write_approval(curated, RECTA, revisado_por=f"{SENTINEL}@x")


def _bad_cross(curated: Path) -> None:
    _write_crosses(
        curated,
        RECTA,
        [f"C01,ancla,{SENTINEL},2175.0,467000,4436500", "C02,ancla,2950.0,640.0,468500,4437500"],
    )


@pytest.mark.parametrize(
    ("mutation", "file", "field"),
    [
        (_unknown_key, "hoja.json", "clave(s) desconocida(s)"),
        (_wrong_type, "hoja.json", "poligono"),
        (_absolute, "hoja.json", "pdf"),
        (_dotdot, "hoja.json", "pdf"),
        (_not_pnoa, "comprobacion.csv", "fuente_coordenada"),
        (_bad_reviewer, "aprobacion.json", "revisado_por"),
        (_bad_cross, "cruces.csv", "col"),
    ],
    ids=["clave", "tipo", "absoluta", "puntos", "no-pnoa", "revisor", "cruce"],
)
def test_ca10_entrada_curada_no_valida_sin_repetir_el_valor(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mutation: Callable[[Path], None],
    file: str,
    field: str,
) -> None:
    """CA10 (añadido por el arquitecto). Dada una entrada curada con una clave desconocida, un
    tipo equivocado, una ruta absoluta o con `..`, un `fuente_coordenada` que no es de PNOA o un
    `revisado_por` que no es un usuario de GitHub, cuando se encaja, entonces falla esa unidad
    con un mensaje que nombra solo el fichero y el campo, nunca el valor (un centinela
    `valor-secreto-rechazado` no aparece en stdout ni stderr), y las demás unidades del lote
    siguen."""
    curated = _copy(tmp_path, RECTA, GIROLEVE)
    mutation(curated)
    out = tmp_path / "salida"
    code, stdout, stderr = _encaje(curated, out, [RECTA, GIROLEVE], capsys)
    assert code == 1
    assert SENTINEL not in stdout and SENTINEL not in stderr
    block = stdout.split(f"unidad {RECTA}")[1].split("\nunidad ")[0]
    failure = next(line for line in block.splitlines() if line.startswith("fallo: "))
    assert file in failure and field in failure
    assert _written(out) == [f"99999/{GIROLEVE}.encaje.json"]
    assert "resumen: escritas 1, rechazadas 0, caducadas 0, fallos 1" in stdout


# --- CA11 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("pdf_sha256", "0" * 64, "sha256 del PDF"),
        ("imagen_sha256", "0" * 64, "sha256 de la imagen"),
        ("imagen_ancho_px", 3201, "imagen_ancho_px no coincide con la imagen"),
        ("imagen_alto_px", 2401, "imagen_alto_px no coincide con la imagen"),
    ],
)
def test_ca11_huellas_o_dimensiones_que_no_coinciden(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str, value: Any, expected: str
) -> None:
    """CA11 (añadido). Dado un `pdf_sha256` o un `imagen_sha256` que no coinciden con los
    ficheros, o un `imagen_ancho_px`/`imagen_alto_px` distinto del de la imagen, cuando se
    encaja, entonces falla esa unidad sin escribir nada. Y `encaje --todas` sobre un directorio
    curado con tres unidades (una buena, una rechazada por veredicto y una con la huella
    caducada) escribe solo la buena, informa las tres y sale con 1."""
    curated = _copy(tmp_path, RECTA)
    _set(key, value)(curated)
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 1
    failure = next(line for line in stdout.splitlines() if line.startswith("fallo: "))
    assert expected in failure
    assert not out.exists() or _written(out) == []


def test_ca11_todas_escribe_solo_la_buena(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA11 (lote). `encaje --todas` sobre un directorio curado con tres unidades (una buena,
    una rechazada por veredicto y una con la huella caducada) escribe solo la buena, informa
    las tres y sale con 1."""
    curated = _copy(tmp_path, RECTA, DESPLAZADO, GIROLEVE)
    _write_crosses(
        curated,
        DESPLAZADO,
        ["C01,ancla,630.0,2175.0,467000,4436500", "C02,ancla,2215.0,1390.0,468000,4437000"],
    )
    _write_approval(curated, GIROLEVE, unit_id=GIROLEVE, huella_sha256="a" * 64)
    out = tmp_path / "salida"
    argv = ["catastro-historico", "encaje", "--todas", "--curated", str(curated)]
    argv += ["--datos", str(FIXTURE), "--salida", str(out)]
    code, stdout, _ = _run(argv, capsys)
    assert code == 1
    for unit in (RECTA, DESPLAZADO, GIROLEVE):
        assert f"unidad {unit} (" in stdout
    assert _written(out) == [f"99999/{RECTA}.encaje.json"]
    assert "resumen: escritas 1, rechazadas 1, caducadas 1, fallos 0" in stdout


def test_ca11_sin_unidades_ni_todas_sale_con_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA11 (uso). Sin unidades ni `--todas` (o con las dos), el comando sale con 1."""
    code, _, stderr = _encaje(tmp_path, tmp_path / "s", [], capsys)
    assert code == 1 and "--todas" in stderr
    code, _, _ = _encaje(tmp_path, tmp_path / "s", [RECTA, "--todas"], capsys)
    assert code == 1


# --- CA12 -----------------------------------------------------------------------------------


def test_ca12_fit_affine_pairs_equivale_a_fit_affine() -> None:
    """CA12 (añadido). `fit_affine_pairs(min_points=6)` da los mismos parámetros y métricas que
    `georeferencing.fit_affine` (±1e-9) sobre los puntos retenidos de la fixture `280075-w1` de
    #139. `lint-imports`, `mypy` y `ruff` en verde."""
    historico = ROOT / "tests" / "fixtures" / "caminos" / "planimetrias" / "historico"
    points = CuratedHistoricFiles(historico).read_control_points("280075-w1").points
    retained = [p for p in points if p.retained]
    reference = fit_affine(retained)
    pairs = [PixelTarget(p.point_id, p.col, p.row, p.target) for p in retained]
    mine = fit_affine_pairs(pairs, min_points=6)
    for name in ("a", "b", "c", "d", "e", "f"):
        assert getattr(mine.transform, name) == pytest.approx(
            getattr(reference.transform, name), abs=1e-9
        )
    assert mine.n == reference.n_retained
    for name in ("rmse_m", "max_residual_m", "loo_rmse_m"):
        assert getattr(mine, name) == pytest.approx(getattr(reference, name), abs=1e-9)
    for a, b in zip(mine.residuals, reference.residuals, strict=True):
        assert a.point_id == b.point_id
        assert a.residual_m == pytest.approx(b.residual_m, abs=1e-9)
        assert a.loo_residual_m == pytest.approx(b.loo_residual_m, abs=1e-9)


# --- CA13 -----------------------------------------------------------------------------------


def test_ca13_la_comprobacion_que_prefiere_la_alternativa_rechaza(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13 (añadido por el arquitecto en el diseño de #308). Dada una unidad con 3 o más
    puntos de comprobación cuyo menor residuo es el de la hipótesis **alternativa**, cuando se
    encaja, entonces el veredicto es negativo con el motivo `la comprobación prefiere <crs>:
    rmse X m frente a Y m del declarado`, sale con 1 y no escribe. Con menos de 3 puntos se
    informa `comprobación: insuficiente (menos de 3 puntos)` y no cambia el veredicto. Es la
    guarda del riesgo R5: un encaje con el datum equivocado (unos 235 m en Colmenar) no se puede
    aprobar."""
    curated = _copy(tmp_path, RECTA)
    _set("crs_declarado", "EPSG:25830")(curated)
    out = tmp_path / "salida"
    code, stdout, _ = _encaje(curated, out, [RECTA], capsys)
    assert code == 1
    verdict = next(line for line in stdout.splitlines() if line.startswith("veredicto:"))
    match = re.search(
        r"la comprobación prefiere EPSG:23030: rmse (\d+\.\d\d) m frente a (\d+\.\d\d) m del "
        r"declarado",
        verdict,
    )
    assert match is not None
    assert float(match.group(1)) < 0.5 and 230 < float(match.group(2)) < 240
    assert not out.exists() or _written(out) == []

    # Con dos puntos: insuficiente y el veredicto no cambia.
    path = curated / RECTA / "comprobacion.csv"
    lines = path.read_bytes().decode("utf-8").splitlines()
    path.write_bytes(("\n".join(lines[:3]) + "\n").encode("utf-8"))
    code, stdout, _ = _encaje(curated, tmp_path / "s2", [RECTA], capsys)
    assert code == 0
    assert "comprobación: insuficiente (menos de 3 puntos)" in stdout
    assert "veredicto: aceptable" in stdout


# --- CA14 -----------------------------------------------------------------------------------


def test_ca14_dos_ejecuciones_identicas_byte_a_byte(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA14 (añadido). Dada la misma unidad, cuando se encaja dos veces, entonces stdout y
    `encaje.json` son idénticos byte a byte. El orden de los cruces y la huella no dependen del
    orden de las filas del CSV más allá de lo que se declara."""
    curated = _copy(tmp_path, RECTA)
    col, row = _node_pixel("recta", 468000.0, 4436500.0)
    rows = [
        "C01,ancla,630.0,2175.0,467000,4436500",
        "C02,ancla,2950.0,640.0,468500,4437500",
        f"C03,control,{col:.2f},{row:.2f},468000,4436500",
    ]
    _write_crosses(curated, RECTA, rows)
    first = _encaje(curated, tmp_path / "a", [RECTA], capsys)
    second = _encaje(curated, tmp_path / "a", [RECTA], capsys)
    assert first == second and first[0] == 0
    path = tmp_path / "a" / "99999" / f"{RECTA}.encaje.json"
    content = path.read_bytes()
    _encaje(curated, tmp_path / "b", [RECTA], capsys)
    assert (tmp_path / "b" / "99999" / f"{RECTA}.encaje.json").read_bytes() == content

    _write_crosses(curated, RECTA, list(reversed(rows)))
    reordered = _encaje(curated, tmp_path / "c", [RECTA], capsys)
    assert _fingerprint(reordered[1], RECTA) == _fingerprint(first[1], RECTA)
    assert reordered[1].replace(str(tmp_path / "c"), "X") == first[1].replace(
        str(tmp_path / "a"), "X"
    )
