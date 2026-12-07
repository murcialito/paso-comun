"""Historia #657: sección «Comprobación de campo» en las fichas del backoffice (ADR 0123 §5).

La interfaz es JavaScript en `infra/revision-worker/public/`. Sus casos de Node (`H657 CA<n>: …`,
en `infra/revision-worker/test/campo-ficha.test.mjs`) se lanzan por nombre con `node --test`, sin
red, y se exige que pase cada nombre escrito (lección de #208). Aquí van además los cruces con el
dominio de Python (copia de los textos, marca del fundador e interruptor) y el guion de capturas.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from parcel_intel.domain import field_check_review_texts as review_texts
from parcel_intel.domain.field_check_review_texts import (
    FIELD_CHECK_REVIEW_TEXTS,
    FieldCheckReviewTextsError,
    check_field_check_review_texts,
    compute_field_check_review_text_hash,
    field_check_review_text_problems,
)
from parcel_intel.domain.public_card import TextValidation
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 657
JS = WORKER / "public" / "js"
CAPTURAS = ROOT / "docs" / "diseno" / "capturas" / "comprobacion-campo-backoffice"
DISENO = ROOT / "docs" / "diseno" / "comprobacion-campo-backoffice.md"
GUION = WORKER / "test" / "capturar-campo.mjs"

# Casos de Node escritos hoy por criterio.
CASOS = {1: 6, 2: 4, 3: 1, 4: 1, 5: 1}
NUEVOS_JS = ("campo.js", "vista-campo.js", "pagina-campo.js")


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_envia_el_cuerpo_cerrado_y_muestra_resultado_o_error_fijo() -> None:
    """CA1. Dada la ficha de un candidato o de un tramo de indicio con la sección activa, cuando la
    revisora elige un resultado, una fecha (hoy por defecto), nota y nombres de foto opcionales,
    entonces se envía el cuerpo cerrado de la API con `comprobado_en` a las 12:00:00 con el desfase
    del navegador y se muestra el resultado o un error con texto fijo por código."""
    _casos(1)
    fuente = (JS / "pagina-campo.js").read_text(encoding="utf-8")
    assert '"/api/campo/registros"' in (JS / "campo.js").read_text(encoding="utf-8")
    assert "getTimezoneOffset" in fuente
    for ficha, coleccion, huella in (
        ("pagina-ficha.js", "candidatos", "candidate_sha256"),
        ("pagina-ficha-indicio.js", "indicios", "tramo_sha256"),
    ):
        texto = (JS / ficha).read_text(encoding="utf-8")
        assert f'coleccion: "{coleccion}"' in texto and huella in texto, ficha


def test_ca2_solo_lo_propio_y_el_aviso_de_las_fotos() -> None:
    """CA2. La sección muestra solo el último registro propio del elemento (resultado y mes), nunca
    registros de otras personas, notas ni fotos guardadas, y advierte, con texto aprobado, de que
    las fotos no se suben."""
    _casos(2)
    campo = (JS / "campo.js").read_text(encoding="utf-8")
    # Solo se leen estos campos de `mis-registros`: nunca `nota`, `fotos` ni `comprobado_en`.
    asignacion = (
        "mapa.set(claveDeElemento(r.coleccion, r.id), "
        "{ resultado: r.resultado, mes: r.mes, vigente: r.vigente })"
    )
    assert asignacion in campo
    for nombre in NUEVOS_JS:
        texto = (JS / nombre).read_text(encoding="utf-8")
        assert "/api/campo/exportar" not in texto, nombre
        assert 'type", "file"' not in texto, nombre
    assert "no se suben" in FIELD_CHECK_REVIEW_TEXTS["fotos_aviso"]
    assert "su nombre" in FIELD_CHECK_REVIEW_TEXTS["fotos_aviso"]


def test_ca3_interruptor_apagado_y_solo_con_marca_vigente() -> None:
    """CA3. Con `CONFIG.campo.activo = false` (valor por defecto) la sección no se pinta ni pide
    nada; ponerlo a `true` exige que `FIELD_CHECK_REVIEW_TEXT_VALIDATION` lleve la huella
    vigente."""
    _casos(3)
    activo = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(CONFIG.campo.activo));"
    )
    assert isinstance(activo, bool)
    if activo:
        # Encendido: la marca ha de ser la del fundador y su huella la de los textos de hoy.
        assert review_texts.FIELD_CHECK_REVIEW_TEXT_VALIDATION is not None
        check_field_check_review_texts()
    else:
        assert activo is False
    # El mecanismo: sin marca, o con otra huella, los textos no se pueden desplegar.
    with pytest.raises(FieldCheckReviewTextsError):
        check_field_check_review_texts(None)
    with pytest.raises(FieldCheckReviewTextsError):
        check_field_check_review_texts(
            TextValidation(date(2026, 12, 7), "https://example.invalid/c", "0" * 64)
        )
    check_field_check_review_texts(
        TextValidation(
            date(2026, 12, 7), "https://example.invalid/c", compute_field_check_review_text_hash()
        )
    )
    # Hoy la marca la tiene que dar el fundador: sin ella, el interruptor sigue apagado.
    if review_texts.FIELD_CHECK_REVIEW_TEXT_VALIDATION is None:
        assert activo is False


def test_ca4_textos_en_el_dominio_con_copia_fiel() -> None:
    """CA4. Los textos nuevos viven en `domain/field_check_review_texts.py` con la marca
    `FIELD_CHECK_REVIEW_TEXT_VALIDATION` (`None` hasta el visto bueno del fundador) y con copia en
    `TEXTOS_CAMPO` de `config.js`; un test compara las dos. Ningún texto dice «confirmado»,
    «cerrado», «ilegal» ni lenguaje de dictamen."""
    _casos(4)
    copia = node_eval_json(
        "import { TEXTOS_CAMPO } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_CAMPO));"
    )
    assert copia == FIELD_CHECK_REVIEW_TEXTS
    assert field_check_review_text_problems() == ()
    for texto in FIELD_CHECK_REVIEW_TEXTS.values():
        minuscula = texto.lower()
        for palabra in ("confirmado", "cerrado", "ilegal"):
            assert palabra not in minuscula, (palabra, texto)
    # Toda clave que usan las vistas existe en la copia.
    for nombre in NUEVOS_JS:
        fuente = (JS / nombre).read_text(encoding="utf-8")
        for clave in re.findall(r"(?:textos|TEXTOS_CAMPO)\.([a-z_]+)", fuente):
            assert clave in FIELD_CHECK_REVIEW_TEXTS, (nombre, clave)


def test_ca5_con_la_seccion_apagada_las_fichas_son_las_de_antes() -> None:
    """CA5. Con la sección apagada las fichas son byte a byte las de antes (mismo árbol, mismas
    rutas pedidas), y los tests de #394, #464 y #567 siguen pasando sin tocar sus aserciones."""
    _casos(5)
    for nombre in ("vista-ficha.js", "vista-ficha-indicio.js"):
        fuente = (JS / nombre).read_text(encoding="utf-8")
        assert "decision = null, campo = null" in fuente, nombre
        assert "...(campo ? [campo] : [])" in fuente, nombre
    for nombre in ("pagina-ficha.js", "pagina-ficha-indicio.js"):
        fuente = (JS / nombre).read_text(encoding="utf-8")
        assert "campoActivo = CONFIG.campo.activo" in fuente, nombre


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6_capturas_de_escritorio_y_movil() -> None:
    """CA6 [local]. Capturas de la ficha del candidato y de la del indicio con la sección activa,
    en móvil y escritorio, en `docs/diseno/capturas/comprobacion-campo-backoffice/` (guion
    `infra/revision-worker/test/capturar-campo.mjs`, que enciende la sección solo en su copia de
    `config.js`).

    `pendiente-local`: las saca quien tenga Playwright con
    `PW_DIR=<dir> node infra/revision-worker/test/capturar-campo.mjs`. Va marcado también
    `integration` porque el paso «Tests unitarios» de CI no excluye `fuera_de_ci` (lección de #394).
    """
    guion = GUION.read_text(encoding="utf-8")
    assert "activo: true" in guion and "/api/campo/mis-registros" in guion
    diseno = DISENO.read_text(encoding="utf-8")
    nombres = sorted(
        n.rsplit("/", 1)[1]
        for n in diseno.replace("(", " ").replace(")", " ").split()
        if n.startswith("capturas/comprobacion-campo-backoffice/")
    )
    pngs = sorted(CAPTURAS.glob("*.png"))
    assert [p.name for p in pngs] == nombres
    assert len(pngs) == 4
    for png in pngs:
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", png.name
        assert png.stat().st_size < 400_000, png.name
    errores = CAPTURAS / "errores.txt"
    assert not errores.exists() or errores.read_text(encoding="utf-8") == ""
