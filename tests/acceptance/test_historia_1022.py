"""Historia #1022: el Worker lee `cauces.json` `@2` y rotula el cruce transversal (hija C de #1017).

Los casos de Node viven en `infra/revision-worker/test/cauces-transversal.test.mjs` (`H1022 CA<n>`).
Los docstrings copian los criterios.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import hashlib
from datetime import date

import pytest

from parcel_intel.domain import watercourse_crossing_review_texts as module
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.watercourse_crossing_review_texts import (
    WATERCOURSE_CROSSING_REVIEW_TEXTS,
    WATERCOURSE_TRAVERSAL_REVIEW_TEXTS,
    compute_watercourse_crossing_review_text_hash,
)
from tests.infra.nodo_revision import assert_node_tests_pass, node_eval_json, written_case_names

pytestmark = pytest.mark.acceptance


def test_ca1_fila_y_ficha_del_transversal() -> None:
    """CA1. Dado un `cauces.json` `cruces_cauce_backoffice@2` válido (claves del apartado «Documento @2» de la madre), cuando el Worker lo carga con `CONFIG.cauces.activo` y `CONFIG.cauces.transversal.activo`, entonces la fila del tramo `transversal` lleva el rótulo «Cruce de cauce (transversal)», va en el mismo grupo final que los cruces de cauce de hoy (en la cola del municipio y en la del ámbito, y en la página del municipio), y la ficha muestra la sección «Cruce de cauce» con el motivo transversal con el nombre del cauce (o la variante sin nombre), la línea del cauce y la de metros de hoy (`metros_dentro` y `fraccion`)."""
    assert len(written_case_names(1, 1022)) == 1
    assert_node_tests_pass(r"^H1022 CA1:", 1)


def test_ca2_interruptor_apagado_descarta_los_transversales() -> None:
    """CA2. Dado el mismo documento con `CONFIG.cauces.transversal.activo` apagado, entonces los tramos `transversal` se descartan al cargar: cola y ficha salen byte a byte como sin ellos, y los `a_lo_largo` como hoy."""
    assert len(written_case_names(2, 1022)) == 1
    assert_node_tests_pass(r"^H1022 CA2:", 1)


def test_ca3_un_arroba1_sale_como_hoy() -> None:
    """CA3. Dado un `@1` como el de hoy, entonces todo sale como hoy (sus tramos son `a_lo_largo`)."""
    assert len(written_case_names(3, 1022)) == 1
    assert_node_tests_pass(r"^H1022 CA3:", 1)


def test_ca4_validar_cauces_rechaza_lo_que_no_vale() -> None:
    """CA4. Dado un `@2` con una clave fuera de la lista blanca, sin `tipo`, con `tipo` desconocido, con `metros_banda` no entero o fuera de `metros_dentro <= metros_banda <= longitud_m`, con `metodo` que no casa con el esquema, o un `@1` con claves de `@2`, entonces `validarCauces` lo rechaza y la cola sale en su orden de siempre con la nota `error_cola`."""
    assert len(written_case_names(4, 1022)) == 1
    assert_node_tests_pass(r"^H1022 CA4:", 1)


def test_ca5_textos_copia_exacta_marca_y_huella_del_a_lo_largo_intacta() -> None:
    """CA5. `TEXTOS_CRUCE_CAUCE_TRANSVERSAL` de `config.js` es copia exacta de `WATERCOURSE_TRAVERSAL_REVIEW_TEXTS`; pasan el veto de palabras; `CONFIG.cauces.transversal.activo` es `true` si y solo si `WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION` tiene marca con la huella de los textos de hoy (test). La huella y la marca de `WATERCOURSE_CROSSING_REVIEW_TEXTS` no cambian."""
    assert len(written_case_names(5, 1022)) == 1
    assert_node_tests_pass(r"^H1022 CA5:", 1)
    copy = node_eval_json(
        "import { TEXTOS_CRUCE_CAUCE_TRANSVERSAL } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_CRUCE_CAUCE_TRANSVERSAL));"
    )
    assert copy == WATERCOURSE_TRAVERSAL_REVIEW_TEXTS
    for text in WATERCOURSE_TRAVERSAL_REVIEW_TEXTS.values():
        assert banned_words_in(text) == ()
    active = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(CONFIG.cauces.transversal.activo));"
    )
    mark = module.WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION
    assert mark is not None and mark.validated_by_founder == date(2026, 12, 25)
    assert active == (mark.text_hash == module.compute_watercourse_traversal_review_text_hash())
    canonical = "\n".join(
        f"{k}|{WATERCOURSE_TRAVERSAL_REVIEW_TEXTS[k]}"
        for k in sorted(WATERCOURSE_TRAVERSAL_REVIEW_TEXTS)
    )
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == mark.text_hash
    # La marca del «a lo largo» no cambia.
    old = module.WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION
    assert old is not None
    assert old.text_hash == "ef72f5e671e90e01c0bad3a692c6c70f420c8ee06f8b40d1dde249e3fdad3f21"
    assert old.text_hash == compute_watercourse_crossing_review_text_hash()
    assert set(WATERCOURSE_CROSSING_REVIEW_TEXTS) == {
        "titulo",
        "motivo",
        "rotulo_cola",
        "cauce_sin_nombre",
        "metros",
        "error_cola",
    }
