"""Aceptación de la historia #1146: retoques de textos tras la épica del enfoque único."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.site import paginas
from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]


def _texto(ruta: str) -> str:
    return (SITE / ruta).read_text(encoding="utf-8")


def _sin_marcas_pendientes() -> None:
    assert not paginas.problemas_validacion(SITE, RAIZ / "curated/paginas/validaciones.json")


def test_ca1_leyenda_de_confianza() -> None:
    """CA1. La leyenda de confianza del visor dice: «La confianza dice cómo de clara es la
    diferencia entre las fuentes. No es un dictamen.», coherente con `cuidar/#confianza`. Ningún
    texto de `site/` (salvo datos) define la confianza como «cuánta evidencia»."""
    frase = "La confianza dice cómo de clara es la diferencia entre las fuentes. No es un dictamen."
    assert frase in _texto("config.js")
    assert "cómo de clara es la diferencia entre las fuentes" in _texto("cuidar/index.html")
    for fichero in SITE.rglob("*"):
        if fichero.suffix in {".html", ".js"} and "datos" not in fichero.parts:
            assert "cuánta evidencia" not in fichero.read_text(encoding="utf-8").lower(), fichero


def test_ca2_quienes_somos() -> None:
    """CA2. `quienes-somos/` sustituye «si se tiene que poder pasar» por «si debe estar abierto al
    paso», con la marca de `curated/paginas/validaciones.json` renovada."""
    pagina = _texto("quienes-somos/index.html")
    assert "si debe estar abierto al paso" in pagina
    assert "si se tiene que poder pasar" not in pagina
    _sin_marcas_pendientes()


def test_ca3_inventario_de_los_diez() -> None:
    """CA3. `curated/inventario/estado.json` incluye 28040, 28091 y 28147 como `sin_localizar` con
    fecha 2026-12-28; `publicar-inventario --ambito` publica los diez y `metodologia/` los lista con
    la misma fecha (marca de la página renovada)."""
    curado = json.loads((RAIZ / "curated/inventario/estado.json").read_text(encoding="utf-8"))
    publicado = json.loads(_texto("datos/inventario.json"))["municipios"]
    metodologia = _texto("metodologia/index.html")
    assert len(publicado) == 10
    for ine in ("28040", "28091", "28147"):
        entrada = {"ine": ine, "estado": "sin_localizar", "fecha": "2026-12-28"}
        assert entrada in curado["municipios"]
        assert any(entrada.items() <= m.items() for m in publicado)
        assert (
            f'data-ine="{ine}" data-estado="sin_localizar" data-fecha="2026-12-28"' in metodologia
        )
    _sin_marcas_pendientes()


def test_ca4_via_sin_estado_juridico(tmp_path: Path) -> None:
    """CA4. Una vía sin estado jurídico muestra en su ficha: «Sin datos de estado jurídico. Eso no
    significa que no exista una disposición: no la hemos localizado.» (con su marca, si la tiene,
    renovada). No se toca la lista de `vias/`."""
    assert_node_tests_pass("H524 CA3", tmp_path)
    assert_node_tests_pass("H1146 CA4", tmp_path)


def test_ca5_medida_con_datos_fijos() -> None:
    """CA5. `test_ca8` de `tests/acceptance/test_historia_1129.py` no elige vía ni tramo leyendo
    `site/datos`: usa fixtures fijas servidas con `sustituir` (como `medir_ficha`), sigue midiendo
    en Chrome y sigue fallando en CI sin Chrome."""
    anterior = (RAIZ / "tests/acceptance/test_historia_1129.py").read_text(encoding="utf-8")
    assert "_via_con_tramos_y_revisados" not in anterior
    assert "DATOS_FIJOS" in anterior and "en CI hace falta Chrome" in anterior
    fijos = RAIZ / "tests/fixtures/historia_1146"
    (via,) = json.loads((fijos / "vias.json").read_text(encoding="utf-8"))["vias"]
    tramos = json.loads((fijos / "discrepancias_28043.geojson").read_text(encoding="utf-8"))
    assert tramos["features"]
    assert all(f["properties"]["tramo"]["via"] == via["id"] for f in tramos["features"])
