"""Historia #740: documentación viva sin el propósito antiguo."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
VISION = (RAIZ / "docs/vision.md").read_text(encoding="utf-8")
CLAUDE = (RAIZ / "CLAUDE.md").read_text(encoding="utf-8")
REGISTRY = (RAIZ / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
HIST21 = next((RAIZ / "docs/stories").glob("0021-*")).read_text(encoding="utf-8")
NUEVO = RAIZ / "docs/adr/0021-caminos-publicos-fase-1-coste-casi-cero.md"


def _no(texto: str, *claves: str) -> None:
    for c in claves:
        assert c not in texto.lower(), c


def test_ca1_vision_sin_propósito_antiguo() -> None:
    """Dado docs/vision.md, no contiene las cadenas del propósito antiguo."""
    _no(VISION, "cambio de rumbo", "iñaki", "compradores", "due diligence")
    assert not re.search(r"\bpisos\b", VISION, re.IGNORECASE)
    assert VISION.splitlines()[2] == "Oct 15, 2026 · revisado Nov 25, 2026"


def test_ca2_fases_solo_caminos() -> None:
    """Fases solo figura la fase 1; las decisiones cerradas no mencionan rústico."""
    fases = VISION.split("## Fases")[1].split("###")[0]
    assert "1. **Caminos públicos**" in fases
    assert "2." not in fases
    cerradas = VISION.split("Decisiones cerradas")[1]
    assert "rústico" not in cerradas.lower()


def test_ca3_claude_limpio() -> None:
    """Dado CLAUDE.md, no contiene «cambio de rumbo», «compradores», «due diligence» ni «pisos»."""
    _no(CLAUDE, "cambio de rumbo", "compradores", "due diligence")
    assert not re.search(r"\bpisos\b", CLAUDE, re.IGNORECASE)


def test_ca4_registry_e_historia_sin_rumbo_y_enlaces_resuelven() -> None:
    """REGISTRY.md y la historia 0021 sin «cambio de rumbo»; enlaces al ADR resuelven."""
    for ruta, texto in (
        (RAIZ / "src/parcel_intel/sources/REGISTRY.md", REGISTRY),
        (next((RAIZ / "docs/stories").glob("0021-*")), HIST21),
    ):
        _no(texto, "cambio de rumbo")
        enlaces = re.findall(r"\]\(([^)]*0021-[^)]*\.md)\)", texto)
        assert enlaces
        for e in enlaces:
            if e.endswith("0021-verificacion-fuentes-caminos-publicos.md"):
                continue
            assert (ruta.parent / e).resolve() == NUEVO


def test_ca5_adr_renombrado() -> None:
    """El ADR 0021 tiene título y fichero neutros, conserva estado y contexto limpio."""
    assert NUEVO.exists()
    assert not list((RAIZ / "docs/adr").glob("0021-cambio-de-rumbo*"))
    t = NUEVO.read_text(encoding="utf-8")
    assert t.startswith("# ADR 0021 — Caminos públicos como fase 1")
    assert "- Estado: aceptada" in t
    _no(t, "cambio de rumbo", "compradores", "due diligence")


def test_ca6_existe_test_de_texto() -> None:
    """Existe el test de documentos vivos."""
    assert (RAIZ / "tests/docs/test_documentos_vivos_sin_proposito_antiguo.py").exists()
