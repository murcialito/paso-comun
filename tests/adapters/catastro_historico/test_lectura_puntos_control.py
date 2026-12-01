"""Lector de la entrada curada por puntos de control (historia #384) y escritura de su
`encaje.json`. Unidades sintéticas copiadas de la fixture a `tmp_path`."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.catastro_historico.curated import CuratedSheetFiles
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.fit_files import MAX_BYTES, SheetFitFiles
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter
from parcel_intel.application.fit_renovation_sheet_points import FitRenovationSheetByPoints
from parcel_intel.domain.renovation_sheet import UndeclaredCrsError
from parcel_intel.ports.errors import (
    CuratedSheetFormatError,
    CuratedSheetNotFoundError,
    SheetFitSinkError,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "catastro_historico_cuadricula"
UNIT = "99999-2R-PUNTOS"
GRID = "99999-2R-RECTA"
SECRET = "valor-secreto-rechazado"
CONTROL_HEADER = "punto_id,col,row,x_25830,y_25830,fuente_coordenada,detalle,estado,motivo_descarte"


@pytest.fixture
def curated(tmp_path: Path) -> Path:
    root = tmp_path / "curated"
    shutil.copytree(FIXTURE / "curated" / UNIT, root / UNIT)
    shutil.copytree(FIXTURE / "curated" / GRID, root / GRID)
    return root


def _files(root: Path) -> CuratedSheetFiles:
    return CuratedSheetFiles(root, FIXTURE)


def _edit_sheet(root: Path, **changes: Any) -> None:
    path = root / UNIT / "hoja.json"
    data = json.loads(path.read_text("utf-8"))
    for key, value in changes.items():
        if value is ...:
            del data[key]
        else:
            data[key] = value
    path.write_text(json.dumps(data), encoding="utf-8")


def _append(root: Path, name: str, line: str) -> None:
    path = root / UNIT / name
    path.write_bytes(path.read_bytes() + line.encode("utf-8") + b"\n")


def test_lee_la_unidad_por_puntos(curated: Path) -> None:
    files = _files(curated)
    assert files.list_units() == (UNIT, GRID)
    assert files.read_method(UNIT) == "puntos_control_pnoa"
    assert files.read_method(GRID) == "cuadricula"
    spec = files.read_point_sheet(UNIT)
    assert spec.declared_crs == "EPSG:23030" and spec.scale_denominator == 5000
    points = files.read_control_points(UNIT)
    assert [p.point_id for p in points] == [f"P{k:02d}" for k in range(1, 10)]
    assert points[-1].status == "descartado" and points[-1].discard_reason == "dudoso_en_pnoa"
    assert points[0].discard_reason is None and points[0].detail == "cruce_caminos"
    readings = files.read_margin_readings(UNIT)
    assert [(r.reading_id, r.axis) for r in readings] == [("M01", "E"), ("M02", "N")]
    files.check_provenance(spec)
    (curated / UNIT / "margen.csv").unlink()
    assert files.read_margin_readings(UNIT) == ()


def test_read_sheet_rechaza_una_unidad_por_puntos(curated: Path) -> None:
    with pytest.raises(CuratedSheetFormatError, match="formato debe ser hoja_renovacion@1"):
        _files(curated).read_sheet(UNIT)
    with pytest.raises(CuratedSheetFormatError, match="formato debe ser hoja_renovacion_puntos@1"):
        _files(curated).read_point_sheet(GRID)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"formato": SECRET}, "formato no admitido"),
        ({"formato": ...}, "formato no admitido"),
    ],
)
def test_metodo_desconocido(curated: Path, changes: dict[str, Any], message: str) -> None:
    _edit_sheet(curated, **changes)
    with pytest.raises(CuratedSheetFormatError, match=message) as error:
        _files(curated).read_method(UNIT)
    assert SECRET not in str(error.value)


def test_metodo_con_ficheros_del_otro(curated: Path) -> None:
    shutil.copy(curated / GRID / "cruces.csv", curated / UNIT / "cruces.csv")
    with pytest.raises(CuratedSheetFormatError, match="cruces.csv: no corresponde al método"):
        _files(curated).read_method(UNIT)
    for name in ("puntos_control.csv", "margen.csv"):
        shutil.copy(curated / UNIT / name, curated / GRID / name)
        with pytest.raises(CuratedSheetFormatError, match=f"{name}: no corresponde al método"):
            _files(curated).read_method(GRID)
        (curated / GRID / name).unlink()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"paso_rejilla_m": 500}, "1 clave"),
        ({"deteccion": {}}, "1 clave"),
        ({"titular": SECRET}, "1 clave"),
        ({"escala": ...}, "falta el campo escala"),
        ({"fecha_acceso": SECRET}, "fecha_acceso"),
        ({"unit_id": "99999-2R-OTRA", "hoja": "OTRA"}, "unit_id no coincide"),
        ({"producto": SECRET}, "producto"),
        ({"pdf": "../fuera.pdf"}, "pdf"),
        ({"encajado_por": SECRET + " x"}, "encajado_por"),
    ],
)
def test_hoja_por_puntos_no_valida(curated: Path, changes: dict[str, Any], message: str) -> None:
    _edit_sheet(curated, **changes)
    with pytest.raises(CuratedSheetFormatError, match=message) as error:
        _files(curated).read_point_sheet(UNIT)
    assert SECRET not in str(error.value)
    assert str(error.value).startswith("hoja.json: ")


def test_hoja_por_puntos_sin_crs(curated: Path) -> None:
    for value in (..., None, "EPSG:4326"):
        _edit_sheet(curated, crs_declarado=value)
        with pytest.raises(UndeclaredCrsError):
            _files(curated).read_point_sheet(UNIT)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("P10,1,1,467000,4437000,PNOA 2009,cruce_caminos,retenido,,extra", "fila 11"),
        ("P01,1,1,467000,4437000,PNOA 2009,cruce_caminos,retenido,", "punto_id repetido"),
        (f"P10,1,1,467000,4437000,PNOA 2009,{SECRET},retenido,", "campo detalle"),
        (f"P10,1,1,467000,4437000,PNOA 2009,hito,{SECRET},", "campo estado"),
        (f"P10,1,1,467000,4437000,PNOA 2009,hito,descartado,{SECRET}", "campo motivo_descarte"),
        ("P10,1,1,467000,4437000,PNOA 2009,hito,descartado,", "motivo_descarte obligatorio"),
        ("P10,1,1,467000,4437000,PNOA 2009,hito,retenido,dudoso_en_hoja", "debe ir vacío"),
        ("P10,1,1,467000,4437000,Catastro 2005,hito,retenido,", "fuente_coordenada"),
        ("P10,nan,1,467000,4437000,PNOA 2009,hito,retenido,", "campo col"),
        ("P10,1,1,4437000,467000,PNOA 2009,hito,retenido,", "fuera del rango"),
        ("P10,1,1,467000,4437000,PNOA 28043A00900012,hito,retenido,", "referencia catastral"),
    ],
)
def test_puntos_de_control_no_validos(curated: Path, line: str, message: str) -> None:
    _append(curated, "puntos_control.csv", line)
    with pytest.raises(CuratedSheetFormatError, match=message) as error:
        _files(curated).read_control_points(UNIT)
    text = str(error.value)
    assert text.startswith("puntos_control.csv: ")
    assert SECRET not in text and "28043A00900012" not in text and "Catastro 2005" not in text


def test_cabecera_bom_y_fichero_que_falta(curated: Path) -> None:
    path = curated / UNIT / "puntos_control.csv"
    raw = path.read_bytes()
    path.write_bytes(b"\xef\xbb\xbf" + raw)
    with pytest.raises(CuratedSheetFormatError, match="cabecera"):
        _files(curated).read_control_points(UNIT)
    path.write_bytes(raw.replace(b"\n", b"\r\n"))
    assert len(_files(curated).read_control_points(UNIT)) == 9
    path.write_bytes(CONTROL_HEADER.replace("detalle", "descripcion").encode() + b"\n")
    with pytest.raises(CuratedSheetFormatError, match="cabecera"):
        _files(curated).read_control_points(UNIT)
    path.unlink()
    with pytest.raises(CuratedSheetNotFoundError, match="falta puntos_control.csv"):
        _files(curated).read_control_points(UNIT)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("M03,X,1,0,467000", "campo eje"),
        ("M01,E,1,0,467000", "lectura_id repetido"),
        ("K03,E,1,0,467000", "lectura_id"),
        ("M03,E,1,0,4437000", "valor fuera de rango"),
        ("M03,E,1,0,abc", "campo valor"),
        ("M03,E,1,0", "fila 4"),
        ("M03,28043A00900012,1,0,467000", "referencia catastral"),
    ],
)
def test_margen_no_valido(curated: Path, line: str, message: str) -> None:
    _append(curated, "margen.csv", line)
    with pytest.raises(CuratedSheetFormatError, match=message) as error:
        _files(curated).read_margin_readings(UNIT)
    assert str(error.value).startswith("margen.csv: ")
    assert "28043A00900012" not in str(error.value)


def _report(curated: Path, tmp_path: Path) -> Any:
    use_case = FitRenovationSheetByPoints(
        _files(curated),
        PdfSheetRasterAdapter(FIXTURE),
        PyprojDatumTransform(),
        SheetFitFiles(tmp_path / "no"),
    )
    return use_case.assess(UNIT)


def test_escribe_el_informe_por_puntos(curated: Path, tmp_path: Path) -> None:
    report = _report(curated, tmp_path)
    sink = SheetFitFiles(tmp_path / "salida")
    written = Path(sink.write_points(report))
    assert written == tmp_path / "salida" / "99999" / f"{UNIT}.encaje.json"
    raw = written.read_bytes()
    assert raw.endswith(b"\n") and len(raw) < MAX_BYTES
    document = json.loads(raw)
    assert sorted(document) == sorted(
        [
            "aprobacion",
            "comprobacion",
            "crs_declarado",
            "envolvente_px",
            "exactitud",
            "formato",
            "hoja",
            "huella",
            "huella_aprobada",
            "margen",
            "metodo",
            "metricas",
            "municipio_ine",
            "periodo",
            "poligono",
            "procedencia",
            "producto",
            "puntos_control",
            "transformacion",
            "unit_id",
            "veredicto",
        ]
    )
    assert document["formato"] == "encaje_hoja_puntos@2"  # historia #437
    assert document["exactitud"] == {
        "clase": "aproximada",
        "perfil": "aproximada@1",
        "rmse_loo_m": round(report.fit.loo_rmse_m, 4),
    }
    assert document["metodo"] == "puntos_control_pnoa"
    assert document["aprobacion"] == "pendiente" and document["huella_aprobada"] is None
    assert document["periodo"] == [1994, 2005]
    metrics = document["metricas"]
    assert (metrics["n"], metrics["retenidos"], metrics["descartados"]) == (9, 8, 1)
    assert metrics["cuadrantes"] == 4 and metrics["umbral_reparto"] == 0.2
    # Perfil «encaje aproximado» (#437).
    assert (metrics["umbral_loo_m"], metrics["umbral_residuo_m"]) == (6.0, 9.0)
    assert metrics["umbral_retenidos"] == 8
    check = document["comprobacion"]
    assert check["n"] == 3 and [p["id"] for p in check["puntos"]] == ["K01", "K02", "K03"]
    assert (check["umbral_rmse_m"], check["umbral_max_m"]) == (6.5, 9.0)
    margin = document["margen"]
    assert margin["estado"] == "confirmada" and margin["crs_alternativo"] == "EPSG:25830"
    assert [r["id"] for r in margin["lecturas"]] == ["M01", "M02"]
    discarded = [p for p in document["puntos_control"] if p["estado"] == "descartado"]
    assert discarded == [
        {
            "col": 2800.0,
            "detalle": "cruce_caminos",
            "estado": "descartado",
            "fuente": "PNOA 2009",
            "id": "P09",
            "motivo": "dudoso_en_pnoa",
            "residuo_loo_m": None,
            "residuo_m": None,
            "row": 2050.0,
            "x": discarded[0]["x"],
            "y": discarded[0]["y"],
        }
    ]
    assert document["procedencia"]["publicable"] is False
    assert "encajado_por" not in raw.decode() and "nota" not in raw.decode()
    assert [p.name for p in written.parent.iterdir()] == [written.name]
    sink.write_points(report)
    assert written.read_bytes() == raw


def test_informe_por_puntos_demasiado_grande_no_deja_nada(
    curated: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.adapters.catastro_historico import fit_files

    report = _report(curated, tmp_path)
    monkeypatch.setattr(fit_files, "MAX_BYTES", 100)
    with pytest.raises(SheetFitSinkError, match="100 bytes"):
        SheetFitFiles(tmp_path / "salida").write_points(report)
    assert not (tmp_path / "salida").exists()
