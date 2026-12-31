"""Historia #1134: los metadatos del sitio salen de los datos publicados. Sin red."""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

from parcel_intel.cli.main import _build_parser
from parcel_intel.domain import site_metadata as sm
from parcel_intel.domain.public_card import banned_words_in
from tests.site import descubribilidad as de

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
MARCAS = RAIZ / "curated" / "descubribilidad" / "validaciones.json"
FIXTURE = RAIZ / "tests" / "fixtures" / "site_metadata" / "site"
FICHEROS = ("sitemap.xml", "llms.txt", "index.html")


def _sitio(tmp_path: Path, municipios: Sequence[tuple[str, str]] | None = None) -> Path:
    sitio = tmp_path / "site"
    shutil.copytree(FIXTURE, sitio)
    if municipios is not None:
        (sitio / "datos" / "indice.json").write_text(
            json.dumps({"municipios": [{"ine": i, "nombre": n} for i, n in municipios]}),
            encoding="utf-8",
        )
    return sitio


def _publicar(sitio: Path) -> int:
    args = _build_parser().parse_args(["publicar-metadatos-sitio", "--sitio", str(sitio)])
    code: int = args.func(args)
    return code


def _bytes(sitio: Path) -> dict[str, bytes | None]:
    return {n: (sitio / n).read_bytes() if (sitio / n).exists() else None for n in FICHEROS}


def _leer(sitio: Path, nombre: str) -> str:
    return (sitio / nombre).read_text(encoding="utf-8")


def _cobertura_jsonld(sitio: Path) -> list[str]:
    datos = next(n for n in de.leer_jsonld(sitio) if n["@type"] == "Dataset")
    return [p["name"] for p in datos["spatialCoverage"]]


def test_ca1_otro_conjunto_de_municipios(tmp_path: Path) -> None:
    """CA1. Dado un `indice.json` con otro conjunto de municipios, `publicar-metadatos-sitio`
    deja `llms.txt`, `spatialCoverage` y las meta-descripciones de la portada (incluida
    `og:description`) coherentes con él, sin editar ningún fichero a mano."""
    sitio = _sitio(tmp_path, [("28001", "Uno"), ("28002", "Dos"), ("28003", "Tres")])
    assert _publicar(sitio) == 0
    assert "tres municipios (Dos, Tres y Uno)" in _leer(sitio, "llms.txt")
    assert _cobertura_jsonld(sitio) == ["Dos", "Tres", "Uno"]
    cab = de.leer_cabecera(sitio / "index.html")
    for texto in (*cab.descripciones, *cab.og_descripciones):
        assert "Hoy hay datos de tres municipios." in texto
    assert len(cab.descripciones) == len(cab.og_descripciones) == 1
    primera = _bytes(sitio)
    assert _publicar(sitio) == 0 and _bytes(sitio) == primera


