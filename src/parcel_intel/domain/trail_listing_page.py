"""Páginas estáticas de «Las vías» (historia #1132, ADR 0182): textos fijos y plantilla.

`render_trail_listing_pages` es puro y determinista: mismos datos, mismos bytes. Todo dato entra
escapado con `html.escape`. Las páginas siguen el régimen de las páginas de texto (ADR 0106 y
0108): CSP fija, sin scripts ni estilos en línea, rutas relativas, y la cabecera, la navegación y
el pie comunes, copiados de las páginas de Divulgación (con «Divulgación» marcada).

La huella de la marca (`compute_text_hash`) cubre solo los textos fijos de `TEXTS`, no la
cabecera ni el pie comunes ni los datos: publicar datos nuevos no invalida la marca; cambiar un
texto fijo, sí. La huella vigente va en `TRAIL_LISTING_TEXT_VALIDATION_HASH` y en la clave `vias`
de `curated/paginas/validaciones.json`; un test exige que coincidan.
"""

import hashlib
from collections.abc import Mapping
from html import escape
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.trail_listing import (
    FEATURED_TRAIL_IDS,
    ListedTrail,
    MunicipalityListing,
    TrailListing,
)

PAGE_SLUG: Final = "vias"
SITE_URL: Final = "https://pasocomun.org/"
CSP: Final = (
    "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "base-uri 'none'; form-action 'none'"
)

TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "indice.titulo": "Las vías · Divulgación · Paso Común",
        "indice.descripcion": (
            "Conoce las vías pecuarias de cada municipio, una a una: su nombre, su tipo y su "
            "longitud. Ábrelas en el mapa para recorrerlas; algunas cuentan su historia."
        ),
        "indice.h1": "Las vías",
        "indice.entradilla": (
            "Las vías pecuarias de cada municipio, una a una. Elige un municipio para ver sus "
            "vías y abre cada una en el mapa para conocerla y recorrerla."
        ),
        "indice.destacadas": "Dos vías con su historia",
        "indice.red.antes": "Además, el mapa cuenta",
        "indice.red.enlace": "La historia de la red",
        "indice.red.despues": ", con sus fuentes.",
        "indice.municipios": "Elige un municipio",
        "indice.anterior.rotulo": "Anterior:",
        "indice.anterior.titulo": "Cómo leer el mapa",
        "indice.pasos": "Páginas de divulgación",
        "destacada.vp-2804303": (
            "Una vereda con un antecedente de 1913: el acuerdo de designar una comisión para "
            "deslindarla, que recoge el Boletín Oficial de la Provincia. Su historia cuenta qué "
            "dice ese documento y qué no se ha localizado."
        ),
        "destacada.vp-2801301": (
            "Un cordel con dos nombres en la cartografía oficial. Su historia cuenta que la ley "
            "reconoce «galiana» como nombre de costumbre y qué actos de la vía constan en las "
            "fuentes."
        ),
        "destacada.enlace": "Abrir su ficha en el mapa",
        "municipio.titulo": "Las vías de {municipio} · Divulgación · Paso Común",
        "municipio.descripcion": (
            "Conoce las vías pecuarias de {municipio} ({recuento}), una a una, y ábrelas en el "
            "mapa para recorrerlas."
        ),
        "municipio.h1": "Las vías de {municipio}",
        "municipio.entradilla": (
            "Vías pecuarias que pasan por {municipio}: {recuento}. Abre cada una en el mapa "
            "para conocerla y recorrerla."
        ),
        "municipio.volver": "Todas las vías, por municipio",
        "municipio.lista": "Vías de {municipio}, por orden alfabético",
        "recuento.una": "1 vía",
        "recuento.varias": "{n} vías",
        "via.datos": "{tipo} · {municipios} · {km} km",
        "via.relato": "Tiene historia",
        "lista.h2": "Qué dice esta lista",
        "lista.km": (
            "Los kilómetros son la longitud del trazado en la cartografía oficial de vías "
            "pecuarias, que es informativa: no son una medida de deslinde."
        ),
        "lista.ficha": (
            "El estado jurídico y la anchura de cada vía están en su ficha del mapa, con sus "
            "fuentes. Las vías marcadas con «Tiene historia» cuentan además su historia en la "
            "ficha."
        ),
        "lista.aviso": (
            "Que una vía figure en la cartografía no dice por sí solo cuál es su estado hoy. "
            "Paso Común señala pistas por comprobar, nunca dictámenes, y no afirma pérdidas ni "
            "responsabilidades. Esta página no sustituye la consulta a la administración "
            "competente."
        ),
        "recuadro.h3": "En la Comunidad de Madrid",
        "recuadro.texto": (
            "Las vías, sus nombres, su tipo y su longitud salen de la capa de vías pecuarias de "
            "la IDEM de la Comunidad de Madrid (cartografía informativa, no deslinde; licencia "
            "CC BY 4.0 Comunidad de Madrid)."
        ),
        "y": " y ",
        "coma": ", ",
    }
)

