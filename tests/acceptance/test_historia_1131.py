"""Historia #1131: «Conoce», portada de contenido y la historia dentro del relato de la red.

Sin red ni navegador: lee `site/` con los comprobadores de `tests/site/`.
"""

from __future__ import annotations

import json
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
CONOCE = SITE / "conoce"
CURATED = RAIZ / "curated"
MARCAS = CURATED / "divulgacion" / "validaciones.json"
VETADO = re.compile(r"\b(indicios?|corte|cerrad[oa]s?|denunci\w*|sospech\w*|candidatos?)\b", re.I)


def _leer(relativa: str) -> str:
    return (SITE / relativa).read_text(encoding="utf-8")


def _visible(relativa: str, bloque: str = "article") -> str:
    html = _leer(relativa).split(f"<{bloque}", 1)[1].split(f"</{bloque}>")[0]
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def test_ca1_paginas_nuevas_y_redirecciones_fuera_del_sitemap() -> None:
    """CA1. Existen `/conoce/` y sus tres páginas; cada URL antigua es una redirección estática
    (incluida la portada y «Cómo leer el mapa», que va a `/cuidar/`) y no va en el sitemap."""
    for nombre in ("index", *dv.PAGINAS):
        assert (CONOCE / f"{nombre}.html").is_file(), nombre
    assert dv.REDIRECCIONES["como-leer-el-mapa"] == "../cuidar/"
    assert dv.REDIRECCIONES["index"] == "../conoce/"
    assert dv.problemas_redirecciones(SITE / "divulgacion", SITE) == []
    for slug, destino in dv.REDIRECCIONES.items():
        html = _leer(f"divulgacion/{slug}.html")
        assert f'<meta http-equiv="refresh" content="0; url={destino}">' in html
        assert f'<a href="{destino}">' in html and '<link rel="canonical"' in html
    assert "/divulgacion/" not in _leer("sitemap.xml")
    assert de.problemas_cobertura_sitemap(SITE) == []


def test_ca2_portada_con_cuatro_tarjetas_e_imagenes_con_procedencia() -> None:
    """CA2. Cuatro tarjetas (red, una vía, qué es, cómo se protege), cada una con entradilla e
    imagen local propia con `alt`, atribución visible y `.procedencia.json`."""
    assert [h for h, _ in dv.TARJETAS] == [
        "../?relato=red",
        "../vias/",
        "que-es-una-via-pecuaria.html",
        "como-se-protegen.html",
    ]
    assert dv.problemas_navegacion(CONOCE) == []
    assert dv.problemas_imagenes(CONOCE) == []
    html = _leer("conoce/index.html")
    tarjetas = html.split('<li class="pc-portada__tarjeta">')[1:]
    assert len(tarjetas) == 4
    for tarjeta in tarjetas:
        assert re.search(r"<p>[^<]{20,}</p>", tarjeta)
        assert re.search(r'<img src="img/[^"]+\.webp" alt="[^"]{20,}"', tarjeta)
    procedencias = sorted((CONOCE / "img").glob("*.procedencia.json"))
    assert len(procedencias) == 4
    for ruta in procedencias:
        meta = json.loads(ruta.read_text(encoding="utf-8"))
        assert meta["url"].startswith("https://www.ign.es/")
        assert meta["atribucion"].startswith("Obra derivada de ")
        assert "CC BY 4.0" in meta["licencia"]
        assert meta["atribucion"] in (RAIZ / "NOTICE").read_text(encoding="utf-8")


def test_ca3_fuentes_de_la_historia_y_enlace_desde_el_panel_de_la_red() -> None:
    """CA3. `historia.html` se titula «Fuentes de la historia», conserva las citas y el panel «La
    historia de la red» del visor enlaza a ella."""
    pagina = dv.leer_pagina(CONOCE / "historia.html")
    assert pagina.h1 == ("Fuentes de la historia",)
    assert pagina.titulo.startswith("Fuentes de la historia")
    html = _leer("conoce/historia.html")
    for cita in ("BOE-A-1995-7241", "BOE-A-1836-2064", "BOE-A-1945-503", "BOE-A-1975-18987"):
        assert cita in html, cita
    assert 'ruta: "conoce/historia.html"' in _leer("config.js")
    assert "enlaceFuentes" in _leer("controlador.js") and "enlaceFuentes" in _leer("vista.js")