def test_ca2_la_huella_cubre_la_plantilla(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA2. La huella de aprobación cubre la plantilla (los textos fijos), no la lista de
    municipios: publicar un municipio nuevo no invalida marcas, y cambiar un texto fijo sí."""
    marcas = json.loads(MARCAS.read_text(encoding="utf-8"))["paginas"]
    assert marcas["metadatos"]["sha256"] == sm.SITE_METADATA_TEXT_VALIDATION_HASH
    assert de.problemas_validacion(MARCAS) == []
    antes = sm.compute_text_hash()
    assert _publicar(_sitio(tmp_path, [("28009", "Nuevo")])) == 0
    assert sm.compute_text_hash() == antes and de.problemas_validacion(MARCAS) == []
    monkeypatch.setattr(sm, "TEXTS", {**sm.TEXTS, "llms_evidencia": "Otro texto."})
    assert any("no coincide" in p for p in de.problemas_validacion(MARCAS))


@pytest.mark.parametrize(
    ("municipios", "frase"),
    [
        ([("28001", "Uno")], ", en la Comunidad de Madrid."),
        ([("28001", "Uno"), ("28002", "Dos")], ", todos en la Comunidad de Madrid."),
        ([("28001", "Uno"), ("45001", "Dos")], None),
    ],
)
def test_ca3_comunidad_solo_si_todos_son_de_ella(
    tmp_path: Path, municipios: list[tuple[str, str]], frase: str | None
) -> None:
    """CA3. La frase de la Comunidad de Madrid solo se genera si todos los municipios son de
    ella (código INE que empieza por `28`). No se afirma cobertura que no esté en el índice."""
    sitio = _sitio(tmp_path, municipios)
    assert _publicar(sitio) == 0
    linea = next(x for x in _leer(sitio, "llms.txt").splitlines() if x.startswith("Cobertura:"))
    if frase is None:
        assert "Comunidad de Madrid" not in linea
    else:
        assert frase in linea
    assert sorted(_cobertura_jsonld(sitio)) == sorted(n for _, n in municipios)


def test_ca4_lenguaje() -> None:
    """CA4. Ningún metadato dice «finca cerrada» ni usa vocabulario vetado. Se conservan «no es
    un dictamen», «nunca ilegalidades», licencias y atribuciones."""
    for nombre in FICHEROS:
        assert "finca cerrada" not in _leer(SITE, nombre).lower(), nombre
    llms = _leer(SITE, "llms.txt")
    assert banned_words_in(llms.replace("nunca ilegalidades", " ")) == ()
    for frase in ("nunca ilegalidades", "CC BY 4.0", "Apache 2.0", "INSPIRE v1.0", "NOTICE"):
        assert frase in llms, frase
    assert "no es un dictamen" in _leer(SITE, "index.html")
    assert de.problemas_lenguaje(SITE) == []


@pytest.mark.parametrize(
    "municipios",
    [
        [],
        [("2801", "Uno")],
        [("28001", " ")],
        [("28001", "Uno"), ("28001", "Dos")],
        [("28001", "Uno"), ("28002", "uno")],
        [("28001", "El Dueño")],
        [("28001", "Finca 9872023VK4797S0001WX")],
    ],
)
def test_ca5_indice_no_valido_no_escribe_nada(
    tmp_path: Path, municipios: list[tuple[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Un `indice.json` que falta, ilegible, vacío o con un municipio no válido (INE que no
    es de 5 cifras, nombre vacío, duplicado, con palabra vetada o con forma de referencia
    catastral) hace fallar el comando con 1 sin escribir nada. Ningún fichero generado contiene
    un marcador de plantilla sin sustituir, y CI falla si el sitio no es lo que genera el
    comando."""
    sitio = _sitio(tmp_path, municipios)
    antes = _bytes(sitio)
    assert _publicar(sitio) == 1
    assert _bytes(sitio) == antes
    assert "no se ha publicado nada" in capsys.readouterr().err


@pytest.mark.parametrize("contenido", [None, b"\xff\xfe", b"{"])
def test_ca5_indice_ausente_o_ilegible(tmp_path: Path, contenido: bytes | None) -> None:
    """CA5. Un `indice.json` que falta o es ilegible hace fallar el comando con 1 sin escribir
    nada."""
    sitio = _sitio(tmp_path)
    indice = sitio / "datos" / "indice.json"
    indice.unlink() if contenido is None else indice.write_bytes(contenido)
    antes = _bytes(sitio)
    assert _publicar(sitio) == 1 and _bytes(sitio) == antes


def test_ca5_el_sitio_publicado_es_lo_que_genera_el_comando(tmp_path: Path) -> None:
    """CA5. CI falla si el sitio no es lo que genera el comando, y ningún fichero generado
    contiene un marcador de plantilla sin sustituir."""
    assert de.problemas_sincronia_metadatos(SITE) == []
    for nombre in ("sitemap.xml", "llms.txt"):
        for marcador in ("{cobertura", "{lista", "{ambito"):
            assert marcador not in _leer(SITE, nombre)
    sitio = _sitio(tmp_path)
    assert any("publicar-metadatos-sitio" in p for p in de.problemas_sincronia_metadatos(sitio))
    assert _publicar(sitio) == 0
    assert de.problemas_sincronia_metadatos(sitio) == []


def test_ca6_llms_lista_las_paginas_vigentes() -> None:
    """CA6. `llms.txt` lista las páginas vigentes (`/conoce/`, `/vias/`, `/cuidar/`)."""
    llms = _leer(SITE, "llms.txt")
    for pagina in ("conoce/", "vias/", "cuidar/"):
        assert f"](https://pasocomun.org/{pagina})" in llms
    assert de.problemas_llms_formato(SITE) == []


def test_ca7_sitemap_del_arbol(tmp_path: Path) -> None:
    """CA7. `sitemap.xml` sale del árbol de `site/`: cada página HTML propia una vez, sin
    `vendor/` ni las páginas con `<meta name="robots" content="noindex">` (las redirecciones del
    ADR 0182 §5). Un municipio nuevo en `/vias/` entra en el sitemap sin escribir su línea."""
    sitio = _sitio(tmp_path)
    assert _publicar(sitio) == 0
    base = "https://pasocomun.org/"
    esperado = [base, base + "conoce/", base + "vias/28001/"]
    assert de.leer_sitemap(sitio / "sitemap.xml") == esperado
    nueva = sitio / "vias" / "28002"
    nueva.mkdir()
    (nueva / "index.html").write_text("<!doctype html><head></head>", encoding="utf-8")
    assert _publicar(sitio) == 0
    assert de.leer_sitemap(sitio / "sitemap.xml") == [*esperado, base + "vias/28002/"]
    assert de.problemas_cobertura_sitemap(SITE) == []


@pytest.mark.parametrize(
    ("total", "frase"),
    [(1, "un municipio"), (21, "veintiún municipios"), (100, "100 municipios")],
)
def test_ca8_cobertura_no_trivial(tmp_path: Path, total: int, frase: str) -> None:
    """CA8. Caso no trivial de cobertura: con un municipio el texto dice «un municipio»
    (singular, sin «todos en»); con 21, «veintiún municipios»; con 100 o más, la cifra. La lista
    de nombres va por orden alfabético sin tildes ni mayúsculas y se une con «y»."""
    municipios = [(f"28{i:03d}", f"Pueblo {i:03d}") for i in range(1, total)]
    municipios.append(("28999", "álamo"))
    sitio = _sitio(tmp_path, municipios)
    assert _publicar(sitio) == 0
    linea = next(x for x in _leer(sitio, "llms.txt").splitlines() if x.startswith("Cobertura:"))
    assert f"hoy hay datos de {frase} (álamo" in linea
    assert ("todos en" in linea) == (total > 1)
    if total > 1:
        assert f"y Pueblo {total - 1:03d})" in linea


@pytest.mark.parametrize("caso", ["falta", "repetido", "fuera"])
def test_ca9_bloque_de_metadatos(tmp_path: Path, caso: str) -> None:
    """CA9. Si en `site/index.html` falta el bloque delimitado de metadatos, está repetido o no
    está dentro de `<head>`, el comando falla con 1 sin escribir nada. Fuera del bloque,
    `index.html` queda byte a byte igual."""
    sitio = _sitio(tmp_path)
    indice = sitio / "index.html"
    html = _leer(sitio, "index.html")
    bloque = html[html.index(sm.BLOCK_START) : html.index(sm.BLOCK_END) + len(sm.BLOCK_END)]
    cambiado = {
        "falta": html.replace(bloque, ""),
        "repetido": html.replace(bloque, bloque + bloque),
        "fuera": html.replace(bloque, "").replace("<body>", "<body>" + bloque),
    }[caso]
    indice.write_text(cambiado, encoding="utf-8")
    antes = _bytes(sitio)
    assert _publicar(sitio) == 1 and _bytes(sitio) == antes


def test_ca9_fuera_del_bloque_no_cambia_un_byte(tmp_path: Path) -> None:
    """CA9. Fuera del bloque, `index.html` queda byte a byte igual."""
    sitio = _sitio(tmp_path)
    indice = sitio / "index.html"
    indice.write_bytes(indice.read_bytes().replace(b"\n", b"\r\n"))
    antes = indice.read_bytes()
    assert _publicar(sitio) == 0
    despues = indice.read_bytes()
    inicio, fin = sm.BLOCK_START.encode(), sm.BLOCK_END.encode()
    assert despues.split(inicio)[0] == antes.split(inicio)[0]
    assert despues.split(fin)[1] == antes.split(fin)[1]
