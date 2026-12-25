"""Tests unitarios de `domain/backoffice_release.py` (historia #651)."""

import hashlib
import json
from collections.abc import Callable
from typing import Any

import pytest

from parcel_intel.domain.backoffice_release import (
    FileDigest,
    PreparationSummary,
    ReleaseStateError,
    deployment_fingerprint,
    parse_release_state,
    render_preparation_summary,
)

H1 = "1" * 64
H2 = "2" * 64


def _state() -> dict[str, Any]:
    return {
        "esquema": "estado_backoffice@1",
        "commit_publico": "a" * 40,
        "huella_despliegue": H1,
        "version_worker": "12345678-1234-1234-1234-123456789abc",
        "municipios": ["28043"],
        "municipios_indicios": ["28043", "28052"],
    }


def test_huella_es_el_sha256_de_las_lineas_ordenadas() -> None:
    files = [FileDigest("b/x.json", H2), FileDigest("a.txt", H1)]
    expected = hashlib.sha256(f"a.txt\t{H1}\nb/x.json\t{H2}\n".encode()).hexdigest()
    assert deployment_fingerprint(files) == expected
    assert deployment_fingerprint(reversed(files)) == expected


def test_huella_cambia_con_un_byte() -> None:
    assert deployment_fingerprint([FileDigest("a", H1)]) != deployment_fingerprint(
        [FileDigest("a", H2)]
    )


@pytest.mark.parametrize("path", ["", "/a", "../a", "a/../b", "a//b", "a\\b", "a\tb", "a/./b"])
def test_huella_rechaza_rutas_no_validas(path: str) -> None:
    with pytest.raises(ValueError, match="ruta no válida"):
        deployment_fingerprint([FileDigest(path, H1)])


def test_huella_rechaza_repetidas_y_sha_mal_formado() -> None:
    with pytest.raises(ValueError, match="repetida"):
        deployment_fingerprint([FileDigest("a", H1), FileDigest("a", H2)])
    with pytest.raises(ValueError, match="sha256"):
        deployment_fingerprint([FileDigest("a", "XYZ")])


def test_estado_valido() -> None:
    state = parse_release_state(_state())
    assert state.huella_despliegue == H1
    assert state.municipios_indicios == ("28043", "28052")
    document = _state()
    document["version_worker"] = ""
    assert parse_release_state(document).version_worker == ""


def test_estado_con_municipios_revision_lo_acepta() -> None:
    """El workflow del privado escribe `municipios_revision` desde #989 (ADR 0168): un
    estado con esa clave se lee, y uno sin ella (anterior) también."""
    document = _state()
    document["municipios_revision"] = ["28040", "28091", "28147"]
    assert parse_release_state(document).municipios_revision == ("28040", "28091", "28147")
    document["municipios_revision"] = []
    assert parse_release_state(document).municipios_revision == ()
    assert parse_release_state(_state()).municipios_revision is None


def _extra(d: dict[str, Any]) -> None:
    d["extra"] = 1


def _drop(d: dict[str, Any]) -> None:
    del d["version_worker"]


def _setter(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    def apply(d: dict[str, Any]) -> None:
        d[key] = value

    return apply


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (_extra, "claves"),
        (_drop, "claves"),
        (_setter("esquema", "otro"), "esquema"),
        (_setter("commit_publico", "SECRETO"), "commit_publico"),
        (_setter("commit_publico", 1), "commit_publico"),
        (_setter("huella_despliegue", "SECRETO"), "huella_despliegue"),
        (_setter("version_worker", "SECRETO"), "version_worker"),
        (_setter("municipios", "28043"), "municipios"),
        (_setter("municipios", ["SECRETO"]), "municipios"),
        (_setter("municipios_indicios", ["28052", "28043"]), "municipios_indicios"),
        (_setter("municipios_revision", ["28091", "28040"]), "municipios_revision"),
        (_setter("municipios_revision", ["SECRETO"]), "municipios_revision"),
    ],
)
def test_estado_no_valido_da_campo_y_motivo_sin_valor(
    change: Callable[[dict[str, Any]], None], field: str
) -> None:
    document = _state()
    change(document)
    with pytest.raises(ReleaseStateError) as error:
        parse_release_state(document)
    assert error.value.field == field
    assert "SECRETO" not in str(error.value)


def test_estado_que_no_es_un_objeto() -> None:
    with pytest.raises(ReleaseStateError) as error:
        parse_release_state(["x"])
    assert error.value.field == "estado"


def test_resumen_es_json_canonico() -> None:
    summary = PreparationSummary(H1, True, ("28043",), ("28043",), 10, 75397)
    data = render_preparation_summary(summary)
    document = json.loads(data)
    assert document["esquema"] == "preparacion_backoffice@1"
    assert document["sin_cambios"] is True
    assert document["ficheros"] == 10
    assert data == (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()
