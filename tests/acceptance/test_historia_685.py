"""Historia #685: el sitio se puede leer y citar desde buscadores y asistentes de IA
(robots.txt, sitemap.xml, llms.txt, JSON-LD y canonical). Sin red: todo se comprueba con los
ficheros de `site/` mediante `tests/site/descubribilidad.py`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.site import descubribilidad as de
from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
MARCAS = RAIZ / "curated" / "descubribilidad" / "validaciones.json"
SCRIPT = RAIZ / "scripts" / "construir_sitio.py"
COMENTARIO_OK = "https://github.com/murcialito/paso-comun/issues/685#issuecomment-123"


def _copia(tmp_path: Path) -> Path:
    destino = tmp_path / "site"
    shutil.copytree(SITE, destino, ignore=shutil.ignore_patterns("datos", "vendor", "fonts", "img"))
    shutil.copytree(SITE / "datos", destino / "datos", ignore=shutil.ignore_patterns("*.geojson"))
    return destino


def _construir(origen: Path, destino: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(origen), str(destino)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_ca1_robots_permite_todo_y_apunta_al_sitemap() -> None:
    """Dado el sitio construido, cuando se lee `site/robots.txt`, entonces permite todo para `*`
    y su única directiva `Sitemap` es `https://pasocomun.org/sitemap.xml`, y no contiene
    `Disallow` ni agentes con nombre."""
    assert de.problemas_robots(SITE / "robots.txt") == []


def test_ca1_robots_rechaza_disallow_y_agentes_con_nombre(tmp_path: Path) -> None:
    """CA1 (negativo): un robots con Disallow o un agente con nombre se señala."""
    malo = tmp_path / "robots.txt"
    malo.write_text(
        "User-agent: GPTBot\nDisallow: /\nSitemap: https://pasocomun.org/otro.xml\n",
        encoding="utf-8",
    )
    assert len(de.problemas_robots(malo)) >= 3


def test_ca2_sitemap_es_xml_valido_con_solo_loc_absoluto() -> None:
    """Dado `site/sitemap.xml`, cuando se parsea, entonces es XML válido con raíz `urlset` y el
    espacio de nombres de sitemaps.org, cada `url` tiene solo `loc` absoluto
    `https://pasocomun.org/...`, y no hay duplicados."""
    assert de.problemas_sitemap(SITE / "sitemap.xml") == []
    locs = de.leer_sitemap(SITE / "sitemap.xml")
    assert locs and len(set(locs)) == len(locs)


def test_ca2_sitemap_rechaza_duplicados_y_hijos_extra(tmp_path: Path) -> None:
    """CA2 (negativo): duplicados, `lastmod` y XML roto se señalan."""
    ns = de.NS_SITEMAP
    dup = tmp_path / "dup.xml"
    dup.write_text(
        f'<urlset xmlns="{ns}"><url><loc>https://pasocomun.org/</loc></url>'
        "<url><loc>https://pasocomun.org/</loc></url></urlset>",
        encoding="utf-8",
    )
    assert de.problemas_sitemap(dup)
    extra = tmp_path / "extra.xml"
    extra.write_text(
        f'<urlset xmlns="{ns}"><url><loc>https://pasocomun.org/</loc><lastmod>2026-01-01</lastmod>'
        "</url></urlset>",
        encoding="utf-8",
    )
    assert de.problemas_sitemap(extra)
    roto = tmp_path / "roto.xml"
    roto.write_text("<urlset", encoding="utf-8")
    assert de.problemas_sitemap(roto)


def test_ca3_sitemap_cubre_las_paginas_del_sitio() -> None:
    """Dado el conjunto de páginas HTML de `site/` (portada, secciones y divulgación), cuando se
    compara con el sitemap, entonces cada página aparece una vez y cada `loc` se corresponde con
    un fichero existente (una carpeta con `index.html` se escribe terminada en `/`)."""
    assert de.problemas_cobertura_sitemap(SITE) == []
    # #1130 añade `cuidar/`; #1132 quita la redirección `vias-de-la-comarca.html` (fuera del
    # sitemap) y añade «Las vías» (`vias/` y una página por municipio, generadas).
    paginas = de.paginas_html(SITE)
    vias = sorted(p for p in paginas if p.startswith("vias/"))
    assert len(paginas) - len(vias) == 10  # #1131: sin «Cómo leer el mapa»
    assert vias == ["vias/"] + [
        f"vias/{p.parent.name}/" for p in sorted((SITE / "vias").glob("*/index.html"))
    ]


def test_ca3_falla_si_falta_una_pagina_o_sobra_una(tmp_path: Path) -> None:
    """CA3 (sintético): falla si se añade una página sin sitemap y si el sitemap lista una que
    no existe."""
    copia = _copia(tmp_path)
    (copia / "nueva.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    assert any("nueva.html" in p for p in de.problemas_cobertura_sitemap(copia))
    (copia / "nueva.html").unlink()
    sitemap = copia / "sitemap.xml"
    sitemap.write_text(
        sitemap.read_text(encoding="utf-8").replace(
            "</urlset>", "  <url><loc>https://pasocomun.org/fantasma/</loc></url>\n</urlset>"
        ),
        encoding="utf-8",
    )
    assert any("fantasma" in p for p in de.problemas_cobertura_sitemap(copia))


def test_ca4_construir_sitio_exime_solo_sitemap_en_la_raiz(tmp_path: Path) -> None:
    """Dado `scripts/construir_sitio.py`, cuando se construye con `sitemap.xml` en la raíz sin
    `.procedencia.json`, entonces no falla por ello; un `.xml` en otra ruta sin procedencia sigue
    fallando. `robots.txt` y `llms.txt` pasan sin procedencia."""
    origen = tmp_path / "origen"
    origen.mkdir()
    for nombre in ("sitemap.xml", "robots.txt", "llms.txt", "index.html"):
        (origen / nombre).write_text("x", encoding="utf-8")
    salida = tmp_path / "salida"
    ok = _construir(origen, salida)
    assert ok.returncode == 0, ok.stderr
    assert (salida / "sitemap.xml").is_file()
    (origen / "otra").mkdir()
    (origen / "otra" / "sitemap.xml").write_text("x", encoding="utf-8")
    mal = _construir(origen, tmp_path / "salida2")
    assert mal.returncode == 1
    assert "otra/sitemap.xml" in mal.stderr
    assert "procedencia" in mal.stderr
    assert "robots.txt" not in mal.stderr and "llms.txt" not in mal.stderr


def test_ca5_llms_cumple_el_formato_de_llmstxt() -> None:
    """Dado `site/llms.txt`, cuando se analiza, entonces cumple el formato de llmstxt.org:
    empieza por un H1 con «Paso Común», sigue un blockquote de resumen, no hay otros H1, las
    secciones son H2 con listas `- [nombre](url)` y cada enlace es `https://` o una ruta que
    existe en `site/`."""
    assert de.problemas_llms_formato(SITE) == []


def test_ca5_llms_rechaza_formato_roto(tmp_path: Path) -> None:
    """CA5 (negativo): sin H1, con segundo H1 o con un enlace a ruta inexistente."""
    copia = tmp_path / "site"
    copia.mkdir()
    ruta = copia / "llms.txt"
    ruta.write_text("# Otro\n\n> r\n", encoding="utf-8")
    assert de.problemas_llms_formato(copia)
    ruta.write_text(
        "# Paso Común\n\n> r\n\n# Segundo\n\n## S\n\n- [a](nada.html)\n", encoding="utf-8"
    )
    problemas = de.problemas_llms_formato(copia)
    assert any("un H1" in p for p in problemas) and any("nada.html" in p for p in problemas)


def test_ca6_llms_dice_que_es_el_ambito_las_licencias_y_enlaza() -> None:
    """Dado el contenido de `llms.txt`, cuando se lee, entonces dice qué es el proyecto
    (indicios a verificar, nunca ilegalidades ni dictámenes; no nombra propietarios), declara el
    ámbito real (7 municipios de la Comunidad de Madrid, que se comparan con
    `site/datos/indice.json`), cita la licencia de los datos publicados (CC BY 4.0) y la del
    código (Apache 2.0) y las fuentes con las licencias tal como figuran en `NOTICE`, y enlaza a
    divulgación, metodología y al repositorio. No contiene «comunidades autónomas» en plural ni
    atribuye al IGN la distinción entre vía pecuaria y camino."""
    assert de.problemas_llms_contenido(SITE, RAIZ) == []
    assert de._municipios_indice(SITE)


def test_ca7_jsonld_de_la_portada() -> None:
    """Dado `site/index.html`, cuando se extraen sus bloques `application/ld+json`, entonces son
    JSON válido con `@context` `https://schema.org`, un `WebSite` y un `Dataset` con exactamente
    los campos listados en el diseño; `license` es la URL de CC BY 4.0, `spatialCoverage` lista
    los mismos 7 municipios que `indice.json`, `distribution.contentUrl` apunta a un fichero que
    existe en `site/datos/`, y no hay `Organization`."""
    assert de.problemas_jsonld(SITE) == []
    tipos = {n["@type"] for n in de.leer_jsonld(SITE)}
    assert tipos == {"WebSite", "Dataset"}


def test_ca7_jsonld_rechaza_organization_y_licencia_distinta(tmp_path: Path) -> None:
    """CA7 (negativo): una licencia distinta, un campo de más o un tipo Organization se señalan."""
    copia = tmp_path / "site"
    (copia / "datos").mkdir(parents=True)
    shutil.copy(SITE / "datos" / "indice.json", copia / "datos" / "indice.json")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    cambiado = html.replace(de.LICENCIA_DATOS, "https://example.org/x").replace(
        '"@type": "WebSite"', '"@type": "Organization"'
    )
    (copia / "index.html").write_text(cambiado, encoding="utf-8")
    problemas = de.problemas_jsonld(copia)
    assert problemas and any("WebSite" in p for p in problemas)


def test_ca8_canonical_y_description_en_todas_las_paginas() -> None:
    """Dado cada página HTML de `site/` (12), al leer su `<head>`, entonces tiene
    exactamente un `link rel="canonical"` con la URL absoluta de su ruta (la misma que el
    sitemap) y una `meta description` no vacía y distinta de las demás."""
    # #1130 añade `cuidar/`; #1132 quita la redirección `vias-de-la-comarca.html` (fuera del
    # sitemap) y añade «Las vías» (`vias/` y una página por municipio, generadas).
    paginas = de.paginas_html(SITE)
    vias = sorted(p for p in paginas if p.startswith("vias/"))
    assert len(paginas) - len(vias) == 10  # #1131: sin «Cómo leer el mapa»
    assert vias == ["vias/"] + [
        f"vias/{p.parent.name}/" for p in sorted((SITE / "vias").glob("*/index.html"))
    ]
    assert de.problemas_head(SITE) == []


def test_ca8_falla_sin_canonical_o_con_description_repetida(tmp_path: Path) -> None:
    """CA8 (negativo): sin canonical o con descripción repetida se señala."""
    copia = _copia(tmp_path)
    contacto = copia / "contacto" / "index.html"
    texto = contacto.read_text(encoding="utf-8")
    contacto.write_text(
        "\n".join(x for x in texto.splitlines() if "canonical" not in x) + "\n", encoding="utf-8"
    )
    assert any("contacto/" in p for p in de.problemas_head(copia))


def test_ca9_portada_no_exagera_el_ambito() -> None:
    """Dada la portada, cuando se lee su `meta description` y `og:description`, entonces no
    dicen «en España» ni plural de comunidades; dicen que el piloto cubre Colmenar de Oreja y su
    entorno en la Comunidad de Madrid, y siguen diciendo que lo por comprobar no es un
    dictamen (#1108)."""
    assert de.problemas_descripcion_portada(SITE) == []


def test_ca10_lenguaje_vetado_y_referencias_catastrales() -> None:
    """Dado el barrido del lenguaje vetado (`banned_words_in`, #602) y el de referencias
    catastrales (`CADASTRAL_REFERENCE_RE`), cuando se pasa sobre `llms.txt`, `robots.txt`,
    `sitemap.xml`, el texto del JSON-LD y la `description` de la portada, entonces no hay
    palabras vetadas ni referencias catastrales ni nombres de personas o sociedades. Si una
    palabra vetada aparece en negativo en un texto aprobado, se aplica el patrón de excepción
    acotada (#602), nunca una excepción general."""
    assert de.problemas_lenguaje(SITE) == []
    # Las excepciones son frases literales de un fichero, no palabras sueltas.
    assert all(" " in f for frases in de.EXCEPCIONES.values() for f in frases)


def test_ca10_el_barrido_detecta_vetadas_y_catastrales(tmp_path: Path) -> None:
    """CA10 (negativo): una palabra vetada fuera de la frase exceptuada se detecta."""
    copia = tmp_path / "site"
    (copia / "datos").mkdir(parents=True)
    shutil.copy(SITE / "datos" / "indice.json", copia / "datos" / "indice.json")
    for nombre in ("robots.txt", "sitemap.xml"):
        shutil.copy(SITE / nombre, copia / nombre)
    shutil.copy(SITE / "index.html", copia / "index.html")
    (copia / "llms.txt").write_text(
        "# Paso Común\n\n> nunca ilegalidades, pero el propietario 0000000AA0000A0001AA\n",
        encoding="utf-8",
    )
    problemas = de.problemas_lenguaje(copia)
    assert any("propietario" in p for p in problemas)
    assert not any("ilegal" in p for p in problemas)
    assert any("referencia catastral" in p for p in problemas)


def _marcas(tmp_path: Path, calculadas: dict[str, str], quitar: str | None = None) -> Path:
    paginas = {
        clave: {"fecha": "2026-12-07", "comentario": COMENTARIO_OK, "sha256": sha}
        for clave, sha in calculadas.items()
        if clave != quitar
    }
    ruta = tmp_path / "validaciones.json"
    ruta.write_text(
        json.dumps({"formato": de.FORMATO_MARCAS, "paginas": paginas}), encoding="utf-8"
    )
    return ruta


def test_ca11_marca_ausente_o_distinta_se_senala_con_la_huella(tmp_path: Path) -> None:
    """Dado `curated/descubribilidad/validaciones.json` (formato
    `validaciones_descubribilidad@1`), cuando falta la marca de `llms.txt` o del JSON-LD, o la
    huella no coincide con el texto, entonces el test lo señala y da la huella calculada sin
    repetir el texto. Con marcas calculadas por el propio test (nunca la real) pasa. La marca
    real queda sin escribir hasta el visto bueno del fundador en la PR."""
    calculadas = de.huellas(SITE)
    assert de.problemas_validacion(SITE, _marcas(tmp_path, calculadas)) == []
    for clave in de.CLAVES_MARCAS:
        sin = de.problemas_validacion(SITE, _marcas(tmp_path, calculadas, quitar=clave))
        assert len(sin) == 1 and calculadas[clave] in sin[0] and "falta la marca" in sin[0]
        otra = dict(calculadas, **{clave: "0" * 64})
        distinta = de.problemas_validacion(SITE, _marcas(tmp_path, otra))
        assert len(distinta) == 1 and calculadas[clave] in distinta[0]
    llms = (SITE / "llms.txt").read_text(encoding="utf-8")
    texto_en_mensajes = " ".join(de.problemas_validacion(SITE, _marcas(tmp_path, {})))
    assert llms.splitlines()[2][:40] not in texto_en_mensajes


def test_ca11_marca_real_del_fundador() -> None:
    """CA11: la marca real del fundador (nunca escrita por el desarrollador) valida los textos.
    Mientras no exista el fichero, se omite dando las huellas que habrá que aprobar."""
    if not MARCAS.exists():
        pytest.skip(f"marca del fundador pendiente; huellas calculadas: {de.huellas(SITE)}")
    assert de.problemas_validacion(SITE, MARCAS) == []


def test_ca12_la_construccion_solo_añade_los_ficheros_de_la_historia(tmp_path: Path) -> None:
    """Dado el repositorio, cuando se ejecutan los tests del sitio y de la historia #602,
    entonces siguen en verde (las huellas de las páginas aprobadas no cambian por el canonical)
    y el sitio construido con `scripts/construir_sitio.py` no incluye ningún fichero nuevo fuera
    de los de esta historia."""
    salida = tmp_path / "salida"
    resultado = _construir(SITE, salida)
    assert resultado.returncode == 0, resultado.stderr
    construidos = {p.relative_to(salida).as_posix() for p in salida.rglob("*") if p.is_file()}
    origen = {p.relative_to(SITE).as_posix() for p in SITE.rglob("*") if p.is_file()}
    assert construidos - origen == {".nojekyll"}
    assert {"robots.txt", "sitemap.xml", "llms.txt"} <= construidos
    # Las huellas de las páginas aprobadas no cambian por el canonical: `head` no es artículo.
    assert dv.SHA256.match(de.huella_llms(SITE))
