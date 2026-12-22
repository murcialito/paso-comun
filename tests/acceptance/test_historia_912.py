"""Historia #912: aviso cuando la cortina del modo Historia no puede cargar el vuelo.

Tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H912 CAn»; comprobaciones estáticas
de `site/` y de las capturas.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest

from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "aviso-vuelo-912"
TEXTO = (
    "No se ha podido cargar el vuelo de la izquierda ahora mismo. "
    "La ortofoto actual sigue a la derecha."
)


def _config(tmp_path: Path) -> Any:
    guion = (
        "import { CONFIG, HISTORIA_AVISO_VUELO_VALIDACION, HISTORIA_TEXTOS_VALIDACION }"
        ' from "./config.js";'
        "console.log(JSON.stringify({ texto: CONFIG.textos.vueloNoDisponible,"
        " marca: HISTORIA_AVISO_VUELO_VALIDACION, base: CONFIG.textos.mapaBaseNoDisponible,"
        " historia: CONFIG.textos.historia, marcaHistoria: HISTORIA_TEXTOS_VALIDACION }));"
    )
    return _node_json(tmp_path, guion)


def test_ca1_tileerror_muestra_una_vez_el_aviso(tmp_path: Path) -> None:
    """CA1. Dado el modo Historia con un vuelo elegido y la marca aprobada, cuando una tesela de la
    capa de la cortina emite `tileerror`, entonces el visor muestra una vez el texto
    `vueloNoDisponible` en la tarjeta del modo (`role="status"`, discreto, sin toast ni bloqueo)."""
    assert_node_tests_pass("H912 CA1:|H912 vista:", tmp_path, minimum=2)
    css = (SITE / "estilo.css").read_text(encoding="utf-8")
    assert ".pc-historia__aviso-vuelo {" in css


def test_ca2_el_resto_sigue_funcionando(tmp_path: Path) -> None:
    """CA2. Dado ese aviso visible, entonces la cortina, el deslizador, el selector de vuelo, el
    reproductor y el resto de capas siguen funcionando igual (el aviso no quita la capa ni cambia
    el modelo de la cortina)."""
    assert_node_tests_pass("H912 CA2:", tmp_path, minimum=1)


def test_ca3_avisos_independientes(tmp_path: Path) -> None:
    """CA3. Dado un fallo de la capa de la cortina, entonces no se activa el aviso del mapa base
    (`mapaBaseNoDisponible`) ni al revés."""
    assert_node_tests_pass("H912 CA3:", tmp_path, minimum=1)


def test_ca4_el_aviso_se_oculta_al_cambiar_de_capa(tmp_path: Path) -> None:
    """CA4. Dado el aviso visible, cuando se elige otro vuelo, se sale del modo Historia o cambia
    el municipio, entonces el aviso se oculta y puede volver a mostrarse si la nueva capa falla."""
    assert_node_tests_pass("H912 CA4:", tmp_path, minimum=1)


def test_ca5_sin_marca_no_se_muestra_ni_se_lee_el_texto(tmp_path: Path) -> None:
    """CA5. Dada la marca `HISTORIA_AVISO_VUELO_VALIDACION === null`, cuando falla la cortina,
    entonces no se muestra ningún texto (y no se lee el texto de la config)."""
    assert_node_tests_pass("H912 CA5:", tmp_path, minimum=1)
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert (
        "HISTORIA_AVISO_VUELO_VALIDACION === null ? null : CONFIG.textos.vueloNoDisponible" in app
    )


def test_ca6_huella_del_texto(tmp_path: Path) -> None:
    """CA6. Test de huella: el sha256 del texto coincide con la marca cuando esta no es `null`;
    sin marca el test comprueba solo que el texto existe."""
    datos = _config(tmp_path)
    assert datos["texto"] == TEXTO
    marca = datos["marca"]
    if marca is not None:
        assert marca["sha256"] == hashlib.sha256(datos["texto"].encode()).hexdigest()
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", marca["fecha"])
        assert "#912" in marca["comentario"] and "github.com" not in marca["comentario"]


def test_ca7_no_repite_ni_toca_los_sellados(tmp_path: Path) -> None:
    """CA7. Un test compara que el literal no repite el de `mapaBaseNoDisponible` ni toca los de
    `historia` ya sellados (la huella de `HISTORIA_TEXTOS_VALIDACION` sigue válida)."""
    import json

    datos = _config(tmp_path)
    assert datos["texto"] != datos["base"]
    assert datos["texto"] not in datos["historia"].values()
    assert "vueloNoDisponible" not in datos["historia"]
    huella = hashlib.sha256(
        json.dumps(
            datos["historia"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    assert datos["marcaHistoria"]["sha256"] == huella


def test_ca8_capturas_con_el_fallo_simulado() -> None:
    """CA8. Capturas del navegador del diseñador en escritorio y móvil con el fallo simulado
    (bloquear el host del WMS), con el aviso sin tapar la franja de la cortina ni los paneles."""
    pngs = sorted([*CAPTURAS.glob("*.png"), *CAPTURAS.glob("*.jpg")])
    assert len(pngs) >= 2
    nombres = " ".join(p.name for p in pngs)
    assert "escritorio" in nombres and "movil" in nombres
    assert all(p.stat().st_size < 400_000 for p in pngs)
