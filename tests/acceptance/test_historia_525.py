"""Historia #525: infraestructura de la sección de divulgación (ADR 0106).

Sin red ni navegador: los tests leen `site/divulgacion/` con `tests/site/divulgacion.py` y
prueban sus reglas con páginas sintéticas en un directorio temporal.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.acceptance.test_historia_114 import _bloque, _contraste, _variables
from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DIVULGACION = SITE / "divulgacion"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
INDEX = SITE / "index.html"
ESTILO = SITE / "estilo.css"
HOJA = DIVULGACION / "divulgacion.css"
# Plantilla común de las páginas de texto desde #602 (ADR 0108): cuerpo, cabecera, pie y foco.
PLANTILLA = SITE / "css" / "paginas.css"
TOKENS = SITE / "css" / "tokens.css"
ADR = RAIZ / "docs" / "adr"

TEXTO_SECRETO = "Texto de prueba que nunca debe salir en un mensaje"
COMENTARIO_OK = "https://github.com/murcialito/paso-comun/issues/530#issuecomment-123"


# --- utilidades ------------------------------------------------------------------------------


def _sitio(tmp_path: Path) -> Path:
    """Copia del sitio sin datos ni Leaflet: lo que las páginas enlazan."""
    destino = tmp_path / "site"
    shutil.copytree(SITE, destino, ignore=shutil.ignore_patterns("datos", "vendor"))
    return destino


def _div(tmp_path: Path) -> Path:
    """Copia de `divulgacion/` con todas las páginas «En preparación»: las pruebas sintéticas
    parten de ahí aunque una historia de contenido (p. ej. #529) ya haya publicado la suya."""
    div = _sitio(tmp_path) / "divulgacion"
    for ruta in div.glob("*.html"):
        texto = ruta.read_text(encoding="utf-8")
        if 'data-pc-estado="contenido"' not in texto:
            continue
        titulo = re.search(r"<h1>(.*?)</h1>", texto, re.DOTALL)
        assert titulo is not None
        articulo = re.search(r"<article[^>]*>.*?</article>", texto, re.DOTALL)
        assert articulo is not None
        sustituto = (
            articulo.group(0).split(">", 1)[0].replace("contenido", "en-preparacion")
            + ">\n"
            + f"    <h1>{titulo.group(1)}</h1>\n"
            + f'    <p class="pc-divulgacion__preparacion">{dv.EN_PREPARACION}</p>\n'
            + "  </article>"
        )
        texto = texto.replace(articulo.group(0), sustituto, 1)
        ruta.write_text(texto, encoding="utf-8")
    return div


def _reemplazar(ruta: Path, viejo: str, nuevo: str) -> None:
    texto = ruta.read_text(encoding="utf-8")
    assert viejo in texto, viejo
    ruta.write_text(texto.replace(viejo, nuevo, 1), encoding="utf-8")


def _con_contenido(div: Path, slug: str = "historia", cuerpo: str | None = None) -> Path:
    """Convierte una página en una página `contenido` con el cuerpo dado."""
    ruta = div / f"{slug}.html"
    texto = ruta.read_text(encoding="utf-8")
    texto = texto.replace('data-pc-estado="en-preparacion"', 'data-pc-estado="contenido"')
    texto = re.sub(
        r'<p class="pc-divulgacion__preparacion">.*?</p>',
        cuerpo if cuerpo is not None else f"<p>{TEXTO_SECRETO}.</p>",
        texto,
        flags=re.DOTALL,
    )
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def _marcas(tmp_path: Path, paginas: dict[str, dict[str, object]]) -> Path:
    ruta = tmp_path / "validaciones.json"
    ruta.write_text(
        json.dumps({"formato": dv.FORMATO_MARCAS, "paginas": paginas}, ensure_ascii=False),
        encoding="utf-8",
    )
    return ruta


def _marca(sha: str) -> dict[str, object]:
    return {"fecha": "2026-12-15", "comentario": COMENTARIO_OK, "sha256": sha}


def _imagen(
    div: Path, nombre: str = "mapa.png", procedencia: dict[str, str | None] | None = None
) -> Path:
    img = div / "img"
    img.mkdir(exist_ok=True)
    ruta = img / nombre
    ruta.write_bytes(b"\x89PNG\r\n\x1a\n" + nombre.encode())
    campos: dict[str, str | None] = {
        "fuente": "Fuente de prueba",
        "url": "https://example.org/mapa",
        "fecha_descarga": "2026-12-02",
        "licencia": "CC BY 4.0",
        "atribucion": "Imagen de prueba, CC BY 4.0",
        "redistribucion": "publicable",
        **(procedencia or {}),
    }
    datos = {k: v for k, v in campos.items() if v is not None}
    (img / f"{nombre}{dv.SUFIJO_PROCEDENCIA}").write_text(json.dumps(datos), encoding="utf-8")
    return ruta


FIGURA = (
    '<figure><img src="img/mapa.png" alt="Mapa de prueba">'
    "<figcaption>Leyenda. Imagen de prueba, CC BY 4.0</figcaption></figure>"
)


def _sin_comentarios(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _regla(css: str, selector: str) -> dict[str, str]:
    """Declaraciones de la primera regla con ese selector exacto fuera de `@media`."""
    sin_media = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", _sin_comentarios(css))
    for sel, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", sin_media):
        if [s.strip() for s in sel.split(",")] == [selector] or sel.strip() == selector:
            return {
                k.strip(): v.strip()
                for k, v in (d.split(":", 1) for d in cuerpo.split(";") if ":" in d)
            }
    raise AssertionError(f"sin regla {selector}")


def _temas() -> dict[str, dict[str, str]]:
    texto = TOKENS.read_text(encoding="utf-8")
    claro = _variables(_bloque(texto, ":root {"))
    return {
        "claro": claro,
        "oscuro": {**claro, **_variables(_bloque(texto, ':root:not([data-tema="claro"])'))},
        "oscuro forzado": {**claro, **_variables(_bloque(texto, ':root[data-tema="oscuro"]'))},
    }


def _tokens(valor: str) -> list[str]:
    return re.findall(r"var\((--[\w-]+)\)", valor)


# --- CA1 -------------------------------------------------------------------------------------


def test_ca1_indice_y_navegacion_comun(tmp_path: Path) -> None:
    """CA1. Dado el sitio publicado cuando se abre `divulgacion/` entonces hay un índice con las
    cinco páginas (que-es-una-via-pecuaria, historia, como-se-protegen, como-leer-el-mapa,
    vias-de-la-comarca) y una navegación común (anterior, siguiente, índice, volver al visor) en
    todas ellas."""
    assert dv.problemas_navegacion(DIVULGACION) == []
    assert (DIVULGACION / "index.html").is_file()
    for slug in dv.PAGINAS:
        assert (DIVULGACION / f"{slug}.html").is_file(), slug

    div = _div(tmp_path)
    _reemplazar(
        div / "historia.html",
        'rel="next" href="como-se-protegen.html"',
        'rel="next" href="como-leer-el-mapa.html"',
    )
    problemas = dv.problemas_navegacion(div)
    assert any(p.startswith("historia: rel=next") for p in problemas), problemas

    div = _div(tmp_path / "b")
    _reemplazar(
        div / "index.html", '<li><a href="historia.html">', '<li><a href="como-se-protegen.html">'
    )
    assert any(p.startswith("index:") for p in dv.problemas_navegacion(div))

    # Desde #602 el índice se alcanza con el enlace «Divulgación» de la navegación común del
    # sitio (cabecera, menú móvil y pie), no con un enlace «Índice» propio: se quitan los tres.
    div = _div(tmp_path / "c")
    ruta = div / "como-leer-el-mapa.html"
    texto = ruta.read_text(encoding="utf-8")
    assert texto.count('href="../divulgacion/"') == 3
    ruta.write_text(texto.replace('href="../divulgacion/"', 'href="../"'), encoding="utf-8")
    assert "como-leer-el-mapa: falta el enlace «Divulgación»" in dv.problemas_navegacion(div)

    div = _div(tmp_path / "d")
    _reemplazar(
        div / "que-es-una-via-pecuaria.html",
        "<h1>Qué es una vía pecuaria</h1>",
        "<h1>Otro título</h1>",
    )
    problemas = dv.problemas_navegacion(div)
    assert any(p.startswith("index:") for p in problemas)
    assert any(p.startswith("historia: rel=prev") for p in problemas)

    # #1132: la secuencia sigue fuera de la sección, en «Las vías» (`../vias/`, con su <h1>).
    assert dv.SECUENCIA_FUERA == ("../vias/",)
    div = _div(tmp_path / "e")
    _reemplazar(
        div / "como-leer-el-mapa.html", 'rel="next" href="../vias/"', 'rel="next" href="../"'
    )
    problemas = dv.problemas_navegacion(div)
    assert "como-leer-el-mapa: rel=next no lleva a ../vias/ con su <h1>" in problemas, problemas


# --- CA2 -------------------------------------------------------------------------------------


def test_ca2_paginas_en_preparacion_con_texto_generico() -> None:
    """CA2. Dado cada una de las cinco páginas cuando se abre antes de que su historia la redacte
    entonces muestra un texto genérico «En preparación», sin ninguna afirmación sobre vías,
    fincas ni personas."""
    for slug in dv.PAGINAS:
        pagina = dv.leer_pagina(DIVULGACION / f"{slug}.html")
        if pagina.estado != "en-preparacion":
            continue  # ya la redactó su historia de contenido (con su marca, CA4)
        assert pagina.slug == slug
        assert len(pagina.h1) == 1
        assert pagina.eventos == (f"T|{pagina.h1[0]}", f"T|{dv.EN_PREPARACION}"), slug
        assert pagina.descripcion.endswith("En preparación."), slug
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []
    prohibidas = ("finca", "propietari", "titular", "parcela", "ilegal", "usurpa", "cortad")
    for palabra in prohibidas:
        assert palabra not in dv.EN_PREPARACION.lower(), palabra


# --- CA3 -------------------------------------------------------------------------------------


def test_ca3_enlace_divulgacion_en_la_cabecera_del_visor() -> None:
    """CA3. Dado el visor cuando se abre entonces hay un enlace «Divulgación» (en el pie o la
    cabecera, a decidir en el diseño) que lleva al índice, con texto en el propio marcado (#185
    CA6) y `:focus-visible`.

    Desde #602 (ADR 0108) el enlace va en el menú común de la cabecera del visor
    (`<details id="menu">`), primero de la lista, en lugar de suelto: se comprueba ahí."""
    html = INDEX.read_text(encoding="utf-8")
    cabecera = re.search(r'<header class="pc-barra cabecera">(.*?)</header>', html, re.DOTALL)
    assert cabecera is not None
    menu = re.search(
        r'<details class="pc-menu" id="menu">.*?<ul class="pc-menu__lista">\s*'
        r'<li><a class="pc-menu__enlace" href="divulgacion/">Divulgación</a></li>',
        cabecera.group(1),
        re.DOTALL,
    )
    assert menu is not None, "falta el enlace «Divulgación» en el menú de la cabecera"
    assert (SITE / "divulgacion" / "index.html").is_file()
    css = ESTILO.read_text(encoding="utf-8")
    for selector in (".pc-menu__enlace", ".pc-menu__boton"):
        regla = _regla(css, selector)
        assert regla["min-height"] == "var(--tap)", selector
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", " ".join(regla.values()))
        assert "outline" not in regla
    # El foco es el `:focus-visible` global, que nadie quita para el menú.
    assert "var(--color-focus)" in _regla(css, ":focus-visible")["outline"]
    for selector, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", _sin_comentarios(css)):
        if "pc-menu" in selector:
            assert not re.search(r"outline\s*:\s*(none|0)", cuerpo), selector


# --- CA4 -------------------------------------------------------------------------------------


def test_ca4_pagina_con_contenido_exige_marca_y_huella(tmp_path: Path) -> None:
    """CA4. Dada una página de divulgación con contenido real cuando le falta la marca de
    validación del fundador, o su huella no coincide con el texto, entonces un test falla y el
    mensaje nombra la página (nunca copia el texto). Las páginas «En preparación» están
    exentas."""
    # El sitio real pasa con su fichero de marcas (las páginas con contenido, con su marca).
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []

    div = _div(tmp_path)
    # Con todas «En preparación» y sin fichero de marcas, pasan.
    assert dv.problemas_validacion(div, tmp_path / "no-existe.json") == []
    ruta = _con_contenido(div)
    calculada = dv.huella(dv.leer_pagina(ruta))
    sin_marca = dv.problemas_validacion(div, tmp_path / "no-existe.json")
    assert sin_marca == [
        f"historia: falta la marca de validación del fundador (huella calculada: {calculada})"
    ]

    distinta = dv.problemas_validacion(div, _marcas(tmp_path, {"historia": _marca("0" * 64)}))
    assert distinta == [
        f"historia: sha256: la huella no coincide con el texto (huella calculada: {calculada})"
    ]

    buena = dv.problemas_validacion(div, _marcas(tmp_path, {"historia": _marca(calculada)}))
    assert buena == []

    for mensaje in sin_marca + distinta:
        assert TEXTO_SECRETO not in mensaje
        assert "Historia de las vías pecuarias" not in mensaje


# --- CA5 -------------------------------------------------------------------------------------


def test_ca5_tokens_movil_temas_contraste_y_teclado() -> None:
    """CA5. Dado el diseño cuando se comparan las páginas con el visor entonces usan
    `css/tokens.css` y los componentes del sistema de diseño (sin colores literales, #166 CA5),
    son legibles en móvil y en modo claro y oscuro, y cumplen contraste WCAG AA y navegación por
    teclado."""
    # Desde #602 la plantilla (cuerpo, cabecera, pie, foco, saltar) vive en css/paginas.css,
    # común a Divulgación y a las páginas informativas; divulgacion.css queda con lo propio de la
    # sección. Se comprueban las dos hojas juntas, con los selectores nuevos.
    css = _sin_comentarios(
        PLANTILLA.read_text(encoding="utf-8") + "\n" + HOJA.read_text(encoding="utf-8")
    )
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", css)
    assert "var(--color-focus)" in _regla(css, ":focus-visible")["outline"]
    for selector, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if re.search(r"outline\s*:\s*(none|0)\b", cuerpo):
            raise AssertionError(f"{selector.strip()} quita el foco")
    assert "animation-duration: 0s" in _bloque(css, "@media (prefers-reduced-motion: reduce)")
    assert ":focus-visible" in _bloque(css, "@media (forced-colors: active)")
    # Columna de lectura: unos 70 caracteres (49rem a tamaño md), común al cuerpo y al pie.
    assert "--pc-columna: 49rem" in css
    assert _regla(css, ".pc-pagina")["max-width"] == "var(--pc-columna)"
    assert _regla(css, ".pc-divulgacion__paso")["min-height"] == "var(--tap)"
    assert _regla(css, ".pc-divulgacion__indice a")["min-height"] == "var(--tap)"
    assert _regla(css, ".pc-sitio-nav__enlace")["min-height"] == "var(--tap)"

    # Contraste: colores leídos de las reglas de la hoja (lección de #166).
    cuerpo = _regla(css, "body")
    fondo = _tokens(cuerpo["background"])[0]
    texto = _tokens(cuerpo["color"])[0]
    enlace = _tokens(_regla(css, "a")["color"])[0]
    apagado = _tokens(_regla(css, ".pc-sitio-pie")["color"])[0]
    superficies = {fondo, _tokens(_regla(css, ".pc-sitio-cabecera")["background"])[0]}
    superficies.add(_tokens(_regla(css, ".pc-sitio-pie")["background"])[0])
    superficies.add(_tokens(_regla(css, ".pc-divulgacion__paso")["background"])[0])
    fallos = []
    for tema, v in _temas().items():
        for bg in superficies:
            for fg in (texto, enlace, apagado):
                if _contraste(v[fg], v[bg]) < 4.5:
                    fallos.append(f"{tema}: {fg} sobre {bg}")
        saltar = _regla(css, ".pc-saltar")
        fg, bg = _tokens(saltar["color"])[0], _tokens(saltar["background"])[0]
        if _contraste(v[fg], v[bg]) < 4.5:
            fallos.append(f"{tema}: saltar")
    assert not fallos, fallos

    # #1132: las redirecciones estáticas no son páginas (forma fija en dv.problemas_redirecciones).
    for ruta in sorted(DIVULGACION.glob("*.html")):
        if ruta.stem in dv.REDIRECCIONES:
            continue
        html = ruta.read_text(encoding="utf-8")
        assert '<html lang="es">' in html
        assert '<link rel="stylesheet" href="../css/tokens.css">' in html, ruta.name
        assert html.index("../css/tokens.css") < html.index('href="../css/paginas.css"')
        assert html.index('href="../css/paginas.css"') < html.index('href="divulgacion.css"')
        viewport = re.search(r'<meta name="viewport" content="([^"]+)">', html)
        assert viewport is not None and viewport.group(1) == "width=device-width, initial-scale=1"
        assert '<a class="pc-saltar" href="#contenido">Saltar al contenido</a>' in html
        assert '<main id="contenido"' in html
        assert "tabindex" not in html  # orden de tabulación natural


# --- CA6 -------------------------------------------------------------------------------------


def test_ca6_sin_terceros_ni_cookies_ni_medicion() -> None:
    """CA6. Dado `site/` entera cuando se recorre entonces ninguna página nueva carga scripts,
    fuentes ni imágenes de terceros, no hay cookies ni medición añadida, y los tests de #85,
    #165, #166, #185 y #369 siguen en verde (módulos o botones nuevos ajustados en el mismo
    cambio, según las lecciones)."""
    assert dv.problemas_recursos(DIVULGACION, SITE) == []
    for ruta in sorted(DIVULGACION.rglob("*")):
        if ruta.is_file() and ruta.suffix in {".html", ".css"}:
            texto = ruta.read_text(encoding="utf-8").lower()
            for marca in ("<script", "cookie", "goatcounter", "medicion", "localstorage"):
                assert marca not in texto, (ruta.name, marca)
    # El visor no gana scripts: sigue con Leaflet y app.js. El bloque JSON-LD de #685 es un
    # bloque de datos (`type="application/ld+json"`), no se ejecuta: se acota solo a ese tipo.
    scripts = [
        s
        for s in re.findall(r"<script\b[^>]*>", INDEX.read_text(encoding="utf-8"))
        if 'type="application/ld+json"' not in s
    ]
    assert len(scripts) == 2, scripts
    resultado = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/acceptance/test_historia_85.py",
            "tests/acceptance/test_historia_165.py",
            "tests/acceptance/test_historia_166.py",
            "tests/acceptance/test_historia_185.py",
            "tests/acceptance/test_historia_369.py",
            "-q",
            "-m",
            "not integration and not red",
            "-p",
            "no:cacheprovider",
        ],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stdout[-4000:] + resultado.stderr[-2000:]


# --- CA7 -------------------------------------------------------------------------------------


def test_ca7_imagenes_con_procedencia_y_atribucion(tmp_path: Path) -> None:
    """CA7. Dada una imagen en una página de divulgación cuando se incluye entonces lleva
    atribución y licencia en un fichero de procedencia junto a ella, y un test rechaza una
    imagen sin ellas (el contenido de cada página decide qué imágenes usa)."""
    assert dv.problemas_imagenes(DIVULGACION) == []

    def caso(nombre: str, **procedencia: str | None) -> list[str]:
        div = _div(tmp_path / nombre)
        _imagen(div, procedencia=procedencia)
        _con_contenido(div, cuerpo=FIGURA)
        return dv.problemas_imagenes(div)

    assert caso("bien") == []
    sidecar = "img/mapa.png.procedencia.json"
    assert caso("sin-atribucion", atribucion=None) == [f"{sidecar}: atribucion: falta o está vacío"]
    assert caso("sin-licencia", licencia=None) == [f"{sidecar}: licencia: falta o está vacío"]
    assert caso("interna", redistribucion="solo_uso_interno") == [
        f"{sidecar}: redistribucion: no es publicable"
    ]

    div = _div(tmp_path / "sin-sidecar")
    _imagen(div).with_name("mapa.png" + dv.SUFIJO_PROCEDENCIA).unlink()
    _con_contenido(div, cuerpo=FIGURA)
    assert "img/mapa.png: imagen sin mapa.png.procedencia.json" in dv.problemas_imagenes(div)

    for extension in ("jpg", "svg"):
        div = _div(tmp_path / extension)
        _imagen(div, nombre=f"mapa.{extension}")
        _con_contenido(div, cuerpo=FIGURA.replace("mapa.png", f"mapa.{extension}"))
        problemas = dv.problemas_imagenes(div)
        assert f"img/mapa.{extension}: formato no admitido (solo PNG o WebP)" in problemas
        assert f"historia: img/mapa.{extension}: formato no admitido" in problemas

    div = _div(tmp_path / "sin-pie")
    _imagen(div)
    _con_contenido(div, cuerpo=FIGURA.replace("Imagen de prueba, CC BY 4.0", "Otra cosa"))
    assert dv.problemas_imagenes(div) == [
        "historia: img/mapa.png: el <figcaption> no lleva la atribución"
    ]

    div = _div(tmp_path / "suelta")
    _imagen(div)
    _con_contenido(div, cuerpo='<p>Texto</p><img src="img/mapa.png" alt="Mapa">')
    assert dv.problemas_imagenes(div) == ["historia: img/mapa.png: fuera de un <figure>"]

    div = _div(tmp_path / "sin-alt")
    _imagen(div)
    _con_contenido(div, cuerpo=FIGURA.replace('alt="Mapa de prueba"', 'alt=""'))
    assert dv.problemas_imagenes(div) == ["historia: img/mapa.png: alt vacío"]

    div = _div(tmp_path / "fuera-de-img")
    _imagen(div)
    shutil.copy(div / "img" / "mapa.png", div / "mapa.png")
    _con_contenido(div, cuerpo=FIGURA.replace('src="img/mapa.png"', 'src="mapa.png"'))
    assert "historia: una imagen del artículo no está en img/" in dv.problemas_imagenes(div)


# --- CA8 -------------------------------------------------------------------------------------


def test_ca8_lote_en_verde() -> None:
    """CA8. Dado el lote `uv run pytest`, `mypy`, `ruff` y `lint-imports` cuando se ejecutan
    entonces están en verde."""
    for orden in (
        [sys.executable, "-m", "ruff", "check", "tests/site/divulgacion.py", __file__],
        [sys.executable, "-m", "mypy", "tests/site/divulgacion.py", __file__],
    ):
        resultado = subprocess.run(orden, cwd=RAIZ, capture_output=True, text=True, check=False)
        assert resultado.returncode == 0, resultado.stdout[-3000:] + resultado.stderr[-2000:]
    # Sin Python de producción: el contrato de capas no cambia.
    assert not list((RAIZ / "src").rglob("*divulgacion*"))


# --- CA9 -------------------------------------------------------------------------------------


def test_ca9_en_preparacion_no_cuela_contenido(tmp_path: Path) -> None:
    """CA9. Dada una página con `data-pc-estado="en-preparacion"` cuando su artículo trae
    cualquier cosa además del título y el texto fijo `EN_PREPARACION` (otro texto, un enlace,
    una imagen) entonces el test falla nombrando la página: la exención de CA4 no se puede usar
    para colar contenido. Un `data-pc-estado` que no sea `en-preparacion` ni `contenido`, o una
    página sin artículo marcado, también falla."""
    preparacion = (
        '<p class="pc-divulgacion__preparacion">En preparación. Publicaremos esta página '
        "cuando su texto esté redactado y revisado.</p>"
    )
    no_marcas = tmp_path / "no-existe.json"
    colados = {
        "texto": preparacion + f"<p>{TEXTO_SECRETO}</p>",
        "enlace": preparacion + '<p><a href="https://example.org">x</a></p>',
        "texto-cambiado": preparacion.replace("revisado", "aprobado"),
        "comentario": preparacion + f"<!-- {TEXTO_SECRETO} -->",
        # Texto tras el último bloque y fuera de BLOQUES: debe entrar en la forma canónica.
        "div-final": preparacion + f"<div>{TEXTO_SECRETO}</div>",
        "span-final": preparacion + f"<span>{TEXTO_SECRETO}</span>",
        "texto-suelto-final": preparacion + TEXTO_SECRETO,
    }
    for nombre, cuerpo in colados.items():
        div = _div(tmp_path / nombre)
        _reemplazar(div / "historia.html", preparacion, cuerpo)
        problemas = dv.problemas_validacion(div, no_marcas)
        assert len(problemas) == 1 and problemas[0].startswith("historia: "), (nombre, problemas)
        assert TEXTO_SECRETO not in problemas[0]

    div = _div(tmp_path / "imagen")
    _imagen(div)
    _reemplazar(div / "historia.html", preparacion, preparacion + FIGURA)
    problemas = dv.problemas_validacion(div, no_marcas)
    assert problemas == [
        "historia: una página «En preparación» solo lleva su <h1> y el texto fijo EN_PREPARACION"
    ]

    div = _div(tmp_path / "fuera")
    _reemplazar(div / "historia.html", "</article>", f"</article><p>{TEXTO_SECRETO}</p>")
    assert dv.problemas_validacion(div, no_marcas) == [
        "historia: texto en <main> fuera del artículo"
    ]

    div = _div(tmp_path / "estado")
    _reemplazar(
        div / "historia.html", 'data-pc-estado="en-preparacion"', 'data-pc-estado="borrador"'
    )
    assert dv.problemas_validacion(div, no_marcas) == [
        "historia: data-pc-estado no es en-preparacion ni contenido"
    ]

    div = _div(tmp_path / "sin-articulo")
    _reemplazar(div / "historia.html", ' data-pc-pagina="historia"', "")
    assert dv.problemas_validacion(div, no_marcas) == ["historia: sin artículo con data-pc-pagina"]

    div = _div(tmp_path / "dos")
    _reemplazar(
        div / "historia.html",
        "</article>",
        '</article><article data-pc-pagina="historia" data-pc-estado="contenido"></article>',
    )
    assert dv.problemas_validacion(div, no_marcas) == [
        "historia: más de un elemento con data-pc-pagina"
    ]

    div = _div(tmp_path / "otro-slug")
    _reemplazar(
        div / "historia.html", 'data-pc-pagina="historia"', 'data-pc-pagina="como-se-protegen"'
    )
    assert dv.problemas_validacion(div, no_marcas) == [
        "historia: data-pc-pagina no coincide con el nombre del fichero"
    ]


# --- CA10 ------------------------------------------------------------------------------------


def test_ca10_marcas_mal_formadas_o_huerfanas(tmp_path: Path) -> None:
    """CA10. Dado `curated/divulgacion/validaciones.json` cuando una marca nombra una página que
    no existe, una página «En preparación» (marca huérfana), trae una clave fuera de la lista
    cerrada, una fecha que no es `AAAA-MM-DD`, un `comentario` que no es un enlace a un
    comentario o revisión de `github.com/murcialito/paso-comun`, o un `sha256` que no son 64
    hexadecimales, entonces el test falla nombrando la página y el campo, nunca el valor. Sin
    fichero no hay marcas (y las cinco páginas «En preparación» pasan)."""
    assert dv.leer_marcas(tmp_path / "no-existe.json") == {}

    div = _div(tmp_path)
    assert dv.problemas_validacion(div, tmp_path / "no-existe.json") == []
    ruta = _con_contenido(div)
    buena = dv.huella(dv.leer_pagina(ruta))
    raro = "VALOR-RECHAZADO-123"

    def problemas(marca: dict[str, object], slug: str = "historia") -> list[str]:
        paginas: dict[str, dict[str, object]] = {"historia": _marca(buena)}
        paginas[slug] = marca
        return dv.problemas_validacion(div, _marcas(tmp_path, paginas))

    casos: list[tuple[dict[str, object], str, list[str]]] = [
        (_marca(buena), "que-no-existe", ["que-no-existe: marca de una página que no existe"]),
        (
            _marca(buena),
            "como-se-protegen",
            ["como-se-protegen: marca huérfana (la página está «En preparación»)"],
        ),
        ({**_marca(buena), "nota": raro}, "historia", ["historia: nota: clave fuera de la lista"]),
        (
            {**_marca(buena), "fecha": raro},
            "historia",
            ["historia: fecha: no es una fecha AAAA-MM-DD"],
        ),
        (
            {**_marca(buena), "fecha": "2026-13-40"},
            "historia",
            ["historia: fecha: no es una fecha AAAA-MM-DD"],
        ),
        (
            {
                **_marca(buena),
                "comentario": f"https://github.com/otro/repo/issues/1#issuecomment-{raro}",
            },
            "historia",
            [
                "historia: comentario: no es un enlace a un comentario o una revisión de "
                "github.com/murcialito/paso-comun"
            ],
        ),
        (
            {**_marca(buena), "comentario": "https://github.com/murcialito/paso-comun/issues/530"},
            "historia",
            [
                "historia: comentario: no es un enlace a un comentario o una revisión de "
                "github.com/murcialito/paso-comun"
            ],
        ),
        (
            {**_marca(buena), "sha256": raro},
            "historia",
            ["historia: sha256: no son 64 hexadecimales en minúscula"],
        ),
        (
            {"fecha": "2026-12-15", "comentario": COMENTARIO_OK},
            "historia",
            ["historia: sha256: falta"],
        ),
    ]
    for marca, slug, esperado in casos:
        obtenido = problemas(marca, slug)
        assert obtenido == esperado, (slug, marca, obtenido)
        assert all(raro not in p for p in obtenido)

    revision = {
        **_marca(buena),
        "comentario": "https://github.com/murcialito/paso-comun/pull/9#pullrequestreview-77",
    }
    assert problemas(revision) == []

    # Errores del fichero entero.
    roto = tmp_path / "roto.json"
    roto.write_text("{", encoding="utf-8")
    assert dv.problemas_validacion(div, roto) == ["roto.json: no es un JSON válido en UTF-8"]
    roto.write_text(json.dumps({"formato": "otro@1", "paginas": {}}), encoding="utf-8")
    assert dv.problemas_validacion(div, roto) == [f"roto.json: formato: no es {dv.FORMATO_MARCAS}"]
    roto.write_text(
        json.dumps({"formato": dv.FORMATO_MARCAS, "paginas": {}, "extra": raro}), encoding="utf-8"
    )
    assert dv.problemas_validacion(div, roto) == ["roto.json: claves fuera de la lista: extra"]


# --- CA11 ------------------------------------------------------------------------------------


def test_ca11_huella_sensible_al_texto_y_estable_al_marcado(tmp_path: Path) -> None:
    """CA11. Dado el cálculo de la huella (`tests/site/divulgacion.py`) cuando se prueba con
    páginas sintéticas en un directorio temporal entonces: una página con su marca pasa;
    cambiar un carácter del texto, el `href` de un enlace, el `alt` de una imagen o un byte de
    la imagen la hace fallar; cambiar solo el marcado (una clase, la sangría, un `<section>`
    envolvente, una entidad por su carácter) no cambia la huella. El mensaje de fallo da la
    huella calculada (para copiarla tras comprobar el texto), nunca el texto."""
    cuerpo = (
        "\n    <h2>Un apartado</h2>\n    <p>Un texto con <em>énfasis</em> y una "
        '<a href="https://www.boe.es/buscar/act.php?id=BOE-A-1995-7595">cita</a>.</p>\n    '
        + FIGURA
    )
    div = _div(tmp_path)
    _imagen(div)
    ruta = _con_contenido(div, cuerpo=cuerpo)
    original = dv.leer_pagina(ruta)
    base = dv.huella(original)
    assert base == hashlib.sha256(dv.forma_canonica(original).encode("utf-8")).hexdigest()
    assert dv.forma_canonica(original).splitlines() == [
        f"TITULO|{original.titulo}",
        f"DESCRIPCION|{original.descripcion}",
        "T|Historia de las vías pecuarias",
        "T|Un apartado",
        "T|Un texto con énfasis y una",
        "A|https://www.boe.es/buscar/act.php?id=BOE-A-1995-7595",
        "T|cita",
        "T|.",
        "I|img/mapa.png|Mapa de prueba|"
        + hashlib.sha256((div / "img" / "mapa.png").read_bytes()).hexdigest(),
        "T|Leyenda. Imagen de prueba, CC BY 4.0",
    ]
    marcas = _marcas(tmp_path, {"historia": _marca(base)})
    assert dv.problemas_validacion(div, marcas) == []

    texto = ruta.read_text(encoding="utf-8")
    estables = {
        "clase": texto.replace("<h2>", '<h2 class="pc-otra">'),
        "sangria": texto.replace("\n    <h2>", "\n\n          <h2>").replace("<p>Un", "<p>\n  Un"),
        "section": texto.replace("<h2>Un apartado</h2>", "<section><h2>Un apartado</h2>").replace(
            "</figure>", "</figure></section>"
        ),
        "entidad": texto.replace("énfasis", "&eacute;nfasis"),
        "nfd": texto.replace("énfasis", "énfasis"),
    }
    for nombre, variante in estables.items():
        ruta.write_text(variante, encoding="utf-8")
        assert dv.huella(dv.leer_pagina(ruta)) == base, nombre

    sensibles = {
        "caracter": texto.replace("Un texto", "Un textos"),
        "href": texto.replace("BOE-A-1995-7595", "BOE-A-1995-7596"),
        "alt": texto.replace('alt="Mapa de prueba"', 'alt="Mapa de pruebas"'),
        "titulo": texto.replace("<title>Historia", "<title>Historias"),
        # Texto final fuera de un bloque (tras la última figura): también cuenta en la huella.
        "div-final": texto.replace("</figure>", "</figure><div>Coda</div>"),
        "texto-suelto-final": texto.replace("</figure>", "</figure>Coda"),
    }
    for nombre, variante in sensibles.items():
        ruta.write_text(variante, encoding="utf-8")
        nueva = dv.huella(dv.leer_pagina(ruta))
        assert nueva != base, nombre
        problemas = dv.problemas_validacion(div, marcas)
        assert problemas == [
            f"historia: sha256: la huella no coincide con el texto (huella calculada: {nueva})"
        ], nombre
        assert "Un texto" not in problemas[0]

    ruta.write_text(texto, encoding="utf-8")
    imagen = div / "img" / "mapa.png"
    imagen.write_bytes(imagen.read_bytes() + b"\x00")
    assert dv.huella(dv.leer_pagina(ruta)) != base
    assert len(dv.problemas_validacion(div, marcas)) == 1


# --- CA12 ------------------------------------------------------------------------------------


def test_ca12_csp_sin_scripts_ni_estilos_en_linea(tmp_path: Path) -> None:
    """CA12. Dada cada página de `site/divulgacion/` cuando se revisa su `<head>` entonces lleva
    la CSP fija del ADR (`default-src 'none'`, sin `unsafe-inline` ni `unsafe-eval`) y no hay
    `<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`, atributos `style=` ni `on…=`; las
    hojas, iconos e imágenes son rutas relativas a ficheros que existen en `site/`. Los enlaces
    de navegación externos (citas) son `https://`."""
    assert "default-src 'none'" in dv.CSP and "unsafe" not in dv.CSP
    assert dv.problemas_recursos(DIVULGACION, SITE) == []
    for ruta in sorted(DIVULGACION.glob("*.html")):
        assert f'<meta http-equiv="Content-Security-Policy" content="{dv.CSP}">' in (
            ruta.read_text(encoding="utf-8")
        ), ruta.name

    adr = sorted(ADR.glob("0106-*.md"))
    assert len(adr) == 1 and dv.CSP in adr[0].read_text(encoding="utf-8")

    casos = {
        "script": ("</head>", "<script>alert(1)</script></head>", "historia: <script> no admitido"),
        "style": ("</head>", "<style>p{}</style></head>", "historia: <style> no admitido"),
        "iframe": (
            "</main>",
            '<iframe src="x.html"></iframe></main>',
            "historia: <iframe> no admitido",
        ),
        "object": ("</main>", "<object></object></main>", "historia: <object> no admitido"),
        "embed": ("</main>", "<embed></main>", "historia: <embed> no admitido"),
        "style=": ("<h1>", '<h1 style="color:red">', "historia: atributo style= no admitido"),
        "onclick": ("<h1>", '<h1 onclick="x()">', "historia: atributo onclick= no admitido"),
        "csp": (
            "default-src 'none';",
            "default-src 'none' 'unsafe-inline';",
            "historia: falta la CSP fija del ADR 0106 o es distinta",
        ),
        "hoja-externa": (
            'href="divulgacion.css"',
            'href="https://cdn.example.org/a.css"',
            "historia: <link> con un recurso no relativo",
        ),
        "hoja-inexistente": (
            'href="divulgacion.css"',
            'href="otra.css"',
            "historia: <link> con un recurso que no existe",
        ),
        "icono-raiz": (
            'href="../favicon.svg"',
            'href="/favicon.svg"',
            "historia: <link> con un recurso no relativo",
        ),
        "http": (
            'href="https://github.com/murcialito/paso-comun"',
            'href="http://github.com/murcialito/paso-comun"',
            "historia: enlace externo que no es https://",
        ),
        # Desde #602 el regreso al mapa es el enlace «Mapa» de la navegación común.
        "javascript": (
            'href="../">Mapa',
            'href="javascript:x()">Mapa',
            "historia: enlace externo que no es https://",
        ),
    }
    for nombre, (viejo, nuevo, esperado) in casos.items():
        sitio = _sitio(tmp_path / nombre)
        _reemplazar(sitio / "divulgacion" / "historia.html", viejo, nuevo)
        problemas = dv.problemas_recursos(sitio / "divulgacion", sitio)
        assert esperado in problemas, (nombre, problemas)

    sitio = _sitio(tmp_path / "js")
    (sitio / "divulgacion" / "extra.js").write_text("", encoding="utf-8")
    assert "extra.js: tipo de fichero no admitido" in dv.problemas_recursos(
        sitio / "divulgacion", sitio
    )
    sitio = _sitio(tmp_path / "url-css")
    hoja = sitio / "divulgacion" / "divulgacion.css"
    hoja.write_text(
        hoja.read_text(encoding="utf-8") + "\nb { background: url(https://x.org/a.png); }"
    )
    assert "divulgacion.css: url() no relativa" in dv.problemas_recursos(
        sitio / "divulgacion", sitio
    )
