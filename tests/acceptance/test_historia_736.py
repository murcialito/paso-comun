"""Historia #736: el visor pinta los indicios revisados y los «sin confirmar» atenuados.

La lógica se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo «H736 CAn»)
sobre la fixture sintética `tests/fixtures/site/indicios_revision_28043.geojson`. CA7 tiene una
parte en Python (las copias de `config.js` son las del dominio) y otra en Node.

Enmendada por #871 (ADR 0153): un tramo rechazado ya no se publica; la marca, el estilo, la
leyenda y la marca de validación «sin confirmar» desaparecen. CA2, CA5, CA7 y CA8 comprueban
ahora el comportamiento nuevo (un `sin_confirmar` antiguo se pinta sin marca)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.field_check_texts import FIELD_CHECK_MARK_TEMPLATE
from parcel_intel.domain.field_check_texts import MONTH_NAMES as FIELD_MONTHS
from parcel_intel.domain.indicio_public_review_texts import (
    INDICIO_IMAGES_WARNING_REVIEWED,
    REVIEWED_MARK_TEXT,
)
from tests.site.nodo import ROOT, SITE, assert_node_tests_pass, copiar_visor

pytestmark = pytest.mark.acceptance

CAPTURAS = ROOT / "docs" / "diseno" / "capturas"


def _config(workdir: Path) -> dict[str, object]:
    copia = copiar_visor(workdir)
    guion = (
        'import { CONFIG } from "./config.js";'
        "console.log(JSON.stringify(CONFIG.textos.revisionIndicios));"
    )
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida: dict[str, object] = json.loads(proceso.stdout)
    return salida


def test_ca1_revisado_muestra_la_marca_junto_a_la_confianza(tmp_path: Path) -> None:
    """CA1. Dado un tramo con `revision.estado = "revisado"` cuando se abre su ficha entonces
    muestra la marca con el texto publicado (igual a la copia de `config.js`), junto a la
    confianza y sin cambiarla; en el mapa conserva el estilo de su confianza."""
    assert_node_tests_pass("H736 CA1:", tmp_path)


def test_ca2_sin_confirmar_se_pinta_y_no_se_oculta(tmp_path: Path) -> None:
    """CA2. Dado un tramo con `revision.estado = "sin_confirmar"` cuando se carga la capa entonces
    se pinta con el estilo `indicioSinConfirmar` (gris, discontinuo, menor opacidad; distinto
    del `atenuado` de #478 y de los tres de confianza) en temas claro y oscuro, y su ficha
    muestra la marca «sin confirmar» y la confianza publicada. Nunca se filtra ni se oculta.

    Enmendado por #871: se pinta con la clave de su confianza y sin marca; no se oculta."""
    assert_node_tests_pass("H736 CA2:", tmp_path)


def test_ca3_sin_revision_o_forma_desconocida_como_hoy(tmp_path: Path) -> None:
    """CA3. Dado un tramo sin `revision`, o con un `revision` de forma desconocida o con un texto
    que no es la copia aprobada, cuando se carga entonces se pinta y se muestra exactamente como
    hoy (sin marca) y se registra el caso con `console.error` sin el texto."""
    assert_node_tests_pass("H736 CA3:", tmp_path)


def test_ca4_marca_de_campo_aparte(tmp_path: Path) -> None:
    """CA4. Dado un tramo con `campo` cuando se abre su ficha entonces muestra su texto («Comprobado
    sobre el terreno, <mes> de <año>») como marca aparte de la de revisión; sin `campo`, nada."""
    assert_node_tests_pass("H736 CA4:", tmp_path)


def test_ca5_estados_distinguibles_sin_color(tmp_path: Path) -> None:
    """CA5. Dado el visor con los tres estados y con o sin campo cuando se mira entonces se
    distinguen sin depender solo del color: patrón de trazo, texto de la marca en la ficha y
    entrada de leyenda para «sin confirmar»; contraste y tamaño de texto como el resto de la
    ficha; las marcas son texto (no solo icono) y se leen con lector de pantalla.

    Enmendado por #871: sin estado «sin confirmar», sin su patrón ni su leyenda."""
    assert_node_tests_pass("H736 CA5:", tmp_path)


def test_ca6_aviso_de_imagenes_de_revisado(tmp_path: Path) -> None:
    """CA6. Dado un tramo revisado cuando se pinta su bloque de imágenes entonces el visor acepta
    `INDICIO_IMAGES_WARNING_REVIEWED` (copia en `config.textos`) además del aviso de siempre; con
    cualquier otro texto no pinta el bloque (como hoy)."""
    assert_node_tests_pass("H736 CA6:", tmp_path)


def test_ca7_copias_de_config_iguales_a_las_del_dominio(tmp_path: Path) -> None:
    """CA7 (parte Python). Las copias de los textos de `config.js` son iguales a las del dominio
    (`indicio_public_review_texts.py` y `field_check_texts.py`)."""
    textos = _config(tmp_path)
    assert textos["revisado"] == REVIEWED_MARK_TEXT
    assert "sinConfirmar" not in textos  # #871, ADR 0153
    assert textos["avisoImagenes"] == INDICIO_IMAGES_WARNING_REVIEWED
    campo = textos["campo"]
    assert isinstance(campo, dict)
    assert campo["plantilla"] == FIELD_CHECK_MARK_TEMPLATE
    assert tuple(campo["meses"]) == FIELD_MONTHS


def test_ca7_marca_de_validacion_del_fundador_vigente(tmp_path: Path) -> None:
    """CA7 (parte Node). La marca `REVISION_INDICIOS_VALIDACION` (texto canónico de la leyenda y de
    los valores del estilo `indicioSinConfirmar`, huella recalculada en Node) es la vigente: sin
    el visto bueno del fundador el test falla y la PR no se fusiona.

    Enmendado por #871: la marca desaparece con lo que marcaba."""
    assert_node_tests_pass("H736 CA7:", tmp_path)


def test_ca8_la_pr_lleva_capturas_y_diseno() -> None:
    """CA8. Dado el diseño cuando se abre la PR entonces lleva capturas en claro, oscuro y móvil de
    los tres estados y de la marca de campo, y los textos exactos, para que el fundador dé las
    dos marcas y decida `FIELD_MARK_ON_UNCONFIRMED`.

    Enmendado por #871: las capturas y el diseño se conservan como histórico; la leyenda sale de
    `index.html`."""
    capturas = sorted(CAPTURAS.glob("revision-*.jpg"))
    assert len(capturas) >= 5
    for captura in capturas:
        assert captura.stat().st_size < 400_000, captura.name
    nombres = " ".join(c.name for c in capturas)
    for pieza in ("claro", "oscuro", "movil", "escritorio", "campo", "sin-confirmar"):
        assert pieza in nombres, pieza
    doc = (ROOT / "docs" / "diseno" / "revision-indicios-visor.md").read_text(encoding="utf-8")
    assert "FIELD_MARK_ON_UNCONFIRMED" in doc
    assert "REVISION_INDICIOS_VALIDACION" in doc
    # #871 (ADR 0153): la leyenda «sin confirmar» ya no está en el visor.
    assert "sin confirmar" not in (SITE / "index.html").read_text(encoding="utf-8")


def test_invariantes_del_visor_en_lo_nuevo(tmp_path: Path) -> None:
    """Invariantes (no se quitan): sin palabras vetadas ni referencias catastrales en lo nuevo; la
    capa de indicios nace apagada."""
    assert_node_tests_pass("H736 CA9:", tmp_path)
