"""Historia #389: cláusula de confidencialidad y uso de datos con licencia en los estatutos.

Un test por criterio. Solo lee `docs/asociacion.md`; sin red ni código de producción.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
ASOCIACION = REPO / "docs" / "asociacion.md"

SECCION = "## Cláusulas que deben estar en los estatutos"
TITULO_NUEVO = "**Confidencialidad y uso de datos con licencia**"

# Cláusulas que ya estaban antes de #389, en su orden y con su etiqueta en negrita.
CLAUSULAS_PREVIAS = [
    "**Fines**",
    "**Sin ánimo de lucro**",
    "**Cargos gratuitos**",
    "**Ni un euro a particulares**",
    "**Reembolsos**",
    "**Conflicto de interés**",
    "**Independencia**",
    "**Transparencia**",
    "**Privacidad**",
    "**Disolución**",
]


def _seccion() -> str:
    texto = ASOCIACION.read_text(encoding="utf-8")
    inicio = texto.index(SECCION) + len(SECCION)
    siguiente = re.search(r"\n## ", texto[inicio:])
    fin = inicio + siguiente.start() if siguiente else len(texto)
    return texto[inicio:fin]


def _clausulas() -> list[str]:
    """Cada viñeta de la sección, sin el guion inicial."""
    return [
        linea[2:].strip()
        for linea in _seccion().splitlines()
        if linea.startswith("- ")
    ]


def _clausula_nueva() -> str:
    coincidencias = [c for c in _clausulas() if c.startswith(TITULO_NUEVO)]
    assert len(coincidencias) == 1, "debe haber exactamente una cláusula de confidencialidad"
    return coincidencias[0]


def test_ca1_clausula_confidencialidad_uso_datos_con_licencia() -> None:
    """CA1. Dado `docs/asociacion.md` cuando se lee la lista «Cláusulas que deben estar en los estatutos» entonces incluye una cláusula **Confidencialidad y uso de datos con licencia**: los socios pueden acceder a datos con licencia de la asociación solo para sus fines, sin redistribuirlos, y pierden el acceso al darse de baja."""
    clausula = _clausula_nueva()
    assert "datos con licencia" in clausula
    assert "solo para sus fines" in clausula
    assert "sin redistribuir" in clausula
    assert "pierden el acceso al darse de baja" in clausula


def test_ca2_acceso_por_persona_dada_de_alta_con_registro() -> None:
    """CA2. La cláusula dice que el acceso es por persona concreta dada de alta, con registro, también cuando el socio es otra asociación."""
    clausula = _clausula_nueva()
    assert "por persona concreta" in clausula
    assert "dada de alta" in clausula
    assert "registro" in clausula
    assert "también cuando el socio es otra asociación" in clausula


def test_ca3_no_cambia_otras_clausulas_ni_nombra_personas() -> None:
    """CA3. No se cambia ninguna otra cláusula ni se menciona a personas concretas."""
    clausulas = _clausulas()
    etiquetas = [c.split(".", 1)[0].split(":", 1)[0] for c in clausulas]
    # Las diez previas siguen, en orden, y la nueva es la única añadida.
    assert [e for e in etiquetas if e != TITULO_NUEVO] == CLAUSULAS_PREVIAS
    assert len(clausulas) == len(CLAUSULAS_PREVIAS) + 1
    # Ninguna cláusula previa ha cambiado de texto: cada una empieza igual que antes.
    for etiqueta in CLAUSULAS_PREVIAS:
        assert any(c.startswith(etiqueta + ":") for c in clausulas), etiqueta
    # La cláusula nueva no nombra a nadie: ni correos ni arrobas.
    assert "@" not in _clausula_nueva()