TRAIL_LISTING_TEXT_VALIDATION_HASH: Final = (
    "82c448de28bb9f7a7207dd3f3630c8bd268e110dc8158add809a821ba75aa9ff"
)
"""Huella vigente de `TEXTS`: la de la clave `vias` de `curated/paginas/validaciones.json`."""


def text_fingerprint() -> str:
    """Texto canónico de todo lo que el fundador valida: los textos fijos, por clave."""
    return "\n".join(f"{key}|{TEXTS[key]}" for key in sorted(TEXTS))


def compute_text_hash() -> str:
    return hashlib.sha256(text_fingerprint().encode("utf-8")).hexdigest()


# --- Cabecera, navegación y pie comunes (copiados de site/divulgacion/*.html) -----------------

_SECTIONS: Final = (
    ("", "Mapa"),
    ("divulgacion/", "Divulgación"),
    ("cuidar/", "Cuidar"),
    ("metodologia/", "Cómo funciona"),
    ("colabora/", "Colabora"),
    ("quienes-somos/", "Quiénes somos"),
    ("contacto/", "Contacto"),
)
_CURRENT: Final = "divulgacion/"

_MENU_ICONS: Final = (
    '<svg class="pc-menu__icono-abrir" aria-hidden="true" viewBox="0 0 24 24">'
    '<line x1="4" y1="7" x2="20" y2="7"/><line x1="4" y1="12" x2="20" y2="12"/>'
    '<line x1="4" y1="17" x2="20" y2="17"/></svg>'
    '<svg class="pc-menu__icono-cerrar" aria-hidden="true" viewBox="0 0 24 24">'
    '<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/></svg>'
)


def _nav_items(prefix: str, link_class: str | None, mark_current: bool) -> str:
    lines = []
    for path, label in _SECTIONS:
        klass = f' class="{link_class}"' if link_class else ""
        current = ' aria-current="true"' if mark_current and path == _CURRENT else ""
        lines.append(f'        <li><a{klass} href="{prefix}{path}"{current}>{label}</a></li>\n')
    return "".join(lines)


def _header(prefix: str) -> str:
    return (
        '<a class="pc-saltar" href="#contenido">Saltar al contenido</a>\n'
        '<header class="pc-sitio-cabecera">\n'
        '  <div class="pc-sitio-cabecera__interior">\n'
        f'    <a class="pc-sitio-cabecera__marca" href="{prefix}"><picture>\n'
        f'      <source srcset="{prefix}img/logo/paso-comun-horizontal-oscuro.svg" '
        'media="(prefers-color-scheme: dark)">\n'
        f'      <img src="{prefix}img/logo/paso-comun-horizontal.svg" '
        'alt="Paso Común · ir al mapa">\n'
        "    </picture></a>\n"
        '    <nav class="pc-sitio-nav" aria-label="Secciones del sitio">\n'
        '      <ul class="pc-sitio-nav__lista">\n'
        f"{_nav_items(prefix, 'pc-sitio-nav__enlace', True)}"
        "      </ul>\n"
        "    </nav>\n"
        '    <details class="pc-menu">\n'
        f'      <summary class="pc-menu__boton">{_MENU_ICONS}Menú</summary>\n'
        '      <nav aria-label="Secciones del sitio">\n'
        '      <ul class="pc-menu__lista">\n'
        f"{_nav_items(prefix, 'pc-menu__enlace', True)}"
        "      </ul>\n"
        "      </nav>\n"
        "    </details>\n"
        "  </div>\n"
        "</header>\n"
    )


