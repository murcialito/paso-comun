"""Historia #1130: página «Cuidar los caminos».

Sin red ni navegador: lee el HTML, `site/config.js`, `site/vista.js` y las marcas de `curated/`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.site import descubribilidad as de
from tests.site import divulgacion as dv
from tests.site import paginas as pg

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CURATED = RAIZ / "curated"
CUIDAR = SITE / "cuidar" / "index.html"
VETADO = re.compile(r"\b(indicios?|cortes?|cortad\w*|cerrad\w*|denunci\w*|sospech\w*)\b", re.I)


def _html(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def _texto(ruta: Path) -> str:
    return " ".join(" ".join(pg.leer(ruta).texto).split())


def _articulo() -> str:
    pagina = dv.leer_pagina(CUIDAR)
    return "\n".join(e.split("|", 1)[1] for e in pagina.eventos if e.startswith("T|"))


def test_ca1_pagina_en_el_sitio() -> None:
    """CA1. Existe `/cuidar/`, con la CSP, cabecera, menú y pie comunes, `canonical` y descripción
    propias, incluida en `sitemap.xml`, `llms.txt` y las comprobaciones de páginas."""
    assert "cuidar" in pg.PAGINAS
    assert pg.problemas_navegacion(SITE) == []
    assert pg.problemas_recursos(SITE) == []
    assert de.problemas_head(SITE) == []
    assert de.problemas_cobertura_sitemap(SITE) == []
    assert "https://pasocomun.org/cuidar/" in _html("sitemap.xml")
    assert "](https://pasocomun.org/cuidar/)" in _html("llms.txt")
    canonico = '<link rel="canonical" href="https://pasocomun.org/cuidar/">'
    assert canonico in _html("cuidar/index.html")


def test_ca2_explica_en_orden() -> None:
    """CA2. Explica, en este orden y en lenguaje corriente: qué es un tramo por comprobar (una
    pista para ir a mirar), qué significa la confianza, las fuentes que coinciden
    (convergencia), qué es «revisado por una persona», cómo mirarlo sobre el terreno (con
    respeto: sin entrar en terrenos cerrados, sin enfrentarse, sin fotografiar personas ni
    matrículas), cómo contarlo y a quién avisar."""
    html = _html("cuidar/index.html")
    ids = re.findall(r'<h2 id="([^"]+)"', html)
    assert ids[:7] == [
        "que-es",
        "confianza",
        "convergencia",
        "revisado",
        "sobre-el-terreno",
        "contarlo",
        "a-quien-avisar",
    ]
    texto = _articulo()
    for frase in (
        "Es una pista para ir a mirar",
        "No entres en fincas ni saltes vallas o puertas",
        "No te enfrentes a nadie",
        "No fotografíes ni nombres a personas, y evita matrículas y rostros",
        "Doble revisión: aprobado por dos personas de forma independiente.",
        "Revisión con desempate: dos revisoras discreparon y una tercera decidió.",
    ):
        assert frase in texto, frase


def test_ca3_madrid_en_recuadro_y_sin_colmenar() -> None:
    """CA3. Lo propio de la Comunidad de Madrid (competencia en vías pecuarias) va en un recuadro
    «En la Comunidad de Madrid», no en el cuerpo. Colmenar no se nombra como ámbito."""
    html = _html("cuidar/index.html")
    recuadro = re.search(r'<aside class="pc-recuadro".*?</aside>', html, re.S)
    assert recuadro is not None
    assert "En la Comunidad de Madrid</h3>" in recuadro.group(0)
    articulo = html.split("<article", 1)[1].split("</article>")[0]
    assert "Madrid" not in articulo.replace(recuadro.group(0), "")
    assert "Colmenar" not in html


def test_ca4_enlaces() -> None:
    """CA4. Enlaza con el mapa en Cuida (`../?modo=cuida`), con `contacto/`, con `metodologia/` y
    con las fuentes de la historia o la protección cuando proceda. «¿Has pasado por aquí?
    Cuéntanos cómo está» lleva a `contacto/` mientras los avisos estén apagados."""
    html = _html("cuidar/index.html")
    for destino in (
        "../?modo=cuida",
        "../contacto/",
        "../metodologia/",
        "../divulgacion/como-se-protegen.html",
        "../divulgacion/historia.html",
    ):
        assert f'href="{destino}"' in html, destino
    assert '<a href="../contacto/">¿Has pasado por aquí? Cuéntanos cómo está</a>' in html
    assert "AVISOS_ABIERTOS = false" in _html("config.js")


def test_ca5_menu_y_tarjeta_del_visor() -> None:
    """CA5. El menú de todas las páginas y del visor incluye «Cuidar» justo después de
    «Divulgación», y la tarjeta de Cuida del visor lleva un enlace «Cómo cuidar los caminos» a
    `cuidar/`."""
    rotulos = [t for _, t in pg.SECCIONES]
    assert rotulos[rotulos.index("Divulgación") + 1] == "Cuidar"
    assert pg.problemas_navegacion(SITE) == []
    config = _html("config.js")
    assert 'comoCuidar: "Cómo cuidar los caminos"' in config
    assert 'comoCuidarRuta: "cuidar/"' in config
    vista = _html("vista.js")
    assert 'como.setAttribute("href", t.comoCuidarRuta)' in vista
    assert "seccion.replaceChildren(titulo, frase, como," in vista


def test_ca6_colabora_enlaza_a_cuidar() -> None:
    """CA6. `colabora/` deja de explicar «Comprueba un tramo» y «Envía un aviso» (incluido
    «Próximamente») y enlaza a `/cuidar/`; conserva casos documentados, ayuda a revisar, código
    y datos, asociaciones y sostenimiento."""
    html = _html("colabora/index.html")
    for fuera in ("Comprueba un tramo", "Envía un aviso", "Próximamente"):
        assert fuera not in html, fuera
    assert 'href="../cuidar/">Cuidar los caminos</a>' in html
    for queda in (
        "Aporta casos documentados",
        "Ayuda a revisar",
        "Código y datos",
        "Asociaciones y ayuntamientos",
        "Cómo se sostiene",
    ):
        assert queda in html, queda


def test_ca7_como_leer_sin_duplicados() -> None:
    """CA7. `como-leer-el-mapa.html` conserva leyenda, «lo que ves al abrirlo» y «lo que el mapa
    no dice», y sustituye los apartados trasladados por un enlace a `/cuidar/`. No quedan textos
    duplicados entre las dos."""
    html = _html("divulgacion/como-leer-el-mapa.html")
    for queda in ("Lo que ves al abrirlo", "El estado de los caminos", "Lo que el mapa no dice"):
        assert f"<h2>{queda}</h2>" in html
    for fuera in ("La confianza", "La revisión humana", "A quién avisar", "verificarlo"):
        assert fuera not in html.split("<main", 1)[1].split("</main>")[0], fuera
    assert 'href="../cuidar/"' in html

    def bloques(ruta: str) -> set[str]:
        articulo = _html(ruta).split("<article", 1)[1].split("</article>")[0]
        trozos = re.findall(r"<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>", articulo, re.S)
        limpios = (re.sub(r"<[^>]+>", "", t) for t in trozos)
        return {f for t in limpios for f in re.split(r"(?<=\.)\s+", t) if len(f) > 30}

    assert not bloques("cuidar/index.html") & bloques("divulgacion/como-leer-el-mapa.html")


def test_ca8_lenguaje_y_marcas() -> None:
    """CA8. Sin «indicio», «corte», «cerrado», «denuncia» ni «sospecha» en el texto visible;
    ningún texto afirma ilegalidad; sin nombres de personas ni referencias catastrales. Marcas
    renovadas."""
    texto = _texto(CUIDAR)
    assert not VETADO.search(texto), VETADO.findall(texto)
    assert not banned_words_in(texto)
    assert not CADASTRAL_REFERENCE_RE.search(texto)
    assert pg.problemas_validacion(SITE, CURATED / "paginas" / "validaciones.json") == []
    assert (
        dv.problemas_validacion(SITE / "divulgacion", CURATED / "divulgacion" / "validaciones.json")
        == []
    )
    assert de.problemas_validacion(SITE, CURATED / "descubribilidad" / "validaciones.json") == []
