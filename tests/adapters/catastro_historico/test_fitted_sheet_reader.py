"""Lector de los `encaje.json` para #306 (`FittedSheetFiles`, historia #437): ida y vuelta con
lo que escribe `SheetFitFiles` en los dos métodos, y los rechazos que no cubre CA12 de la
historia (perfil, LOO, ruta, aprobación, `unit_id`, JSON roto...). Fixture sintética de #384."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.catastro_historico.curated import CuratedSheetFiles
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.fit_files import FittedSheetFiles, SheetFitFiles
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter
from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.domain.renovation_sheet_points import PointFitReport
from parcel_intel.ports.errors import FittedSheetFormatError, FittedSheetNotFoundError

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "fixtures" / "catastro_historico_cuadricula"
POINTS = "99999-2R-PUNTOS_APROX"
GRID = "99999-2R-RECTA"
SENTINEL = "valor-secreto-rechazado"


@pytest.fixture(scope="module")
def written(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    """`encaje.json` de una unidad por puntos y otra por cuadrícula, con sus informes."""
    base = tmp_path_factory.mktemp("encajes")
    curated = base / "curated"
    for unit in (POINTS, GRID):
        shutil.copytree(FIXTURE / "curated" / unit, curated / unit)
    out = base / "salida"
    use_case = FitRenovationSheets(
        CuratedSheetFiles(curated, FIXTURE),
        PdfSheetRasterAdapter(FIXTURE),
        PyprojDatumTransform(),
        SheetFitFiles(out),
    )
    outcomes = use_case.run([POINTS, GRID])
    assert [o.status for o in outcomes] == ["escrito", "escrito"]
    return out, {o.unit_id: o.report for o in outcomes}


def _copy(written: tuple[Path, dict[str, Any]], tmp_path: Path) -> Path:
    out = tmp_path / "salida"
    shutil.copytree(written[0], out)
    return out


def _edit(out: Path, unit: str, change: Any) -> None:
    path = out / "99999" / f"{unit}.encaje.json"
    document = json.loads(path.read_text("utf-8"))
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")


def test_ida_y_vuelta_por_puntos(written: tuple[Path, dict[str, Any]]) -> None:
    out, reports = written
    report = reports[POINTS]
    assert isinstance(report, PointFitReport) and report.fit is not None
    sheet = FittedSheetFiles(out).read("99999", POINTS)
    assert (sheet.unit_id, sheet.municipality_code, sheet.polygon) == (POINTS, "99999", 1)
    assert (sheet.product, sheet.sheet_label, sheet.period) == ("2R", "PUNTOS_APROX", (1994, 2005))
    assert (sheet.method, sheet.accuracy) == ("puntos_control_pnoa", "aproximada")
    assert sheet.loo_rmse_m == round(report.fit.loo_rmse_m, 4)
    assert sheet.transform == report.fit.transform
    assert sheet.hull_px == report.hull_px and len(sheet.hull_px) >= 3
    assert sheet.fingerprint == report.fingerprint
    assert (sheet.approval, sheet.approved_fingerprint) == ("pendiente", None)


def test_ida_y_vuelta_por_cuadricula(written: tuple[Path, dict[str, Any]]) -> None:
    out, reports = written
    report = reports[GRID]
    sheet = FittedSheetFiles(out).read("99999", GRID)
    assert (sheet.method, sheet.accuracy, sheet.hull_px) == ("cuadricula", "precisa", ())
    assert sheet.loo_rmse_m == round(report.fit.loo_rmse_m, 4)
    assert sheet.transform == report.fit.transform
    assert sheet.fingerprint == report.fingerprint


def test_lista_las_unidades_e_ignora_temporales(
    written: tuple[Path, dict[str, Any]], tmp_path: Path
) -> None:
    out = _copy(written, tmp_path)
    (out / "99999" / f".{POINTS}.encaje.json.tmp").write_text("{}", encoding="utf-8")
    (out / "99999" / "otro.json").write_text("{}", encoding="utf-8")
    reader = FittedSheetFiles(out)
    assert reader.list_units("99999") == (POINTS, GRID)
    assert reader.list_units("28043") == ()
    with pytest.raises(FittedSheetFormatError, match="municipio"):
        reader.list_units(SENTINEL)


def _set(path: str, value: Any) -> Any:
    keys = path.split(".")

    def change(document: dict[str, Any]) -> None:
        target = document
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value

    return change


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        (_set("formato", SENTINEL), "formato no admitido"),
        (_set("metodo", SENTINEL), "metodo no corresponde al formato"),
        (_set("exactitud", SENTINEL), "exactitud falta o no es un objeto"),
        (_set("exactitud.perfil", SENTINEL), "exactitud.perfil no es el de la clase"),
        (_set("exactitud.perfil", "precisa@1"), "exactitud.perfil no es el de la clase"),
        (_set("exactitud.rmse_loo_m", -1.0), "exactitud.rmse_loo_m debe ser un número finito >= 0"),
        (_set("exactitud.rmse_loo_m", None), "exactitud.rmse_loo_m"),
        (_set("exactitud.rmse_loo_m", SENTINEL), "exactitud.rmse_loo_m"),
        (_set("exactitud.rmse_loo_m", True), "exactitud.rmse_loo_m"),
        (_set("veredicto", SENTINEL), "veredicto.aceptable debe ser true"),
        (_set("procedencia.publicable", True), "procedencia.publicable debe ser false"),
        (_set("aprobacion", "rechazado"), "aprobacion debe ser aprobado o pendiente"),
        (_set("aprobacion", "aprobado"), "huella_aprobada no coincide con huella"),
        (_set("unit_id", SENTINEL), "unit_id no corresponde a la ruta"),
        (_set("municipio_ine", "28043"), "municipio_ine no corresponde a la ruta"),
        (_set("producto", SENTINEL), "producto no admitido"),
        (_set("poligono", SENTINEL), "poligono debe ser un entero"),
        (_set("poligono", True), "poligono debe ser un entero"),
        (_set("hoja", ""), "hoja debe ser un texto"),
        (_set("periodo", [1994]), "periodo debe ser dos años enteros"),
        (_set("huella", SENTINEL), "huella debe ser 64 hexadecimales"),
        (_set("huella_aprobada", 7), "huella_aprobada debe ser un texto o null"),
        (_set("transformacion", {"a": 1.0}), "transformacion debe llevar a..f"),
        (_set("transformacion.a", SENTINEL), "transformacion debe llevar a..f finitos"),
        (_set("envolvente_px", [[1.0, SENTINEL]]), "envolvente_px debe ser una lista"),
        (_set("envolvente_px", [[1.0, 2.0, 3.0]]), "envolvente_px debe ser una lista"),
        (_set("envolvente_px", SENTINEL), "envolvente_px debe ser una lista"),
    ],
)
def test_rechaza_sin_repetir_el_valor(
    written: tuple[Path, dict[str, Any]], tmp_path: Path, change: Any, detail: str
) -> None:
    out = _copy(written, tmp_path)
    _edit(out, POINTS, change)
    with pytest.raises(FittedSheetFormatError, match=detail) as error:
        FittedSheetFiles(out).read("99999", POINTS)
    assert error.value.path == f"{POINTS}.encaje.json"
    assert SENTINEL not in str(error.value)


def test_json_roto_o_no_objeto(written: tuple[Path, dict[str, Any]], tmp_path: Path) -> None:
    out = _copy(written, tmp_path)
    path = out / "99999" / f"{POINTS}.encaje.json"
    path.write_bytes(b"{" + SENTINEL.encode())
    with pytest.raises(FittedSheetFormatError, match="no es JSON válido") as error:
        FittedSheetFiles(out).read("99999", POINTS)
    assert SENTINEL not in str(error.value)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(FittedSheetFormatError, match="no es un objeto JSON"):
        FittedSheetFiles(out).read("99999", POINTS)


def test_rutas_fuera_de_la_raiz_y_ausentes(tmp_path: Path) -> None:
    reader = FittedSheetFiles(tmp_path)
    with pytest.raises(FittedSheetFormatError, match="ruta fuera de la raíz") as error:
        reader.read("99999", "../" + SENTINEL)
    assert SENTINEL not in str(error.value)
    with pytest.raises(FittedSheetFormatError, match="ruta fuera de la raíz"):
        reader.read("../x", POINTS)
    with pytest.raises(FittedSheetNotFoundError):
        reader.read("99999", POINTS)