def _footer(prefix: str) -> str:
    return (
        '<footer class="pc-sitio-pie">\n'
        '  <div class="pc-sitio-pie__interior">\n'
        "    <p><strong>Paso Común</strong> · Asociación Paso Común (en constitución)</p>\n"
        "    <p>Herramienta abierta y sin ánimo de lucro para conocer, recorrer y cuidar lo "
        "público. Lo que marca está por comprobar, no es un dictamen.</p>\n"
        '    <nav aria-label="Pie">\n'
        '      <ul class="pc-sitio-pie__enlaces">\n'
        f"{_nav_items(prefix, None, False)}"
        "      </ul>\n"
        "    </nav>\n"
        '    <p><a href="mailto:contacto@pasocomun.org">contacto@pasocomun.org</a> · '
        '<a href="https://github.com/murcialito/paso-comun">Código y datos en GitHub</a></p>\n'
        '    <p>Datos con licencia <a href="https://creativecommons.org/licenses/by/4.0/deed.es">'
        "CC BY 4.0</a> (la atribución de cada capa se muestra junto al mapa) · Código con "
        "licencia Apache 2.0</p>\n"
        "  </div>\n"
        "</footer>\n"
    )


def _head(prefix: str, title: str, description: str, canonical: str) -> str:
    return (
        "<!doctype html>\n"
        '<html lang="es">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        f"<title>{escape(title)}</title>\n"
        f'<meta name="description" content="{escape(description)}">\n'
        f'<link rel="canonical" href="{escape(canonical)}">\n'
        '<meta name="referrer" content="no-referrer">\n'
        f'<link rel="icon" type="image/svg+xml" href="{prefix}favicon.svg">\n'
        f'<link rel="stylesheet" href="{prefix}css/tokens.css">\n'
        f'<link rel="stylesheet" href="{prefix}css/paginas.css">\n'
        f'<link rel="stylesheet" href="{prefix}divulgacion/divulgacion.css">\n'
        "</head>\n"
        '<body class="pc-sitio pc-divulgacion">\n'
    )


# --- Piezas con datos -------------------------------------------------------------------------


def count_text(n: int) -> str:
    return TEXTS["recuento.una"] if n == 1 else TEXTS["recuento.varias"].format(n=n)


def join_names(names: tuple[str, ...]) -> str:
    """«A», «A y B», «A, B y C»."""
    if len(names) <= 1:
        return "".join(names)
    return TEXTS["coma"].join(names[:-1]) + TEXTS["y"] + names[-1]


def _map_link(prefix: str, trail: ListedTrail) -> str:
    return f"{prefix}?municipio={trail.link_municipality}&tramo={trail.link_piece_id}"


def _trail_data(trail: ListedTrail) -> str:
    return TEXTS["via.datos"].format(
        tipo=trail.kind, municipios=join_names(trail.municipality_names), km=trail.km_text
    )


def _trail_item(trail: ListedTrail) -> str:
    relato = (
        f' <strong class="pc-estado">{escape(TEXTS["via.relato"])}</strong>'
        if trail.has_relato
        else ""
    )
    return (
        "<li>"
        f'<a href="{escape(_map_link("../../", trail))}">{escape(trail.name)}</a>{relato}'
        f'<span class="pc-vias__datos">{escape(_trail_data(trail))}</span>'
        "</li>\n"
    )


def _featured_card(trail: ListedTrail) -> str:
    return (
        '<li><div class="pc-tarjeta">\n'
        f"<h3>{escape(trail.name)}</h3>\n"
        f'<p class="pc-vias__datos">{escape(_trail_data(trail))}</p>\n'
        f"<p>{escape(TEXTS['destacada.' + trail.trail_id])}</p>\n"
        f'<p><a href="{escape(_map_link("../", trail))}">'
        f"{escape(TEXTS['destacada.enlace'])}</a></p>\n"
        "</div></li>\n"
    )


def _about_list() -> str:
    return (
        f'<h2 id="que-dice">{escape(TEXTS["lista.h2"])}</h2>\n'
        f"<p>{escape(TEXTS['lista.km'])}</p>\n"
        f"<p>{escape(TEXTS['lista.ficha'])}</p>\n"
        f"<p>{escape(TEXTS['lista.aviso'])}</p>\n"
        '<aside class="pc-recuadro" aria-labelledby="en-madrid">\n'
        f'<h3 id="en-madrid">{escape(TEXTS["recuadro.h3"])}</h3>\n'
        f"<p>{escape(TEXTS['recuadro.texto'])}</p>\n"
        "</aside>\n"
    )


