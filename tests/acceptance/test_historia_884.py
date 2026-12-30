"""Historia #884: atribuciones del mapa plegables en móvil (botón «Fuentes»)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
MAPA = (SITE / "mapa.js").read_text(encoding="utf-8")
CSS = re.sub(r"/\*.*?\*/", "", (SITE / "estilo.css").read_text(encoding="utf-8"), flags=re.S)
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "fuentes-884"


def _movil() -> str:
    """Cuerpo del último bloque `@media (max-width: 899px)` que contiene la regla de #884."""
    i = CSS.index(".pc-atrib--plegada")
    ini = CSS.rindex("@media (max-width: 899px)", 0, i)
    return CSS[ini : i + 700]


def test_ca1_plegada_ocupa_una_fila_de_44px() -> None:
    """CA1. A 375 px, con el modo Caminos y todas sus capas encendidas, la atribución plegada
    no ocupa más de una fila de 44 px."""
    movil = _movil()
    assert re.search(r"\.pc-atrib--plegada\s*\{\s*display:\s*none", movil)
    # #1126: la fila plegada lleva los titulares y el botón «Fuentes» en línea (flex), una píldora
    # de una fila con el botón de 44 px.
    assert re.search(r"\.pc-atrib-control\s*\{\s*display:\s*flex", movil)
    boton = re.search(r"\.pc-atrib-boton\s*\{([^}]*)\}", CSS)
    assert boton and "min-height: var(--tap)" in boton.group(1)


def test_ca2_un_toque_muestra_el_texto_completo_sin_cambiar_literales() -> None:
    """CA2. Desde el mapa, en un toque, se ve el texto completo de todas las atribuciones de las
    capas encendidas y del fondo, con el mismo literal que hoy."""
    assert 'boton.addEventListener("click"' in MAPA
    assert "ponerAtribuciones" in MAPA and "control.addAttribution" in MAPA
    # Sigue siendo el control de Leaflet quien pinta los textos: solo se pliega su caja.
    assert 'classList.toggle("pc-atrib--plegada"' in MAPA


def test_ca3_teclado_y_lector_de_pantalla() -> None:
    """CA3. Accesible por teclado y lector de pantalla (`aria-expanded`, etiqueta clara,
    Escape cierra)."""
    assert 'boton.type = "button"' in MAPA
    assert 'setAttribute("aria-expanded"' in MAPA and 'setAttribute("aria-controls"' in MAPA
    assert "Fuentes" in MAPA
    assert 'e.key === "Escape"' in MAPA
    assert '"click movestart"' in MAPA  # tocar fuera (el mapa) o moverlo la pliega


def test_ca4_escritorio_no_cambia() -> None:
    """CA4. En escritorio, la atribución no tapa la barra de modos ni la ficha."""
    # El botón solo existe en la media query móvil; fuera de ella la atribución sigue como antes.
    assert re.search(r"^\.pc-atrib-control\s*\{\s*display:\s*none", CSS, flags=re.M)
    fuera = CSS.replace(_movil(), "")
    assert "pc-atrib--plegada" not in fuera
    assert "min(28rem, calc(100vw - var(--panel-ancho)" in CSS


def test_ca5_capturas() -> None:
    """CA5. Capturas a 375 px y en escritorio, en claro y oscuro, plegada y desplegada."""
    nombres = {p.name for p in CAPTURAS.glob("*.png")}
    assert {
        "movil-plegada-claro.png",
        "movil-abierta-claro.png",
        "movil-plegada-oscuro.png",
        "movil-abierta-oscuro.png",
        "escritorio-claro.png",
        "escritorio-oscuro.png",
    } <= nombres
    assert all(p.stat().st_size < 400_000 for p in CAPTURAS.glob("*.png"))
