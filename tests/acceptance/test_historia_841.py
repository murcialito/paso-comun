# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #841: las listas del backoffice muestran por defecto solo lo pendiente. La interfaz es
JavaScript en `infra/revision-worker/`: sus casos de Node (`H841 CA<n>: ...`, en
`test/filtro-pendientes.test.mjs`) se lanzan por nombre con `node --test`, sin red."""

import pytest

from tests.infra.nodo_revision import assert_node_tests_pass, written_case_names

pytestmark = pytest.mark.acceptance

HISTORIA = 841


def _lanzar(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert escritos, f"falta el caso H{HISTORIA} CA{criterio}"
    assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))


def test_ca1_solo_pendientes_marcada_por_defecto() -> None:
    """CA1. Dado una lista de tramos, indicios o franjas con decisiones propias y sin preferencia guardada, cuando se pinta, entonces «Solo pendientes» sale marcada y las filas con decisión vigente (aprobada, rechazada, etc.) llevan `hidden`, mientras las `pendiente` y `caducada` se ven."""
    _lanzar(1)


def test_ca2_desmarcar_muestra_todo_y_guarda() -> None:
    """CA2. Dado la casilla marcada, cuando el revisor la desmarca, entonces se ven todas las filas (como hoy) y la preferencia «desmarcada» se guarda."""
    _lanzar(2)


def test_ca3_preferencia_guardada_por_lista() -> None:
    """CA3. Dado una preferencia guardada (marcada o desmarcada), cuando se vuelve a pintar la lista (otro municipio, recarga), entonces la casilla refleja lo guardado; la preferencia de una lista no cambia la de las otras dos."""
    _lanzar(3)


def test_ca4_almacenamiento_no_disponible() -> None:
    """CA4. Dado el almacenamiento del navegador no disponible o con un valor inválido, cuando se pinta, entonces se usa el valor por defecto (marcada) sin error."""
    _lanzar(4)


def test_ca5_revisar_de_nuevo_excluyente() -> None:
    """CA5. Dado «Solo a revisar de nuevo», cuando se marca, entonces se desmarca «Solo pendientes» y solo se ven las `caducada` (comportamiento actual); al desmarcarla vuelve a aplicarse la preferencia de «Solo pendientes» guardada."""
    _lanzar(5)


def test_ca6_recuento() -> None:
    """CA6. Dado la lista con filtro activo, entonces un recuento visible dice «N pendientes de M» (N = filas visibles por pendiente o caducada, M = total) y se actualiza al cambiar las casillas; con la casilla desmarcada sigue mostrando el mismo recuento."""
    _lanzar(6)


def test_ca7_texto_nada_pendiente() -> None:
    """CA7. Dado que no queda ninguna fila pendiente y la casilla está marcada, entonces se muestra un texto «No queda nada pendiente en este municipio. Desmarca «Solo pendientes» para ver los ya revisados.» (en `config.js`, no en el código de la vista)."""
    _lanzar(7)


def test_ca8_sin_decisiones_no_hay_casilla() -> None:
    """CA8. Dado un municipio sin decisiones disponibles (`decisionesDisponibles` falso), entonces no hay casilla ni se oculta nada, como hoy."""
    _lanzar(8)


def test_ca9_sin_ocultar_en_caliente() -> None:
    """CA9. Dado un cambio de decisión que hace pasar una fila de pendiente a decidida sin recargar, no se reordena ni se oculta en caliente (se refleja al volver a pintar); no se pide esto en esta historia."""
    _lanzar(9)
