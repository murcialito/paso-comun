"""Historia #1147: recorrer una vía pecuaria aunque no haya tramos por comprobar a la vista
(enmienda del ADR 0181, épica #1136). El comportamiento se ejercita en
`tests/site/visor.test.mjs` («H1147 CAn», con fixtures sintéticas y dobles de geolocalización);
aquí van, además, las comprobaciones estáticas de `site/` y las capturas."""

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
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "recorre-1147"


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def test_ca1_via_elegida_sin_barra_lisa(tmp_path: Path) -> None:
    """CA1. Dada una vía elegida y «Estado de los caminos» apagado, cuando se ve la tarjeta,
    entonces no hay barra lisa: muestra tipo, municipios, longitud (solo si hay `longitud_eje_m`;
    nunca `longitud_idem_m`), los botones «Seguir esta vía» y «Ver la ficha de la vía» (la ficha de
    siempre: relato, GPX, vía entera) y, en una línea secundaria, cómo ver los tramos por
    comprobar. Vale también para las vías sin eje."""
    assert_node_tests_pass("^H1147 CA1:", tmp_path)
    for modulo in ("cinta.js", "vista-cinta.js"):
        assert "longitud_idem_m" not in _texto(modulo)


def test_ca2_encendido_la_cinta_debajo(tmp_path: Path) -> None:
    """CA2. Con «Estado de los caminos» encendido, la cinta y sus notas son las de hoy y aparecen
    debajo de lo anterior."""
    assert_node_tests_pass("^H1147 CA2:", tmp_path)


def test_ca3_el_seguimiento_se_refiere_a_la_via_elegida(tmp_path: Path) -> None:
    """CA3. Dada una vía elegida, cuando se sigue la posición, entonces el mensaje y la vía
    destacada se refieren a **esa** vía (dentro / a N m / lejos), aunque otra esté más cerca. Se
    mantienen la exclusión urbana (#411), el aviso de precisión y el aviso de respeto antes de pedir
    la ubicación (#410). [fixtures y dobles]"""
    assert_node_tests_pass("^H1147 CA3:", tmp_path)
    app = _texto("app.js")
    seguir = app[app.index("function seguirVia()") :]
    seguir = seguir[: seguir.index("\n}")]
    assert seguir.index("avisoRecorrer.antesDeRecorrer(") < seguir.index("recorrido.iniciar()")


def test_ca4_via_cercana_se_ofrece_y_no_se_elige_sola(tmp_path: Path) -> None:
    """CA4. Sin vía elegida, cuando se sigue la posición y hay una vía cercana (dentro o a menos de
    `cercaM`), la tarjeta ofrece «Recorrer esta vía»; al pulsarlo queda elegida sin apagar el
    seguimiento. No se elige sola. Nunca se ofrece una vía en zona excluida. Se miden las vías del
    municipio cargado; sin ellas, el mensaje de hoy."""
    assert_node_tests_pass("^H1147 CA4:", tmp_path)


def test_ca5_sin_posicion_lo_demas_funciona(tmp_path: Path) -> None:
    """CA5. Sin geolocalización o sin permiso, todo lo demás de CA1 y CA2 funciona y se dice por qué
    no hay posición."""
    assert_node_tests_pass("^H1147 CA5:", tmp_path)


def test_ca6_la_posicion_no_sale_del_dispositivo(tmp_path: Path) -> None:
    """CA6. La posición no sale del dispositivo: sin peticiones nuevas, sin guardarla y sin ponerla
    en el enlace (mismas comprobaciones que #408)."""
    assert_node_tests_pass("^H408 CA(9|10|11|13):", tmp_path)
    recorrer = _texto("recorrer.js")
    prohibido = r"fetch|XMLHttpRequest|sendBeacon|localStorage|sessionStorage|indexedDB|cookie|URL"
    assert re.search(rf"\b({prohibido})\b", recorrer) is None
    assert re.findall(r'^import .* from "([^"]+)";', recorrer, flags=re.MULTILINE) == [
        "./recorte.js"
    ]
    controlador = _texto("controlador.js")
    assert re.search(r"geolocation|watchPosition|latitude|longitude|coords", controlador) is None


def test_ca7_textos_con_marca_y_capturas(tmp_path: Path) -> None:
    """CA7. Textos nuevos en `config.js` con su marca de validación, sin vocabulario vetado, sin
    afirmar que se puede pasar ni nombrar personas o fincas. A 375 px la tarjeta y el botón de
    posición no se solapan (capturas en la PR)."""
    datos = _node_json(
        tmp_path,
        'import { RECORRE_VIA_TEXTOS as t, RECORRE_VIA_TEXTOS_VALIDACION as m } from "./config.js";'
        "console.log(JSON.stringify({ t, m }));",
    )
    assert isinstance(datos, dict)
    textos = datos["t"]
    canonico = json.dumps(textos, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert datos["m"]["sha256"] == hashlib.sha256(canonico.encode("utf-8")).hexdigest()
    for texto in textos.values():
        assert not banned_words_in(texto), texto
        assert re.search(r"puede[ns]? pasar|finca|propietari|parcela", texto.lower()) is None
    for nombre in ("movil-375-via", "movil-375-siguiendo", "escritorio-via"):
        assert (CAPTURAS / f"{nombre}.png").stat().st_size < 400_000
