"""Aceptación de la historia #1111 (formato `relato@1` y `publicar-relatos`)."""

import json
import tomllib
from pathlib import Path

import pytest

from parcel_intel.cli.main import _build_parser
from parcel_intel.domain.relato import RELATO_VETOED_TERMS
from tests.site.relatos import (
    TRAIL,
    UNMARKED,
    assert_published_relatos,
    curated_copy,
    read,
    remark,
    vias_file,
    write,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def _run(curated: Path, vias: Path, out: Path) -> int:
    args = _build_parser().parse_args(
        [
            "publicar-relatos",
            "--curated-relatos",
            str(curated),
            "--vias",
            str(vias),
            "--out",
            str(out),
        ]
    )
    code: int = args.func(args)
    return code


def _rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], curated: Path, *hidden: str
) -> str:
    out = tmp_path / "out"
    assert _run(curated, vias_file(tmp_path), out) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("ERROR: relatos: ")
    assert captured.err.strip().endswith("; no se ha publicado nada")
    for value in hidden:
        assert value not in captured.err + captured.out
    assert not out.exists()
    return captured.err


def test_ca1_formato_y_tabla_cerrada_de_fuentes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un fichero `curated/relatos/<clave>.json` (`relato@1`), cuando se carga, entonces cada fragmento tiene `tipo` (`documentado` o `tradicion`), texto de 1 a 600 caracteres y de 1 a 4 fuentes con `tipo`, `nombre`, `url`, `consultado` y `licencia`. Se rechaza todo el lote si a un fragmento le falta la fuente, si la fuente es de un tipo fuera de la tabla cerrada (Catastro, Catastro histórico, OSM, bibliografía, webs) o si su `licencia` o el prefijo de su `url` no son los de su tipo. El mensaje nombra el fichero, el fragmento, la fuente y el campo, y nunca repite el valor."""  # noqa: E501
    cases = [
        ("tipo", "catastro"),
        ("tipo", "catastro_historico"),
        ("tipo", "osm"),
        ("tipo", "bibliografia"),
        ("tipo", "webs"),
        ("licencia", "licencia inventada"),
        ("url", "https://otro.example/x"),
    ]
    for number, (field, value) in enumerate(cases):
        curated = curated_copy(tmp_path / str(number))
        payload = read(curated, TRAIL)
        payload["fragmentos"][1]["fuentes"][0][field] = value
        write(curated, TRAIL, payload)
        error = _rejected(tmp_path / str(number), capsys, curated, value)
        assert f"{TRAIL}.json: fragmento 2: fuente 1: campo {field}" in error

    curated = curated_copy(tmp_path / "sin")
    payload = read(curated, TRAIL)
    payload["fragmentos"][0]["fuentes"] = []
    write(curated, TRAIL, payload)
    assert "fragmento 1: campo fuentes" in _rejected(tmp_path / "sin", capsys, curated)


def test_ca2_publica_solo_lo_marcado_y_es_determinista(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado `publicar-relatos`, cuando hay relatos válidos, entonces escribe `site/datos/relatos.json` (`relatos@1`) y su `.procedencia.json` solo con los relatos cuya marca de `curated/relatos/validaciones.json` casa con su huella. Los que no tienen marca o la tienen caducada se listan por clave en la salida y no se publican. Sin red. Dos pasadas iguales dan ficheros idénticos byte a byte, sin fecha de generación."""  # noqa: E501
    curated, vias = curated_copy(tmp_path), vias_file(tmp_path)
    out = tmp_path / "site" / "datos"
    assert _run(curated, vias, out) == 0
    assert f"sin marca vigente: {UNMARKED}" in capsys.readouterr().out
    names = ("relatos.json", "relatos.json.procedencia.json")
    first = [(out / name).read_bytes() for name in names]
    assert _run(curated, vias, out) == 0
    assert [(out / name).read_bytes() for name in names] == first
    document = json.loads(first[0])
    assert document["formato"] == "relatos@1"
    assert "red" in document and TRAIL in document["vias"] and UNMARKED not in document["vias"]
    sidecar = json.loads(first[1])
    assert sidecar["redistribucion"] == "publicable"
    assert set(sidecar["validaciones"]) == {"red", TRAIL}
    assert_published_relatos(curated, out, vias, tmp_path)

    payload = read(curated, TRAIL)
    payload["titulo"] += ","
    write(curated, TRAIL, payload)
    capsys.readouterr()
    assert _run(curated, vias, out) == 0
    assert f"sin marca vigente: {TRAIL}" in capsys.readouterr().out
    assert TRAIL not in json.loads((out / names[0]).read_bytes())["vias"]


