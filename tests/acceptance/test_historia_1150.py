"""Historia #1150: en qué km estoy y dónde empieza y acaba la vía (épica #1136, datos del ADR 0184).
El comportamiento se ejercita en `tests/site/visor.test.mjs` («H1150 CAn», con un eje sintético y
dobles de geolocalización); aquí van además las comprobaciones estáticas de `site/`, las invariantes
de lo publicado y las capturas."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "recorre-1150"


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def test_ca1_longitud_y_extremos(tmp_path: Path) -> None:
    """CA1. Dada una vía elegida con eje, la tarjeta muestra la longitud y permite ir a sus dos
    extremos en el mapa, nombrados por orientación y km, como extremos del trazado en la
    cartografía, no del camino ni con hitos."""
    assert_node_tests_pass("^H1150 CA1:", tmp_path)
    datos = _node_json(
        tmp_path,
        'import { readFileSync } from "node:fs";'
        'import { validarEjes, extremosDeVia } from "./eje.js";'
        "const json = JSON.parse(readFileSync(0, 'utf8'));"
        "const vias = validarEjes(json);"
        "const n = [...vias.values()].reduce((a, e) => a + e.length, 0);"
        "console.log(JSON.stringify({ n, total: json.features.length,"
        " extremos: [...vias.values()].map((e) => extremosDeVia(e).length) }));",
        (SITE / "datos" / "ejes.json").read_text(encoding="utf-8"),
    )
    assert isinstance(datos, dict)
    # Invariante sobre lo publicado: todo eje se entiende y cada vía tiene sus dos extremos.
    assert datos["n"] == datos["total"]
    assert set(datos["extremos"]) == {2}


def test_ca2_km_y_lo_que_falta(tmp_path: Path) -> None:
    """CA2. Dentro o cerca de la vía elegida: «km aproximado X de Y» y lo que falta a cada extremo,
    a 0,1 km."""
    assert_node_tests_pass("^H1150 CA2:", tmp_path)


def test_ca3_cuando_no_hay_km(tmp_path: Path) -> None:
    """CA3. Lejos, en un hueco del eje, en zona excluida o con precisión peor que el umbral no se da
    km; en un ramal o parte separada se dice y el km es el suyo."""
    assert_node_tests_pass("^H1150 CA3:", tmp_path)


def test_ca4_sin_eje_como_antes(tmp_path: Path) -> None:
    """CA4. Las vías sin eje siguen como en #1147, sin km ni extremos."""
    assert_node_tests_pass("^H1150 CA4:", tmp_path)


def test_ca5_el_eje_no_se_dibuja_y_el_km_dice_que_es_orientativo(tmp_path: Path) -> None:
    """CA5. El eje no se dibuja como línea y junto al km se dice que es orientativo, calculado sobre
    cartografía informativa."""
    assert_node_tests_pass("^H1150 CA2:", tmp_path)
    # El eje solo lo conocen el módulo puro y el controlador: nunca el mapa.
    assert re.search(r"validarEjes|rutaEjes|ejes\.json", _texto("mapa.js")) is None
    assert re.search(r"LineString|polyline|geoJSON", _texto("eje.js")) is None
    textos = _textos(tmp_path)
    assert "orientativo" in textos["orientativo"].lower()
    assert "cartografía informativa" in textos["orientativo"]
    assert 'id="recorrer-km-aviso"' in _texto("index.html")


def test_ca6_bajo_demanda_y_la_posicion_no_sale(tmp_path: Path) -> None:
    """CA6. El eje se pide solo al elegir vía; la posición no se envía, guarda ni pone en el
    enlace."""
    assert_node_tests_pass("^H1150 CA6:", tmp_path)
    assert_node_tests_pass("^H408 CA(9|10|11|13):", tmp_path)
    assert "ejes.json" not in _texto("index.html")


def test_revision_el_aviso_de_respeto_no_se_oculta() -> None:
    """Revisión de la PR: el «Aviso de respeto» sigue a un toque mientras se recorre, también con
    «Volver a mi posición» a la vista; ninguna regla lo oculta."""
    css = re.sub(r"/\*.*?\*/", "", _texto("estilo.css"), flags=re.DOTALL)
    for selector, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if "pc-recorrer__aviso-control" in selector:
            assert not re.search(r"display:\s*none|visibility:\s*hidden|opacity:\s*0", cuerpo)
    html = _texto("index.html")
    control = re.search(r"<button[^>]*recorrer-aviso-control[^>]*>", html)
    assert control is not None and "hidden" not in control.group(0).replace("aria-hidden", "")
    assert ".pc-recorrer__volver { position: absolute;" in css


def _textos(tmp_path: Path) -> dict[str, str]:
    datos = _node_json(
        tmp_path,
        'import { RECORRE_KM_TEXTOS as t } from "./config.js";console.log(JSON.stringify(t));',
    )
    assert isinstance(datos, dict)
    return datos


def test_ca7_textos_con_marca_y_capturas(tmp_path: Path) -> None:
    """CA7. Textos en `config.js` con su marca, sin vocabulario vetado y sin afirmar que se puede
    pasar. A 375 px no se solapa nada (capturas en la PR)."""
    textos = _textos(tmp_path)
    marca = _node_json(
        tmp_path,
        'import { RECORRE_KM_TEXTOS_VALIDACION as m } from "./config.js";'
        "console.log(JSON.stringify(m));",
    )
    assert isinstance(marca, dict)
    canonico = json.dumps(textos, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert marca["sha256"] == hashlib.sha256(canonico.encode("utf-8")).hexdigest()
    for texto in [t for t in textos.values() if isinstance(t, str)]:
        assert not banned_words_in(texto), texto
        assert re.search(r"puede[ns]? pasar|finca|propietari|parcela", texto.lower()) is None
    for nombre in ("movil-375-via", "movil-375-siguiendo", "escritorio-siguiendo"):
        assert (CAPTURAS / f"{nombre}.png").stat().st_size < 400_000
