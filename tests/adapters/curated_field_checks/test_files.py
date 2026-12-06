"""Lector de `curated/campo/<ine>/<alias>.json` (historia #655, ADR 0123). Todo sintético."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.ports.errors import FieldCheckFileError
from tests.fixtures.campo import (
    ID_A,
    ID_B,
    INDICIO_AB,
    INE,
    candidate_entry,
    check_entry,
    document_text,
    write_checks,
)

GOOD = check_entry(ID_A, INDICIO_AB, "ana")


def _fail(root: Path, entries: list[dict[str, object]], alias: str = "ana") -> str:
    write_checks(root, alias, entries)
    with pytest.raises(FieldCheckFileError) as error:
        CuratedFieldCheckFiles(root).checks(INE)
    return error.value.detail


def test_lee_indicios_y_candidatos_con_todos_sus_campos(tmp_path: Path) -> None:
    write_checks(tmp_path, "ana", [GOOD, candidate_entry("aprobado", "ana")])
    write_checks(tmp_path, "Bea", [check_entry(ID_B, INDICIO_AB, "Bea", "no_comprobable")])
    checks = CuratedFieldCheckFiles(tmp_path).checks(INE).checks
    assert [(c.collection, c.checked_by, c.result) for c in checks] == [
        ("indicios", "Bea", "no_comprobable"),  # por nombre de fichero
        ("indicios", "ana", "comprobado_en_campo"),
        ("candidatos", "ana", "comprobado_en_campo"),
    ]
    first = checks[1]
    assert (first.element_id, first.indicio, first.month) == (ID_A, INDICIO_AB, "2026-12")
    assert first.registered_at.tzinfo is not None and first.record_id == "0123456789abcdef"
    assert checks[2].indicio is None


def test_sin_directorio_no_hay_comprobaciones(tmp_path: Path) -> None:
    assert CuratedFieldCheckFiles(tmp_path / "no-existe").checks(INE).checks == ()
    with pytest.raises(ValueError, match="5 dígitos"):
        CuratedFieldCheckFiles(tmp_path).checks("123")


@pytest.mark.parametrize("key", ["nota", "notas", "fotos", "comprobado_en", "otra"])
def test_clave_de_mas_se_cuenta_sin_nombrarla(tmp_path: Path, key: str) -> None:
    detail = _fail(tmp_path, [{**GOOD, key: "texto-secreto-sin-forma"}])
    assert "1 claves desconocidas" in detail
    assert key not in detail.replace("comprobación", "") and "texto-secreto" not in detail
    assert detail.startswith(f"{INE}/ana.json: {ID_A}")


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ({"resultado": "dudoso"}, "resultado no reconocido"),
        ({"resultado": 3}, "resultado debe ser texto"),
        ({"mes": "2026-13"}, "mes debe tener la forma"),
        ({"mes": "diciembre"}, "mes debe tener la forma"),
        ({"registrado_en": "2026-12-03T10:00:00"}, "registrado_en necesita zona"),
        ({"registrado_en": "ayer"}, "registrado_en no es un instante"),
        ({"registrado_por": "bea"}, "registrado_por no coincide con el nombre del fichero"),
        ({"huella_sha256": "abc"}, "huella_sha256 debe ser 64 hex"),
        ({"registro_id": "abc"}, "registro_id debe ser 16 hex"),
        ({"coleccion": "otra"}, "coleccion no reconocida"),
        ({"id": "no-es-id"}, "id no cumple el formato"),
        ({"indicio": None}, "indicio debe ser texto"),
    ],
)
def test_valor_invalido_falla_el_municipio_con_campo_y_sin_valor(
    tmp_path: Path, change: dict[str, object], fragment: str
) -> None:
    entry = {**GOOD, **change}
    if change == {"indicio": None}:
        del entry["indicio"]
        fragment = "indicio no cumple el formato"
    detail = _fail(tmp_path, [entry])
    assert fragment in detail
    for value in change.values():
        if isinstance(value, str) and len(value) > 4:
            assert value not in detail


def test_indicio_en_candidatos_y_entrada_repetida(tmp_path: Path) -> None:
    detail = _fail(tmp_path, [{**candidate_entry("aprobado", "ana"), "indicio": INDICIO_AB}])
    assert "indicio solo se admite en la colección indicios" in detail
    assert "comprobación repetida" in _fail(tmp_path, [GOOD, GOOD])


def test_un_municipio_o_formato_que_no_casan_fallan(tmp_path: Path) -> None:
    write_checks(tmp_path, "ana", [GOOD], municipio=INE)
    path = tmp_path / INE / "ana.json"
    document = json.loads(path.read_text("utf-8"))
    path.write_text(json.dumps({**document, "municipio": "28999"}), encoding="utf-8")
    with pytest.raises(FieldCheckFileError, match="municipio no coincide"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)
    path.write_text(json.dumps({**document, "formato": "campo@2"}), encoding="utf-8")
    with pytest.raises(FieldCheckFileError, match="formato debe ser campo@1"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)
    path.write_text(json.dumps({**document, "extra": 1}), encoding="utf-8")
    with pytest.raises(FieldCheckFileError, match="1 claves desconocidas"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)


BARRIER_VALUES = {
    "referencia": "99999A00109101",
    "localizador": "https://x.example/mapa?parcela=",
    "dni": "12345678Z",
    "correo": "persona@ejemplo.org",
    "sociedad": "Algo Sintetico S.L.",
}


@pytest.mark.parametrize("kind", list(BARRIER_VALUES))
@pytest.mark.parametrize("field", ["mes", "resultado", "registro_id", "notas", "indicio"])
def test_la_barrera_va_antes_que_la_forma_de_cada_campo(
    tmp_path: Path, kind: str, field: str
) -> None:
    value = BARRIER_VALUES[kind]
    detail = _fail(tmp_path, [{**GOOD, field: value}])
    assert "contiene" in detail  # la barrera, no «mes debe tener la forma…»
    assert value not in detail
    assert "desconocidas" not in detail and "debe tener" not in detail


def test_la_barrera_alcanza_a_las_claves_anidadas_y_al_documento(tmp_path: Path) -> None:
    detail = _fail(tmp_path, [{**GOOD, "mes": {"12345678Z": ["99999A00109101"]}}])
    assert "una clave contiene una forma de DNI" in detail and "12345678Z" not in detail
    path = tmp_path / INE / "ana.json"
    path.write_text(
        json.dumps({"formato": "campo@1", "municipio": "persona@ejemplo.org"}), encoding="utf-8"
    )
    with pytest.raises(FieldCheckFileError, match="el documento: municipio contiene un correo"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)


def test_el_valor_de_formato_queda_fuera_de_la_barrera(tmp_path: Path) -> None:
    path = write_checks(tmp_path, "ana", [GOOD])
    assert "@" in json.loads(path.read_text("utf-8"))["formato"]
    assert len(CuratedFieldCheckFiles(tmp_path).checks(INE).checks) == 1


def test_json_roto_claves_repetidas_y_ficheros_ajenos(tmp_path: Path) -> None:
    path = write_checks(tmp_path, "ana", [GOOD])
    path.write_text("{no es json", encoding="utf-8")
    with pytest.raises(FieldCheckFileError, match="no es JSON válido"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)
    path.write_text('{"formato": "campo@1", "formato": "campo@1"}', encoding="utf-8")
    with pytest.raises(FieldCheckFileError, match="una clave repetida"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)
    path.write_text(document_text([GOOD]), encoding="utf-8")
    (tmp_path / INE / "notas.txt").write_text("x", encoding="utf-8")
    with pytest.raises(FieldCheckFileError, match="un fichero no se llama <usuario>.json"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)


def test_dos_ficheros_de_la_misma_revisora_y_fichero_enorme(tmp_path: Path) -> None:
    write_checks(tmp_path, "ana", [GOOD])
    write_checks(tmp_path, "ANA", [check_entry(ID_B, INDICIO_AB, "ANA")])
    names = {p.name for p in (tmp_path / INE).iterdir()}
    if len(names) == 2:  # sistema de ficheros que distingue mayúsculas
        with pytest.raises(FieldCheckFileError, match="misma revisora"):
            CuratedFieldCheckFiles(tmp_path).checks(INE)
    (tmp_path / INE / "ana.json").write_bytes(b" " * 2_000_001)
    for extra in (tmp_path / INE).iterdir():
        if extra.name != "ana.json":
            extra.unlink()
    with pytest.raises(FieldCheckFileError, match="pasa de"):
        CuratedFieldCheckFiles(tmp_path).checks(INE)
