"""Los documentos vivos no mencionan el propósito antiguo del proyecto."""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PROHIBIDAS = ("cambio de rumbo", "iñaki", "compradores", "due diligence")


def _vivos() -> list[Path]:
    ficheros = [
        RAIZ / "docs/vision.md",
        RAIZ / "CLAUDE.md",
        RAIZ / "src/parcel_intel/sources/REGISTRY.md",
        RAIZ / "docs/proceso.md",
        RAIZ / "docs/comandos.md",
    ]
    ficheros += sorted((RAIZ / "docs/stories").glob("0021-*"))
    ficheros += sorted((RAIZ / "docs/adr").glob("0021-*"))
    return [f for f in ficheros if f.exists()]


def test_sin_cadenas_del_proposito_antiguo() -> None:
    fallos = [
        f"{f.relative_to(RAIZ)}: {p}"
        for f in _vivos()
        for p in PROHIBIDAS
        if p in f.read_text(encoding="utf-8").lower()
    ]
    assert not fallos, fallos


def test_vision_sin_pisos_y_sin_enlace_antiguo() -> None:
    texto = (RAIZ / "docs/vision.md").read_text(encoding="utf-8")
    assert not re.search(r"\bpisos\b", texto, re.IGNORECASE)
    claude = (RAIZ / "CLAUDE.md").read_text(encoding="utf-8")
    assert not re.search(r"\bpisos\b", claude, re.IGNORECASE)
    antiguos = [
        str(f.relative_to(RAIZ))
        for base in ("docs", "src")
        for f in (RAIZ / base).rglob("*.md")
        if "0021-cambio-de-rumbo" in f.read_text(encoding="utf-8")
    ]
    if "0021-cambio-de-rumbo" in claude:
        antiguos.append("CLAUDE.md")
    assert not antiguos, antiguos