def _page(prefix: str, title: str, description: str, canonical: str, article: str) -> str:
    return (
        _head(prefix, title, description, canonical)
        + _header(prefix)
        + '<main id="contenido" class="pc-pagina">\n'
        + f'<article data-pc-pagina="{PAGE_SLUG}" data-pc-estado="contenido">\n'
        + article
        + "</article>\n"
        + "</main>\n"
        + (_steps() if prefix == "../" else "")
        + _footer(prefix)
        + "</body>\n"
        + "</html>\n"
    )


def _steps() -> str:
    return (
        f'<nav class="pc-divulgacion__pasos" aria-label="{escape(TEXTS["indice.pasos"])}">\n'
        '  <a class="pc-divulgacion__paso" rel="prev" href="../divulgacion/como-leer-el-mapa.html">'
        f'<span class="pc-divulgacion__paso-rotulo">{escape(TEXTS["indice.anterior.rotulo"])}'
        f"</span> {escape(TEXTS['indice.anterior.titulo'])}</a>\n"
        "</nav>\n"
    )


def _index_page(listing: TrailListing) -> str:
    featured = "".join(_featured_card(t) for t in listing.featured)
    municipalities = "".join(
        f'<li><a href="{m.ine}/">{escape(m.name)}</a> · {escape(count_text(len(m.trails)))}</li>\n'
        for m in listing.municipalities
    )
    article = (
        f"<h1>{escape(TEXTS['indice.h1'])}</h1>\n"
        f'<p class="pc-pagina__entradilla">{escape(TEXTS["indice.entradilla"])}</p>\n'
        f'<h2 id="con-historia">{escape(TEXTS["indice.destacadas"])}</h2>\n'
        f'<ul class="pc-tarjetas">\n{featured}</ul>\n'
        f"<p>{escape(TEXTS['indice.red.antes'])} "
        f'<a href="../?relato=red">{escape(TEXTS["indice.red.enlace"])}</a>'
        f"{escape(TEXTS['indice.red.despues'])}</p>\n"
        f'<h2 id="municipios">{escape(TEXTS["indice.municipios"])}</h2>\n'
        f'<ul class="pc-vias">\n{municipalities}</ul>\n' + _about_list()
    )
    return _page(
        "../",
        TEXTS["indice.titulo"],
        TEXTS["indice.descripcion"],
        f"{SITE_URL}{PAGE_SLUG}/",
        article,
    )


def _municipality_page(municipality: MunicipalityListing) -> str:
    name = municipality.name
    count = count_text(len(municipality.trails))
    items = "".join(_trail_item(t) for t in municipality.trails)
    article = (
        f"<h1>{escape(TEXTS['municipio.h1'].format(municipio=name))}</h1>\n"
        '<p class="pc-pagina__entradilla">'
        f"{escape(TEXTS['municipio.entradilla'].format(municipio=name, recuento=count))}</p>\n"
        f'<p><a href="../">{escape(TEXTS["municipio.volver"])}</a></p>\n'
        f'<ul class="pc-vias" aria-label="'
        f'{escape(TEXTS["municipio.lista"].format(municipio=name))}">\n'
        f"{items}</ul>\n" + _about_list()
    )
    return _page(
        "../../",
        TEXTS["municipio.titulo"].format(municipio=name),
        TEXTS["municipio.descripcion"].format(municipio=name, recuento=count),
        f"{SITE_URL}{PAGE_SLUG}/{municipality.ine}/",
        article,
    )


def render_trail_listing_pages(listing: TrailListing) -> Mapping[str, str]:
    """`{"index.html": …, "<ine>/index.html": …}`, en orden de municipios."""
    missing = [i for i in FEATURED_TRAIL_IDS if f"destacada.{i}" not in TEXTS]
    if missing:  # pragma: no cover - lo impide un test del dominio
        raise ValueError("falta la entradilla de una vía destacada")
    pages: dict[str, str] = {"index.html": _index_page(listing)}
    for municipality in listing.municipalities:
        pages[f"{municipality.ine}/index.html"] = _municipality_page(municipality)
    return MappingProxyType(pages)
