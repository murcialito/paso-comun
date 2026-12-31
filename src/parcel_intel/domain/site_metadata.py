"""Metadatos del sitio generados desde los datos publicados (historia #1134, ADR 0183).

Render puro y determinista de `sitemap.xml`, `llms.txt` y el bloque de metadatos del `<head>`
de la portada. Los textos fijos viven en `TEXTS`; su huella es la marca de validación, así que
publicar municipios no la caduca. Solo stdlib y dominio.
"""

import hashlib
import html
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE

SITE_URL: Final = "https://pasocomun.org/"
BLOCK_START: Final = (
    "<!-- metadatos: inicio (lo genera publicar-metadatos-sitio; no editar a mano) -->"
)
BLOCK_END: Final = "<!-- metadatos: fin -->"

_MADRID_PREFIX: Final = "28"
_INE: Final = re.compile(r"[0-9]{5}")
_UNFILLED: Final = re.compile(r"\{(cobertura|lista|ambito)\b")
_HEAD_OPEN: Final = re.compile(r"<head[\s>]")


@dataclass(frozen=True)
class CoveredMunicipality:
    ine: str
    name: str


@dataclass(frozen=True)
class SitePage:
    path: str  # relativa a site/, POSIX
    noindex: bool


@dataclass(frozen=True)
class SiteMetadataInput:
    municipalities: tuple[CoveredMunicipality, ...]
    pages: tuple[SitePage, ...]
    index_html: str


@dataclass(frozen=True)
class Coverage:
    count: str  # «diez municipios»
    names: tuple[str, ...]  # en orden alfabético
    listing: str  # «A, B y C»
    scope: str  # «, todos en la Comunidad de Madrid» o cadena vacía


class InvalidSiteMetadataError(Exception):
    def __init__(self, location: str, detail: str) -> None:
        super().__init__(f"{location}: {detail}")
        self.location = location
        self.detail = detail


TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "llms_titulo": "# Paso Común",
        "llms_resumen": (
            "> Para conocer, recorrer y cuidar las vías pecuarias y los caminos. Mapa abierto y "
            "sin ánimo de lucro: reconstruye qué trazados deberían ser públicos a partir de "
            "fuentes oficiales y marca los tramos por comprobar, donde las fuentes no coinciden "
            "o donde el trazado parece haberse perdido. Lo que marca está por comprobar, nunca "
            "ilegalidades ni dictámenes, y no nombra a personas ni sociedades."
        ),
        "llms_cobertura": (
            "Cobertura: hoy hay datos de {cobertura} ({lista}){ambito}. Ninguna otra zona está "
            "cubierta todavía."
        ),
        "llms_evidencia": (
            "Cada tramo por comprobar lleva su confianza y la evidencia en que se apoya, y debe "
            "contrastarse con la administración competente. Nada del sitio es un deslinde ni una "
            "resolución oficial. Los datos derivados que se publican tienen licencia CC BY 4.0; "
            "el código tiene licencia Apache 2.0. Cada capa se publica con su fuente, su fecha "
            "de descarga y su licencia."
        ),
        "llms_fuentes": (
            "Fuentes públicas, con la licencia que consta en el fichero NOTICE del repositorio: "
            "IGN/CNIG (ortofotos del PNOA, mapas base, red de transporte, límites municipales, "
            "hidrografía, nomenclátor y cartografía histórica), CC BY 4.0; Comunidad de Madrid "
            "(vías pecuarias, montes de utilidad pública, planeamiento y vuelos históricos de "
            "IDEM), CC BY 4.0; Agencia Estatal Boletín Oficial del Estado (texto de la "
            "legislación citada), con sus condiciones de reutilización; Dirección General del "
            "Catastro, solo como contraparte de la comparación y con su licencia INSPIRE v1.0, "
            "sin publicar su geometría ni sus atributos."
        ),
        "llms_seccion_sitio": "\n".join(
            (
                "## Qué es y cómo se lee",
                "",
                "- [Mapa](https://pasocomun.org/): el visor con las vías pecuarias y los caminos "
                "actuales, y los tramos por comprobar si se encienden.",
                "- [Conoce](https://pasocomun.org/conoce/): historias e imágenes de las vías "
                "pecuarias, qué son, las fuentes de su historia y cómo se protegen.",
                "- [Las vías](https://pasocomun.org/vias/): las vías pecuarias de cada "
                "municipio, una a una, con su enlace al mapa.",
                "- [Cuidar los caminos](https://pasocomun.org/cuidar/): cómo mirar un tramo por "
                "comprobar, contarlo y a quién avisar.",
                "- [Cómo funciona](https://pasocomun.org/metodologia/): fuentes, método, "
                "licencias y límites de los tramos por comprobar.",
            )
        ),
        "llms_seccion_proyecto": "\n".join(
            (
                "## Proyecto",
                "",
                "- [Quiénes somos](https://pasocomun.org/quienes-somos/): el proyecto y su "
                "organización.",
                "- [Colabora](https://pasocomun.org/colabora/): formas de ayudar.",
                "- [Contacto](https://pasocomun.org/contacto/): cómo escribir al proyecto.",
            )
        ),
        "llms_seccion_codigo": "\n".join(
            (
                "## Código y datos",
                "",
                "- [Repositorio en GitHub](https://github.com/murcialito/paso-comun): código, "
                "licencias y NOTICE con las atribuciones.",
                "- [Índice de datos publicados](https://pasocomun.org/datos/indice.json): "
                "municipios y capas disponibles, en JSON.",
            )
        ),
        "meta_descripcion": (
            "Paso Común: conoce, recorre y cuida las vías pecuarias y los caminos. Hoy hay "
            "datos de {cobertura}. Lo que está por comprobar no es un dictamen."
        ),
        "web_nombre": "Paso Común",
        "web_descripcion": (
            "Para conocer, recorrer y cuidar las vías pecuarias y los caminos. Mapa abierto y "
            "sin ánimo de lucro. Hoy hay datos de {cobertura}. Lo que está por comprobar no es "
            "un dictamen."
        ),
        "dataset_nombre": "Paso Común: vías pecuarias y caminos para conocer, recorrer y cuidar",
        "dataset_descripcion": (
            "Trazados de vías pecuarias y caminos actuales para conocerlos, recorrerlos y "
            "cuidarlos, con sus tramos por comprobar. Hoy hay datos de {cobertura}. Cada tramo "
            "por comprobar lleva su confianza y su evidencia; no es un dictamen."
        ),
        "dataset_keywords": (
            "vías pecuarias, caminos públicos, cañadas, datos abiertos, cartografía histórica"
        ),
        "ambito_madrid_uno": ", en la Comunidad de Madrid",
        "ambito_madrid_varios": ", todos en la Comunidad de Madrid",
    }
)

