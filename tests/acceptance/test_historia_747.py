"""Historia #747: la ficha del indicio y una página del backoffice muestran los cruces con
infraestructura (hija 3 de #737).

La interfaz es JavaScript en `infra/revision-worker/public/`. Sus casos de Node (`H747 CA<n>: …`,
en `infra/revision-worker/test/cruces.test.mjs`) se lanzan por nombre con `node --test`, sin red,
con un `cruces.json` sintético (#745 y #746 aún no producen el real), y se exige que pase cada
nombre escrito (lección de #208). Aquí van además los cruces con el dominio de Python (copia de los
textos, marca del fundador e interruptor) y la comprobación de que nada llega a `site/`.
"""

from __future__ import annotations

from datetime import date

import pytest

from parcel_intel.domain import crossing_review_texts as review_texts
from parcel_intel.domain.crossing_review_texts import (
    CROSSING_REVIEW_TEXTS,
    CrossingReviewTextsError,
    check_crossing_review_texts,
    compute_crossing_review_text_hash,
    crossing_review_text_problems,
)
from parcel_intel.domain.planning_stretch import INFRASTRUCTURE_CROSSING_NOTE
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 747
JS = WORKER / "public" / "js"

# Casos de Node escritos hoy por criterio.
CASOS = {1: 4, 2: 2, 3: 2, 4: 3}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def _interruptor() -> bool:
    activo = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(CONFIG.cruces.activo));"
    )
    assert isinstance(activo, bool)
    return activo


def test_ca1_la_ficha_muestra_los_cruces_de_su_indicio() -> None:
    """CA1. Con `CONFIG.cruces.activo = true` y la marca vigente, dada la ficha de un tramo cuyo
    indicio tiene cruces en `cruces.json`, entonces la ficha muestra una sección con cada cruce de
    ese indicio, ordenados por km: vía, km de inicio y fin (con `km_text` como el resto de la
    ficha), metros y la nota `TEXTOS_CRUCES.nota`; y, si `ENLACES_EXTERNOS_VALIDADOS`, los
    enlaces externos al `punto` del cruce."""
    _casos(1)


def test_ca2_pagina_de_cruces_del_municipio_y_enlace_en_la_cola() -> None:
    """CA2. La página `cruces.html?municipio=<ine>` lista todos los cruces del municipio; los de
    `tramos: []` se marcan «indicio retirado entero del visor» y los demás enlazan a la ficha de
    cada tramo. La cola de indicios enlaza a esa página solo con el interruptor encendido."""
    _casos(2)
    assert (WORKER / "public" / "cruces.html").is_file()
    assert "inicio-cruces.js" in (WORKER / "public" / "cruces.html").read_text(encoding="utf-8")


def test_ca3_interruptor_apagado_no_pide_ni_pinta_nada() -> None:
    """CA3. Con el interruptor apagado no se pide `cruces.json` ni se crea ningún nodo: el árbol
    serializado de todas las fichas y páginas de #567 es el de antes (lección de #657)."""
    _casos(3)
    ficha = (JS / "pagina-ficha-indicio.js").read_text(encoding="utf-8")
    assert "crucesActivo = CONFIG.cruces.activo" in ficha
    assert "cruces = null" in (JS / "vista-ficha-indicio.js").read_text(encoding="utf-8")
    assert "...(cruces ? [cruces] : [])" in (JS / "vista-ficha-indicio.js").read_text(
        encoding="utf-8"
    )
    cola = (JS / "pagina-cola-indicios.js").read_text(encoding="utf-8")
    assert "crucesActivo = CONFIG.cruces.activo" in cola


def test_ca4_sin_fichero_no_hay_seccion_y_con_uno_invalido_hay_error_fijo() -> None:
    """CA4. Sin `cruces.json` (404) la sección no se pinta; con uno que no valida (esquema,
    claves, `municipio`, ids) la sección muestra el error fijo y el resto de la ficha no cambia.
    Ningún mensaje repite un valor leído."""
    _casos(4)


