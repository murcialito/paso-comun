"""Historia #648: las colas del backoffice (candidatos e indicios) se leen como tarjetas en móvil.

Solo CSS más `data-etiqueta` (sin cambiar el DOM de escritorio). Los casos de Node
(`H648 CA7: …`) se lanzan por nombre con `node --test`; el resto lee el texto de `ficha.css` y de
las vistas, y las capturas de `docs/diseno/capturas/`.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

import pytest

from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    run_node_tests,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 648
PUBLIC = WORKER / "public"
CSS = (PUBLIC / "css" / "ficha.css").read_text(encoding="utf-8")
CAPTURAS = ROOT / "docs" / "diseno" / "capturas"
CAPTURAS_COLAS = (
    (CAPTURAS / "cola-backoffice", "cola-backoffice-cola"),
    (CAPTURAS / "ficha-indicio-backoffice", "ficha-indicio-backoffice-cola"),
)
VISTAS = ("vista-cola.js", "vista-cola-indicios.js")
MEDIA = "@media (max-width: 47.99rem) {"
ID_ANYWHERE = ".pc-cola .pc-cola__id { overflow-wrap: anywhere; }"


def _movil() -> str:
    """Cuerpo del bloque `@media (max-width: 47.99rem)` (el primero, sin anidar)."""
    inicio = CSS.index(MEDIA) + len(MEDIA)
    nivel = 1
    for i in range(inicio, len(CSS)):
        nivel += {"{": 1, "}": -1}.get(CSS[i], 0)
        if nivel == 0:
            return re.sub(r"/\*.*?\*/", "", CSS[inicio:i], flags=re.S)
    raise AssertionError("bloque móvil sin cerrar")


def _regla(selector: str) -> str:
    """Declaraciones de la regla móvil cuyo selector es exactamente `selector`."""
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", _movil()):
        if m.group(1).strip() == selector:
            return m.group(2)
    raise AssertionError(f"no hay regla móvil para {selector!r}")


def _vista(nombre: str) -> str:
    return (PUBLIC / "js" / nombre).read_text(encoding="utf-8")


def _png_ancho(path: Path) -> int:
    datos = path.read_bytes()
    assert datos[:8] == b"\x89PNG\r\n\x1a\n", path
    return int(struct.unpack(">I", datos[16:20])[0])


def test_ca1_cola_de_candidatos_como_tarjetas_en_movil() -> None:
    """CA1. A 390 px cada fila es una tarjeta (bloque) con rótulo junto al valor, sin partir
    palabras: las celdas dejan de ser de tabla y los rótulos no se parten por letras."""
    movil = _movil()
    bloque = ".pc-cola, .pc-cola tbody, .pc-cola tr, .pc-cola th, .pc-cola td"
    assert "display: block" in _regla(bloque)
    assert "table-layout: auto" in _regla(".pc-lista:not(.pc-cola)")
    assert "content: attr(data-etiqueta)" in _regla(".pc-cola td::before")
    assert "grid-template-columns" in _regla(".pc-cola td")
    assert "overflow-wrap: normal" in _regla(".pc-cola td, .pc-cola th")
    tarjeta = _regla(".pc-cola tbody tr")
    assert "border:" in tarjeta and "padding: var(--space-3)" in tarjeta
    # Ningún rótulo puede romperse por letras: `anywhere` solo para el id.
    assert "anywhere" not in movil.replace(ID_ANYWHERE, "")
    assert "overflow-x" not in tarjeta


def test_ca2_cola_de_indicios_usa_la_misma_tabla_y_las_mismas_reglas() -> None:
    """CA2. La cola de indicios pinta `table.pc-lista.pc-cola`, así que recibe las mismas
    reglas que la de candidatos."""
    for vista in VISTAS:
        assert 'el("table", "pc-lista pc-cola")' in _vista(vista)


def test_ca3_enlace_primero_a_ancho_completo_y_estado_con_texto_a_su_lado() -> None:
    """CA3. El enlace va el primero, con `min-height: var(--tap)`; el estado va justo después y
    se dice con texto (`estadoTexto`)."""
    fila = _regla(".pc-cola tbody th")
    assert "order: -2" in fila and "display: flex" in fila
    assert "min-height: var(--tap)" in _regla(".pc-cola tbody th a")
    assert "order: -1" in _regla(".pc-cola tbody td:last-child")
    for vista in VISTAS:
        assert "estadoTexto" in _vista(vista)


def test_ca4_el_id_va_en_una_linea_y_solo_el_id_puede_partirse() -> None:
    """CA4. El id usa la clase monoespaciada y solo `.pc-cola__id` admite `anywhere`."""
    for vista in VISTAS:
        assert "pc-ficha-mono" in _vista(vista)
    assert "overflow-wrap: anywhere" in _regla(".pc-cola .pc-cola__id")
    assert "overflow-wrap: normal" in _regla(".pc-cola td, .pc-cola th")


def test_ca5_el_escritorio_no_cambia() -> None:
    """CA5. Toda regla nueva de `.pc-cola` vive dentro del `@media` móvil: fuera de él quedan
    solo las que ya había (`pc-cola__pos`, `pc-cola-resumen`, `pc-cola__id`)."""
    fuera = CSS.replace(CSS[CSS.index(MEDIA) :].split("\n}\n", 1)[0], "")
    previas = re.compile(r"\.pc-cola(__pos|-resumen(__estado)?|__id)")
    nuevas = [
        s.strip()
        for s in re.findall(r"([^{}]*)\{", fuera)
        if ".pc-cola" in re.sub(r"/\*.*?\*/", "", s, flags=re.S)
        and not previas.fullmatch(re.sub(r"/\*.*?\*/", "", s, flags=re.S).strip())
    ]
    assert nuevas == [], nuevas
    assert "table-layout: fixed" in CSS  # la tabla de escritorio sigue siendo la de antes


def test_ca6_orden_filtro_y_textos_intactos() -> None:
    """CA6. Las vistas no escriben textos nuevos (los rótulos salen de la cabecera), el filtro
    sigue con `hidden` y los tests de textos, orden y huellas existentes pasan."""
    for vista in VISTAS:
        codigo = _vista(vista)
        # Desde #841 el filtro vive en `filtro-pendientes.js`, común a las colas.
        assert 'setAttribute("hidden", "")' in codigo or (
            "filtro-pendientes.js" in codigo
            and 'setAttribute("hidden", "")' in _vista("filtro-pendientes.js")
        )
        assert "celda(" in codigo and "data-etiqueta" in codigo
    resultado = run_node_tests("^(H464 CA|H567 CA1|H567 CA5)")
    assert resultado.returncode == 0 and not resultado.failed, resultado.output
    assert resultado.passed


def test_ca7_thead_oculto_visualmente_y_rotulos_de_la_cabecera() -> None:
    """CA7. `thead` queda para los lectores de pantalla (no `display: none`) y cada celda lleva
    `data-etiqueta` igual a su cabecera."""
    cabeza = _regla(".pc-cola thead")
    assert "display" not in cabeza and "clip-path" in cabeza and "position: absolute" in cabeza
    escritos = written_case_names(7, HISTORIA)
    assert len(escritos) >= 2
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA7:", len(escritos))
    assert not [n for n in escritos if n not in set(resultado.passed)]


def test_ca8_capturas_de_las_dos_colas_sin_errores() -> None:
    """CA8. Hay capturas de escritorio y móvil de ambas colas, con `errores.txt` vacío."""
    for carpeta, base in CAPTURAS_COLAS:
        assert (carpeta / "errores.txt").read_text(encoding="utf-8") == ""
        escritorio = carpeta / f"{base}-escritorio-claro.png"
        movil = carpeta / f"{base}-movil-claro.png"
        assert _png_ancho(escritorio) == 1440
        assert _png_ancho(movil) == 390
        assert escritorio.stat().st_size < 400_000 and movil.stat().st_size < 400_000