# Marca de validación de los textos fijos (ADR 0183); la misma que la de
# `curated/descubribilidad/validaciones.json`, clave `metadatos`.
SITE_METADATA_TEXT_VALIDATION_HASH: Final[str] = (
    "c46d5338034ae31bed71e3e6e2103516c22cdd6a959fe4cdb6e5d085255aed07"
)


def compute_text_hash() -> str:
    canonical = {
        key: " ".join(unicodedata.normalize("NFC", value).split()) for key, value in TEXTS.items()
    }
    payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_UNITS: Final = (
    "",
    "un",
    "dos",
    "tres",
    "cuatro",
    "cinco",
    "seis",
    "siete",
    "ocho",
    "nueve",
    "diez",
    "once",
    "doce",
    "trece",
    "catorce",
    "quince",
    "dieciséis",
    "diecisiete",
    "dieciocho",
    "diecinueve",
    "veinte",
    "veintiún",
    "veintidós",
    "veintitrés",
    "veinticuatro",
    "veinticinco",
    "veintiséis",
    "veintisiete",
    "veintiocho",
    "veintinueve",
)
_TENS: Final = {
    3: "treinta",
    4: "cuarenta",
    5: "cincuenta",
    6: "sesenta",
    7: "setenta",
    8: "ochenta",
    9: "noventa",
}


def _cardinal(n: int) -> str:
    """Forma apocopada ante masculino hasta 99; desde 100, la cifra."""
    if n >= 100:
        return str(n)
    if n < len(_UNITS):
        return _UNITS[n]
    tens, unit = divmod(n, 10)
    return _TENS[tens] + (f" y {_UNITS[unit]}" if unit else "")


def _sort_key(name: str) -> str:
    decomposed = unicodedata.normalize("NFD", name)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def build_coverage(municipalities: Sequence[CoveredMunicipality]) -> Coverage:
    if not municipalities:
        raise InvalidSiteMetadataError("indice.json", "no hay municipios")
    ines: set[str] = set()
    names: set[str] = set()
    for item in municipalities:
        if not _INE.fullmatch(item.ine):
            raise InvalidSiteMetadataError("indice.json", "un INE no es de 5 cifras")
        if not item.name.strip():
            raise InvalidSiteMetadataError("indice.json", "un municipio no tiene nombre")
        if item.ine in ines or _sort_key(item.name) in names:
            raise InvalidSiteMetadataError("indice.json", "hay un municipio repetido")
        if banned_words_in(item.name):
            raise InvalidSiteMetadataError("indice.json", "un nombre lleva una palabra vetada")
        if CADASTRAL_REFERENCE_RE.search(item.name):
            raise InvalidSiteMetadataError(
                "indice.json", "un nombre tiene forma de referencia catastral"
            )
        ines.add(item.ine)
        names.add(_sort_key(item.name))
    ordered = tuple(
        item.name for item in sorted(municipalities, key=lambda m: (_sort_key(m.name), m.ine))
    )
    total = len(ordered)
    listing = ordered[0] if total == 1 else f"{', '.join(ordered[:-1])} y {ordered[-1]}"
    scope = ""
    if all(item.ine.startswith(_MADRID_PREFIX) for item in municipalities):
        scope = TEXTS["ambito_madrid_uno" if total == 1 else "ambito_madrid_varios"]
    noun = "municipio" if total == 1 else "municipios"
    return Coverage(f"{_cardinal(total)} {noun}", ordered, listing, scope)


