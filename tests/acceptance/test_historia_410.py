"""Historia #410: modo recorrer — aviso de seguridad y respeto y enganche con los avisos.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H410 CAn»),
con dobles del almacenamiento, la vista y la geolocalización.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance


def test_ca1_primera_vez_aviso_antes_de_pedir_la_ubicacion(tmp_path: Path) -> None:
    """CA1. Dado el modo recorrer, cuando la persona lo abre por primera vez (no hay indicador
    «visto») y aún no ha activado la ubicación, entonces se muestra el aviso y no se pide la
    ubicación (`geolocation`) hasta que pulsa «Entendido»; sin pulsarlo no hay llamada a la
    geolocalización. Tras pulsarlo se guarda «visto» y las aperturas siguientes (también en
    sesiones nuevas) no lo muestran solo, pero la ubicación se sigue pidiendo solo por acción de
    la persona."""
    assert_node_tests_pass("H410 CA1:", tmp_path)


def test_ca2_control_aviso_de_respeto_accesible(tmp_path: Path) -> None:
    """CA2. Dado el modo recorrer activo, cuando la persona quiere releer el aviso, entonces hay
    un control siempre visible («Aviso de respeto») que lo abre de nuevo, accesible con teclado,
    con etiqueta y foco gestionado al abrir y cerrar."""
    assert_node_tests_pass("H410 CA2:", tmp_path)


def test_ca3_texto_aprobado_sin_palabras_vetadas(tmp_path: Path) -> None:
    """CA3. Dado el aviso, cuando se muestra, entonces contiene exactamente el texto aprobado por
    el fundador (constante única en el módulo, con su aprobación anotada) y ninguna palabra de
    `BANNED_WORDS` ni «denuncia»; no nombra a propietarios ni fincas. Se prueba con un test que
    lee las palabras vetadas."""
    assert_node_tests_pass("H410 CA3:", tmp_path)


def test_ca4_sin_avisos_abiertos_no_hay_enlace(tmp_path: Path) -> None:
    """CA4. Dado `AVISOS_ABIERTOS` apagado (valor por defecto) o sin formulario de #369, cuando
    se muestra el aviso, entonces no hay enlace ni botón de avisos y el texto no promete un canal
    que no existe."""
    assert_node_tests_pass("H410 CA4:", tmp_path)


def test_ca5_con_avisos_abiertos_enlaza_con_el_formulario(tmp_path: Path) -> None:
    """CA5. Dado `AVISOS_ABIERTOS` encendido y el formulario de #369 presente, cuando hay un
    tramo seleccionado, entonces el aviso enlaza al formulario con el id público del tramo
    prellenado (un tramo no publicado no genera enlace)."""
    assert_node_tests_pass("H410 CA5:", tmp_path)


def test_ca6_movil_de_360_px_con_el_sistema_de_diseno(tmp_path: Path) -> None:
    """CA6. Dado un móvil de 360 px de ancho y el sistema de diseño (contraste, tamaño táctil
    mínimo, `prefers-reduced-motion`), cuando se muestra el aviso, entonces no tapa el control de
    cerrar ni desborda; se comprueba con captura del navegador."""
    assert_node_tests_pass("H410 CA6:", tmp_path)


def test_ca7_no_guarda_nada_de_la_persona(tmp_path: Path) -> None:
    """CA7. Dado el aviso, cuando se revisa el código, entonces no guarda nada de la persona ni de
    su posición: solo un indicador booleano «visto» en `localStorage` (si el almacenamiento falla
    o está bloqueado, el aviso se muestra igual y no se rompe nada) y no hace llamadas de red."""
    assert_node_tests_pass("H410 CA7:", tmp_path)
