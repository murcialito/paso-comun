"""Comprobaciones de descubribilidad del sitio: robots.txt, sitemap.xml, llms.txt, JSON-LD y
`head` de las páginas (historia #685). Solo stdlib y el dominio (palabras vetadas, referencias
catastrales), en la línea de `tests/site/paginas.py`.

`sitemap.xml`, `llms.txt` y el bloque de metadatos de la portada los genera
`publicar-metadatos-sitio` (historia #1134, ADR 0183). La marca del fundador
(`curated/descubribilidad/validaciones.json`, `validaciones_descubribilidad@2`, clave
`metadatos`) es la huella de los textos fijos, no del contenido. Los mensajes nombran el
fichero y el campo, nunca el texto ni el valor de la marca; solo dan la huella calculada cuando
falta la marca o no coincide.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Final

from parcel_intel.adapters.published_layers.site_metadata_files import PublishedSiteFiles
from parcel_intel.application.publish_site_metadata import PublishSiteMetadataUseCase
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.site_metadata import InvalidSiteMetadataError, compute_text_hash
from parcel_intel.ports.site_metadata import SiteMetadataFileError
from tests.site import divulgacion as dv

DOMINIO: Final = "https://pasocomun.org/"
SITEMAP_URL: Final = DOMINIO + "sitemap.xml"
NS_SITEMAP: Final = "http://www.sitemaps.org/schemas/sitemap/0.9"
FORMATO_MARCAS: Final = "validaciones_descubribilidad@2"
CLAVES_MARCAS: Final = ("metadatos",)
LICENCIA_DATOS: Final = "https://creativecommons.org/licenses/by/4.0/"
REPOSITORIO: Final = "https://github.com/murcialito/paso-comun"
CAMPOS_DATASET: Final = frozenset(
    {
        "@type",
        "name",
        "description",
        "url",
        "license",
        "isAccessibleForFree",
        "inLanguage",
        "spatialCoverage",
        "distribution",
        "isBasedOn",
        "keywords",
    }
)
CAMPOS_WEBSITE: Final = frozenset({"@type", "name", "url", "inLanguage", "description"})
# Excepciones acotadas a un fichero y a una frase literal (patrón de #602): el mensaje del
# proyecto lleva la palabra vetada en negativo.
EXCEPCIONES: Final[dict[str, tuple[str, ...]]] = {
    "llms.txt": ("nunca ilegalidades",),
    "jsonld": ("nunca ilegalidades",),
    "index.html": ("nunca ilegalidades",),
}
ENLACE_LLMS: Final = re.compile(r"^- \[([^\]]+)\]\(([^)\s]+)\)(: .+)?$")


def _colapsar(texto: str) -> str:
    return " ".join(unicodedata.normalize("NFC", texto).split())


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


# --- páginas y sitemap -----------------------------------------------------------------------


def paginas_html(raiz_sitio: Path) -> dict[str, str]:
    """Páginas HTML propias del sitio: ruta del sitemap (relativa, `''` para la portada, `/`
    final en las carpetas) -> `loc` absoluto. Excluye `vendor/` y las redirecciones estáticas
    (historia #1132, ADR 0182 §5): no van en el sitemap y su canonical es el del destino."""
    paginas: dict[str, str] = {}
    redirecciones = {f"{dv.CARPETA_REDIRECCIONES}/{slug}.html" for slug in dv.REDIRECCIONES}
    for ruta in sorted(raiz_sitio.rglob("*.html")):
        rel = ruta.relative_to(raiz_sitio)
        if rel.parts[0] == "vendor" or rel.as_posix() in redirecciones:
            continue
        if rel.name == "index.html":
            carpeta = "/".join(rel.parts[:-1])
            clave = carpeta + "/" if carpeta else ""
        else:
            clave = rel.as_posix()
        paginas[clave] = DOMINIO + clave
    return paginas


def problemas_robots(ruta: Path) -> list[str]:
    if not ruta.is_file():
        return ["robots.txt: falta"]
    lineas = [
        linea.strip() for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()
    ]
    problemas: list[str] = []
    agentes = [x.split(":", 1)[1].strip() for x in lineas if x.lower().startswith("user-agent:")]
    if agentes != ["*"]:
        problemas.append("robots.txt: debe haber un único User-agent «*»")
    if any(x.lower().startswith("disallow") for x in lineas):
        problemas.append("robots.txt: no debe llevar Disallow")
    if not any(x.lower().replace(" ", "") == "allow:/" for x in lineas):
        problemas.append("robots.txt: falta «Allow: /»")
    mapas = [x.split(":", 1)[1].strip() for x in lineas if x.lower().startswith("sitemap:")]
    if mapas != [SITEMAP_URL]:
        problemas.append("robots.txt: la única directiva Sitemap debe ser la del sitio")
    return problemas


def leer_sitemap(ruta: Path) -> list[str]:
    """`loc` de cada `url`; `ValueError` si no es un sitemap con el formato esperado."""
    try:
        raiz = ET.fromstring(ruta.read_bytes())
    except ET.ParseError as exc:
        raise ValueError("no es XML válido") from exc
    if raiz.tag != f"{{{NS_SITEMAP}}}urlset":
        raise ValueError("la raíz no es urlset del espacio de nombres de sitemaps.org")
    locs: list[str] = []
    for url in raiz:
        if url.tag != f"{{{NS_SITEMAP}}}url":
            raise ValueError("hay un elemento que no es url")
        hijos = list(url)
        if len(hijos) != 1 or hijos[0].tag != f"{{{NS_SITEMAP}}}loc":
            raise ValueError("cada url debe llevar solo loc")
        locs.append((hijos[0].text or "").strip())
    return locs


def problemas_sitemap(ruta: Path) -> list[str]:
    if not ruta.is_file():
        return ["sitemap.xml: falta"]
    try:
        locs = leer_sitemap(ruta)
    except ValueError as exc:
        return [f"sitemap.xml: {exc}"]
    problemas = [
        f"sitemap.xml: loc no absoluto del dominio: {loc}"
        for loc in locs
        if not loc.startswith(DOMINIO)
    ]
    if len(set(locs)) != len(locs):
        problemas.append("sitemap.xml: hay loc duplicados")
    return problemas


def problemas_cobertura_sitemap(raiz_sitio: Path) -> list[str]:
    """Cada página HTML aparece una vez y cada `loc` corresponde a un fichero existente."""
    ruta = raiz_sitio / "sitemap.xml"
    try:
        locs = leer_sitemap(ruta)
    except (ValueError, OSError) as exc:
        return [f"sitemap.xml: {exc}"]
    problemas: list[str] = []
    esperadas = set(paginas_html(raiz_sitio).values())
    for loc in sorted(esperadas - set(locs)):
        problemas.append(f"sitemap.xml: falta la página {loc}")
    for loc in sorted(set(locs) - esperadas):
        problemas.append(f"sitemap.xml: lista una página que no existe: {loc}")
    for loc in sorted({x for x in locs if locs.count(x) > 1}):
        problemas.append(f"sitemap.xml: página repetida: {loc}")
    return problemas


# --- lector de <head> y JSON-LD ----------------------------------------------------------------


class _Cabecera(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.canonicos: list[str] = []
        self.descripciones: list[str] = []
        self.og_descripciones: list[str] = []
        self.bloques: list[str] = []
        self._en_jsonld = False

    def handle_starttag(self, tag: str, attrs_lista: list[tuple[str, str | None]]) -> None:
        attrs = {k: (v or "") for k, v in attrs_lista}
        if tag == "link" and attrs.get("rel", "").lower() == "canonical":
            self.canonicos.append(attrs.get("href", ""))
        if tag == "meta" and attrs.get("name", "").lower() == "description":
            self.descripciones.append(attrs.get("content", ""))
        if tag == "meta" and attrs.get("property", "").lower() == "og:description":
            self.og_descripciones.append(attrs.get("content", ""))
        if tag == "script" and attrs.get("type", "").lower() == "application/ld+json":
            self._en_jsonld = True
            self.bloques.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._en_jsonld = False

    def handle_data(self, data: str) -> None:
        if self._en_jsonld:
            self.bloques[-1] += data


def leer_cabecera(ruta: Path) -> _Cabecera:
    lector = _Cabecera()
    lector.feed(ruta.read_text(encoding="utf-8"))
    lector.close()
    return lector


def problemas_head(raiz_sitio: Path) -> list[str]:
    """Un único canonical con la URL del sitemap y una descripción no vacía y única."""
    problemas: list[str] = []
    vistas: dict[str, str] = {}
    for clave, loc in paginas_html(raiz_sitio).items():
        ruta = raiz_sitio / (clave + "index.html" if clave.endswith("/") or not clave else clave)
        nombre = clave or "/"
        cab = leer_cabecera(ruta)
        if cab.canonicos != [loc]:
            problemas.append(f"{nombre}: debe haber exactamente un canonical con su URL absoluta")
        if len(cab.descripciones) != 1 or not _colapsar(cab.descripciones[0]):
            problemas.append(f"{nombre}: debe haber una meta description no vacía")
            continue
        descripcion = _colapsar(cab.descripciones[0])
        if descripcion in vistas:
            problemas.append(f"{nombre}: la description repite la de {vistas[descripcion]}")
        vistas[descripcion] = nombre
    return problemas


def problemas_descripcion_portada(raiz_sitio: Path) -> list[str]:
    cab = leer_cabecera(raiz_sitio / "index.html")
    problemas: list[str] = []
    pares = (("description", cab.descripciones), ("og:description", cab.og_descripciones))
    for rotulo, valores in pares:
        if len(valores) != 1:
            problemas.append(f"index.html: falta {rotulo}")
            continue
        texto = _colapsar(valores[0])
        bajo = texto.lower()
        if "en españa" in bajo or "comunidades autónomas" in bajo:
            problemas.append(f"index.html: {rotulo} exagera el ámbito")
        # #1120: identidad genérica; la cobertura se dice como dato que cambia.
        if "hoy hay datos de" not in bajo or not re.search(r"\bmunicipios?\b", bajo):
            problemas.append(f"index.html: {rotulo} no dice la cobertura de hoy")
        if any(p in bajo for p in ("piloto", "comarca", "colmenar", "comunidad de madrid")):
            problemas.append(f"index.html: {rotulo} presenta la zona como identidad")
        # #1108: la portada habla de lo que está por comprobar, y que no es un dictamen.
        if "por comprobar no es un dictamen" not in bajo:
            problemas.append(f"index.html: {rotulo} no dice que lo por comprobar no es un dictamen")
    return problemas


def leer_jsonld(raiz_sitio: Path) -> list[dict[str, Any]]:
    """Nodos del `@graph` (o los bloques sueltos) de la portada; `ValueError` si no valen."""
    cab = leer_cabecera(raiz_sitio / "index.html")
    nodos: list[dict[str, Any]] = []
    if not cab.bloques:
        raise ValueError("la portada no tiene bloques application/ld+json")
    for bloque in cab.bloques:
        try:
            datos = json.loads(bloque)
        except ValueError as exc:
            raise ValueError("un bloque ld+json no es JSON válido") from exc
        if not isinstance(datos, dict) or datos.get("@context") != "https://schema.org":
            raise ValueError("un bloque ld+json no tiene @context https://schema.org")
        grafo = datos.get("@graph")
        nodos.extend(grafo if isinstance(grafo, list) else [datos])
    return nodos


def _municipios_indice(raiz_sitio: Path) -> list[str]:
    indice = json.loads((raiz_sitio / "datos" / "indice.json").read_text(encoding="utf-8"))
    return sorted(m["nombre"] for m in indice["municipios"])


def problemas_jsonld(raiz_sitio: Path) -> list[str]:
    try:
        nodos = leer_jsonld(raiz_sitio)
    except ValueError as exc:
        return [f"jsonld: {exc}"]
    problemas: list[str] = []
    tipos = [n.get("@type") for n in nodos]
    if sorted(map(str, tipos)) != ["Dataset", "WebSite"]:
        return [f"jsonld: debe haber un WebSite y un Dataset, no {sorted(map(str, tipos))}"]
    web = next(n for n in nodos if n["@type"] == "WebSite")
    datos = next(n for n in nodos if n["@type"] == "Dataset")
    if set(web) != CAMPOS_WEBSITE:
        problemas.append("jsonld: WebSite: campos distintos de los del diseño")
    if set(datos) != CAMPOS_DATASET:
        problemas.append("jsonld: Dataset: campos distintos de los del diseño")
    if datos.get("license") != LICENCIA_DATOS:
        problemas.append("jsonld: Dataset: license no es la URL de CC BY 4.0")
    cobertura = datos.get("spatialCoverage")
    nombres = (
        sorted(p.get("name", "") for p in cobertura if isinstance(p, dict))
        if isinstance(cobertura, list)
        else []
    )
    if nombres != _municipios_indice(raiz_sitio):
        problemas.append("jsonld: Dataset: spatialCoverage no son los municipios de indice.json")
    if isinstance(cobertura, list) and any(
        not isinstance(p, dict) or set(p) != {"@type", "name"} or p["@type"] != "Place"
        for p in cobertura
    ):
        problemas.append("jsonld: Dataset: spatialCoverage solo admite Place con name")
    dist = datos.get("distribution")
    url = dist.get("contentUrl", "") if isinstance(dist, dict) else ""
    if not (isinstance(url, str) and url.startswith(DOMINIO + "datos/")):
        problemas.append("jsonld: Dataset: distribution.contentUrl no apunta a datos/")
    elif not (raiz_sitio / url[len(DOMINIO) :]).is_file():
        problemas.append("jsonld: Dataset: distribution.contentUrl no existe en site/datos/")
    if isinstance(dist, dict) and dist.get("encodingFormat") != "application/json":
        problemas.append("jsonld: Dataset: encodingFormat no es application/json")
    if datos.get("isBasedOn") != REPOSITORIO:
        problemas.append("jsonld: Dataset: isBasedOn no es el repositorio")
    return problemas


def _textos_jsonld(raiz_sitio: Path) -> list[str]:
    def recorrer(valor: object) -> list[str]:
        if isinstance(valor, str):
            return [valor]
        if isinstance(valor, dict):
            return [t for v in valor.values() for t in recorrer(v)]
        if isinstance(valor, list):
            return [t for v in valor for t in recorrer(v)]
        return []

    return recorrer(leer_jsonld(raiz_sitio))


# --- llms.txt ----------------------------------------------------------------------------------


def problemas_llms_formato(raiz_sitio: Path) -> list[str]:
    ruta = raiz_sitio / "llms.txt"
    if not ruta.is_file():
        return ["llms.txt: falta"]
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    utiles = [(i, x) for i, x in enumerate(lineas) if x.strip()]
    problemas: list[str] = []
    if len(utiles) < 2 or utiles[0][1] != "# Paso Común":
        return ["llms.txt: debe empezar por el H1 «Paso Común»"]
    if not utiles[1][1].startswith("> ") or utiles[1][1][2:].strip() == "":
        problemas.append("llms.txt: tras el H1 debe ir un blockquote de resumen")
    en_seccion = False
    for _, linea in utiles[1:]:
        if re.match(r"^# ", linea):
            problemas.append("llms.txt: solo puede haber un H1")
        elif linea.startswith("## "):
            en_seccion = True
        elif en_seccion:
            m = ENLACE_LLMS.match(linea)
            if m is None:
                problemas.append("llms.txt: una línea de sección no es «- [nombre](url)»")
                continue
            destino = m.group(2)
            if destino.startswith("https://"):
                continue
            if destino.startswith(("http:", "//")) or ":" in destino.split("/")[0]:
                problemas.append("llms.txt: enlace que no es https:// ni una ruta del sitio")
            elif not (raiz_sitio / destino.lstrip("/")).exists():
                problemas.append(f"llms.txt: la ruta {destino} no existe en site/")
    if not en_seccion:
        problemas.append("llms.txt: faltan secciones H2")
    return problemas


def problemas_llms_contenido(raiz_sitio: Path, raiz_repo: Path) -> list[str]:
    texto = (raiz_sitio / "llms.txt").read_text(encoding="utf-8")
    bajo = _colapsar(texto).lower()
    problemas: list[str] = []
    if "finca cerrada" in bajo:
        problemas.append("llms.txt: dice «finca cerrada»")
    for frase in (
        "tramos por comprobar",
        "nunca ilegalidades",
        "comunidad de madrid",
        "cc by 4.0",
        "apache 2.0",
    ):
        if frase not in bajo:
            problemas.append(f"llms.txt: falta «{frase}»")
    for nombre in _municipios_indice(raiz_sitio):
        if nombre.lower() not in bajo:
            problemas.append(f"llms.txt: falta el municipio {nombre}")
    if "comunidades autónomas" in bajo:
        problemas.append("llms.txt: habla de comunidades autónomas en plural")
    if re.search(r"ign[^.]*(distingue|diferencia)", bajo):
        problemas.append("llms.txt: atribuye al IGN la distinción entre vía pecuaria y camino")
    notice = (raiz_repo / "NOTICE").read_text(encoding="utf-8")
    for licencia in ("INSPIRE v1.0",):
        if licencia in texto and licencia not in notice:
            problemas.append("llms.txt: cita una licencia que NOTICE no recoge")
    for destino in (
        "https://pasocomun.org/conoce/",
        "https://pasocomun.org/metodologia/",
        REPOSITORIO,
    ):
        if f"]({destino})" not in texto:
            problemas.append(f"llms.txt: falta el enlace a {destino}")
    return problemas


# --- lenguaje ------------------------------------------------------------------------------------


def problemas_lenguaje(raiz_sitio: Path) -> list[str]:
    textos: dict[str, str] = {
        "llms.txt": (raiz_sitio / "llms.txt").read_text(encoding="utf-8"),
        "robots.txt": (raiz_sitio / "robots.txt").read_text(encoding="utf-8"),
        "sitemap.xml": (raiz_sitio / "sitemap.xml").read_text(encoding="utf-8"),
        "jsonld": " ".join(_textos_jsonld(raiz_sitio)),
    }
    cab = leer_cabecera(raiz_sitio / "index.html")
    textos["index.html"] = " ".join(cab.descripciones + cab.og_descripciones)
    problemas: list[str] = []
    for nombre, texto in textos.items():
        for frase in EXCEPCIONES.get(nombre, ()):
            texto = texto.replace(frase, " ")
        for palabra in banned_words_in(texto):
            problemas.append(f"{nombre}: palabra vetada «{palabra}»")
        if CADASTRAL_REFERENCE_RE.search(texto):
            problemas.append(f"{nombre}: algo con forma de referencia catastral")
    return problemas


# --- aprobación del fundador ---------------------------------------------------------------------


def huellas() -> dict[str, str]:
    return {"metadatos": compute_text_hash()}


def problemas_validacion(marcas: Path) -> list[str]:
    """Marca y huella de la plantilla de los metadatos (ADR 0183)."""
    try:
        todas = dv.leer_marcas(marcas, FORMATO_MARCAS)
    except ValueError as exc:
        return [f"{marcas.name}: {exc}"]
    problemas: list[str] = []
    for clave, marca in todas.items():
        if clave not in CLAVES_MARCAS:
            problemas.append(f"{dv._nombre(clave)}: marca de un texto que no existe")
        problemas.extend(dv.problemas_marca(clave, marca))
    calculadas = huellas()
    for clave in CLAVES_MARCAS:
        marca_clave = todas.get(clave)
        if marca_clave is None:
            problemas.append(
                f"{clave}: falta la marca de validación del fundador "
                f"(huella calculada: {calculadas[clave]})"
            )
            continue
        sha = marca_clave.get("sha256")
        if isinstance(sha, str) and dv.SHA256.match(sha) and sha != calculadas[clave]:
            problemas.append(
                f"{clave}: sha256: la huella no coincide con el texto "
                f"(huella calculada: {calculadas[clave]})"
            )
    return problemas


# --- sincronía con el comando -----------------------------------------------------------------


class _SinEscritura:
    def write_all(self, files: object) -> None:
        raise AssertionError("la comprobación de sincronía no escribe")


def problemas_sincronia_metadatos(raiz_sitio: Path) -> list[str]:
    """Lo publicado es, byte a byte, lo que genera `publicar-metadatos-sitio`."""
    use_case = PublishSiteMetadataUseCase(PublishedSiteFiles(raiz_sitio), _SinEscritura())
    try:
        esperados = use_case.render().files
    except (SiteMetadataFileError, InvalidSiteMetadataError) as error:
        return [f"metadatos: {error.location}: {error.detail}"]
    return [
        f"{nombre}: no es lo que genera el comando; lanza "
        "`uv run python -m parcel_intel.cli.main publicar-metadatos-sitio`"
        for nombre, contenido in esperados.items()
        if not (raiz_sitio / nombre).is_file()
        or (raiz_sitio / nombre).read_bytes() != contenido.encode("utf-8")
    ]
