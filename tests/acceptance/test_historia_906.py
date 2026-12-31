"""Historia #906: cintas de los ejes secundarios en el modo Ruta y en `vias.json`.

`vias.json` gana `ejes_secundarios` (de `tramos-indicio`, sin recalcular) solo en las vías que los
tienen; el modo Ruta pinta una cinta por ramal o parte separada bajo la del tronco, que marca cada
empalme. Visor: tests de módulo de `tests/site/visor.test.mjs` con el prefijo «H906» o «unidad:
H906» (`cinta.js` puro y `vista-cinta.js` con un documento falso). ADR 0159 y ADR 0160 §6 y §8.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.route_sink import ROUTE_KEYS, SECONDARY_AXIS_KEYS
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.published_stretches import (
    SECONDARY_RIBBON_BRANCH_TEMPLATE,
    SECONDARY_RIBBON_PART_TEMPLATE,
    secondary_texts_approved,
)
from tests.acceptance.test_historia_404 import _load, _run
from tests.acceptance.test_historia_865 import _ambito_con_tramos, _config
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "ejes-906"
EJES = [
    {"n": 1, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 2100.456, "longitud_eje_m": 800.0},
    {"n": 2, "tipo": "parte", "sale_de": None, "km_empalme_m": None, "longitud_eje_m": 400.0},
    {"n": 3, "tipo": "ramal", "sale_de": 1, "km_empalme_m": 300.0, "longitud_eje_m": 150.123},
]


def _publicar(base: Path, con_ejes: bool) -> tuple[int, str, Path]:
    ambito, tramos, via = _ambito_con_tramos(base)
    fichero = tramos / "28043.json"
    if con_ejes:
        doc: dict[str, Any] = json.loads(fichero.read_text(encoding="utf-8"))
        doc["ejes"][0]["ejes_secundarios"] = EJES
        fichero.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    else:
        fichero.unlink()
    pub = base / "pub"
    shutil.copytree(ambito.pub, pub)
    code, _, err = _run(
        ["publicar-vias", "--cache", str(ambito.raw), "--publicado", str(pub)]
        + ["--salida", str(pub), "--tramos-indicio", str(tramos)]
    )
    return code, err, pub


def test_ca7_publicar_vias_anade_ejes_secundarios(tmp_path: Path) -> None:
    """CA7. Dado `publicar-vias --tramos-indicio` con ejes secundarios en el fichero interno,
    entonces la vía que los tiene lleva `ejes_secundarios` por número (2 decimales, tal cual del
    fichero), `longitud_eje_m` sigue siendo la del principal y las demás vías (sin ejes
    secundarios) salen con los mismos bytes que antes.

    Actualizado por #1148 (ADR 0184): los ejes secundarios salen del cálculo de `publicar-vias`
    (el de `tramos-indicio`); el fichero interno solo se compara, y uno que da otros ejes
    secundarios (aquí, falseados) hace salir con 1 sin escribir nada."""
    code, err, _ = _publicar(tmp_path / "con", con_ejes=True)
    assert code == 1
    assert "el eje calculado no coincide con el de tramos-indicio" in err
    code, err, pub = _publicar(tmp_path / "sin", con_ejes=False)
    assert code == 0, err
    texto = (pub / "vias.json").read_text(encoding="utf-8")
    rutas = {v["id"]: v for v in _load(pub / "vias.json")["vias"]}
    con = [v for v in rutas.values() if "ejes_secundarios" in v]
    assert con, "el esqueleto doble deja partes separadas en alguna vía"
    for ruta in con:
        assert ruta["longitud_eje_m"] is not None
        ejes = ruta["ejes_secundarios"]
        assert [a["n"] for a in ejes] == list(range(1, len(ejes) + 1))
        assert all(set(a) == SECONDARY_AXIS_KEYS for a in ejes)
        assert all(round(a["longitud_eje_m"], 2) == a["longitud_eje_m"] for a in ejes)
    assert all(set(v) == ROUTE_KEYS for v in rutas.values() if v not in con)
    assert texto.count("ejes_secundarios") == len(con)


def test_ca10_cintas_de_los_ejes_secundarios(tmp_path: Path) -> None:
    """CA10. Dada una vía con ramales y partes, entonces hay una cinta por eje secundario en orden
    de número, el principal marca cada empalme y un tramo con `tramo.eje` nunca se pinta en la
    del principal; sin la marca de los rótulos no se dibujan las cintas secundarias ni sus
    tramos, que se avisan como «no se pueden situar»."""
    assert_node_tests_pass("H906", tmp_path)
    guion = (
        "import { RUTA_EJES_SECUNDARIOS as t, RUTA_EJES_SECUNDARIOS_VALIDACION as m }"
        ' from "./config.js";'
        "console.log(JSON.stringify({ textos: t, marca: m }));"
    )
    datos: Any = _node_json(tmp_path, guion)
    # Copia literal de los rótulos aprobados y sellados en el dominio (#905).
    assert datos["textos"] == {
        "ramal": SECONDARY_RIBBON_BRANCH_TEMPLATE,
        "parte": SECONDARY_RIBBON_PART_TEMPLATE,
    }
    assert secondary_texts_approved()
    huella = hashlib.sha256(
        json.dumps(
            datos["textos"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    marca = datos["marca"]
    assert marca is not None, "textos aprobados el 2026-12-22: falta la marca"
    assert marca["sha256"] == huella, "textos cambiados sin renovar la marca"
    assert marca["fecha"] == "2026-12-22" and "#902" in marca["comentario"]
    assert "github.com" not in marca["comentario"]
    # Sin marca, app.js no entrega los rótulos (y el controlador no pide cintas secundarias).
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert app.count("RUTA_EJES_SECUNDARIOS_VALIDACION === null ? null") == 2
    controlador = (SITE / "controlador.js").read_text(encoding="utf-8")
    assert "ejesSecundarios: Boolean(textos?.ramal && textos?.parte)" in controlador
    cinta = (SITE / "cinta.js").read_text(encoding="utf-8")
    assert "document" not in cinta and "import " not in cinta and "fetch" not in cinta


def test_ca10_invariantes_de_texto(tmp_path: Path) -> None:
    """CA10. Invariantes: los rótulos nuevos no llevan palabras vetadas ni referencias catastrales
    y el código nuevo no menciona titulares."""
    for literal in (SECONDARY_RIBBON_BRANCH_TEMPLATE, SECONDARY_RIBBON_PART_TEMPLATE):
        assert literal in _config()
        for palabra in BANNED_WORDS:
            assert not re.search(rf"\b{re.escape(palabra.lower())}\b", literal.lower()), palabra
        assert not CADASTRAL_REFERENCE_RE.search(literal)
    for nombre in ("cinta.js", "vista-cinta.js"):
        codigo = (SITE / nombre).read_text(encoding="utf-8")
        assert "titular" not in codigo and "propietari" not in codigo, nombre
    css = (SITE / "estilo.css").read_text(encoding="utf-8")
    assert ".pc-cinta-eje__rotulo" in css and ".pc-cinta__insignia--empalme" in css


@pytest.mark.integration
def test_ca12_capturas_adjuntas() -> None:
    """CA12. [integración] Capturas en escritorio y móvil, claro y oscuro, de una vía sintética con
    un ramal."""
    capturas = sorted(CAPTURAS.glob("*.png"))
    nombres = {p.name for p in capturas}
    assert 4 <= len(capturas) <= 8, nombres
    for esperado in (
        "ramal-escritorio-claro.png",
        "ramal-escritorio-oscuro.png",
        "ramal-movil-claro.png",
        "ramal-movil-oscuro.png",
    ):
        assert esperado in nombres
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
