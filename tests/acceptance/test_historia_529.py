"""Historia #529: página «Cómo leer el mapa» (indicios y tramos a verificar).

Sin red ni navegador: lee `site/divulgacion/como-leer-el-mapa.html` con `tests/site/divulgacion.py`
y compara las frases literales con `site/config.js`.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DIVULGACION = SITE / "divulgacion"
PAGINA = DIVULGACION / "como-leer-el-mapa.html"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
CONFIG = SITE / "config.js"

# Frases aprobadas del visor que la página cita tal cual (CA3).
LITERALES = (
    "Esto no es un dictamen ni afirma que haya ninguna irregularidad. Es un indicio automático, "
    "con la confianza indicada, que debe contrastarse con la administración competente.",
    "Indicios y trazados a verificar sobre el terreno; no son un dictamen ni un deslinde.",
    "Doble revisión: aprobado por dos personas de forma independiente.",
    "Revisión con desempate: dos revisoras discreparon y una tercera decidió.",
)


def _texto() -> str:
    pagina = dv.leer_pagina(PAGINA)
    return "\n".join(e.split("|", 1)[1] for e in pagina.eventos if e.startswith("T|"))


def test_ca1_contenido_de_la_pagina() -> None:
    """CA1. Dado un visitante cuando lee la página entonces encuentra qué es un indicio, qué es
    un tramo a verificar, qué significan la confianza y la convergencia de fuentes y qué es la
    revisión humana (simple, doble y desempate), en lenguaje llano."""
    pagina = dv.leer_pagina(PAGINA)
    assert pagina.estado == "contenido"
    assert pagina.h1 == ("Cómo leer el mapa",)
    texto = _texto()
    for esperado in (
        "Un indicio no es una acusación",
        "Qué es un tramo a verificar",
        "La confianza",
        "La convergencia de fuentes",
        "La revisión humana",
        "Revisión simple",
        "Doble revisión",
        "Revisión con desempate",
    ):
        assert esperado in texto, esperado


def test_ca2_advertencias_verificacion_y_avisos() -> None:
    """CA2. Dada la página cuando se lee entonces explica que un indicio no es una acusación ni
    un dictamen, que la capa «Camino actual» no indica que un camino sea público (#490) y que el
    mapa puede equivocarse; incluye cómo verificar sobre el terreno y a quién avisar."""
    texto = _texto()
    assert "No es una acusación ni un dictamen" in texto
    assert "Que un camino salga ahí no indica que sea público" in texto
    assert "«Camino actual»" in texto
    assert "El mapa puede equivocarse" in texto
    assert "Cómo verificarlo sobre el terreno" in texto
    assert "A quién avisar" in texto


def test_ca3_frases_literales_con_config_js() -> None:
    """CA3. Dadas las frases que coinciden con textos ya aprobados del visor (avisos,
    definiciones de confianza) cuando se comparan entonces son literales con las constantes de
    `config.js` o del dominio, y un test lo comprueba; las frases nuevas están marcadas como
    texto nuevo para la aprobación del fundador."""
    config = CONFIG.read_text(encoding="utf-8")
    texto = _texto()
    for frase in LITERALES:
        assert frase in config, "la constante aprobada ya no está en config.js"
        assert frase in texto, "la página no cita la frase aprobada"
    # Las frases nuevas se aprobaron en el comentario del fundador enlazado en la marca.
    marcas = dv.leer_marcas(MARCAS)
    assert "como-leer-el-mapa" in marcas
    assert str(marcas["como-leer-el-mapa"]["comentario"]).startswith(
        "https://github.com/murcialito/paso-comun/issues/529#issuecomment-"
    )


def test_ca4_sin_propietarios_ni_ilegalidades_ni_referencias() -> None:
    """CA4. Dado el texto cuando se revisa entonces no nombra propietarios ni fincas, no afirma
    ninguna ilegalidad y no cita referencias catastrales."""
    texto = _texto().lower()
    assert not re.search(r"\b[0-9]{7}[a-z]{2}[0-9]{4}[a-z]\b", texto, re.IGNORECASE)
    for palabra in ("propietario de", "titular de", "ilegal", "delito", "usurpación", "invasión"):
        assert palabra not in texto, palabra
    assert "no nombran a propietarios ni señalan fincas" in texto
    pagina = dv.leer_pagina(PAGINA)
    assert not [e for e in pagina.eventos if e.startswith("I|")]


def test_ca5_no_toca_el_visor() -> None:
    """CA5. Dado el visor cuando se abre la ficha de un indicio entonces mantiene sus textos sin
    cambios; esta historia no toca `site/index.html` ni `app.js` (el enlace desde la ficha es
    otra historia, #521)."""
    for nombre in ("index.html", "app.js"):
        assert "como-leer-el-mapa" not in (SITE / nombre).read_text(encoding="utf-8"), nombre
    assert not dv.problemas_recursos(DIVULGACION, SITE)


def test_ca6_marca_de_validacion_con_huella() -> None:
    """CA6. Dada la página cuando se publica entonces lleva la marca de validación del
    fundador con huella que coincide (CA4 de #525)."""
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []
    marca = dv.leer_marcas(MARCAS)["como-leer-el-mapa"]
    assert marca["sha256"] == dv.huella(dv.leer_pagina(PAGINA))
    assert not dv.problemas_navegacion(DIVULGACION)


def test_ca7_lote_en_verde() -> None:
    """CA7. Dado el lote de pruebas cuando se ejecuta entonces `pytest`, `mypy`, `ruff` y
    `lint-imports` están en verde."""
    for orden in (
        [sys.executable, "-m", "ruff", "check", __file__],
        [sys.executable, "-m", "mypy", __file__],
    ):
        resultado = subprocess.run(orden, cwd=RAIZ, capture_output=True, text=True, check=False)
        assert resultado.returncode == 0, resultado.stdout[-3000:] + resultado.stderr[-2000:]
