"""Historia #478: el camino actual y los indicios de los municipios vecinos se ven atenuados.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H478 CAn»).
Los criterios de contraste real (CA5) se comprueban además en las capturas de la PR.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]


def test_ca1_camino_actual_vecino_atenuado(tmp_path: Path) -> None:
    """CA1. Dado un municipio elegido con vecinos cargados, cuando se dibuja `camino_actual`,
    entonces los rasgos cuyo `ine` de origen no es el elegido llevan un estilo atenuado (línea y
    halo con menos grosor y menos opacidad que el normal) y los del elegido el estilo normal."""
    assert_node_tests_pass("H478 CA1", tmp_path)


def test_ca2_indicios_vecinos_atenuados_con_su_confianza(tmp_path: Path) -> None:
    """CA2. Dado lo mismo para la capa de indicios, cuando se dibuja, entonces los de vecinos se
    atenúan igual y conservan su diferencia de confianza (patrón y grosor relativo)."""
    assert_node_tests_pass("H478 CA2", tmp_path)


def test_ca3_cambio_de_municipio_intercambia_estilo_sin_red(tmp_path: Path) -> None:
    """CA3. Dado un cambio de municipio elegido que reutiliza vecinos ya cargados, cuando se
    elige, entonces se intercambia el estilo sin ninguna petición de red nueva."""
    assert_node_tests_pass("H478 CA3", tmp_path)


def test_ca4_atenuado_pulsable_con_ficha_normal(tmp_path: Path) -> None:
    """CA4. Dado un tramo o indicio atenuado, cuando se pulsa, entonces abre la misma ficha con
    el estilo de seleccionado normal; no reduce el área pulsable."""
    assert_node_tests_pass("H478 CA4", tmp_path)


def test_ca5_distinguible_en_los_dos_temas(tmp_path: Path) -> None:
    """CA5. Dado el tema claro y el oscuro, cuando se pintan vecinos atenuados, entonces siguen
    distinguibles (constantes por tema en `estilos-capas.js`)."""
    assert_node_tests_pass("H478 CA5", tmp_path)


def test_ca6_recuento_del_elegido(tmp_path: Path) -> None:
    """CA6. Dado el panel de capas, cuando hay vecinos cargados, entonces el recuento es el del
    municipio elegido y se actualiza al cambiar sin volver a pedir."""
    assert_node_tests_pass("H478 CA6", tmp_path)


def test_ca7_otras_capas_no_cambian(tmp_path: Path) -> None:
    """CA7. Dadas las vías pecuarias, los candidatos, los montes y los cauces, cuando se elige un
    municipio, entonces no cambian de estilo ni de ámbito."""
    assert_node_tests_pass("H478 CA7", tmp_path)


def test_ca8_ca9_enlace_y_fallos_como_en_407(tmp_path: Path) -> None:
    """CA8/CA9. El enlace `?municipio=&tramo=` señala un único municipio y el fallo de un vecino
    se avisa y se reintenta como en #407."""
    assert_node_tests_pass("H478 CA8", tmp_path)


def test_ca10_nada_publicado_cambia_y_el_espejo_coincide(tmp_path: Path) -> None:
    """CA10. Dados los ficheros de `site/datos/` y el espejo del sistema de diseño, cuando corren
    los tests, entonces no cambia ningún fichero publicado ni el índice, y `estilos-capas.js`
    coincide con el espejo."""
    assert_node_tests_pass("H478 CA10", tmp_path)
    cambiados = subprocess.run(
        ["git", "status", "--porcelain", "--", "site/datos"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert cambiados == "", cambiados
    indice = json.loads((ROOT / "site/datos/indice.json").read_text(encoding="utf-8"))
    assert all(len(m["bbox"]) == 4 for m in indice["municipios"])
