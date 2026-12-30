"""Historia #602: páginas informativas (Quiénes somos, Cómo funciona, Colabora, Contacto) y
navegación común del sitio (ADR 0108, diseño en `docs/diseno/paginas-informativas.md`).

Sin red ni navegador: los tests leen `site/` con `tests/site/paginas.py` (que reutiliza la forma
canónica y la huella de `tests/site/divulgacion.py`, ADR 0106) y prueban sus reglas sobre copias
del sitio alteradas en un directorio temporal. Las capturas de escritorio y móvil, en claro y en
oscuro, están en `docs/diseno/capturas/602/` (CA7).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.acceptance.test_historia_114 import _bloque, _contraste, _variables
from tests.site import divulgacion as dv
from tests.site import paginas as pg

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
MARCAS = RAIZ / "curated" / "paginas" / "validaciones.json"
PLANTILLA = SITE / "css" / "paginas.css"
TOKENS = SITE / "css" / "tokens.css"
ESTILO = SITE / "estilo.css"
CASOS = RAIZ / "docs" / "validacion" / "casos.json"
CONGELADO = RAIZ / "docs" / "validacion" / "CONGELADO.md"
ADR = RAIZ / "docs" / "adr"
COMENTARIO_OK = "https://github.com/murcialito/paso-comun/issues/602#issuecomment-123"


# --- utilidades ------------------------------------------------------------------------------


def _sitio(tmp_path: Path) -> Path:
    """Copia del sitio sin datos ni Leaflet: lo que las páginas enlazan."""
    destino = tmp_path / "site"
    shutil.copytree(SITE, destino, ignore=shutil.ignore_patterns("datos", "vendor"))
    return destino


def _reemplazar(ruta: Path, viejo: str, nuevo: str, veces: int = 1) -> None:
    texto = ruta.read_text(encoding="utf-8")
    assert viejo in texto, viejo
    ruta.write_text(texto.replace(viejo, nuevo, veces), encoding="utf-8")


def _pagina(slug: str, raiz: Path = SITE) -> dv.Pagina:
    return dv.leer_pagina(raiz / slug / "index.html")


def _texto(slug: str) -> str:
    """Texto visible del artículo, colapsado."""
    eventos = _pagina(slug).eventos
    return " ".join(" ".join(e[2:] for e in eventos if e.startswith("T|")).split())


def _enlaces(slug: str) -> list[str]:
    return [e[2:] for e in _pagina(slug).eventos if e.startswith("A|")]


def _sin_comentarios(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _regla(css: str, selector: str) -> dict[str, str]:
    """Declaraciones de la primera regla con ese selector exacto fuera de `@media`."""
    sin_media = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", _sin_comentarios(css))
    for sel, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", sin_media):
        if sel.strip() == selector:
            return {
                k.strip(): v.strip()
                for k, v in (d.split(":", 1) for d in cuerpo.split(";") if ":" in d)
            }
    raise AssertionError(f"sin regla {selector}")


def _token(valor: str) -> str:
    encontrado = re.search(r"var\((--[\w-]+)\)", valor)
    assert encontrado is not None, valor
    return encontrado.group(1)


def _temas() -> dict[str, dict[str, str]]:
    texto = TOKENS.read_text(encoding="utf-8")
    claro = _variables(_bloque(texto, ":root {"))
    return {
        "claro": claro,
        "oscuro": {**claro, **_variables(_bloque(texto, ':root:not([data-tema="claro"])'))},
        "oscuro forzado": {**claro, **_variables(_bloque(texto, ':root[data-tema="oscuro"]'))},
    }


# --- CA1 -------------------------------------------------------------------------------------


def test_ca1_navegacion_comun_en_todo_el_sitio(tmp_path: Path) -> None:
    """CA1. Dado cualquier página del sitio (visor y divulgación incluidos), cuando la persona
    busca más información, entonces encuentra una navegación común hacia Quiénes somos,
    Metodología, Colabora y Contacto.

    En las páginas de texto: la misma lista (Mapa, Divulgación, Cómo funciona, Colabora, Quiénes
    somos, Contacto) en la cabecera de escritorio, en el menú móvil y en el pie, con
    `aria-current` solo en la sección actual. En el visor: el menú de la cabecera."""
    assert pg.problemas_navegacion(SITE) == []
    textos = [t for _, t in pg.SECCIONES]
    for rotulo in ("Quiénes somos", "Cómo funciona", "Colabora", "Contacto"):
        assert rotulo in textos
    # «Cómo funciona» en el menú, /metodologia/ en la URL (decisión del fundador).
    assert ("metodologia/", "Cómo funciona") in pg.SECCIONES

    sitio = _sitio(tmp_path / "orden")
    _reemplazar(
        sitio / "colabora" / "index.html",
        '<li><a class="pc-sitio-nav__enlace" href="../metodologia/">Cómo funciona</a></li>',
        "",
    )
    assert (
        "colabora/index.html: cabecera: los destinos o el orden no son los de la navegación común"
    ) in pg.problemas_navegacion(sitio)

    sitio = _sitio(tmp_path / "actual")
    _reemplazar(sitio / "contacto" / "index.html", ' aria-current="page"', "", veces=2)
    problemas = pg.problemas_navegacion(sitio)
    assert "contacto/index.html: cabecera: aria-current no marca solo la página actual" in problemas
    assert "contacto/index.html: menú: aria-current no marca solo la página actual" in problemas

    sitio = _sitio(tmp_path / "pie")
    _reemplazar(
        sitio / "divulgacion" / "historia.html",
        " · Asociación Paso Común (en constitución)",
        "",
    )
    problemas = pg.problemas_navegacion(sitio)
    assert "divulgacion/historia.html: el pie no empieza por el texto común" in problemas

    sitio = _sitio(tmp_path / "visor")
    _reemplazar(
        sitio / "index.html",
        '<li><a class="pc-menu__enlace" href="quienes-somos/">Quiénes somos</a></li>',
        "",
    )
    problemas = pg.problemas_navegacion(sitio)
    assert "index.html: menú: los destinos o el orden no son los de la navegación común" in (
        problemas
    )

    sitio = _sitio(tmp_path / "sin-pagina")
    shutil.rmtree(sitio / "quienes-somos")
    assert "quienes-somos/index.html: falta la página" in pg.problemas_navegacion(sitio)


# --- CA2 -------------------------------------------------------------------------------------


def test_ca2_quienes_somos() -> None:
    """CA2. Quiénes somos presenta la Asociación Paso Común (en constitución), sus fines y
    principios (sin ánimo de lucro, independencia, transparencia, indicios y nunca dictámenes,
    nunca se nombra a propietarios), sin nombres de personas.

    Decisiones del fundador: el equipo se describe como «un conjunto de ciudadanos», sin
    número de fundadores ni quién paga el dominio; sin número de registro ni NIF inventados."""
    texto = _texto("quienes-somos")
    assert _pagina("quienes-somos").h1 == ("Quiénes somos",)
    assert "un conjunto de ciudadanos" in texto
    assert "La Asociación Paso Común está en constitución" in texto
    for principio in (
        "Sin ánimo de lucro.",
        "Independencia.",
        "Transparencia.",
        "Por comprobar, nunca dictámenes.",
        "Revisión humana.",
        "No identificamos a personas.",
        "No damos dictámenes.",
    ):
        assert principio in texto, principio
    assert "no recoge ni publica quién posee cada finca" in texto
    # Sin personas ni datos de la asociación que aún no existen.
    for prohibido in ("fundador", "presidente", "secretari", "tesorer", "dominio", "NIF:"):
        assert prohibido.lower() not in texto.lower(), prohibido
    assert not re.search(r"\b\d+\s+(personas|fundador|socios|miembros)", texto)
    assert not re.search(r"\b[A-Z]\d{7}[A-Z0-9]\b|\b\d{8}[A-Z]\b", texto)  # NIF o DNI
    # El pie de todas las páginas nombra la asociación en constitución (CA1 lo comprueba).
    assert pg.PIE_FIJO[0] == "Paso Común · Asociación Paso Común (en constitución)"


# --- CA3 -------------------------------------------------------------------------------------


def test_ca3_como_funciona() -> None:
    """CA3. Metodología explica, en lenguaje llano y con enlaces a las fuentes, de dónde salen
    los trazados (vías pecuarias, red del IGN, cartografía histórica), cómo se detecta un
    indicio, la revisión humana, la medición y sus límites.

    La medición publica el tamaño del conjunto y sus límites, no la lista de casos; los números
    salen de `docs/validacion/casos.json`, así que el texto no puede quedarse atrás."""
    pagina = _pagina("metodologia")
    texto = _texto("metodologia")
    assert pagina.h1 == ("Cómo funciona",)
    html = (SITE / "metodologia" / "index.html").read_text(encoding="utf-8")
    for ancla in (
        "fuentes",
        "indicios",
        "confianza",
        "tramos",
        "revision",
        "medicion",
        "limites",
    ):
        assert f'id="{ancla}"' in html, ancla
        assert f'href="#{ancla}"' in html, ancla  # «En esta página»
    for fuente in ("Vías pecuarias", "Camino actual", "Cartografía histórica", "Catastro"):
        assert fuente in texto, fuente
    enlaces = _enlaces("metodologia")
    externos = [e for e in enlaces if e.startswith("https://")]
    assert any("comunidad.madrid" in e for e in externos), externos  # IDEM
    assert any("ign.es" in e for e in externos), externos
    assert any("cnig.es" in e for e in externos), externos
    # Cartografía histórica: hoy da las imágenes de comparación; su capa, en preparación.
    assert "Hoy dan las imágenes de comparación" in texto
    assert "Una capa propia con los trazados de los mapas antiguos está en preparación" in texto
    for tipo in (
        "Trazado en una fuente y no en otra.",
        "Desplazamiento entre fuentes.",
        "Cobertura parcial entre fuentes.",
    ):
        assert tipo in texto, tipo
    assert "ninguna inteligencia artificial" in texto
    assert "Una persona revisa cada tramo revisado a mano antes de publicarlo." in texto

    casos = json.loads(CASOS.read_text(encoding="utf-8"))["casos"]
    en_zona = sum(1 for c in casos if c["ambito"] == "hito")
    assert f"Tiene {len(casos)} casos, {en_zona} de ellos en la zona en la que trabajamos" in texto
    fecha = re.search(r"^fecha: (\d{4})-11-(\d{2})$", CONGELADO.read_text(encoding="utf-8"), re.M)
    assert fecha is not None
    assert f"El conjunto se congeló el {int(fecha.group(2))} de noviembre de {fecha.group(1)}" in (
        texto
    )
    assert "No publicamos la lista de casos" in texto
    for caso in casos:  # ni identificadores ni descripciones de los casos
        assert caso["id"] not in html
        assert caso["tramo_descripcion"][:40] not in texto
    for limite in ("julio de 2023", "25 cm por píxel", "inventario de caminos"):
        assert limite in texto, limite


# --- CA4 -------------------------------------------------------------------------------------


def test_ca4_colabora() -> None:
    """CA4. Colabora explica las formas de ayudar (avisos ciudadanos, verificar sobre el terreno,
    código y datos en GitHub, asociaciones y ayuntamientos), sin pagos a particulares (ADR 0056).

    Los avisos ciudadanos aún no existen: llevan «Próximamente». La revisión voluntaria se
    menciona de forma genérica."""
    texto = _texto("colabora")
    html = (SITE / "colabora" / "index.html").read_text(encoding="utf-8")
    tarjetas = re.findall(r'<div class="pc-tarjeta">\s*<h3>([^<]+)</h3>', html)
    assert tarjetas == [
        "Comprueba un tramo sobre el terreno",
        "Envía un aviso sobre un tramo",
        "Aporta casos documentados",
        "Ayuda a revisar",
        "Código y datos",
        "Asociaciones y ayuntamientos",
    ]
    aviso = html[html.index("Envía un aviso sobre un tramo") :]
    aviso = aviso[: aviso.index("</li>")]
    assert '<span class="pc-estado pc-estado--proximamente">Próximamente</span>' in aviso
    assert "https://github.com/murcialito/paso-comun" in _enlaces("colabora")
    # ADR 0056: la colaboración es altruista; no se habla de pagos porque no los hay
    # (fundador, 2026-12-05).
    assert "colaboración altruista" in texto
    assert "Por ahora no aceptamos donaciones" in texto
    for medio in ("paypal", "bizum", "iban", "patreon", "transferencia", "€"):
        assert medio not in texto.lower(), medio


# --- CA5 -------------------------------------------------------------------------------------


def test_ca5_contacto() -> None:
    """CA5. Contacto muestra `contacto@pasocomun.org` y remite a los avisos para tramos
    concretos y a GitHub para lo técnico.

    Decisiones del fundador: los tramos van por correo con el enlace de «Copiar enlace» y se
    anuncian los avisos ciudadanos como «Próximamente»; sobre privacidad, solo la frase corta."""
    texto = _texto("contacto")
    html = (SITE / "contacto" / "index.html").read_text(encoding="utf-8")
    enlaces = _enlaces("contacto")
    assert "mailto:contacto@pasocomun.org" in enlaces
    assert '<a href="mailto:contacto@pasocomun.org">contacto@pasocomun.org</a>' in html
    assert "«Copiar enlace»" in texto
    assert "Próximamente" in texto and "aviso ciudadano" in texto
    assert any(e.startswith("https://github.com/murcialito/paso-comun") for e in enlaces)
    assert "Usamos tu dirección solo para responderte; no la publicamos ni la cedemos." in texto
    assert "<form" not in html and "<input" not in html  # sin formulario: el sitio es estático
    # «Copiar enlace» existe de verdad en la ficha del visor.
    assert 'copiarEnlace: "Copiar enlace"' in (SITE / "config.js").read_text(encoding="utf-8")


# --- CA6 -------------------------------------------------------------------------------------


def test_ca6_lenguaje_sin_vetadas_ni_referencias(tmp_path: Path) -> None:
    """CA6 (lenguaje). Ninguna palabra vetada, ni siquiera en negativo, ni nada con forma de
    referencia catastral en el texto visible, los `alt`, las etiquetas accesibles y los
    metadatos de las páginas de texto (informativas y Divulgación)."""
    assert pg.problemas_lenguaje(SITE) == []

    sitio = _sitio(tmp_path / "negativo")
    _reemplazar(
        sitio / "quienes-somos" / "index.html",
        "<p>Hasta entonces no aceptamos dinero.</p>",
        "<p>Hasta entonces no aceptamos dinero. Nada de esto es ilegal.</p>",
    )
    assert pg.problemas_lenguaje(sitio) == ["quienes-somos/index.html: palabra vetada «ilegal»"]

    sitio = _sitio(tmp_path / "etiqueta")
    _reemplazar(
        sitio / "contacto" / "index.html",
        'aria-label="Pie"',
        'aria-label="Pie para el propietario"',
    )
    assert "contacto/index.html: palabra vetada «propietario»" in pg.problemas_lenguaje(sitio)

    sitio = _sitio(tmp_path / "catastro")
    _reemplazar(
        sitio / "metodologia" / "index.html",
        "Ya hay tramos revisados publicados en algunos municipios.",
        "Ya hay tramos revisados publicados en algunos municipios: 28043A01200034.",
    )
    assert pg.problemas_lenguaje(sitio) == [
        "metodologia/index.html: algo con forma de referencia catastral"
    ]


def test_ca6_sitio_estatico_csp_enlaces_y_peso(tmp_path: Path) -> None:
    """CA6 (sitio). Sitio estático sin backend ni compilación: cada página es su `index.html`
    con la CSP de Divulgación, sin scripts ni estilos en línea, con recursos locales que existen
    y enlaces internos válidos; el sitio construido pasa el script de peso."""
    assert pg.problemas_recursos(SITE) == []
    for slug in pg.PAGINAS:
        html = (SITE / slug / "index.html").read_text(encoding="utf-8")
        assert f'<meta http-equiv="Content-Security-Policy" content="{dv.CSP}">' in html, slug
        assert "<script" not in html.lower(), slug

    casos = {
        "script": ("</head>", "<script>alert(1)</script></head>", "<script> no admitido"),
        "hoja-externa": (
            'href="../css/paginas.css"',
            'href="https://cdn.example.org/a.css"',
            "<link> con un recurso no relativo",
        ),
        "enlace-roto": (
            'href="../colabora/"',
            'href="../colaborar/"',
            "enlace a una ruta que no existe",
        ),
        "http": (
            'href="https://github.com/murcialito/paso-comun"',
            'href="http://github.com/murcialito/paso-comun"',
            "enlace externo que no es https://",
        ),
    }
    for nombre, (viejo, nuevo, esperado) in casos.items():
        sitio = _sitio(tmp_path / nombre)
        _reemplazar(sitio / "colabora" / "index.html", viejo, nuevo)
        problemas = pg.problemas_recursos(sitio)
        assert any(p.startswith("colabora/") and esperado in p for p in problemas), (
            nombre,
            problemas,
        )
    sitio = _sitio(tmp_path / "extra")
    (sitio / "contacto" / "enviar.js").write_text("", encoding="utf-8")
    assert "contacto: ficheros fuera de index.html" in pg.problemas_recursos(sitio)

    destino = tmp_path / "_site"
    construir = subprocess.run(
        [sys.executable, str(RAIZ / "scripts" / "construir_sitio.py"), str(SITE), str(destino)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert construir.returncode == 0, construir.stderr
    for slug in pg.PAGINAS:
        assert (destino / slug / "index.html").is_file(), slug
    assert (destino / "css" / "paginas.css").is_file()
    peso = subprocess.run(
        [sys.executable, str(RAIZ / "scripts" / "comprobar_peso_sitio.py"), str(destino)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert peso.returncode == 0, peso.stdout + peso.stderr


def test_ca6_visor_sin_error_por_el_kit_no_publicado() -> None:
    """CA6 (visor sin errores). El visor solo pide `datos/kit/indice.json` si el kit está
    publicado: `CONFIG.kit.publicado` coincide con la existencia del fichero, así que una visita
    sin kit no deja un 404 ni un error en la consola (decisión del fundador en #602)."""
    config = (SITE / "config.js").read_text(encoding="utf-8")
    valor = re.search(r"kit: Object\.freeze\(\{.*?publicado: (true|false),", config, re.DOTALL)
    assert valor is not None
    publicado = (SITE / "datos" / "kit" / "indice.json").is_file()
    assert (valor.group(1) == "true") == publicado
    controlador = (SITE / "controlador.js").read_text(encoding="utf-8")
    assert "if (!config.kit.publicado) return;" in controlador


def test_ca6_mecanismo_de_marca_de_los_textos(tmp_path: Path) -> None:
    """CA6 (textos validados). Cada página informativa necesita la marca del fundador en
    `curated/paginas/validaciones.json` con la huella de su texto (ADR 0106 aplicado por el ADR
    0108): sin marca, o con otra huella, un test falla y el mensaje nombra la página y da la
    huella, nunca el texto."""
    sitio = _sitio(tmp_path)
    sin_marcas = pg.problemas_validacion(sitio, tmp_path / "no-existe.json")
    assert len(sin_marcas) == len(pg.PAGINAS)
    huellas = {slug: dv.huella(_pagina(slug, sitio)) for slug in pg.PAGINAS}
    for slug in pg.PAGINAS:
        assert (
            f"{slug}: falta la marca de validación del fundador (huella calculada: {huellas[slug]})"
        ) in sin_marcas

    def marcas(paginas: dict[str, dict[str, object]]) -> Path:
        ruta = tmp_path / "validaciones.json"
        ruta.write_text(
            json.dumps({"formato": pg.FORMATO_MARCAS, "paginas": paginas}), encoding="utf-8"
        )
        return ruta

    def marca(sha: str) -> dict[str, object]:
        return {"fecha": "2026-12-05", "comentario": COMENTARIO_OK, "sha256": sha}

    todas = {slug: marca(sha) for slug, sha in huellas.items()}
    assert pg.problemas_validacion(sitio, marcas(todas)) == []

    # Cambiar una palabra del texto invalida la marca de esa página, y solo de esa.
    colabora = sitio / "colabora" / "index.html"
    _reemplazar(colabora, "colaboración altruista", "colaboración altruistas")
    problemas = pg.problemas_validacion(sitio, marcas(todas))
    assert len(problemas) == 1 and problemas[0].startswith("colabora: sha256:")
    assert "altruista" not in problemas[0]

    # Otro formato o una página que no existe se rechazan.
    ruta = tmp_path / "otro.json"
    ruta.write_text(json.dumps({"formato": dv.FORMATO_MARCAS, "paginas": {}}), encoding="utf-8")
    assert pg.problemas_validacion(sitio, ruta) != []
    huerfana = {**todas, "prensa": marca("0" * 64)}
    assert any("prensa" in p for p in pg.problemas_validacion(sitio, marcas(huerfana)))


def test_ca6_textos_aprobados_por_el_fundador() -> None:
    """CA6 (textos validados, sitio real). Las cuatro páginas llevan la marca vigente del
    fundador. Rojo hasta que el fundador apruebe cada texto en #602 y su marca entre en
    `curated/paginas/validaciones.json` (ningún agente la escribe)."""
    assert pg.problemas_validacion(SITE, MARCAS) == []


# --- CA7 -------------------------------------------------------------------------------------


def test_ca7_accesibilidad_movil_y_temas() -> None:
    """CA7. Accesibilidad AA, móvil a 390 px y escritorio, tema claro y oscuro.

    Solo tokens (claro y oscuro por `prefers-color-scheme`), contraste AA del texto, los enlaces,
    el texto apagado y las etiquetas «Próximamente» sobre cada superficie; 3:1 en el borde del
    botón de menú; foco visible que nadie quita; objetivos de 44 px; movimiento reducido y
    colores forzados; marcado accesible en cada página. Las capturas finales a 390 y 1440 px,
    en claro y oscuro, están en `docs/diseno/capturas/602/`."""
    css = _sin_comentarios(PLANTILLA.read_text(encoding="utf-8"))
    sin_forzados = re.sub(r"@media \(forced-colors: active\)\s*\{.*", "", css, flags=re.DOTALL)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", sin_forzados)
    assert "var(--color-focus)" in _regla(css, ":focus-visible")["outline"]
    for selector, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        assert not re.search(r"outline\s*:\s*(none|0)\b", cuerpo), selector.strip()
    assert "animation-duration: 0s" in _bloque(css, "@media (prefers-reduced-motion: reduce)")
    assert ":focus-visible" in _bloque(css, "@media (forced-colors: active)")
    movil = _bloque(css, "@media (max-width: 899px)")
    assert ".pc-sitio-nav { display: none; }" in movil
    assert ".pc-menu { display: block; }" in movil
    for selector in (".pc-sitio-nav__enlace", ".pc-menu__boton", ".pc-sitio-pie__enlaces a"):
        assert _regla(css, selector)["min-height"] == "var(--tap)", selector
    # Las filas del menú móvil, algo más altas que el mínimo.
    assert _regla(css, ".pc-menu__enlace")["min-height"].startswith("calc(var(--tap) + ")

    fondo = _token(_regla(css, "body")["background"])
    texto = _token(_regla(css, "body")["color"])
    enlace = _token(_regla(css, "a")["color"])
    apagado = _token(_regla(css, ".pc-sitio-pie")["color"])
    superficies = {
        fondo,
        _token(_regla(css, ".pc-sitio-cabecera")["background"]),
        _token(_regla(css, ".pc-sitio-pie")["background"]),
        _token(_regla(css, ".pc-tarjeta")["background"]),
        _token(_regla(css, ".pc-correo")["background"]),
    }
    nota = _regla(css, ".pc-nota")
    proximamente = _regla(css, ".pc-estado--proximamente")
    actual = _regla(css, ".pc-sitio-nav__enlace[aria-current]")
    boton = _regla(css, ".pc-menu__boton")
    fallos = []
    for tema, v in _temas().items():
        for bg in superficies:
            for fg in (texto, enlace, apagado):
                if _contraste(v[fg], v[bg]) < 4.5:
                    fallos.append(f"{tema}: {fg} sobre {bg}")
        for nombre, regla in (("nota", nota), ("próximamente", proximamente), ("actual", actual)):
            fg, bg = _token(regla["color"]), _token(regla["background"])
            if _contraste(v[fg], v[bg]) < 4.5:
                fallos.append(f"{tema}: {nombre}")
        borde = _token(boton["border"])
        if _contraste(v[borde], v[_token(boton["background"])]) < 3:
            fallos.append(f"{tema}: borde del botón de menú")
    assert not fallos, fallos

    for ruta in pg.paginas_de_texto(SITE):
        html = ruta.read_text(encoding="utf-8")
        nombre = ruta.relative_to(SITE).as_posix()
        assert '<html lang="es">' in html, nombre
        assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
        assert html.index("css/tokens.css") < html.index("css/paginas.css"), nombre
        assert '<a class="pc-saltar" href="#contenido">Saltar al contenido</a>' in html, nombre
        assert '<main id="contenido"' in html, nombre
        assert '<nav class="pc-sitio-nav" aria-label="Secciones del sitio">' in html, nombre
        assert '<summary class="pc-menu__boton">' in html, nombre
        assert "tabindex" not in html, nombre
        for alt in re.findall(r"<img\b[^>]*>", html):
            assert re.search(r'\balt="[^"]*"', alt), nombre
    # El menú del visor: sus estilos usan el `:focus-visible` global y objetivos de 44 px.
    estilo = _sin_comentarios(ESTILO.read_text(encoding="utf-8"))
    assert _regla(estilo, ".pc-menu__boton")["min-height"] == "var(--tap)"
    assert _regla(estilo, ".pc-menu__enlace")["min-height"] == "var(--tap)"

    # En su carpeta, para no tocar el conjunto de capturas del visor que fija #185.
    capturas = sorted((RAIZ / "docs" / "diseno" / "capturas" / "602").glob("*.png"))
    assert 4 <= len(capturas) <= 8, capturas
    for etiqueta in ("escritorio-claro", "escritorio-oscuro", "movil-claro", "movil-oscuro"):
        assert any(etiqueta in c.name for c in capturas), etiqueta
    for captura in capturas:
        assert captura.stat().st_size < 400_000, captura.name


def test_ca7_adr_y_diseno() -> None:
    """CA7 (documentación). El diseño está en `docs/diseno/paginas-informativas.md` y la
    decisión técnica en el ADR 0108, enlazado desde el diseño."""
    adr = sorted(ADR.glob("0108-*.md"))
    assert len(adr) == 1
    diseno = (RAIZ / "docs" / "diseno" / "paginas-informativas.md").read_text(encoding="utf-8")
    assert f"../adr/{adr[0].name}" in diseno
    assert "curated/paginas/validaciones.json" in adr[0].read_text(encoding="utf-8")
