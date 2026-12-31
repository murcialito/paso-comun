"""Comprobaciones de las páginas estáticas de divulgación (historia #525, ADR 0106).

Lo usan el test de aceptación de #525 y los de cada historia de contenido. Solo stdlib.

Cada función recibe rutas para poder probarla con páginas sintéticas en un directorio temporal.
Cada problema es una cadena ``"<página>: <motivo>"`` o ``"<página>: <campo>: <motivo>"`` que
**nunca** copia texto de la página ni el valor de un campo de la marca; solo da la huella
calculada cuando falta la marca o no coincide, para copiarla tras comprobar el texto.

Forma canónica (lo que aprueba el fundador, ADR 0106 §7):

1. ``HTMLParser(convert_charrefs=True)``; todas las cadenas en Unicode NFC.
2. ``TITULO|<title>`` y ``DESCRIPCION|<meta name="description">`` con los espacios colapsados.
3. Dentro del único elemento con ``data-pc-pagina``, en orden de documento: el texto se acumula
   y se vacía (``T|<texto>`` si queda algo) al abrir o cerrar un bloque (``BLOQUES``) o un ``a``;
   ``<a href="X">`` emite ``A|X``; ``<img src="S" alt="A">`` emite ``I|S|A|<sha256 de S>``.
4. Las líneas se unen con ``\\n``; la huella es el sha256 de la forma en UTF-8.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Final

# Historia #1131: las páginas viven en `site/conoce/`. «Cómo leer el mapa» pasó a la ayuda de la
# leyenda del visor y a `cuidar/`.
PAGINAS: Final[tuple[str, ...]] = (
    "que-es-una-via-pecuaria",
    "historia",
    "como-se-protegen",
)
# La portada también lleva marca de validación: su artículo es `data-pc-pagina="conoce"`.
PORTADA: Final = "conoce"
# Las cuatro tarjetas de la portada, en orden: (destino, <h2>).
TARJETAS: Final[tuple[tuple[str, str], ...]] = (
    ("../?relato=red", "La historia de la red"),
    ("../vias/", "Conoce una vía"),
    ("que-es-una-via-pecuaria.html", "Qué es una vía pecuaria"),
    ("como-se-protegen.html", "Cómo se protegen"),
)
# Historias #1132 (ADR 0182 §5) y #1131: URL retiradas de `site/divulgacion/` que quedan como
# redirección estática, con su destino relativo. No son páginas de contenido: no llevan artículo,
# marca ni navegación común, y no van en el sitemap.
CARPETA_REDIRECCIONES: Final = "divulgacion"
REDIRECCIONES: Final[dict[str, str]] = {
    "index": "../conoce/",
    "que-es-una-via-pecuaria": "../conoce/que-es-una-via-pecuaria.html",
    "historia": "../conoce/historia.html",
    "como-se-protegen": "../conoce/como-se-protegen.html",
    "como-leer-el-mapa": "../cuidar/",
    "vias-de-la-comarca": "../vias/",
}
# Tras las páginas de PAGINAS, el índice y la secuencia anterior/siguiente siguen por páginas de
# fuera de `conoce/` (historia #1132): su ruta relativa; el rótulo es el <h1> de la página.
SECUENCIA_FUERA: Final[tuple[str, ...]] = ("../vias/",)
DOMINIO: Final = "https://pasocomun.org/"
PLANTILLA_REDIRECCION: Final = (
    "<!doctype html>\n"
    '<html lang="es">\n'
    "<head>\n"
    '<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '<meta http-equiv="Content-Security-Policy" content="{csp}">\n'
    '<meta http-equiv="refresh" content="0; url={destino}">\n'
    "<title>{titulo} · Paso Común</title>\n"
    '<link rel="canonical" href="{canonico}">\n'
    '<meta name="robots" content="noindex">\n'
    "</head>\n"
    "<body>\n"
    "<main>\n"
    '<p><a href="{destino}">{titulo}</a></p>\n'
    "</main>\n"
    "</body>\n"
    "</html>\n"
)
ESTADOS: Final = frozenset({"en-preparacion", "contenido"})
EN_PREPARACION: Final = (
    "En preparación. Publicaremos esta página cuando su texto esté redactado y revisado."
)
CSP: Final = (
    "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "base-uri 'none'; form-action 'none'"
)
FORMATOS_IMAGEN: Final = frozenset({".png", ".webp"})
CLAVES_MARCA: Final = frozenset({"fecha", "comentario", "sha256"})
CLAVES_FICHERO_MARCAS: Final = frozenset({"formato", "paginas"})
FORMATO_MARCAS: Final = "validaciones_divulgacion@1"
CAMPOS_PROCEDENCIA_IMAGEN: Final = (
    "fuente",
    "url",
    "fecha_descarga",
    "licencia",
    "atribucion",
    "redistribucion",
)
SUFIJO_PROCEDENCIA: Final = ".procedencia.json"
TITULO_INDICE: Final = "Conoce"
# Historia #602 (ADR 0108): la cabecera propia «Volver al mapa · Índice» pasó a ser la navegación
# común del sitio; volver al mapa es «Mapa» y el índice es «Conoce» (#1131).
VOLVER: Final = ("../", "Mapa")
INDICE: Final = ("../conoce/", "Conoce")
# Único enlace que no es https:// admitido: el correo del proyecto, en el pie común (#602).
CORREO: Final = "mailto:contacto@pasocomun.org"

BLOQUES: Final = frozenset(
    {
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "ol",
        "ul",
        "dl",
        "dt",
        "dd",
        "blockquote",
        "figure",
        "figcaption",
        "table",
        "tr",
        "th",
        "td",
        "section",
        "aside",
        "details",
        "summary",
        "br",
    }
)
VACIOS: Final = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
PROHIBIDOS: Final = frozenset(
    {"script", "style", "iframe", "object", "embed", "frame", "frameset", "applet", "base"}
)
ATRIBUTOS_RECURSO: Final = ("src", "srcset", "data", "poster")
COMENTARIO: Final = re.compile(
    r"^https://github\.com/murcialito/paso-comun/(issues|pull)/\d+"
    r"#(issuecomment|pullrequestreview|discussion_r)-?\d+$"
)
SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
FECHA: Final = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NOMBRE: Final = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
ESQUEMA: Final = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def _colapsar(texto: str) -> str:
    return " ".join(_nfc(texto).split())


@dataclass(frozen=True)
class Pagina:
    """Lo que el test lee de una página de divulgación."""

    slug: str  # valor de data-pc-pagina
    estado: str  # valor de data-pc-estado
    titulo: str  # <title>
    descripcion: str  # <meta name="description">
    eventos: tuple[str, ...]  # líneas canónicas del artículo
    h1: tuple[str, ...] = ()  # textos de los <h1> del artículo


@dataclass
class _Imagen:
    src: str
    alt: str
    figura: int | None  # índice en _Documento.figuras, o None fuera de <figure>


@dataclass
class _Enlace:
    href: str
    rel: str
    texto: str


@dataclass
class _Documento:
    titulo: list[str] = field(default_factory=list)
    descripcion: str | None = None
    csp: list[str] = field(default_factory=list)
    viewport: list[str] = field(default_factory=list)
    regiones: list[dict[str, str]] = field(default_factory=list)
    eventos: list[tuple[str, ...]] = field(default_factory=list)
    h1: list[str] = field(default_factory=list)
    etiquetas: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    enlaces: list[_Enlace] = field(default_factory=list)
    imagenes: list[_Imagen] = field(default_factory=list)
    figuras: list[str] = field(default_factory=list)  # texto de su figcaption
    comentarios_en_region: int = 0
    texto_fuera_de_region: bool = False


class _Analizador(HTMLParser):
    """Recorre el HTML una vez. La región es el elemento con `data-pc-pagina` (las páginas) o
    `<main>` (el índice)."""

    def __init__(self, region: str) -> None:
        super().__init__(convert_charrefs=True)
        self.region = region
        self.doc = _Documento()
        self._profundidad = 0  # dentro de la región: anidamiento de su etiqueta
        self._etiqueta_region = ""
        self._en_main = 0
        self._en_titulo = False
        self._bufer: list[str] = []
        self._h1: list[str] | None = None
        self._enlace: _Enlace | None = None
        self._figuras: list[int] = []
        self._figcaption: list[str] | None = None

    # --- utilidades ---
    @property
    def _en_region(self) -> bool:
        return self._profundidad > 0

    def _es_region(self, tag: str, attrs: dict[str, str]) -> bool:
        if self.region == "main":
            return tag == "main"
        return "data-pc-pagina" in attrs

    def _vaciar(self) -> None:
        texto = _colapsar("".join(self._bufer))
        self._bufer = []
        if texto and self._en_region:
            self.doc.eventos.append(("T", texto))

    # --- HTMLParser ---
    def handle_starttag(self, tag: str, attrs_lista: list[tuple[str, str | None]]) -> None:
        attrs = {k: (v or "") for k, v in attrs_lista}
        self.doc.etiquetas.append((tag, attrs))
        if tag == "main":
            self._en_main += 1
        if tag == "title":
            self._en_titulo = True
        if tag == "meta":
            nombre = attrs.get("name", "").lower()
            equiv = attrs.get("http-equiv", "").lower()
            if nombre == "description":
                self.doc.descripcion = attrs.get("content", "")
            elif nombre == "viewport":
                self.doc.viewport.append(attrs.get("content", ""))
            if equiv == "content-security-policy":
                self.doc.csp.append(attrs.get("content", ""))
        if self._en_region:
            if tag == self._etiqueta_region:
                self._profundidad += 1
        elif self._es_region(tag, attrs):
            self.doc.regiones.append(attrs)
            if len(self.doc.regiones) == 1:
                self._etiqueta_region = tag
                self._profundidad = 1
                self._bufer = []
                return
        if not self._en_region:
            if tag == "a":
                self._enlace = _Enlace(attrs.get("href", ""), attrs.get("rel", ""), "")
            return
        if tag in BLOQUES or tag == "a":
            self._vaciar()
        if tag == "h1":
            self._h1 = []
        if tag == "a":
            href = _nfc(attrs.get("href", ""))
            self.doc.eventos.append(("A", href))
            self._enlace = _Enlace(attrs.get("href", ""), attrs.get("rel", ""), "")
        if tag == "figure":
            self.doc.figuras.append("")
            self._figuras.append(len(self.doc.figuras) - 1)
        if tag == "figcaption":
            self._figcaption = []
        if tag == "img":
            src, alt = _nfc(attrs.get("src", "")), _nfc(attrs.get("alt", ""))
            self.doc.eventos.append(("I", src, alt))
            figura = self._figuras[-1] if self._figuras else None
            self.doc.imagenes.append(_Imagen(src, alt, figura))

    def handle_startendtag(self, tag: str, attrs_lista: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs_lista)
        if tag not in VACIOS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "main":
            self._en_main = max(0, self._en_main - 1)
        if tag == "title":
            self._en_titulo = False
        if tag == "a" and self._enlace is not None:
            self._enlace.texto = _colapsar(self._enlace.texto)
            self.doc.enlaces.append(self._enlace)
            self._enlace = None
        if not self._en_region:
            return
        if tag in BLOQUES or tag == "a":
            self._vaciar()
        if tag == "h1" and self._h1 is not None:
            self.doc.h1.append(_colapsar("".join(self._h1)))
            self._h1 = None
        if tag == "figcaption" and self._figcaption is not None:
            if self._figuras:
                self.doc.figuras[self._figuras[-1]] = _colapsar("".join(self._figcaption))
            self._figcaption = None
        if tag == "figure" and self._figuras:
            self._figuras.pop()
        if tag == self._etiqueta_region:
            if self._profundidad == 1:
                # Vaciar ANTES de salir de la región: el texto que queda tras el último
                # bloque (un <div>, un <span> o texto suelto) también entra en la huella.
                self._vaciar()
            self._profundidad -= 1

    def handle_data(self, data: str) -> None:
        if self._en_titulo:
            self.doc.titulo.append(data)
        if self._enlace is not None:
            self._enlace.texto += data
        if self._en_region:
            self._bufer.append(data)
            if self._h1 is not None:
                self._h1.append(data)
            if self._figcaption is not None:
                self._figcaption.append(data)
        elif self._en_main and data.strip():
            self.doc.texto_fuera_de_region = True

    def handle_comment(self, data: str) -> None:
        if self._en_region:
            self.doc.comentarios_en_region += 1


def _analizar(ruta: Path, region: str) -> _Documento:
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError("no se puede leer el fichero como UTF-8") from exc
    analizador = _Analizador(region)
    analizador.feed(texto)
    analizador.close()
    return analizador.doc


def _ruta_imagen(pagina: Path, src: str) -> Path:
    """Fichero de una imagen del artículo: relativo y dentro del directorio de la página."""
    if not src or ESQUEMA.match(src) or src.startswith(("/", "//")):
        raise ValueError("una imagen del artículo no es una ruta relativa")
    base = pagina.parent.resolve()
    destino = (base / src).resolve()
    if not destino.is_relative_to(base):
        raise ValueError("una imagen del artículo está fuera de la sección")
    if not destino.is_file():
        raise ValueError("una imagen del artículo no existe")
    return destino


def leer_pagina(ruta: Path) -> Pagina:
    """Lee una página. `ValueError` con el motivo (nunca el texto) si no se puede leer."""
    doc = _analizar(ruta, "articulo")
    if not doc.regiones:
        raise ValueError("sin artículo con data-pc-pagina")
    if len(doc.regiones) > 1:
        raise ValueError("más de un elemento con data-pc-pagina")
    if not doc.titulo:
        raise ValueError("sin <title>")
    if doc.descripcion is None:
        raise ValueError('sin <meta name="description">')
    if doc.comentarios_en_region:
        raise ValueError("comentario HTML dentro del artículo")
    if doc.texto_fuera_de_region:
        raise ValueError("texto en <main> fuera del artículo")
    eventos: list[str] = []
    for evento in doc.eventos:
        if evento[0] == "I":
            _, src, alt = evento
            datos = _ruta_imagen(ruta, src).read_bytes()
            eventos.append(f"I|{src}|{alt}|{hashlib.sha256(datos).hexdigest()}")
        else:
            eventos.append(f"{evento[0]}|{evento[1]}")
    region = doc.regiones[0]
    return Pagina(
        slug=region.get("data-pc-pagina", ""),
        estado=region.get("data-pc-estado", ""),
        titulo=_colapsar("".join(doc.titulo)),
        descripcion=_colapsar(doc.descripcion),
        eventos=tuple(eventos),
        h1=tuple(doc.h1),
    )


def forma_canonica(pagina: Pagina) -> str:
    lineas = [f"TITULO|{pagina.titulo}", f"DESCRIPCION|{pagina.descripcion}", *pagina.eventos]
    return "\n".join(lineas)


def huella(pagina: Pagina) -> str:
    return hashlib.sha256(forma_canonica(pagina).encode("utf-8")).hexdigest()


def _nombre(clave: str) -> str:
    """Nombre seguro de una página o un campo para un mensaje (nunca un valor arbitrario)."""
    return clave if NOMBRE.match(clave) else "(nombre no válido)"


def leer_marcas(ruta: Path, formato: str = FORMATO_MARCAS) -> dict[str, dict[str, object]]:
    """Marcas por página. `{}` si el fichero no existe; `ValueError` con el motivo si no vale.
    `formato` es el de su fichero: el de divulgación o el de las páginas informativas (#602)."""
    if not ruta.exists():
        return {}
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("no es un JSON válido en UTF-8") from exc
    if not isinstance(contenido, dict):
        raise ValueError("no es un objeto JSON")
    sobran = set(contenido) - CLAVES_FICHERO_MARCAS
    if sobran:
        raise ValueError("claves fuera de la lista: " + ", ".join(sorted(map(_nombre, sobran))))
    if contenido.get("formato") != formato:
        raise ValueError(f"formato: no es {formato}")
    paginas = contenido.get("paginas")
    if not isinstance(paginas, dict):
        raise ValueError("paginas: no es un objeto")
    marcas: dict[str, dict[str, object]] = {}
    for slug, marca in paginas.items():
        if not isinstance(marca, dict):
            raise ValueError(f"{_nombre(slug)}: la marca no es un objeto")
        marcas[slug] = dict(marca)
    return marcas


def _fecha_valida(valor: object) -> bool:
    if not isinstance(valor, str) or not FECHA.match(valor):
        return False
    try:
        dt.date.fromisoformat(valor)
    except ValueError:
        return False
    return True


def problemas_marca(slug: str, marca: dict[str, object]) -> list[str]:
    nombre = _nombre(slug)
    problemas: list[str] = []
    for clave in sorted(set(marca) - CLAVES_MARCA, key=str):
        problemas.append(f"{nombre}: {_nombre(clave)}: clave fuera de la lista")
    for clave in sorted(CLAVES_MARCA - set(marca)):
        problemas.append(f"{nombre}: {clave}: falta")
    if "fecha" in marca and not _fecha_valida(marca["fecha"]):
        problemas.append(f"{nombre}: fecha: no es una fecha AAAA-MM-DD")
    comentario = marca.get("comentario")
    if "comentario" in marca and not (isinstance(comentario, str) and COMENTARIO.match(comentario)):
        problemas.append(
            f"{nombre}: comentario: no es un enlace a un comentario o una revisión de "
            "github.com/murcialito/paso-comun"
        )
    sha = marca.get("sha256")
    if "sha256" in marca and not (isinstance(sha, str) and SHA256.match(sha)):
        problemas.append(f"{nombre}: sha256: no son 64 hexadecimales en minúscula")
    return problemas


def _problemas_en_preparacion(pagina: Pagina) -> list[str]:
    titulo = pagina.h1[0] if len(pagina.h1) == 1 else None
    esperado = (f"T|{titulo}", f"T|{EN_PREPARACION}")
    if titulo is None or not titulo or pagina.eventos != esperado:
        return [
            f"{pagina.slug}: una página «En preparación» solo lleva su <h1> y el texto fijo "
            "EN_PREPARACION"
        ]
    return []


def problemas_validacion(raiz_divulgacion: Path, marcas: Path) -> list[str]:
    """CA4, CA9 y CA10: estado de cada página, marca y huella."""
    problemas: list[str] = []
    try:
        todas = leer_marcas(marcas)
    except ValueError as exc:
        return [f"{marcas.name}: {exc}"]
    for slug, marca in todas.items():
        if slug not in (*PAGINAS, PORTADA):
            problemas.append(f"{_nombre(slug)}: marca de una página que no existe")
        problemas.extend(problemas_marca(slug, marca))
    for slug, fichero_pagina in (
        (PORTADA, "index.html"),
        *((s, f"{s}.html") for s in PAGINAS),
    ):
        ruta = raiz_divulgacion / fichero_pagina
        if not ruta.is_file():
            problemas.append(f"{slug}: falta la página")
            continue
        try:
            pagina = leer_pagina(ruta)
        except ValueError as exc:
            problemas.append(f"{slug}: {exc}")
            continue
        if pagina.slug != slug:
            problemas.append(f"{slug}: data-pc-pagina no coincide con el nombre del fichero")
            continue
        if pagina.estado not in ESTADOS:
            problemas.append(f"{slug}: data-pc-estado no es en-preparacion ni contenido")
            continue
        marca_pagina = todas.get(slug)
        if pagina.estado == "en-preparacion":
            problemas.extend(_problemas_en_preparacion(pagina))
            if marca_pagina is not None:
                problemas.append(f"{slug}: marca huérfana (la página está «En preparación»)")
            continue
        calculada = huella(pagina)
        if marca_pagina is None:
            problemas.append(
                f"{slug}: falta la marca de validación del fundador (huella calculada: {calculada})"
            )
            continue
        sha = marca_pagina.get("sha256")
        if isinstance(sha, str) and SHA256.match(sha) and sha != calculada:
            problemas.append(
                f"{slug}: sha256: la huella no coincide con el texto (huella calculada: "
                f"{calculada})"
            )
    for ruta in sorted(raiz_divulgacion.glob("*.html")):
        if ruta.stem not in PAGINAS and ruta.name != "index.html":
            problemas.append(f"{_nombre(ruta.stem)}: página fuera de la lista PAGINAS")
    return problemas


def _leer_procedencia(ruta: Path) -> tuple[dict[str, object] | None, list[str]]:
    nombre = f"img/{ruta.name}"
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None, [f"{nombre}: procedencia ilegible"]
    if not isinstance(contenido, dict):
        return None, [f"{nombre}: la procedencia no es un objeto"]
    problemas: list[str] = []
    for campo in CAMPOS_PROCEDENCIA_IMAGEN:
        valor = contenido.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            problemas.append(f"{nombre}: {campo}: falta o está vacío")
    if isinstance(contenido.get("redistribucion"), str) and (
        contenido["redistribucion"] != "publicable"
    ):
        problemas.append(f"{nombre}: redistribucion: no es publicable")
    return contenido, problemas


def problemas_imagenes(raiz_divulgacion: Path) -> list[str]:
    """CA7: cada imagen en `img/`, PNG o WebP, con su procedencia y su atribución visible."""
    problemas: list[str] = []
    img = raiz_divulgacion / "img"
    atribuciones: dict[str, str] = {}
    if img.is_dir():
        for ruta in sorted(img.iterdir()):
            nombre = f"img/{ruta.name}"
            if ruta.is_dir():
                problemas.append(f"{nombre}: subdirectorio no admitido")
            elif ruta.name.endswith(SUFIJO_PROCEDENCIA):
                if not ruta.with_name(ruta.name[: -len(SUFIJO_PROCEDENCIA)]).is_file():
                    problemas.append(f"{nombre}: procedencia sin su imagen")
            elif ruta.suffix.lower() not in FORMATOS_IMAGEN:
                problemas.append(f"{nombre}: formato no admitido (solo PNG o WebP)")
            else:
                sidecar = ruta.with_name(ruta.name + SUFIJO_PROCEDENCIA)
                if not sidecar.is_file():
                    problemas.append(f"{nombre}: imagen sin {ruta.name}{SUFIJO_PROCEDENCIA}")
                    continue
                contenido, faltan = _leer_procedencia(sidecar)
                problemas.extend(faltan)
                if contenido is not None and isinstance(contenido.get("atribucion"), str):
                    atribuciones[ruta.name] = _colapsar(str(contenido["atribucion"]))
    for ruta in _paginas_html(raiz_divulgacion):
        nombre = _nombre(ruta.stem)
        try:
            doc = _analizar(ruta, "main" if ruta.name == "index.html" else "articulo")
        except ValueError as exc:
            problemas.append(f"{nombre}: {exc}")
            continue
        for imagen in doc.imagenes:
            partes = imagen.src.split("/")
            if len(partes) != 2 or partes[0] != "img" or not partes[1]:
                problemas.append(f"{nombre}: una imagen del artículo no está en img/")
                continue
            fichero = partes[1]
            if Path(fichero).suffix.lower() not in FORMATOS_IMAGEN:
                problemas.append(f"{nombre}: img/{fichero}: formato no admitido")
                continue
            if not (img / fichero).is_file():
                problemas.append(f"{nombre}: img/{fichero}: no existe")
                continue
            if not imagen.alt.strip():
                problemas.append(f"{nombre}: img/{fichero}: alt vacío")
            atribucion = atribuciones.get(fichero)
            if atribucion is None:
                continue  # ya señalado al recorrer img/
            if imagen.figura is None:
                problemas.append(f"{nombre}: img/{fichero}: fuera de un <figure>")
            elif atribucion not in doc.figuras[imagen.figura]:
                problemas.append(f"{nombre}: img/{fichero}: el <figcaption> no lleva la atribución")
    return problemas


def _destino_local(pagina: Path, ref: str, raiz_sitio: Path) -> Path | None:
    """Fichero (o índice de directorio) de una ruta relativa dentro del sitio, o None."""
    ref = ref.split("#", 1)[0].split("?", 1)[0]
    base = raiz_sitio.resolve()
    destino = (pagina.parent / ref).resolve() if ref else pagina.resolve()
    if not destino.is_relative_to(base):
        return None
    if destino.is_dir():
        destino = destino / "index.html"
    return destino if destino.is_file() else None


def problemas_recursos(raiz_divulgacion: Path, raiz_sitio: Path) -> list[str]:
    """CA6 y CA12: CSP fija, sin scripts ni estilos en línea, todo recurso local y existente."""
    problemas: list[str] = []
    for ruta in sorted(raiz_divulgacion.rglob("*")):
        rel = ruta.relative_to(raiz_divulgacion)
        if ruta.is_dir():
            if rel.parts != ("img",):
                problemas.append(f"{rel.as_posix()}: directorio no admitido")
            continue
        if rel.parts[0] == "img":
            continue  # lo revisa problemas_imagenes
        if ruta.suffix not in {".html", ".css"}:
            problemas.append(f"{rel.as_posix()}: tipo de fichero no admitido")
    for hoja in sorted(raiz_divulgacion.glob("*.css")):
        texto = re.sub(r"/\*.*?\*/", "", hoja.read_text(encoding="utf-8"), flags=re.DOTALL)
        if "@import" in texto:
            problemas.append(f"{hoja.name}: @import no admitido")
        for ref in re.findall(r"url\(\s*['\"]?([^'\")]+)", texto):
            if ESQUEMA.match(ref) or ref.startswith(("/", "//")):
                problemas.append(f"{hoja.name}: url() no relativa")
            elif _destino_local(hoja, ref, raiz_sitio) is None:
                problemas.append(f"{hoja.name}: url() a un fichero que no existe")
    for ruta in _paginas_html(raiz_divulgacion):
        problemas.extend(problemas_recursos_pagina(ruta, _nombre(ruta.stem), raiz_sitio))
    # Las redirecciones de `divulgacion/` se revisan al revisar `conoce/` (la misma función
    # revisa además las carpetas de las páginas informativas, #602).
    if raiz_divulgacion.resolve() == (raiz_sitio / "conoce").resolve():
        problemas.extend(
            problemas_redirecciones(raiz_sitio / CARPETA_REDIRECCIONES, raiz_sitio)
        )
    return problemas


def problemas_recursos_pagina(ruta: Path, nombre: str, raiz_sitio: Path) -> list[str]:
    """Recursos de una página de texto: CSP fija, sin scripts ni estilos en línea, recursos y
    enlaces relativos que existen en `raiz_sitio`. La usa también «Las vías» (#1132)."""
    problemas: list[str] = []
    try:
        doc = _analizar(ruta, "main" if ruta.name == "index.html" else "articulo")
    except ValueError as exc:
        problemas.append(f"{nombre}: {exc}")
        return problemas
    if doc.csp != [CSP]:
        problemas.append(f"{nombre}: falta la CSP fija del ADR 0106 o es distinta")
    for tag, attrs in doc.etiquetas:
        if tag in PROHIBIDOS:
            problemas.append(f"{nombre}: <{tag}> no admitido")
        for atributo in attrs:
            if atributo == "style" or atributo.startswith("on"):
                problemas.append(f"{nombre}: atributo {_nombre(atributo)}= no admitido")
        if tag == "meta" and attrs.get("http-equiv", "").lower() in {"refresh", "set-cookie"}:
            problemas.append(f"{nombre}: <meta http-equiv> no admitido")
        refs = [attrs[a] for a in ATRIBUTOS_RECURSO if a in attrs]
        # El canonical (#685) es metadato, no un recurso que se cargue: se acota a ese rel.
        if tag == "link" and "href" in attrs and attrs.get("rel", "").lower() != "canonical":
            refs.append(attrs["href"])
        for valor in refs:
            for ref in (p.strip().split(" ")[0] for p in valor.split(",")):
                if ESQUEMA.match(ref) or ref.startswith(("/", "//")):
                    problemas.append(f"{nombre}: <{tag}> con un recurso no relativo")
                elif _destino_local(ruta, ref, raiz_sitio) is None:
                    problemas.append(f"{nombre}: <{tag}> con un recurso que no existe")
        if tag == "a" and "href" in attrs:
            href = attrs["href"]
            if ESQUEMA.match(href) or href.startswith("//"):
                if not href.startswith("https://") and href != CORREO:
                    problemas.append(f"{nombre}: enlace externo que no es https://")
            elif href.startswith("/"):
                problemas.append(f"{nombre}: enlace con ruta absoluta")
            elif _destino_local(ruta, href, raiz_sitio) is None:
                problemas.append(f"{nombre}: enlace a una ruta que no existe")
    return problemas


def _paginas_html(raiz_divulgacion: Path) -> list[Path]:
    """Páginas HTML de la sección."""
    return sorted(raiz_divulgacion.glob("*.html"))


def redireccion_esperada(raiz_divulgacion: Path, destino: str, titulo: str) -> str:
    """HTML exacto de una redirección estática (ADR 0182 §5) a `destino`."""
    ruta = (raiz_divulgacion / destino).resolve()
    relativa = ruta.relative_to(raiz_divulgacion.parent.resolve()).as_posix()
    canonico = DOMINIO + relativa + ("/" if destino.endswith("/") else "")
    return PLANTILLA_REDIRECCION.format(csp=CSP, destino=destino, titulo=titulo, canonico=canonico)


def problemas_redirecciones(raiz_divulgacion: Path, raiz_sitio: Path) -> list[str]:
    """Cada URL retirada es exactamente la plantilla de redirección: `meta refresh` inmediato al
    destino, `canonical` absoluto al destino, `noindex`, la CSP fija y un único enlace visible
    con el <h1> del destino. El destino debe existir en el sitio."""
    problemas: list[str] = []
    for otro in sorted(raiz_divulgacion.rglob("*")):
        if otro.suffix != ".html" or otro.stem not in REDIRECCIONES:
            problemas.append(f"{_nombre(otro.stem)}: en la carpeta solo hay redirecciones")
    for slug, destino in REDIRECCIONES.items():
        ruta = raiz_divulgacion / f"{slug}.html"
        if not ruta.is_file():
            problemas.append(f"{slug}: falta la redirección")
            continue
        fichero = _destino_local(ruta, destino, raiz_sitio)
        if fichero is None:
            problemas.append(f"{slug}: la redirección lleva a una ruta que no existe")
            continue
        doc = _analizar(fichero, "articulo")
        titulo = doc.h1[0] if len(doc.h1) == 1 else ""
        if ruta.read_text(encoding="utf-8") != redireccion_esperada(
            raiz_divulgacion, destino, titulo
        ):
            problemas.append(f"{slug}: la redirección no tiene la forma fija")
    return problemas


def problemas_navegacion(raiz_divulgacion: Path) -> list[str]:
    """CA1-CA2: portada con sus cuatro tarjetas y navegación común en las páginas."""
    problemas: list[str] = []
    titulos: dict[str, str] = {}
    paginas: dict[str, _Documento] = {}
    for slug in PAGINAS:
        ruta = raiz_divulgacion / f"{slug}.html"
        if not ruta.is_file():
            problemas.append(f"{slug}: falta la página")
            continue
        try:
            doc = _analizar(ruta, "articulo")
        except ValueError as exc:
            problemas.append(f"{slug}: {exc}")
            continue
        paginas[slug] = doc
        if len(doc.h1) != 1 or not doc.h1[0]:
            problemas.append(f"{slug}: el artículo no lleva exactamente un <h1>")
        else:
            titulos[slug] = doc.h1[0]
    # Secuencia de lectura: las páginas de PAGINAS y luego las de fuera (#1132), con su <h1>.
    secuencia: list[tuple[str, str]] = [(f"{slug}.html", titulos.get(slug, "")) for slug in PAGINAS]
    for href in SECUENCIA_FUERA:
        fuera = _destino_local(raiz_divulgacion / "index.html", href, raiz_divulgacion.parent)
        if fuera is None:
            problemas.append(f"index: la página de la secuencia {href} no existe")
            secuencia.append((href, ""))
            continue
        doc_fuera = _analizar(fuera, "articulo")
        secuencia.append((href, doc_fuera.h1[0] if len(doc_fuera.h1) == 1 else ""))
    indice = raiz_divulgacion / "index.html"
    if not indice.is_file():
        problemas.append("index: falta la portada")
    else:
        try:
            doc = _analizar(indice, "main")
        except ValueError as exc:
            problemas.append(f"index: {exc}")
        else:
            if doc.h1 != [TITULO_INDICE]:
                problemas.append("index: el <h1> no es «Conoce»")
            obtenidas = [
                (e.href, e.texto) for e in doc.enlaces if (e.href, e.texto) in set(TARJETAS)
            ]
            if obtenidas != list(TARJETAS) or len(doc.imagenes) != len(TARJETAS):
                problemas.append(
                    "index: la portada no tiene las cuatro tarjetas, en orden y con su imagen"
                )
            if len({i.src for i in doc.imagenes}) != len(doc.imagenes):
                problemas.append("index: dos tarjetas comparten imagen")
            for href, _ in doc_enlaces_locales(doc):
                if _destino_local(indice, href, raiz_divulgacion.parent) is None:
                    problemas.append("index: enlace a una ruta que no existe")
            if not _tiene_enlace(doc, *VOLVER):
                problemas.append("index: falta el enlace «Volver al mapa»")
            if any(e.rel in {"prev", "next"} for e in doc.enlaces):
                problemas.append("index: la portada no lleva anterior ni siguiente")
    for i, slug in enumerate(PAGINAS):
        pagina = paginas.get(slug)
        if pagina is None:
            continue
        for href, texto in (VOLVER, INDICE):
            if not _tiene_enlace(pagina, href, texto):
                problemas.append(f"{slug}: falta el enlace «{texto}»")
        for rel, vecino in (
            ("prev", secuencia[i - 1] if i > 0 else None),
            ("next", secuencia[i + 1] if i + 1 < len(secuencia) else None),
        ):
            enlaces = [e for e in pagina.enlaces if rel in e.rel.split()]
            if vecino is None:
                if enlaces:
                    problemas.append(f"{slug}: rel={rel} sobra")
                continue
            href, titulo = vecino
            nombre_vecino = href.removesuffix(".html")
            if (
                len(enlaces) != 1
                or enlaces[0].href != href
                or not titulo
                or not enlaces[0].texto.endswith(titulo)
            ):
                problemas.append(f"{slug}: rel={rel} no lleva a {nombre_vecino} con su <h1>")
    return problemas


def doc_enlaces_locales(doc: _Documento) -> list[tuple[str, str]]:
    return [(e.href, e.texto) for e in doc.enlaces if not ESQUEMA.match(e.href)]


def _tiene_enlace(doc: _Documento, href: str, texto: str) -> bool:
    return any(e.href == href and e.texto == texto for e in doc.enlaces)
