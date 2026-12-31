"""Historia #1156: la ficha de una vía no dice «sin marcas automáticas» cuando casi no se ha
analizado, y `publicar-vias` no deja `ejes.json` colocado si `vias.json` falla. El
comportamiento del visor se ejercita en `tests/site/visor.test.mjs` («H1156», con fixtures
sintéticas y con el `vias.json` publicado); aquí van la marca de los textos y la escritura."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.application.test_publish_livestock_trail_routes import (
    FakePublished,
    _axis_layers,
    _skeleton,
    _use_case,
)
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
VIAS = RAIZ / "site" / "datos" / "vias.json"


def test_ca1_via_casi_sin_analizar_no_dice_sin_marcas(tmp_path: Path) -> None:
    """CA1. Una vía con eje largo y casi nada de su recorrido dentro del ámbito analizado no
    muestra «Sin marcas automáticas en las fuentes consultadas» como si estuviera bien: por debajo
    de un umbral de cobertura lleva un texto propio con el porcentaje analizado, en Recorre y en
    la ficha de la vía (p. ej. vp-2811001, 7,6 km con un 0,09 % analizado)."""
    assert_node_tests_pass("H1156", tmp_path, minimum=4)


def test_ca2_textos_con_marca_y_sin_vocabulario_vetado(tmp_path: Path) -> None:
    """CA2. El texto nuevo, en tono de guía del lugar, lleva su marca de validación (sha256 de
    su JSON canónico) y no usa vocabulario vetado."""
    datos = _node_json(
        tmp_path,
        "import { RECORRE_POCO_ANALIZADA as t, RECORRE_POCO_ANALIZADA_VALIDACION as m }"
        ' from "./config.js"; console.log(JSON.stringify({ t, m }));',
    )
    assert isinstance(datos, dict)
    textos = datos["t"]
    canonico = json.dumps(textos, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert datos["m"]["sha256"] == hashlib.sha256(canonico.encode("utf-8")).hexdigest()
    assert textos["umbral"] == 0.25
    for texto in (v for v in textos.values() if isinstance(v, str)):
        assert not banned_words_in(texto), texto


def test_ca3_publicar_vias_prepara_los_dos_ficheros_antes_de_colocar() -> None:
    """CA3. `publicar-vias` escribe `ejes.json` y `vias.json` de forma atómica: si el segundo
    falla, no se coloca el primero y el mensaje «no se ha publicado nada» es veraz."""
    layers, published = _axis_layers()
    use_case, sink = _use_case(FakePublished(published), skeleton=_skeleton())
    sink.fail = OSError("disco lleno")
    with pytest.raises(OSError):
        use_case.execute(layers)
    assert sink.log == ["descartado ejes"]


def test_ca4_la_cinta_distingue_lo_no_analizado(tmp_path: Path) -> None:
    """CA4. La cinta pinta de forma distinta (vacío) los km fuera de la zona analizada, con su
    entrada de leyenda «Fuera de la zona analizada», y el gris solo significa «sin marcas en lo
    mirado»; con tramos por comprobar en la vía, el aviso usa la variante «Lo que no hemos mirado
    no dice cómo está el camino». `vias.json` publica esos km por eje (`fuera_ambito_km_m`)."""
    assert_node_tests_pass("H1156", tmp_path, minimum=7)
    # Sobre lo publicado, solo invariantes (lección de #1098): los intervalos crecen, no se solapan
    # y caen dentro de su eje; sin eje, ninguno.
    for via in json.loads(VIAS.read_text(encoding="utf-8"))["vias"]:
        ejes = [(via["longitud_eje_m"], via["fuera_ambito_km_m"])] + [
            (e["longitud_eje_m"], e["fuera_ambito_km_m"]) for e in via.get("ejes_secundarios", [])
        ]
        for largo, fuera in ejes:
            assert isinstance(fuera, list), via["id"]
            if largo is None:
                assert fuera == [], via["id"]
                continue
            previo = 0.0
            for a, b in fuera:
                assert previo <= a < b <= largo + 0.1, via["id"]
                previo = b