@pytest.mark.parametrize(
    "hostile",
    [
        "usurpado",
        "titularidad",
        "finca",
        "parcela",
        "sociedad",
        "28043A01200034",
        "?poligono=12",
        "Ocupaciones antiguas",
        "Fincas colindantes",
        "Parcelas",
        "Sociedades",
        "ocupadas",
        "ocupados",
        "cortados",
        "cortadas",
        "lo invadieron",
        "lo usurparon",
        "quedó vallado",
        "cerrado al paso",
        *RELATO_VETOED_TERMS,
    ],
)
@pytest.mark.parametrize("field", ["titulo", "texto"])
def test_ca3_texto_vetado_sin_repetir_el_valor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], hostile: str, field: str
) -> None:
    """CA3. Dado un relato con texto o título que lleva una palabra de `BANNED_WORDS`, un término de `OWNERSHIP_TERMS` o de `PERSON_MARKERS` (incluye «finca», «parcela» y «sociedad»), una referencia catastral o un localizador, o un término de la lista cerrada `RELATO_VETOED_TERMS` («indicio», «candidato», «por comprobar», «a verificar», «ocupación», «intrusión»…), cuando se valida, entonces se rechaza sin repetir el valor. Prueba hostil: el valor no sale ni en el error ni en la salida."""  # noqa: E501
    curated = curated_copy(tmp_path)
    payload = read(curated, TRAIL)
    value = f"Zzz {hostile} qqq."
    if field == "titulo":
        payload["titulo"] = value
    else:
        payload["fragmentos"][0]["texto"] = value
    write(curated, TRAIL, payload)
    _rejected(tmp_path, capsys, curated, "Zzz", "qqq", value)


def test_ca4_clave_inexistente_o_nombre_distinto(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada una clave de vía (`vp-…`) que no está en `site/datos/vias.json`, o un fichero cuyo nombre no coincide con su `clave`, cuando se publica, entonces falla todo y no se escribe nada (`ERROR: relatos: …; no se ha publicado nada`)."""  # noqa: E501
    curated = curated_copy(tmp_path / "a")
    out = tmp_path / "a" / "out"
    assert _run(curated, vias_file(tmp_path / "a", (UNMARKED,)), out) == 1
    assert "no está en vias.json; no se ha publicado nada" in capsys.readouterr().err
    assert not out.exists()

    curated = curated_copy(tmp_path / "b")
    write(curated, "vp-9900002-1", read(curated, TRAIL))
    assert "campo clave" in _rejected(tmp_path / "b", capsys, curated)


def test_ca5_no_localizado_sin_texto_fijo(tmp_path: Path) -> None:
    """CA5. Dado un relato con `no_localizado`, entonces se publica cada entrada con su `que` y sus fuentes consultadas. El texto fijo «No localizado en las fuentes consultadas» lo pone el visor, no el dato."""  # noqa: E501
    curated, out = curated_copy(tmp_path), tmp_path / "out"
    remark(curated, TRAIL)
    assert _run(curated, vias_file(tmp_path), out) == 0
    text = (out / "relatos.json").read_text(encoding="utf-8")
    published = json.loads(text)["vias"][TRAIL]["no_localizado"]
    source = read(curated, TRAIL)["no_localizado"]
    assert [n["que"] for n in published] == [n["que"] for n in source]
    assert all(
        len(n["fuentes"]) == len(s["fuentes"]) for n, s in zip(published, source, strict=True)
    )
    assert "No localizado en las fuentes consultadas" not in text


def test_ca6_comando_documentado_y_adr(tmp_path: Path) -> None:
    """CA6. Dados `lint-imports` y `mypy`, entonces pasan, y `docs/comandos.md` documenta `publicar-relatos` y el ADR queda en `docs/adr/`."""  # noqa: E501
    assert "main publicar-relatos" in (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert list((ROOT / "docs" / "adr").glob("*-relatos-de-las-vias-*.md"))
    # `lint-imports` y `mypy` los ejecuta CI con el contrato de `pyproject.toml`.
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "importlinter" in config["tool"]
    # Invariante de la hija de contenido sobre el sitio real (sin relatos, no comprueba nada).
    datos = ROOT / "site" / "datos"
    assert_published_relatos(ROOT / "curated" / "relatos", datos, datos / "vias.json", tmp_path)
