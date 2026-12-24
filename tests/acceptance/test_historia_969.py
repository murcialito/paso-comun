"""Historia #969 (hija A de #968): cola única de indicios del ámbito, por confianza, con filtros,
contador y muestra.

La lógica es de front: los casos de Node `H969 CA<k>: …` (`infra/revision-worker/test/
cola-ambito-indicios.test.mjs`) se lanzan por nombre con `node --test`. Sin red.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import pytest

from tests.infra.nodo_revision import WORKER, assert_node_tests_pass, written_case_names

pytestmark = pytest.mark.acceptance

HISTORIA = 969
JS = WORKER / "public" / "js"


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert escritos, f"no hay casos H969 CA{criterio} escritos"
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    assert not [n for n in escritos if n not in set(resultado.passed)]


def test_ca1_una_sola_lista_por_confianza_con_municipio_y_tanda() -> None:
    """CA1. Dados los índices y las decisiones propias de varios municipios, cuando se abre `/indicios`, entonces hay una sola lista con los tramos de todos los municipios del ámbito ordenados por confianza ascendente (`baja`, `media`, `alta`; una confianza desconocida va después de `alta`), con el orden publicado dentro de cada banda (y, entre municipios, el de la tabla del ámbito), y cada fila muestra su municipio y su tanda."""
    _casos(1)


def test_ca2_calificativo_informativo_al_final() -> None:
    """CA2. Dado un tramo con calificativo informativo vigente propio (#820), cuando se ordena, entonces va al final de la lista, después de todos los demás y con el mismo orden relativo."""
    _casos(2)


def test_ca3_filtros_combinados_sin_cambiar_el_orden() -> None:
    """CA3. Dados filtros de tanda, de municipio y de estado (`pendiente`, `aprobado`, `rechazado`, `caducada`, `completo`, y `en_disputa` solo para quien desempata), cuando se combinan, entonces la lista muestra solo lo que cumple todos, sin cambiar el orden. El estado inicial es «Solo pendientes» como hoy (#841) y la elección queda en el navegador."""
    _casos(3)


def test_ca4_contador_por_tanda_y_municipio_sin_indice() -> None:
    """CA4. Dada la lista, cuando se carga, entonces un contador muestra por tanda `{pendientes} de {total}` (pendiente = sin decisión propia vigente, incluida la caducada) y el total del ámbito. Un municipio sin índice desplegado no rompe la lista ni el contador, y se avisa de cuál falta."""
    _casos(4)


def test_ca5_muestra_al_azar_con_semilla() -> None:
    """CA5. Dado el modo «muestra al azar» con un tamaño `n` y una semilla (`?muestra=<n>&semilla=<texto>`), cuando se aplica, entonces la lista pasa a ser `n` tramos pendientes elegidos con un generador determinista de la semilla (misma semilla, misma muestra), sin priorizar, y se indica «muestra de {n}». Sin semilla se genera una y se muestra, para poder repetirla."""
    _casos(5)


def test_ca6_recuento_propio_de_aprobados_y_rechazados_por_tanda() -> None:
    """CA6. Dada la cola, cuando el revisor ha decidido tramos, entonces se muestra por tanda el recuento propio de aprobados y rechazados (solo decisiones propias, nunca las ajenas) para medir la precisión de la tanda."""
    _casos(6)


def test_ca7_enlace_a_la_ficha_y_filtros_conservados() -> None:
    """CA7. Dada la cola, cuando se abre un tramo y se vuelve, entonces el enlace a la ficha es el de hoy (`enlaceFichaIndicio`) y la lista conserva los filtros."""
    _casos(7)


def test_ca8_cola_por_municipio_igual_y_logica_pura_en_modulo_propio() -> None:
    """CA8. Dados los tests del Worker, cuando se ejecutan, entonces la cola por municipio de la página de municipio (#760) sigue igual, y la lógica nueva es pura (sin DOM ni red) en un módulo propio, con la vista aparte y los dobles actuales (`dom-falso.mjs`, `dobles.mjs`)."""
    _casos(8)
    puro = (JS / "cola-ambito-indicios.js").read_text(encoding="utf-8")
    for prohibido in ("document", "fetch(", "location", "createElement", "localStorage"):
        assert prohibido not in puro, prohibido
    assert "export function crearVistaColaAmbitoIndicios" in (
        JS / "vista-cola-indicios.js"
    ).read_text(encoding="utf-8")
