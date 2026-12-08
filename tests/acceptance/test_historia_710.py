"""Historia #710 — el backoffice admite un service token de Access que solo puede exportar
(hija B de #707, ADR 0127). Los casos de Node: `infra/revision-worker/test/servicio.test.mjs`.
"""

import re

import pytest

from tests.infra import test_revision_worker as estatico
from tests.infra.nodo_revision import assert_node_tests_pass, written_case_names

pytestmark = pytest.mark.acceptance

RUNBOOK = estatico.RUNBOOK.read_text(encoding="utf-8")


def _node(criterio: int, minimo: int) -> None:
    assert len(written_case_names(criterio, historia=710)) >= minimo
    assert_node_tests_pass(rf"^H710 CA{criterio}:", minimo)


def test_ca1_las_tres_rutas_de_exportar_dan_los_mismos_bytes_al_servicio() -> None:
    """Dado un JWT de servicio válido con `common_name` igual a `SERVICIO_EXPORTAR`, las tres
    rutas `GET .../exportar` responden como para una persona con rol `exportar`."""
    _node(1, 1)


def test_ca2_el_servicio_no_puede_nada_mas_que_exportar() -> None:
    """Con esa misma identidad, los POST, los `mis-*`, `HEAD` de exportar, `/`, un activo y una
    ruta reservada dan 403."""
    _node(2, 1)


def test_ca3_sin_servicio_exportar_o_distinto_todo_da_403() -> None:
    """Con `SERVICIO_EXPORTAR` ausente, vacío o distinto, un JWT de servicio da 403."""
    _node(3, 1)


def test_ca4_formas_de_servicio_no_validas_y_firma_mala_dan_403() -> None:
    """Un JWT sin `email` con `type` distinto de `app`, `sub` no vacío o `common_name` ausente,
    vacío, largo o con caracteres fuera de la lista da 403; con firma, `iss`, `aud` o `exp`
    malos también."""
    _node(4, 2)


def test_ca5_el_camino_de_persona_no_cambia() -> None:
    """Un JWT con `email` de una revisora y `common_name` sigue el camino de persona sin
    cambios: la suite actual pasa entera."""
    _node(5, 1)
    assert_node_tests_pass(r"^H(417|463|656) CA", 40)


def test_ca6_runbook_documenta_alta_rotacion_y_baja_sin_valores_reales() -> None:
    """Runbook §4, §5 y §9: alta, rotación y baja del service token y del secreto
    `SERVICIO_EXPORTAR`, sin valores reales."""
    secciones = estatico.runbook_sections()
    assert "Service Auth" in secciones[4]
    assert "SERVICIO_EXPORTAR" in secciones[5]
    assert "Rotación" in secciones[5] and "Baja" in secciones[5]
    assert "service token" in secciones[9]
    estatico.test_runbook_sin_correos_aud_ni_claves_reales()
    assert not re.search(r"[0-9a-f]{32,}", RUNBOOK)
