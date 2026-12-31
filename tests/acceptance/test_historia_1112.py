"""Historia #1112: «Su historia» en la ficha de la vía y la historia de la red en el visor.

El comportamiento se prueba en `tests/site/visor.test.mjs` (prefijo «H1112 CAn»); aquí, además, la
divulgación y las capturas. ADR 0180.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parcel_intel.domain.trail_listing_page import TEXTS, compute_text_hash
from tests.marcas import assert_url_comentario
from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
PAGINA = RAIZ / "site" / "vias" / "index.html"  # #1132: antes divulgacion/vias-de-la-comarca.html
MARCAS = RAIZ / "curated" / "paginas" / "validaciones.json"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "relatos-1112"


def test_ca1_su_historia_en_la_ficha_de_la_via(tmp_path: Path) -> None:
    """CA1. Dada la ficha de una vía con relato en `relatos.json`, en cualquier modo (también
    Historia y Ruta), entonces aparece la sección «Su historia» con el título del relato. Debajo
    van los fragmentos documentados y, aparte y rotulados, los de la tradición; cada fragmento
    lleva sus fuentes como enlaces (nombre, licencia y fecha de consulta), y las entradas de
    `no_localizado` se enuncian como «No localizado en las fuentes consultadas: <que>.». Sin
    relato, o con `relatos.json` ausente o con otro formato, no aparece nada ni ningún mensaje."""
    assert_node_tests_pass("H1112 CA1:", tmp_path, minimum=4)


def test_ca2_la_historia_de_la_red_por_enlace(tmp_path: Path) -> None:
    """CA2. Dado un enlace con `?relato=red`, cuando se abre el visor, entonces se abre el panel
    «La historia de la red» con el relato de la red. Cerrarlo quita el parámetro. Un valor
    distinto de `red` se ignora. Los enlaces de antes se leen y se escriben igual, byte a byte
    (`leerEnlace`/`escribirEnlace`)."""
    assert_node_tests_pass("H1112 CA2:", tmp_path, minimum=2)


def test_ca3_enlace_en_la_divulgacion_con_marca_renovada() -> None:
    """CA3. Dada `site/divulgacion/vias-de-la-comarca.html`, entonces lleva un enlace «La historia
    de la red» a `../?relato=red`, con la marca de `curated/divulgacion/validaciones.json`
    renovada (huella nueva)."""
    # #1132 (ADR 0182): el enlace pasa a «Las vías» (`/vias/`), cuya marca cubre sus textos fijos.
    assert '<a href="../?relato=red">La historia de la red</a>' in PAGINA.read_text("utf-8")
    marca = json.loads(MARCAS.read_text("utf-8"))["paginas"]["vias"]
    assert_url_comentario(marca["comentario"])
    assert marca["sha256"] == compute_text_hash()
    assert "indice.red.enlace" in TEXTS and TEXTS["indice.red.enlace"] == "La historia de la red"


def test_ca4_texto_hostil_con_textcontent_y_solo_https(tmp_path: Path) -> None:
    """CA4. Dado un relato con texto hostil (`<script>`, `javascript:`, una URL `http:`, comillas),
    entonces todo se pinta con `textContent`; solo se enlaza una URL que cumpla `urlSegura`
    (https), con `rel="noopener noreferrer"`, y lo demás se pinta como texto sin enlace."""
    assert_node_tests_pass("H1112 CA4:", tmp_path)
    assert "innerHTML" not in (RAIZ / "site" / "vista.js").read_text("utf-8").replace(
        "nunca como HTML", ""
    )


def test_ca5_textos_fijos_con_marca_por_huella(tmp_path: Path) -> None:
    """CA5. Dados los textos fijos nuevos de `config.js` (rótulos de la sección y del panel, la
    frase de no localizado y el aviso «Relato redactado por Paso Común a partir de las fuentes
    citadas; cartografía informativa, no deslinde»), entonces llevan su marca por huella
    (lección de #1836; el comentario va como texto, lección de #1846), y sin marca vigente la
    sección no se pinta. Ninguno lleva `BANNED_WORDS`."""
    assert_node_tests_pass("H1112 CA5:", tmp_path)


@pytest.mark.integration
def test_ca6_capturas_de_la_ficha_y_del_panel() -> None:
    """CA6. Dadas capturas de escritorio y móvil, en claro y en oscuro, de una ficha con relato y
    del panel de la red (con un `relatos.json` sintético servido a la captura), entonces están
    en `docs/diseno/capturas/` y `errores.txt` está vacío."""
    for escena in ("ficha", "red"):
        for pantalla in ("escritorio", "movil"):
            for tema in ("claro", "oscuro"):
                ruta = CAPTURAS / f"{escena}-{pantalla}-{tema}.png"
                assert ruta.is_file() and ruta.stat().st_size < 400_000, ruta.name
    assert (CAPTURAS / "errores.txt").read_text("utf-8").strip() in ("", "Sin errores.")
