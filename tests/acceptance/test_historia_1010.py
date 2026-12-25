"""Historia #1010: cruces de cauce al final de la cola del backoffice, con motivo en la ficha (hija C de #1006).

La interfaz es JavaScript en `infra/revision-worker/public/`. Sus casos de Node (`H1010 CA<n>: …`,
en `infra/revision-worker/test/cauces.test.mjs`) se lanzan por nombre con `node --test`, sin red.
CA5 (copia de los textos del dominio y huella del fundador) queda para cuando exista
`domain/watercourse_crossing_review_texts.py` (ADR 0169, historia #1009): aquí solo se comprueba
la parte del Worker, con el interruptor apagado.
"""

from __future__ import annotations

import pytest

from tests.infra.nodo_revision import assert_node_tests_pass, written_case_names

# ruff: noqa: E501  (las docstrings copian el criterio literal)

pytestmark = pytest.mark.acceptance

HISTORIA = 1010
CASOS = {1: 2, 2: 2, 3: 2, 4: 1, 5: 1, 6: 1}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_orden_en_tres_grupos() -> None:
    """Dado un municipio con `cauces.json` válido y `CONFIG.cauces.activo`, cuando se arma la cola del municipio, entonces el orden es estable en tres grupos: el resto, los de cruce de cauce y los de calificativo informativo (#820). Un tramo que es de los dos grupos va con los informativos. Su `confianza` y su `posicion` son las del índice. La cola única del ámbito ordena con la clave informativo → cruce de cauce → banda de confianza → orden."""
    _casos(1)


def test_ca2_rotulo_y_seccion_de_la_ficha() -> None:
    """Dado un tramo marcado, cuando se pinta la cola, entonces la fila lleva el rótulo «Cruce de cauce». Cuando se abre su ficha, una sección muestra el motivo fijo, el cauce (o «cauce sin nombre») y los metros dentro y la fracción en texto. Ningún texto habla de corte, ilegalidad ni propietarios."""
    _casos(2)


def test_ca3_fichero_ausente_o_no_valido() -> None:
    """Dado `cauces.json` ausente (404), la cola y la ficha quedan como sin la señal y sin error. Si no es válido o es de otro municipio, no se reordena nada, la cola muestra la nota fija y la ficha no pinta la sección."""
    _casos(3)


def test_ca4_apagado_no_cambia_nada() -> None:
    """Dado `CONFIG.cauces.activo` en `false`, cuando se carga la cola o la ficha, entonces no se pide `cauces.json` y el HTML es el mismo que antes."""
    _casos(4)


def test_ca5_textos_del_worker_e_interruptor_apagado() -> None:
    """Los textos viven en `TEXTOS_CRUCE_CAUCE` de `config.js` y `CONFIG.cauces.activo` es `false` hasta la marca del fundador (la copia del dominio llega con #1009)."""
    _casos(5)


def test_ca6_validar_cauces_lista_blanca() -> None:
    """`validarCauces` (Node) rechaza cada violación de la lista blanca del formato y la fixture pasa."""
    _casos(6)
