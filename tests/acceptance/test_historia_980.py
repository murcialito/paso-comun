"""Historia #980: sin modo Evidencia (su confianza pasa a Caminos) y ortofoto en el municipio.

Los tests de módulo son «H980 CAn» de `tests/site/visor.test.mjs`; aquí van, además, las
comprobaciones estáticas de `site/`, de los ADR y de las capturas. Sustituye a
`test_historia_866.py` (modo retirado).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "ortofoto-980"
ADR = next((RAIZ / "docs" / "adr").glob("0154-*.md"))
TOKENS = (
    SITE / "css" / "tokens.css",
    RAIZ / "docs" / "design-system" / "site" / "css" / "tokens.css",
    RAIZ / "infra" / "revision-worker" / "public" / "css" / "tokens.css",
)


def test_ca1_solo_caminos_ruta_e_historia(tmp_path: Path) -> None:
    """CA1. La tabla `MODOS` solo tiene caminos, ruta e historia y la barra muestra esos tres."""
    assert_node_tests_pass("H980 CA1:", tmp_path)
    modos = (SITE / "modos.js").read_text(encoding="utf-8")
    # #1126 (ADR 0181): las tres son hoy las pestañas Conoce, Recorre y Cuida; sigue sin haber
    # Evidencia ni otro modo.
    assert re.findall(r'^    id: "([a-z]+)"', modos, re.MULTILINE) == ["conoce", "recorre", "cuida"]


def test_ca2_enlace_con_modo_evidencia_abre_caminos(tmp_path: Path) -> None:
    """CA2. `modo=evidencia` abre Caminos sin error y el enlace se reescribe sin `modo`."""
    assert_node_tests_pass("H980 CA2:", tmp_path)


def test_ca3_confianza_en_palabras_en_caminos(tmp_path: Path) -> None:
    """CA3. Caminos rotula con la confianza y su leyenda lleva el bloque; Ruta e Historia, no."""
    assert_node_tests_pass("H980 CA3:", tmp_path)
    assert "confianza: true" in (SITE / "modos.js").read_text(encoding="utf-8")
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert (
        "La confianza indica cuánta evidencia hay detrás de cada tramo por comprobar. "
        "No es un dictamen."
        in config
    )


def test_ca4_la_tabla_de_fuentes_sigue_en_la_ficha(tmp_path: Path) -> None:
    """CA4. La ficha de cualquier modo dice qué fuentes apoyan el indicio, sin muestra de color."""
    assert_node_tests_pass("H980 CA4:", tmp_path)
    assert_node_tests_pass("H248 CA6:", tmp_path)


def test_ca5_ortofoto_al_entrar_en_un_municipio(tmp_path: Path) -> None:
    """CA5. Caminos pone la ortofoto con rótulos en un municipio y «Mapa» en España."""
    assert_node_tests_pass("H980 CA5:", tmp_path)
    assert_node_tests_pass("H185 CA2:", tmp_path)
    assert 'fondoMunicipio: "ortofoto"' in (SITE / "modos.js").read_text(encoding="utf-8")


def test_ca6_literales_sin_numeros_ni_vetadas(tmp_path: Path) -> None:
    """CA6 (invariantes). Los literales del modo no llevan números, palabras vetadas ni refcat."""
    assert_node_tests_pass("H980 CA6/CA9:", tmp_path)


def test_ca7_sin_rastro_de_hebras() -> None:
    """CA7. Ni paleta, ni tokens, ni CSS, ni ajuste «Fuentes del mapa» de la hebra."""
    for ruta in (
        *TOKENS,
        SITE / "estilo.css",
        SITE / "vista.js",
        SITE / "modos.js",
        SITE / "estilos-capas.js",
        SITE / "controlador.js",
    ):
        texto = ruta.read_text(encoding="utf-8")
        assert not re.search(r"hebra|Fuentes del mapa", texto, re.IGNORECASE), ruta
    copias = [t.read_text(encoding="utf-8") for t in TOKENS]
    assert copias[0] == copias[1] == copias[2]
    worker = RAIZ / "infra" / "revision-worker" / "public" / "js" / "estilos-capas.js"
    assert worker.read_bytes() == (SITE / "estilos-capas.js").read_bytes()


def test_ca8_enmienda_del_adr_y_diseno() -> None:
    """CA8. El ADR 0154 lleva la enmienda #980 y `modos-visor.md` lo refleja."""
    adr = ADR.read_text(encoding="utf-8")
    assert "Enmienda #980" in adr
    diseno = (RAIZ / "docs" / "diseno" / "modos-visor.md").read_text(encoding="utf-8")
    assert "#980" in diseno


@pytest.mark.integration
def test_ca6_capturas_de_caminos_sobre_la_ortofoto() -> None:
    """CA6. [integración: navegador] Capturas de Caminos sobre la ortofoto, escritorio y móvil."""
    capturas = sorted(CAPTURAS.glob("*.png"))
    assert 4 <= len(capturas) <= 8, [p.name for p in capturas]
    for p in capturas:
        assert p.stat().st_size < 400_000, p.name
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
