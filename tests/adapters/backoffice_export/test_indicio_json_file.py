"""Lector estricto de `exportacion_indicios@1` (historia #566, CA2)."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.backoffice_export.indicio_json_file import IndicioExportFiles
from parcel_intel.adapters.backoffice_export.json_file import MAX_EXPORT_BYTES
from parcel_intel.domain.indicio_backoffice_export import INDICIO_NOT_EXPORTED_REASONS
from parcel_intel.ports.errors import IndicioExportFileError

SECRET = "CENTINELA566"
SHA = "a" * 64
VALID: dict[str, Any] = {
    "esquema": "exportacion_indicios@1",
    "municipio": "28043",
    "exportado_en": "2026-12-01T12:00:00Z",
    "regimen": "doble",
    "decisiones": [
        {
            "tramo_id": "a1b2c3d4e5f60718",
            "tramo_sha256": SHA,
            "decision": "aprobado",
            "revisora": "revisora-a",
            "decidido_en": "2026-12-01T09:00:00Z",
            "decision_id": "a000000000000001",
            "modalidad": "doble",
        },
        {
            "tramo_id": "a1b2c3d4e5f60718",
            "tramo_sha256": SHA,
            "decision": "aprobado",
            "revisora": "revisora-b",
            "decidido_en": "2026-12-01T10:00:00Z",
            "decision_id": "b000000000000001",
            "modalidad": "doble",
        },
    ],
    "resumen": {
        "tramos_con_decisiones": 1,
        "tramos_exportados": 1,
        "decisiones_exportadas": 2,
        "no_exportados": {reason: 0 for reason in INDICIO_NOT_EXPORTED_REASONS},
    },
}


def _doc() -> dict[str, Any]:
    return copy.deepcopy(VALID)


def _read(tmp_path: Path, data: bytes) -> IndicioExportFileError | None:
    path = tmp_path / "e.json"
    path.write_bytes(data)
    try:
        IndicioExportFiles().read(str(path))
    except IndicioExportFileError as error:
        return error
    return None


def _encode(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


def test_lee_una_exportacion_valida(tmp_path: Path) -> None:
    path = tmp_path / "e.json"
    path.write_bytes(_encode(VALID))
    export = IndicioExportFiles().read(str(path))
    assert export.municipality_code == "28043"
    assert [d.reviewer for d in export.decisions] == ["revisora-a", "revisora-b"]
    assert export.summary.exported_tramos == 1


def _set(path: list[str | int], value: object) -> Callable[[dict[str, Any]], bytes]:
    def apply(document: dict[str, Any]) -> bytes:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return _encode(document)

    return apply


def _drop(path: list[str | int]) -> Callable[[dict[str, Any]], bytes]:
    def apply(document: dict[str, Any]) -> bytes:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]
        return _encode(document)

    return apply


CASES: list[tuple[str, Callable[[dict[str, Any]], bytes], str]] = [
    ("no_utf8", lambda d: b"\xff\xfe" + _encode(d), "no es UTF-8"),
    ("no_json", lambda d: b"{", "no es JSON válido"),
    (
        "clave_duplicada",
        lambda d: _encode(d).replace(b'"municipio"', b'"municipio": "28043", "municipio"', 1),
        "una clave JSON está repetida",
    ),
    ("clave_de_mas", _set(["extra"], SECRET), "1 claves desconocidas"),
    ("nota_en_decision", _set(["decisiones", 0, "nota"], SECRET), "decisión 1: 1 claves"),
    ("nota_arriba", _set(["nota"], SECRET), "el documento: 1 claves"),
    ("falta_clave", _drop(["decisiones", 1, "decision_id"]), "decisión 2: faltan decision_id"),
    ("arroba_en_valor", _set(["decisiones", 0, "revisora"], f"{SECRET}@x.org"), "contiene una @"),
    ("arroba_en_clave", _set(["resumen", f"{SECRET}@x"], 1), "contiene una @"),
    (
        "referencia_catastral",
        _set(["decisiones", 0, "revisora"], "1234567VK1234S0001WX"),
        "referencia catastral",
    ),
    ("esquema_de_candidatos", _set(["esquema"], "exportacion@1"), "esquema no reconocido"),
    ("esquema_otro", _set(["esquema"], SECRET), "esquema no reconocido"),
    ("dudoso", _set(["decisiones", 0, "decision"], "dudoso"), "decisión 1: decision no reconocida"),
    (
        "instante_mal",
        _set(["decisiones", 1, "decidido_en"], f"{SECRET}"),
        "decisión 2: decidido_en no tiene la forma",
    ),
    ("exportado_mal", _set(["exportado_en"], "2026-12-01"), "exportado_en no tiene la forma"),
    (
        "tramo_id_mal",
        _set(["decisiones", 0, "tramo_id"], f"{SECRET}-0"),
        "decisión 1: tramo_id no cumple",
    ),
    (
        "tramo_id_de_candidato_con_otro_nombre",
        _set(["decisiones", 0, "candidate_id"], "a1b2c3d4e5f60718"),
        "decisión 1: 1 claves desconocidas",
    ),
    ("huella_mal", _set(["decisiones", 0, "tramo_sha256"], "zz"), "decisión 1: tramo_sha256"),
    ("modalidad_mal", _set(["decisiones", 0, "modalidad"], "triple"), "modalidad no reconocida"),
    (
        "modalidad_incoherente",
        _set(["decisiones", 0, "modalidad"], "simple"),
        "las decisiones del tramo tienen modalidades distintas",
    ),
    ("regimen_mal", _set(["regimen"], "otro"), "regimen no reconocido"),
    ("municipio_mal", _set(["municipio"], "2804"), "municipio no es un código INE"),
    ("resumen_no_cuadra", _set(["resumen", "decisiones_exportadas"], 5), "no cuadra"),
    ("resumen_negativo", _set(["resumen", "tramos_exportados"], -1), "tramos_exportados debe ser"),
    (
        "resumen_con_dudoso",
        _set(["resumen", "no_exportados", "dudoso"], 0),
        "resumen: no_exportados: 1 claves desconocidas",
    ),
    ("decisiones_no_lista", _set(["decisiones"], {}), "decisiones debe ser una lista"),
    (
        "decision_repetida",
        _set(["decisiones", 1, "revisora"], "revisora-a"),
        "decisión repetida de la misma revisora",
    ),
]


@pytest.mark.parametrize(("name", "build", "message"), CASES, ids=[c[0] for c in CASES])
def test_rechaza_entero_sin_repetir_valores(
    tmp_path: Path, name: str, build: Callable[[dict[str, Any]], bytes], message: str
) -> None:
    error = _read(tmp_path, build(_doc()))
    assert error is not None, name
    assert message in error.detail, (name, error.detail)
    assert SECRET not in error.detail and SECRET not in str(error)


def test_mas_de_dos_millones_de_bytes(tmp_path: Path) -> None:
    error = _read(tmp_path, _encode(VALID) + b" " * MAX_EXPORT_BYTES)
    assert error is not None and error.detail == f"pasa de {MAX_EXPORT_BYTES} bytes"


def test_fichero_ausente(tmp_path: Path) -> None:
    with pytest.raises(IndicioExportFileError) as error:
        IndicioExportFiles().read(str(tmp_path / "no-existe.json"))
    assert error.value.detail == "el fichero no existe"