def _fill(key: str, coverage: Coverage) -> str:
    return (
        TEXTS[key]
        .replace("{cobertura}", coverage.count)
        .replace("{lista}", coverage.listing)
        .replace("{ambito}", coverage.scope)
    )


def render_llms_txt(coverage: Coverage) -> str:
    keys = (
        "llms_titulo",
        "llms_resumen",
        "llms_cobertura",
        "llms_evidencia",
        "llms_fuentes",
        "llms_seccion_sitio",
        "llms_seccion_proyecto",
        "llms_seccion_codigo",
    )
    return "\n\n".join(_fill(key, coverage) for key in keys) + "\n"


def render_metadata_block(coverage: Coverage) -> str:
    description = html.escape(_fill("meta_descripcion", coverage), quote=True)
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": TEXTS["web_nombre"],
                "url": SITE_URL,
                "inLanguage": "es",
                "description": _fill("web_descripcion", coverage),
            },
            {
                "@type": "Dataset",
                "name": TEXTS["dataset_nombre"],
                "description": _fill("dataset_descripcion", coverage),
                "url": SITE_URL,
                "license": "https://creativecommons.org/licenses/by/4.0/",
                "isAccessibleForFree": True,
                "inLanguage": "es",
                "spatialCoverage": [{"@type": "Place", "name": n} for n in coverage.names],
                "distribution": {
                    "@type": "DataDownload",
                    "contentUrl": f"{SITE_URL}datos/indice.json",
                    "encodingFormat": "application/json",
                },
                "isBasedOn": "https://github.com/murcialito/paso-comun",
                "keywords": TEXTS["dataset_keywords"],
            },
        ],
    }
    # «</» escapado: un nombre nunca cierra el <script>.
    jsonld = json.dumps(graph, ensure_ascii=False, indent=2).replace("</", "<\\/")
    return (
        f'<meta name="description" content="{description}">\n'
        f'<meta property="og:description" content="{description}">\n'
        f'<script type="application/ld+json">\n{jsonld}\n</script>\n'
    )


def splice_metadata_block(index_html: str, block: str) -> str:
    """Sustituye solo lo que hay entre los dos comentarios; el resto no cambia."""
    opening = _HEAD_OPEN.search(index_html)
    closing = index_html.find("</head>")
    start = index_html.find(BLOCK_START)
    end = index_html.find(BLOCK_END)
    if index_html.count(BLOCK_START) != 1 or index_html.count(BLOCK_END) != 1:
        raise InvalidSiteMetadataError("index.html", "el bloque de metadatos falta o está repetido")
    if opening is None or not opening.start() < start < end < closing:
        raise InvalidSiteMetadataError(
            "index.html", "el bloque de metadatos no está dentro de <head>"
        )
    return f"{index_html[: start + len(BLOCK_START)]}\n{block}{index_html[end:]}"


def _page_url(path: str) -> str:
    if path == "index.html" or path.endswith("/index.html"):
        return SITE_URL + path[: -len("index.html")]
    return SITE_URL + path


def render_sitemap(pages: Sequence[SitePage]) -> str:
    listed = sorted(
        (p.path for p in pages if not p.noindex and not p.path.startswith("vendor/")),
        key=lambda path: (path != "index.html", path),
    )
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        *(f"  <url><loc>{html.escape(_page_url(path))}</loc></url>" for path in listed),
        "</urlset>",
    ]
    return "\n".join(lines) + "\n"


def render_site_metadata(data: SiteMetadataInput) -> Mapping[str, str]:
    coverage = build_coverage(data.municipalities)
    llms = render_llms_txt(coverage)
    block = render_metadata_block(coverage)
    if _UNFILLED.search(llms) or _UNFILLED.search(block):
        raise InvalidSiteMetadataError("textos fijos", "queda un marcador sin sustituir")
    return {
        "sitemap.xml": render_sitemap(data.pages),
        "llms.txt": llms,
        "index.html": splice_metadata_block(data.index_html, block),
    }
