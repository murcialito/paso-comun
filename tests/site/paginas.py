"""Comprobaciones de las páginas informativas y de la navegación común del sitio (historia #602,
ADR 0108). Solo stdlib y el dominio (palabras vetadas, referencias catastrales).

Reutiliza la forma canónica, la huella y la validación de marcas de `tests/site/divulgacion.py`
(ADR 0106): las páginas informativas son páginas de texto con la misma regla, en su carpeta
(`site/<slug>/index.html`) y con su propio fichero de marcas (`curated/paginas/validaciones.json`).

Los mensajes nombran la página y el campo, nunca el texto de la página ni el valor de la marca;
solo dan la huella calculada cuando falta la marca o no coincide, para copiarla tras comprobar
el texto.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Final

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.trail_listing_page import compute_text_hash as huella_vias
from tests.site import divulgacion as dv

# Páginas informativas: carpeta del sitio = valor de data-pc-pagina.
PAGINAS: Final[tuple[str, ...]] = ("quienes-somos", "metodologia", "colabora", "contacto", "cuidar")
FORMATO_MARCAS: Final = "validaciones_paginas@1"
# Páginas generadas desde los datos (historia #1132, ADR 0182 §4): su marca cubre solo los textos
# fijos del dominio, no el HTML (que cambia con cada dato publicado).
GENERADAS: Final[dict[str, str]] = {"vias": "vias"}  # clave de la marca -> carpeta del sitio

# Navegación común: (ruta desde la raíz del sitio, rótulo), en el orden del menú (#602).
SECCIONES: Final[tuple[tuple[str, str], ...]] = (
    ("", "Mapa"),
    ("divulgacion/", "Divulgación"),
    ("cuidar/", "Cuidar"),
    ("metodologia/", "Cómo funciona"),
    ("colabora/", "Colabora"),
    ("quienes-somos/", "Quiénes somos"),
    ("contacto/", "Contacto"),
)
# El menú del visor no lleva «Mapa» (ya se está en él) y termina con el repositorio.
REPOSITORIO: Final = ("https://github.com/murcialito/paso-comun", "Código y datos en GitHub")
CORREO: Final = "contacto@pasocomun.org"
LISTA_CABECERA: Final = "pc-sitio-nav__lista"
LISTA_MENU: Final = "pc-menu__lista"
LISTA_PIE: Final = "pc-sitio-pie__enlaces"
PIE_FIJO: Final[tuple[str, ...]] = (
    "Paso Común · Asociación Paso Común (en constitución)",
    "Herramienta abierta y sin ánimo de lucro para conocer, recorrer y cuidar lo público. "
    "Lo que marca está por comprobar, no es un dictamen.",
)
NO_TEXTO: Final = frozenset({"script", "style"})
# Excepciones acotadas a una página y a una frase literal (no a la palabra): decisión del
# fundador en la PR #611. La frase aprobada «tal cual» niega que se nombre a nadie.
EXCEPCIONES_VETADAS: Final[dict[str, tuple[str, ...]]] = {
    "divulgacion/como-leer-el-mapa.html": ("no nombran a propietarios ni señalan fincas",),
}


def _colapsar(texto: str) -> str:
    return " ".join(unicodedata.normalize("NFC", texto).split())


@dataclass
class Enlace:
    href: str
    texto: str
    actual: str | None  # valor de aria-current, o None


@dataclass
class Sitio:
    """Lo que el test lee de una página del sitio: sus listas de navegación y su texto."""

    listas: dict[str, list[list[Enlace]]] = field(default_factory=dict)
    texto: list[str] = field(default_factory=list)  # texto visible, alt y metadatos
    pie: list[str] = field(default_factory=list)  # párrafos del pie común


class _Lector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sitio = Sitio()
        self._listas: list[str | None] = []  # clase de cada <ul> abierto
        self._enlace: Enlace | None = None
        self._ignorar = 0
        self._en_pie = 0
        self._parrafo_pie: list[str] | None = None

    def handle_starttag(self, tag: str, attrs_lista: list[tuple[str, str | None]]) -> None:
        attrs = {k: (v or "") for k, v in attrs_lista}
        clases = attrs.get("class", "").split()
        if tag in NO_TEXTO:
            self._ignorar += 1
        if tag == "footer" and "pc-sitio-pie" in clases:
            self._en_pie += 1
        if self._en_pie and tag == "p":
            self._parrafo_pie = []
        if tag == "ul":
            clase = next((c for c in clases if c in {LISTA_CABECERA, LISTA_MENU, LISTA_PIE}), None)
            self._listas.append(clase)
            if clase is not None:
                self.sitio.listas.setdefault(clase, []).append([])
        if tag == "a":
            self._enlace = Enlace(attrs.get("href", ""), "", attrs.get("aria-current"))
        if tag == "img" and attrs.get("alt"):
            self.sitio.texto.append(attrs["alt"])
        if tag == "meta" and attrs.get("name", "").lower() == "description":
            self.sitio.texto.append(attrs.get("content", ""))
        if attrs.get("aria-label"):
            self.sitio.texto.append(attrs["aria-label"])

    def handle_endtag(self, tag: str) -> None:
        if tag in NO_TEXTO:
            self._ignorar = max(0, self._ignorar - 1)
        if tag == "a" and self._enlace is not None:
            self._enlace.texto = _colapsar(self._enlace.texto)
            clase = next((c for c in reversed(self._listas) if c is not None), None)
            if clase is not None:
                self.sitio.listas[clase][-1].append(self._enlace)
            self._enlace = None
        if tag == "ul" and self._listas:
            self._listas.pop()
        if tag == "p" and self._parrafo_pie is not None:
            self.sitio.pie.append(_colapsar("".join(self._parrafo_pie)))
            self._parrafo_pie = None
        if tag == "footer" and self._en_pie:
            self._en_pie -= 1

    def handle_data(self, data: str) -> None:
        if self._ignorar:
            return
        self.sitio.texto.append(data)
        if self._enlace is not None:
            self._enlace.texto += data
        if self._parrafo_pie is not None:
            self._parrafo_pie.append(data)


def leer(ruta: Path) -> Sitio:
    lector = _Lector()
    lector.feed(ruta.read_text(encoding="utf-8"))
    lector.close()
    return lector.sitio


def paginas_generadas(raiz_sitio: Path) -> list[Path]:
    """Páginas de «Las vías» (#1132): el índice y una por municipio."""
    vias = raiz_sitio / "vias"
    return [vias / "index.html", *sorted(vias.glob("*/index.html"))]


def paginas_de_texto(raiz_sitio: Path) -> list[Path]:
    """Todas las páginas con la cabecera común: Divulgación (sin las redirecciones), las
    informativas y las generadas de «Las vías»."""
    divulgacion = raiz_sitio / "divulgacion"
    return [
        *(p for p in sorted(divulgacion.glob("*.html")) if p.stem not in dv.REDIRECCIONES),
        *(raiz_sitio / slug / "index.html" for slug in PAGINAS),
        *paginas_generadas(raiz_sitio),
    ]


def _nombre(raiz_sitio: Path, ruta: Path) -> str:
    return ruta.relative_to(raiz_sitio).as_posix()


def _seccion_actual(raiz_sitio: Path, ruta: Path) -> tuple[str, str]:
    """(ruta de la sección a la que pertenece la página, valor esperado de aria-current)."""
    partes = ruta.relative_to(raiz_sitio).parts
    if partes[0] == "divulgacion":
        return "divulgacion/", "page" if partes[-1] == "index.html" else "true"
    if partes[0] == "vias":  # «Las vías» cuelga de Divulgación (#1132)
        return "divulgacion/", "true"
    return f"{partes[0]}/", "page"


def _comparar(
    nombre: str,
    lista: list[Enlace],
    esperado: list[tuple[str, str]],
    actual: tuple[str, str] | None,
) -> list[str]:
    problemas: list[str] = []
    obtenido = [(e.href, e.texto) for e in lista]
    if obtenido != esperado:
        problemas.append(f"{nombre}: los destinos o el orden no son los de la navegación común")
        return problemas
    marcados = [(e.href, e.actual) for e in lista if e.actual is not None]
    if actual is None:
        if marcados:
            problemas.append(f"{nombre}: aria-current donde no corresponde")
    elif marcados != [actual]:
        problemas.append(f"{nombre}: aria-current no marca solo la página actual")
    return problemas


def problemas_navegacion(raiz_sitio: Path) -> list[str]:
    """CA1: la misma navegación, en el mismo orden, en todas las páginas y en el visor."""
    problemas: list[str] = []
    for ruta in paginas_de_texto(raiz_sitio):
        nombre = _nombre(raiz_sitio, ruta)
        if not ruta.is_file():
            problemas.append(f"{nombre}: falta la página")
            continue
        sitio = leer(ruta)
        prefijo = "../" * (len(ruta.relative_to(raiz_sitio).parts) - 1)
        esperado = [(f"{prefijo}{r}", t) for r, t in SECCIONES]
        seccion, valor = _seccion_actual(raiz_sitio, ruta)
        actual = (f"{prefijo}{seccion}", valor)
        for clase, rotulo, marcada in (
            (LISTA_CABECERA, "cabecera", True),
            (LISTA_MENU, "menú", True),
            (LISTA_PIE, "pie", False),
        ):
            listas = sitio.listas.get(clase, [])
            if len(listas) != 1:
                problemas.append(f"{nombre}: {rotulo}: no hay exactamente una lista {clase}")
                continue
            problemas.extend(
                _comparar(f"{nombre}: {rotulo}", listas[0], esperado, actual if marcada else None)
            )
        if sitio.pie[: len(PIE_FIJO)] != list(PIE_FIJO):
            problemas.append(f"{nombre}: el pie no empieza por el texto común")
        if not any(CORREO in p for p in sitio.pie):
            problemas.append(f"{nombre}: el pie no lleva el correo del proyecto")
        for destino in {r for r, _ in SECCIONES}:
            if not (raiz_sitio / destino / "index.html").is_file():
                problemas.append(f"{nombre}: la sección «{destino or '/'}» no existe en el sitio")
    visor = raiz_sitio / "index.html"
    listas = leer(visor).listas.get(LISTA_MENU, [])
    if len(listas) != 1:
        problemas.append("index.html: menú: no hay exactamente una lista pc-menu__lista")
    else:
        esperado_visor = [(r, t) for r, t in SECCIONES[1:]] + [REPOSITORIO]
        problemas.extend(_comparar("index.html: menú", listas[0], esperado_visor, None))
    return problemas


def problemas_validacion(raiz_sitio: Path, marcas: Path) -> list[str]:
    """Estado, marca y huella de cada página informativa (ADR 0106 §4-§8 aplicado por #602)."""
    problemas: list[str] = []
    try:
        todas = dv.leer_marcas(marcas, FORMATO_MARCAS)
    except ValueError as exc:
        return [f"{marcas.name}: {exc}"]
    for slug, marca in todas.items():
        if slug not in PAGINAS and slug not in GENERADAS:
            problemas.append(f"{dv._nombre(slug)}: marca de una página que no existe")
        problemas.extend(dv.problemas_marca(slug, marca))
    for slug, carpeta in GENERADAS.items():
        if not (raiz_sitio / carpeta / "index.html").is_file():
            problemas.append(f"{slug}: falta la página")
            continue
        calculada = huella_vias()
        marca_generada = todas.get(slug)
        if marca_generada is None:
            problemas.append(
                f"{slug}: falta la marca de validación del fundador (huella calculada: {calculada})"
            )
        elif marca_generada.get("sha256") != calculada:
            problemas.append(
                f"{slug}: sha256: la huella no coincide con los textos fijos (huella calculada: "
                f"{calculada})"
            )
    for slug in PAGINAS:
        ruta = raiz_sitio / slug / "index.html"
        if not ruta.is_file():
            problemas.append(f"{slug}: falta la página")
            continue
        try:
            pagina = dv.leer_pagina(ruta)
        except ValueError as exc:
            problemas.append(f"{slug}: {exc}")
            continue
        if pagina.slug != slug:
            problemas.append(f"{slug}: data-pc-pagina no coincide con la carpeta")
            continue
        if pagina.estado != "contenido":
            problemas.append(f"{slug}: data-pc-estado no es contenido")
            continue
        if len(pagina.h1) != 1 or not pagina.h1[0]:
            problemas.append(f"{slug}: el artículo no lleva exactamente un <h1>")
        calculada = dv.huella(pagina)
        marca_pagina = todas.get(slug)
        if marca_pagina is None:
            problemas.append(
                f"{slug}: falta la marca de validación del fundador (huella calculada: {calculada})"
            )
            continue
        sha = marca_pagina.get("sha256")
        if isinstance(sha, str) and dv.SHA256.match(sha) and sha != calculada:
            problemas.append(
                f"{slug}: sha256: la huella no coincide con el texto (huella calculada: "
                f"{calculada})"
            )
    return problemas


def problemas_recursos(raiz_sitio: Path) -> list[str]:
    """CA6: CSP fija, sin scripts ni estilos en línea, recursos locales y existentes, enlaces
    relativos que existen, externos solo https:// o el correo del proyecto."""
    problemas: list[str] = []
    for slug in PAGINAS:
        carpeta = raiz_sitio / slug
        if not carpeta.is_dir():
            problemas.append(f"{slug}: falta la carpeta")
            continue
        sobran = sorted(p.name for p in carpeta.iterdir() if p.name != "index.html")
        if sobran:
            problemas.append(f"{slug}: ficheros fuera de index.html")
        problemas.extend(f"{slug}/{p}" for p in dv.problemas_recursos(carpeta, raiz_sitio))
    for generada in GENERADAS.values():  # #1132: solo páginas index.html, una por municipio
        raiz = raiz_sitio / generada
        de_mas = [p for p in raiz.rglob("*") if p.is_file() and p.name != "index.html"]
        if de_mas:
            problemas.append(f"{generada}: ficheros fuera de las páginas generadas")
        for ruta in paginas_generadas(raiz_sitio):
            nombre = ruta.relative_to(raiz_sitio).as_posix()
            problemas.extend(dv.problemas_recursos_pagina(ruta, nombre, raiz_sitio))
    return problemas


def problemas_lenguaje(raiz_sitio: Path) -> list[str]:
    """CA6: ninguna palabra vetada (ni en negativo) ni referencia catastral en el texto visible,
    los `alt`, las etiquetas accesibles y los metadatos de las páginas de texto."""
    problemas: list[str] = []
    for ruta in paginas_de_texto(raiz_sitio):
        nombre = _nombre(raiz_sitio, ruta)
        texto = " ".join(leer(ruta).texto)
        for frase in EXCEPCIONES_VETADAS.get(nombre, ()):
            texto = texto.replace(frase, " ")
        for palabra in banned_words_in(texto):
            problemas.append(f"{nombre}: palabra vetada «{palabra}»")
        if CADASTRAL_REFERENCE_RE.search(texto):
            problemas.append(f"{nombre}: algo con forma de referencia catastral")
    return problemas
