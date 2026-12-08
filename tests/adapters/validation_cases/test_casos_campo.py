"""Tests del esquema y del fichero `casos_campo@1` (historia #547, ADR 0125). Sintéticos."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.validation_cases.casos_campo_json import (
    CasosCampoFiles,
    parse_casos_campo,
    render_casos_campo,
)
from parcel_intel.adapters.validation_cases.casos_campo_schema import (
    leer_documento,
    problemas_casos_campo,
)
from parcel_intel.domain.field_case import (
    DISCARD_REASONS,
    EXCLUSION_REASONS,
    CollectionSummary,
    FieldCase,
    FieldCaseFile,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.ports.errors import FieldCaseFileError, FieldCaseSinkError

INE = "28043"
NAME = f"{INE}.json"
P0 = [460000.0, 4436000.0]
P1 = [460001.0, 4436000.0]


def _summary(positives: int = 0, negatives: int = 0, excluded: int = 0) -> CollectionSummary:
    return CollectionSummary(
        positives,
        negatives,
        tuple((r, excluded if r == "sin_campo" else 0) for r in EXCLUSION_REASONS),
        tuple((r, 0) for r in DISCARD_REASONS),
    )


def _file() -> FieldCaseFile:
    indicio = FieldCase(
        "indicios",
        "a1b2c3d4e5f60718",
        MultiLineGeometry((((460000.1, 4436000.2), (460010.0, 4436005.5)),), 25830),
        "positivo",
        "2026-10",
        "desempate",
        "a" * 64,
    )
    candidate = FieldCase(
        "candidatos",
        "0123456789abcdef",
        MultiLineGeometry(
            (
                ((460000.0, 4437000.0), (460100.0, 4437000.0)),
                ((460200.0, 4437000.0), (460300.0, 4437000.0)),
            ),
            25830,
        ),
        "negativo",
        "2026-11",
        "revisora",
        "b" * 64,
    )
    return FieldCaseFile(
        INE,
        (indicio, candidate),
        (("indicios", _summary(1, 0, 2)), ("candidatos", _summary(0, 1))),
    )


def _document() -> dict[str, object]:
    data: dict[str, object] = json.loads(render_casos_campo(_file()))
    return data


def _cases(document: dict[str, object]) -> list[dict[str, object]]:
    cases = document["casos"]
    assert isinstance(cases, list)
    return cases


def test_render_y_lectura_dan_el_mismo_objeto(tmp_path: Path) -> None:
    files = CasosCampoFiles(tmp_path / "campo")
    assert files.read(INE) is None
    assert files.matches(INE, None)
    file = _file()
    files.write(file)
    assert files.read(INE) == file
    assert files.matches(INE, file) and not files.matches(INE, None)
    data = render_casos_campo(file)
    assert data.endswith(b"\n") and data == (tmp_path / "campo" / NAME).read_bytes()
    assert list(json.loads(data)) == ["formato", "municipio", "uso", "casos", "resumen"]
    files.remove(INE)
    files.remove(INE)  # sin fichero: no falla
    assert files.read(INE) is None


def test_problemas_no_repiten_valores_y_la_barrera_va_antes() -> None:
    document = _document()
    _cases(document)[0]["rol"] = "ana@ejemplo"
    problems = problemas_casos_campo(document, NAME)
    assert problems and all("ana" not in p for p in problems)
    assert any("contiene una @" in p for p in problems)
    # Con la barrera fallida no se mira la forma (rol no reconocido no sale).
    assert not any("rol no reconocido" in p for p in problems)


def test_el_valor_de_formato_es_la_unica_arroba() -> None:
    document = _document()
    assert problemas_casos_campo(document, NAME) == []
    document["formato"] = "casos_campo@2"
    assert problemas_casos_campo(document, NAME) == ["el documento: formato debe ser casos_campo@1"]


def _multi(*lines: list[object], srid: int = 25830, kind: str = "MultiLineString") -> object:
    return {"type": kind, "srid": srid, "coordinates": list(lines)}


@pytest.mark.parametrize(
    ("geometry", "expected"),
    [
        (_multi([P0, P1], kind="LineString"), "MultiLineString"),
        (_multi([P0, P1], srid=4326), "EPSG"),
        (_multi(), "sin líneas"),
        (_multi([P0]), "2 puntos"),
        (_multi([[1.0, 2.0], [3.0, 4.0]]), "rango"),
        (_multi([P0, P0]), "consecutivo"),
        (_multi([P0, P1, P0]), "cerrada"),
        (_multi([[460000.0, True], P1]), "finito"),
    ],
)
def test_geometria_no_valida(geometry: object, expected: str) -> None:
    document = _document()
    _cases(document)[0]["geometria"] = geometry
    problems = problemas_casos_campo(document, NAME)
    assert any(expected in p for p in problems), problems


def test_orden_y_nombre_de_fichero() -> None:
    document = _document()
    _cases(document).reverse()
    assert any("fuera de orden" in p for p in problemas_casos_campo(document, NAME))
    assert any("municipio" in p for p in problemas_casos_campo(_document(), "28044.json"))


def test_leer_documento() -> None:
    assert leer_documento(b'{"a": 1, "a": 2}')[1] == ["el documento tiene una clave repetida"]
    assert leer_documento(b"\xff")[1] == ["el documento no es UTF-8"]
    assert "JSON" in leer_documento(b"{")[1][0]
    with pytest.raises(FieldCaseFileError, match="debe ser un objeto JSON"):
        parse_casos_campo(b"[]", NAME)


def test_escritura_atomica_sin_temporales_y_error_sin_ruta(tmp_path: Path) -> None:
    root = tmp_path / "campo"
    files = CasosCampoFiles(root)
    files.write(_file())
    files.write(_file())
    assert sorted(p.name for p in root.iterdir()) == [NAME]
    blocked = tmp_path / "bloqueado"
    blocked.write_text("no es un directorio", encoding="utf-8")
    with pytest.raises(FieldCaseSinkError) as error:
        CasosCampoFiles(blocked).write(_file())
    assert str(tmp_path) not in error.value.detail
