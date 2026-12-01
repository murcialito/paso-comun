"""Adapters de ficheros del encaje (historia #308): entrada curada estricta y escritura del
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
from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets
from parcel_intel.domain.renovation_sheet import DetectionParams, UndeclaredCrsError
from parcel_intel.ports.errors import (
    CuratedSheetFormatError,
    CuratedSheetNotFoundError,
    SheetFitSinkError,
    SheetSourceUnavailableError,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "catastro_historico_cuadricula"
UNIT = "99999-2R-RECTA"
SECRET = "valor-secreto-rechazado"


@pytest.fixture
def curated(tmp_path: Path) -> Path:
    root = tmp_path / "curated"
    shutil.copytree(FIXTURE / "curated" / UNIT, root / UNIT)
    (root / "no-es-unidad").mkdir()
    return root


def _files(root: Path, data: Path = FIXTURE) -> CuratedSheetFiles:
    return CuratedSheetFiles(root, data)


def _edit_sheet(root: Path, **changes: Any) -> None:
    path = root / UNIT / "hoja.json"
    data = json.loads(path.read_text("utf-8"))
    for key, value in changes.items():
        if value is ...:
            del data[key]
        else:
            data[key] = value
    path.write_text(json.dumps(data), encoding="utf-8")


def test_lee_la_unidad_y_lista_solo_las_validas(curated: Path) -> None:
    files = _files(curated)
    assert files.list_units() == (UNIT,)
    spec = files.read_sheet(UNIT)
    assert spec.declared_crs == "EPSG:23030" and spec.grid_step_m == 500
    assert spec.detection == DetectionParams()
    crosses = files.read_declared_crosses(UNIT)
    assert [c.cross_id for c in crosses] == ["C01", "C02"]
    assert [p.point_id for p in files.read_check_points(UNIT)] == ["K01", "K02", "K03"]
    assert files.read_approval(UNIT) is None
    files.check_provenance(spec)
    assert _files(curated.parent / "no-existe").list_units() == ()


def test_deteccion_opcional_con_valores_por_defecto(curated: Path) -> None:
    _edit_sheet(curated, deteccion=...)
    assert _files(curated).read_sheet(UNIT).detection == DetectionParams()
    _edit_sheet(curated, deteccion={"puntuacion_minima": 0.7})
    assert _files(curated).read_sheet(UNIT).detection.min_score == 0.7
    _edit_sheet(curated, deteccion={"otra": SECRET})
    with pytest.raises(CuratedSheetFormatError, match="1 clave"):
        _files(curated).read_sheet(UNIT)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"formato": SECRET}, "formato"),
        ({"escala": ...}, "falta el campo escala"),
        ({"escala": "5000"}, "escala debe ser un entero"),
        ({"fecha_acceso": SECRET}, "fecha_acceso"),
        ({"encajado_en": "2026-11-29T10:00:00"}, "zona horaria"),
        ({"unit_id": "99999-2R-OTRA", "hoja": "OTRA"}, "unit_id no coincide"),
        ({"producto": SECRET}, "producto"),
        ({"pdf": "a\\b.pdf"}, "pdf"),
    ],
)
def test_hoja_no_valida(curated: Path, changes: dict[str, Any], message: str) -> None:
    _edit_sheet(curated, **changes)
    with pytest.raises(CuratedSheetFormatError, match=message) as error:
        _files(curated).read_sheet(UNIT)
    assert SECRET not in str(error.value)
    assert str(error.value).startswith("hoja.json: ")


def test_crs_ausente_null_u_otro(curated: Path) -> None:
    for value in (..., None, "EPSG:4326"):
        _edit_sheet(curated, crs_declarado=value)
        with pytest.raises(UndeclaredCrsError):
            _files(curated).read_sheet(UNIT)


def test_csv_con_bom_crlf_o_columnas_de_mas(curated: Path) -> None:
    path = curated / UNIT / "cruces.csv"
    raw = path.read_bytes()
    path.write_bytes(b"\xef\xbb\xbf" + raw)
    with pytest.raises(CuratedSheetFormatError, match="cabecera"):
        _files(curated).read_declared_crosses(UNIT)
    path.write_bytes(raw.replace(b"\n", b"\r\n"))
    assert len(_files(curated).read_declared_crosses(UNIT)) == 2
    path.write_bytes(raw + b"C03,control,1,1,467000,4437000,extra\n")
    with pytest.raises(CuratedSheetFormatError, match="fila 4"):
        _files(curated).read_declared_crosses(UNIT)
    path.write_bytes(raw + b"C02,control,1,1,467000,4437000\n")
    with pytest.raises(CuratedSheetFormatError, match="repetido"):
        _files(curated).read_declared_crosses(UNIT)
    path.write_bytes(b"\xff" + raw)
    with pytest.raises(CuratedSheetFormatError, match="UTF-8"):
        _files(curated).read_declared_crosses(UNIT)
    path.write_bytes(raw + b"C03,otra,1,1,467000,4437000\n")
    with pytest.raises(CuratedSheetFormatError, match="tipo"):
        _files(curated).read_declared_crosses(UNIT)
    path.write_bytes(raw + b"C03,control,nan,1,467000,4437000\n")
    with pytest.raises(CuratedSheetFormatError, match="campo col"):
        _files(curated).read_declared_crosses(UNIT)


def test_ficheros_que_faltan(curated: Path) -> None:
    (curated / UNIT / "cruces.csv").unlink()
    with pytest.raises(CuratedSheetNotFoundError, match="falta cruces.csv"):
        _files(curated).read_declared_crosses(UNIT)
    with pytest.raises(CuratedSheetNotFoundError):
        _files(curated).read_sheet("99999-2R-NADA")
    with pytest.raises(CuratedSheetNotFoundError, match="no válido"):
        _files(curated).read_sheet("../fuera")


def test_aprobacion(curated: Path) -> None:
    path = curated / UNIT / "aprobacion.json"
    base = {
        "formato": "aprobacion_encaje@1",
        "unit_id": UNIT,
        "estado": "rechazado",
        "huella_sha256": "a" * 64,
        "revisado_por": "persona",
        "revisado_en": "2026-11-29T12:00:00+01:00",
        "nota": SECRET,
    }
    path.write_text(json.dumps(base), encoding="utf-8")
    approval = _files(curated).read_approval(UNIT)
    assert approval is not None and approval.status == "rechazado" and approval.note == SECRET
    for key, value in (("nota", None), ("estado", SECRET), ("extra", SECRET), ("nota", 3)):
        path.write_text(json.dumps({**base, key: value}), encoding="utf-8")
        with pytest.raises(CuratedSheetFormatError) as error:
            _files(curated).read_approval(UNIT)
        assert SECRET not in str(error.value)


def test_procedencia(curated: Path, tmp_path: Path) -> None:
    data = tmp_path / "datos"
    data.mkdir()
    spec = _files(curated).read_sheet(UNIT)
    with pytest.raises(SheetSourceUnavailableError):
        _files(curated, data).check_provenance(spec)
    (data / "sintetica.procedencia.json").write_text('{"publicable": true}', encoding="utf-8")
    with pytest.raises(CuratedSheetFormatError, match="publicable"):
        _files(curated, data).check_provenance(spec)
    (data / "sintetica.procedencia.json").write_text("[", encoding="utf-8")
    with pytest.raises(CuratedSheetFormatError, match="JSON"):
        _files(curated, data).check_provenance(spec)


def _report(curated: Path, tmp_path: Path) -> Any:
    use_case = FitRenovationSheets(
        _files(curated),
        PdfSheetRasterAdapter(FIXTURE),
        PyprojDatumTransform(),
        SheetFitFiles(tmp_path / "no"),
    )
    return use_case.assess(UNIT)


def test_escribe_el_informe_de_forma_atomica_y_determinista(curated: Path, tmp_path: Path) -> None:
    report = _report(curated, tmp_path)
    sink = SheetFitFiles(tmp_path / "salida")
    written = Path(sink.write(report))
    assert written == tmp_path / "salida" / "99999" / f"{UNIT}.encaje.json"
    raw = written.read_bytes()
    assert raw.endswith(b"\n") and len(raw) < MAX_BYTES
    document = json.loads(raw)
    assert document["formato"] == "encaje_hoja_renovacion@2"  # historia #437
    assert document["exactitud"]["clase"] == "precisa"
    assert document["exactitud"]["perfil"] == "precisa@1"
    assert document["exactitud"]["rmse_loo_m"] == round(report.fit.loo_rmse_m, 4)
    assert document["procedencia"]["publicable"] is False
    assert document["periodo"] == [1994, 2005]
    assert document["aprobacion"] == "pendiente"
    assert document["metricas"]["previstos"] == 12
    assert [p.name for p in written.parent.iterdir()] == [written.name]
    sink.write(report)
    assert written.read_bytes() == raw


def test_informe_demasiado_grande_no_deja_nada(
    curated: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.adapters.catastro_historico import fit_files

    report = _report(curated, tmp_path)
    monkeypatch.setattr(fit_files, "MAX_BYTES", 100)
    with pytest.raises(SheetFitSinkError, match="100 bytes"):
        SheetFitFiles(tmp_path / "salida").write(report)
    assert not (tmp_path / "salida").exists()
