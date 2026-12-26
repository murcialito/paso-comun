"""El lector de exportaciones de campo admite raíces de tanda sin `indicio` solo si se le pide
(historia #1081, ADR 0179 §4)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.backoffice_export.field_check_json_file import FieldCheckExportFiles
from parcel_intel.ports.errors import FieldCheckExportFileError

DOCUMENT = {
    "esquema": "exportacion_campo@1",
    "municipio": "28043",
    "exportado_en": "2027-01-15T10:00:00Z",
    "registros": [
        {
            "coleccion": "indicios",
            "id": "000000a100000001",
            "huella": "a1" * 32,
            "resultado": "comprobado_en_campo",
            "mes": "2027-01",
            "revisora": "pc-2",
            "registrado_en": "2027-01-11T10:00:00Z",
            "registro_id": "0000000000000002",
        }
    ],
    "resumen": {
        "registros_leidos": 1,
        "registros_exportados": 1,
        "no_exportados": {"huella_caducada": 0, "fuera_del_indice": 0},
        "con_fotos": 0,
    },
}


def test_sin_admitir_raices_un_registro_de_indicios_sin_indicio_se_rechaza(tmp_path: Path) -> None:
    path = tmp_path / "campo.json"
    path.write_text(json.dumps(DOCUMENT), encoding="utf-8")
    with pytest.raises(FieldCheckExportFileError):
        FieldCheckExportFiles().read(str(path))


def test_admitiendo_raices_el_registro_queda_sin_indicio(tmp_path: Path) -> None:
    path = tmp_path / "campo.json"
    path.write_text(json.dumps(DOCUMENT), encoding="utf-8")
    export = FieldCheckExportFiles(admit_roots=True).read(str(path))
    assert [r.indicio for r in export.records] == [None]
