"""Historia #800: un timeout dentro de un comando no cuenta como «cambio real» en red-externa."""

import ast
from pathlib import Path

import pytest

from tests.red_support import ServiceUnavailableExit, assert_exit_ok, service_unavailable_cause

pytestmark = pytest.mark.acceptance

ACCEPTANCE = Path(__file__).parent
AFFECTED = {
    "test_historia_122.py": "test_ca7_integracion_tramo_real_corto",
    "test_historia_183.py": (
        "test_ca8_colmenar_con_red_los_solapes_sobre_asfalto_desaparecen_y_el_desplazamiento_sigue"
    ),
    "test_historia_208.py": "test_ca10_integracion_colmenar_contra_la_idem",
    "test_historia_239.py": "test_ca9_colmenar_con_red_real",
    "test_historia_250.py": "test_ca8_aranjuez_real_completa_con_al_menos_una_franja",
    "test_historia_444.py": "test_ca6_numeros_del_catastro_real_de_colmenar",
    "test_historia_84.py": "test_ca15_integracion_colmenar_real_19_vias_y_893_tramos",
}


def test_ca1_fallos_de_servicio_se_reconocen_como_no_disponible() -> None:
    """CA1. Dado un test `red` cuyo comando sale con código != 0, cuando todas las líneas
    `FALLO` son de servicio no disponible, entonces se lanza una excepción que
    `service_unavailable_cause` reconoce."""
    with pytest.raises(ServiceUnavailableExit) as info:
        assert_exit_ok(
            1, "FALLO 28043 franja 1975: ReadTimeout\nFALLO 28043 franja 1991: ReadTimeout"
        )
    assert service_unavailable_cause(info.value) is not None


def test_ca2_un_fallo_ajeno_o_sin_lineas_es_aserto() -> None:
    """CA2. Dado el mismo caso, cuando alguna línea de fallo no es de servicio no disponible
    (o no hay ninguna clasificable), entonces falla con `AssertionError`."""
    with pytest.raises(AssertionError):
        assert_exit_ok(1, "FALLO 1: ReadTimeout\nFALLO 2: ValueError: x")
    with pytest.raises(AssertionError):
        assert_exit_ok(1, "")


def _calls_assert_exit_ok(path: Path, name: str) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return any(
                isinstance(n, ast.Call) and getattr(n.func, "id", "") == "assert_exit_ok"
                for n in ast.walk(node)
            )
    return False


@pytest.mark.parametrize(("fichero", "nombre"), sorted(AFFECTED.items()))
def test_ca3_los_siete_tests_usan_assert_exit_ok(fichero: str, nombre: str) -> None:
    """CA3. Los siete tests listados usan `assert_exit_ok` en lugar de `assert code == 0`."""
    assert _calls_assert_exit_ok(ACCEPTANCE / fichero, nombre)


def test_ca4_hay_tests_unitarios_de_la_clasificacion() -> None:
    """CA4. Existe `tests/test_red_servicio_no_disponible.py` con la clasificación de la salida."""
    texto = (ACCEPTANCE.parent / "test_red_servicio_no_disponible.py").read_text("utf-8")
    assert "assert_exit_ok" in texto