def test_ca5_textos_copia_exacta_y_marca_a_la_par_del_interruptor() -> None:
    """CA5. `TEXTOS_CRUCES` de `config.js` es igual a `CROSSING_REVIEW_TEXTS` de
    `domain/crossing_review_texts.py`, su `nota` es `INFRASTRUCTURE_CROSSING_NOTE`, y un test
    exige que `CONFIG.cruces.activo` y `CROSSING_REVIEW_TEXT_VALIDATION` vayan a la par (con
    marca, su huella es la de los textos)."""
    copia = node_eval_json(
        "import { TEXTOS_CRUCES } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_CRUCES));"
    )
    assert copia == CROSSING_REVIEW_TEXTS
    assert CROSSING_REVIEW_TEXTS["nota"] == INFRASTRUCTURE_CROSSING_NOTE
    assert crossing_review_text_problems() == ()
    for texto in CROSSING_REVIEW_TEXTS.values():
        assert banned_words_in(texto) == ()
    assert len(compute_crossing_review_text_hash()) == 64

    marca = review_texts.CROSSING_REVIEW_TEXT_VALIDATION
    # Interruptor y marca van a la par: sin marca, apagado; con marca, su huella es la vigente.
    assert _interruptor() == (marca is not None)
    if marca is not None:
        check_crossing_review_texts()
    # El mecanismo: sin marca, o con otra huella, los textos no se pueden desplegar.
    with pytest.raises(CrossingReviewTextsError):
        check_crossing_review_texts(None)
    with pytest.raises(CrossingReviewTextsError):
        check_crossing_review_texts(
            TextValidation(date(2026, 12, 10), "https://x.invalid/c", "0" * 64)
        )
    check_crossing_review_texts(
        TextValidation(
            date(2026, 12, 10), "https://x.invalid/c", compute_crossing_review_text_hash()
        )
    )


def test_ca5_el_armado_no_depende_de_la_marca() -> None:
    """CA5 (sin bloqueo, lección de #682): el armado del backoffice no consulta esta marca."""
    fuente = (
        ROOT / "src" / "parcel_intel" / "application" / "assemble_backoffice_deployment.py"
    ).read_text(encoding="utf-8")
    assert "crossing_review" not in fuente


def test_ca6_nada_de_esto_llega_a_site() -> None:
    """CA6. Nada de esto llega a `site/`: un test comprueba que ningún fichero de `site/` contiene
    `cruces_backoffice` ni las claves de `TEXTOS_CRUCES`."""
    prohibidos = ["cruces_backoffice", "TEXTOS_CRUCES", "CROSSING_REVIEW"]
    # Las claves genéricas (`titulo`, `intro`, `nota`) salen en cualquier JSON; el resto es propio.
    propias = [c for c in CROSSING_REVIEW_TEXTS if c not in ("titulo", "intro", "nota")]
    prohibidos += [f"{clave}:" for clave in propias]
    prohibidos += [f'"{clave}"' for clave in propias]
    textos = (".html", ".js", ".json", ".css", ".txt", ".md", ".geojson", ".svg", ".xml")
    revisados = 0
    for fichero in sorted((ROOT / "site").rglob("*")):
        if not fichero.is_file() or fichero.suffix not in textos:
            continue
        contenido = fichero.read_text(encoding="utf-8", errors="ignore")
        revisados += 1
        for prohibido in prohibidos:
            assert prohibido not in contenido, (fichero.relative_to(ROOT), prohibido)
    assert revisados > 0
    # La nota interna tampoco se publica (ADR 0124: hace falta la marca del fundador).
    for fichero in sorted((ROOT / "site").rglob("*.js")):
        assert INFRASTRUCTURE_CROSSING_NOTE not in fichero.read_text(
            encoding="utf-8", errors="ignore"
        ), fichero.name
