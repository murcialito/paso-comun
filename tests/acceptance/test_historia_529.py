"""Historia #529: página «Cómo leer el mapa» (indicios y tramos a verificar).

Sin red ni navegador. Desde #1131 la página es la ayuda plegada de la leyenda del visor
(`site/index.html`, `#ayuda-mapa`) y la URL antigua redirige a `cuidar/`, donde viven las
explicaciones desde #1130. Las frases literales se comparan con `site/config.js`.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.site import divulgacion as dv
from tests.site import paginas as pg

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CONOCE = SITE / "conoce"
CUIDAR = SITE / "cuidar" / "index.html"
MARCAS = RAIZ / "curated" / "paginas" / "validaciones.json"
CONFIG = SITE / "config.js"

# Frases aprobadas del visor que la página cita tal cual (CA3).
LITERALES = (
    "Esto no es un dictamen ni afirma que haya ninguna irregularidad. Es una marca automática, "
    "con la confianza indicada, que debe contrastarse con la administración competente.",
    "Tramos y trazados por comprobar sobre el terreno; no son un dictamen ni un deslinde.",
    "Doble revisión: aprobado por dos personas de forma independiente.",
    "Revisión con desempate: dos revisoras discreparon y una tercera decidió.",
)


def _texto(ruta: Path = CUIDAR) -> str:
    pagina = dv.leer_pagina(ruta)
    return "\n".join(e.split("|", 1)[1] for e in pagina.eventos if e.startswith("T|"))


def _ayuda() -> str:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    ayuda = html.split('id="ayuda-mapa"', 1)[1].split("</details>")[0]
    return " ".join(re.sub(r"<[^>]+>", " ", ayuda).split())


def test_ca1_contenido_de_la_pagina() -> None:
    """CA1. Dado un visitante cuando busca qué es un indicio, un tramo a verificar, la confianza,
    la convergencia y la revisión humana, lo encuentra en lenguaje llano en `cuidar/`, enlazada
    desde la ayuda del visor."""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'href="cuidar/"' in html.split('id="ayuda-mapa"', 1)[1].split("</details>")[0]
    texto = _texto()
    for esperado in (
        "Qué es un tramo por comprobar",
        "Qué es «revisado por una persona»",
        "Qué significa la confianza",
        "Las fuentes que coinciden",
        "Revisión simple",
        "Doble revisión",
        "Revisión con desempate",
    ):
        assert esperado in texto, esperado


def test_ca2_advertencias_verificacion_y_avisos() -> None:
    """CA2. Explica que un indicio no es una acusación ni un dictamen, que «Camino actual» no
    indica que un camino sea público (#490) y que el mapa puede equivocarse; incluye cómo
    verificar sobre el terreno y a quién avisar."""
    texto = _texto()
    assert "No es una acusación ni un dictamen" in texto
    mapa = _ayuda()
    assert "no indica que sea público" in mapa
    assert "«Camino actual»" in mapa
    assert "El mapa puede equivocarse" in mapa
    assert "Cómo mirarlo sobre el terreno" in texto
    assert "A quién avisar" in texto


def test_ca3_frases_literales_con_config_js() -> None:
    """CA3. Las frases que coinciden con textos ya aprobados del visor son literales con las
    constantes de `config.js`, y las nuevas están aprobadas con la marca de la página."""
    config = CONFIG.read_text(encoding="utf-8")
    texto = _texto()
    for frase in LITERALES:
        assert frase in config, "la constante aprobada ya no está en config.js"
        assert frase in texto, "la página no cita la frase aprobada"
    marcas = dv.leer_marcas(MARCAS, pg.FORMATO_MARCAS)
    assert str(marcas["cuidar"]["comentario"]).startswith(
        "https://github.com/murcialito/paso-comun/"
    )


def test_ca4_sin_propietarios_ni_ilegalidades_ni_referencias() -> None:
    """CA4. No nombra propietarios ni fincas, no afirma ninguna ilegalidad y no cita referencias
    catastrales."""
    texto = _ayuda().lower()
    assert not re.search(r"\b[0-9]{7}[a-z]{2}[0-9]{4}[a-z]\b", texto, re.IGNORECASE)
    for palabra in ("propietario de", "titular de", "ilegal", "delito", "usurpación", "invasión"):
        assert palabra not in texto, palabra
    assert "no da nombres de personas ni dice de quién es cada terreno" in texto


def test_ca5_no_toca_el_visor() -> None:
    """CA5. El visor no enlaza la página retirada, que queda como redirección a `cuidar/`."""
    for nombre in ("index.html", "app.js"):
        assert "como-leer-el-mapa" not in (SITE / nombre).read_text(encoding="utf-8"), nombre
    assert dv.REDIRECCIONES["como-leer-el-mapa"] == "../cuidar/"
    assert not dv.problemas_recursos(CONOCE, SITE)


def test_ca6_marca_de_validacion_con_huella() -> None:
    """CA6. La página que recoge las explicaciones lleva su marca con huella que coincide."""
    assert pg.problemas_validacion(SITE, MARCAS) == []
    marca = dv.leer_marcas(MARCAS, pg.FORMATO_MARCAS)["cuidar"]
    assert marca["sha256"] == dv.huella(dv.leer_pagina(CUIDAR))
    assert not dv.problemas_navegacion(CONOCE)


def test_ca7_lote_en_verde() -> None:
    """CA7. Dado el lote de pruebas cuando se ejecuta entonces `pytest`, `mypy`, `ruff` y
    `lint-imports` están en verde."""
    for orden in (
        [sys.executable, "-m", "ruff", "check", __file__],
        [sys.executable, "-m", "mypy", __file__],
    ):
        resultado = subprocess.run(orden, cwd=RAIZ, capture_output=True, text=True, check=False)
        assert resultado.returncode == 0, resultado.stdout[-3000:] + resultado.stderr[-2000:]