def test_ca4_como_se_protegen_en_media_pagina() -> None:
    """CA4. Visible: competente en general y recuadro madrileño; las citas literales largas y la
    policía local van solo dentro de `<details>`."""
    html = _leer("conoce/como-se-protegen.html")
    articulo = html.split("<article", 1)[1].split("</article>")[0]
    visible = re.sub(r"<details.*?</details>", "", articulo, flags=re.S)
    assert "Quién es competente" in visible
    assert '<h3 id="en-madrid">En la Comunidad de Madrid</h3>' in visible
    assert "Policía" not in visible and "policía" not in visible
    assert "Policía Local" in articulo
    largas = [c for c in re.findall(r"«([^»]+)»", visible) if len(c) > 60]
    assert not largas
    palabras = len(re.sub(r"<[^>]+>", " ", visible).split())
    assert palabras < 320, palabras


def test_ca5_que_es_sin_bloque_madrileno_en_el_cuerpo() -> None:
    """CA5. Lo madrileño de «Qué es una vía pecuaria» va en recuadro."""
    html = _leer("conoce/que-es-una-via-pecuaria.html")
    articulo = html.split("<article", 1)[1].split("</article>")[0]
    cuerpo = re.sub(r"<aside.*?</aside>", "", articulo, flags=re.S)
    assert "Madrid" not in cuerpo
    assert "en Madrid lo recoge también la Ley 8/1998, art. 3" in articulo


def test_ca6_ayuda_de_la_leyenda_en_el_visor() -> None:
    """CA6. La leyenda del visor lleva una ayuda plegada con las capas y «lo que el mapa no
    dice»."""
    html = _leer("index.html")
    assert html.index('id="leyenda"') < html.index('id="ayuda-mapa"')
    ayuda = html.split('id="ayuda-mapa"', 1)[1].split("</details>")[0]
    assert "Cómo leer el mapa</summary>" in ayuda
    texto = " ".join(re.sub(r"<[^>]+>", " ", ayuda).split())
    for trozo in (
        "Vías pecuarias",
        "Camino actual",
        "Estado de los caminos",
        "no indica que sea público",
        "la geometría es aproximada",
        "No da nombres de personas ni dice de quién es cada terreno",
    ):
        assert trozo in texto, trozo
    assert not VETADO.search(texto)


def test_ca7_menu_conoce_y_enlaces_sin_romper() -> None:
    """CA7. El menú dice «Conoce» en todas las páginas y en el visor; sitemap, `llms.txt`,
    enlaces internos y marcas quedan al día."""
    assert pg.problemas_navegacion(SITE) == []
    assert ("conoce/", "Conoce") in pg.SECCIONES
    for ruta in pg.paginas_de_texto(SITE):
        assert "divulgacion/" not in ruta.read_text(encoding="utf-8").replace(
            "conoce/", ""
        ), ruta.name
        assert dv.problemas_recursos_pagina(ruta, ruta.name, SITE) == []
    for nombre in ("llms.txt", "sitemap.xml", "index.html"):
        assert "divulgacion/" not in _leer(nombre), nombre
    assert "https://pasocomun.org/conoce/" in _leer("llms.txt")
    assert pg.problemas_validacion(SITE, CURATED / "paginas" / "validaciones.json") == []
    assert de.problemas_validacion(SITE, CURATED / "descubribilidad" / "validaciones.json") == []


def test_ca8_lenguaje_y_marcas() -> None:
    """CA8. Sin vocabulario vetado, sin referencias catastrales y marcas renovadas."""
    assert dv.problemas_validacion(CONOCE, MARCAS) == []
    assert pg.problemas_lenguaje(SITE) == []
    assert de.problemas_lenguaje(SITE) == []
    for nombre in ("index", *dv.PAGINAS):
        texto = _visible(f"conoce/{nombre}.html")
        assert not VETADO.search(texto), nombre
        assert not banned_words_in(texto), nombre
        assert not CADASTRAL_REFERENCE_RE.search(texto), nombre
    assert set(dv.leer_marcas(MARCAS)) == {"conoce", *dv.PAGINAS}
