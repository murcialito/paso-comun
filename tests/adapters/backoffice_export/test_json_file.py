"""Lector estricto de `exportacion@1` (historia #418, Diseño §3)."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.backoffice_export.json_file import (
    MAX_EXPORT_BYTES,
    BackofficeExportFiles,
)
from parcel_intel.ports.errors import BackofficeExportFileError
from tests.fixtures.backoffice.exportaciones import generar_exportaciones as gen

EXPORTS = Path(gen.__file__).resolve().parent
SENTINEL = "CENTINELA418"


def test_las_fixtures_versionadas_son_las_del_generador() -> None:
    for name, text in gen.texts().items():
        assert (EXPORTS / name).read_text(encoding="utf-8") == text, name


def test_lee_la_exportacion_doble() -> None:
    export = BackofficeExportFiles().read(str(EXPORTS / "doble.json"))
    assert export.municipality_code == "28043"
    assert export.regime == "doble"
    assert export.exported_at == datetime(2026, 12, 1, 12, tzinfo=UTC)
    assert len(export.decisions) == 7
    assert export.decisions[0].decided_at.tzinfo is UTC
    assert dict(export.summary.not_exported)["disputa_sin_desempate"] == 1


def _document() -> dict[str, Any]:
    return copy.deepcopy(gen.documents()["doble"])


def _encode(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


Case = Callable[[dict[str, Any]], bytes]


def _with(change: Callable[[dict[str, Any]], None]) -> Case:
    def build(document: dict[str, Any]) -> bytes:
        change(document)
        return _encode(document)

    return build


def _set(*path: str | int, value: object) -> Case:
    def change(document: dict[str, Any]) -> None:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return _with(change)


def _delete(*path: str | int) -> Case:
    def change(document: dict[str, Any]) -> None:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return _with(change)


CASES: dict[str, tuple[Case, str]] = {
    "clave_raiz": (_set(SENTINEL, value=1), "el documento: 1 claves desconocidas"),
    "nota": (_set("decisiones", 0, "nota", value=SENTINEL), "decisión 1: 1 claves desconocidas"),
    "falta_clave": (_delete("decisiones", 1, "decision_id"), "decisión 2: faltan decision_id"),
    "clave_resumen": (_set("resumen", SENTINEL, value=0), "resumen: 1 claves desconocidas"),
    "motivo_desconocido": (
        _set("resumen", "no_exportados", SENTINEL, value=0),
        "resumen: no_exportados: 1 claves desconocidas",
    ),
    "duplicada": (
        lambda d: _encode(d).replace(
            b'"regimen": "doble"', f'"regimen": "{SENTINEL}", "regimen": "doble"'.encode()
        ),
        "una clave JSON está repetida",
    ),
    "no_json": (lambda d: b"{" + SENTINEL.encode(), "no es JSON válido"),
    "raiz_lista": (lambda d: b"[]", "el documento debe ser un objeto JSON"),
    "correo_en_clave": (_set(f"{SENTINEL}@x", value=1), "contiene una @"),
    "correo": (_set("decisiones", 0, "revisora", value=f"{SENTINEL}@x.test"), "contiene una @"),
    "referencia": (
        _set("decisiones", 0, "revisora", value="99999A00109101"),
        "referencia catastral",
    ),
    "localizador": (
        _set("decisiones", 0, "revisora", value=f"a?refcat={SENTINEL}"),
        "localizador de parcela",
    ),
    "esquema": (_set("esquema", value=f"exportacion@{SENTINEL}"), "esquema no reconocido"),
    "municipio": (_set("municipio", value=SENTINEL), "municipio no es un código INE"),
    "regimen": (_set("regimen", value=SENTINEL), "regimen no reconocido"),
    "decisiones_no_lista": (_set("decisiones", value=SENTINEL), "decisiones debe ser una lista"),
    "candidato": (
        _set("decisiones", 0, "candidate_id", value=SENTINEL),
        "decisión 1: candidate_id",
    ),
    "huella": (_set("decisiones", 0, "candidate_sha256", value=SENTINEL), "decisión 1: candidate_"),
    "dudoso": (_set("decisiones", 2, "decision", value="dudoso"), "decisión 3: decision no"),
    "alias": (_set("decisiones", 0, "revisora", value=f"{SENTINEL}_x"), "decisión 1: revisora"),
    "decision_id": (
        _set("decisiones", 0, "decision_id", value=SENTINEL),
        "decisión 1: decision_id",
    ),
    "modalidad": (_set("decisiones", 0, "modalidad", value=SENTINEL), "decisión 1: modalidad"),
    "instante_zona": (
        _set("decisiones", 0, "decidido_en", value="2026-12-01T09:00:00+00:00"),
        "decisión 1: decidido_en no tiene la forma",
    ),
    "instante_imposible": (
        _set("exportado_en", value="2026-13-41T09:00:00Z"),
        "exportado_en no tiene la forma",
    ),
    "entero_bool": (
        _set("resumen", "candidatos_exportados", value=True),
        "resumen: candidatos_exportados debe ser un entero",
    ),
    "entero_negativo": (
        _set("resumen", "no_exportados", "dudoso", value=-1),
        "resumen: no_exportados.dudoso debe ser un entero",
    ),
    "resumen_no_cuadra": (
        _set("resumen", "decisiones_exportadas", value=8),
        "decisiones_exportadas no cuadra",
    ),
    "no_utf8": (lambda d: _encode(d).replace(b"doble", b"\xff\xfe", 1), "no es UTF-8"),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_rechazos_sin_repetir_el_valor(case: str, tmp_path: Path) -> None:
    build, reason = CASES[case]
    path = tmp_path / f"{SENTINEL}.json"
    path.write_bytes(build(_document()))
    with pytest.raises(BackofficeExportFileError) as raised:
        BackofficeExportFiles().read(str(path))
    assert reason in raised.value.detail
    assert str(raised.value) == raised.value.detail
    assert SENTINEL not in str(raised.value)
    assert "99999A00109101" not in str(raised.value)


def test_tamano_maximo_se_mira_antes_de_leer(tmp_path: Path) -> None:
    path = tmp_path / "grande.json"
    path.write_bytes(b" " * (MAX_EXPORT_BYTES + 1))
    with pytest.raises(BackofficeExportFileError, match="pasa de 2000000 bytes"):
        BackofficeExportFiles().read(str(path))


def test_fichero_ausente(tmp_path: Path) -> None:
    with pytest.raises(BackofficeExportFileError, match="no existe") as raised:
        BackofficeExportFiles().read(str(tmp_path / f"{SENTINEL}.json"))
    assert SENTINEL not in str(raised.value)
    assert raised.value.entry.endswith(f"{SENTINEL}.json")


# --- Historia #839 (ADR 0156): `calificativos` opcional, solo con «rechazado» -----------------

_DESPL = "desplazado_transitable"
_DESDIB = "desdibujado_sin_ocupacion"


def _read(tmp_path: Path, document: dict[str, Any]) -> Any:
    path = tmp_path / "exportacion.json"
    path.write_bytes(_encode(document))
    return BackofficeExportFiles().read(str(path))


def test_un_rechazo_con_calificativos_se_lee_y_sin_ellos_queda_vacio(tmp_path: Path) -> None:
    document = _document()
    document["decisiones"][3]["calificativos"] = [_DESPL, _DESDIB]
    export = _read(tmp_path, document)
    assert export.decisions[3].qualifiers == (_DESPL, _DESDIB)
    assert all(d.qualifiers == () for i, d in enumerate(export.decisions) if i != 3)


QUALIFIER_CASES: dict[str, tuple[object, int, str]] = {
    "con_aprobado": ([_DESPL], 0, "calificativos solo con una revisión rechazado"),
    "fuera_de_lista": ([SENTINEL], 3, "calificativo fuera de la lista cerrada"),
    "estrechamiento": (["estrechamiento_requiere_deslinde"], 3, "calificativo fuera de la lista"),
    "repetido": ([_DESPL, _DESPL], 3, "calificativo repetido"),
    "desordenado": ([_DESDIB, _DESPL], 3, "calificativos fuera de orden"),
    "vacia": ([], 3, "calificativos debe ser una lista de textos no vacía"),
    "no_lista": (SENTINEL, 3, "calificativos debe ser una lista de textos no vacía"),
}


@pytest.mark.parametrize("case", sorted(QUALIFIER_CASES))
def test_calificativos_no_validos_rechazan_sin_repetir_el_valor(case: str, tmp_path: Path) -> None:
    value, position, reason = QUALIFIER_CASES[case]
    document = _document()
    document["decisiones"][position]["calificativos"] = value
    with pytest.raises(BackofficeExportFileError) as raised:
        _read(tmp_path, document)
    assert f"decisión {position + 1}: {reason}" in raised.value.detail
    assert SENTINEL not in str(raised.value)


def test_las_exportaciones_antiguas_siguen_leyendose() -> None:
    for name in gen.texts():
        export = BackofficeExportFiles().read(str(EXPORTS / name))
        assert all(d.qualifiers == () for d in export.decisions)
