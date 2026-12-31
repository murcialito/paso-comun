"""Historia #1135: rótulos duplicados con la ortofoto.

El comportamiento se prueba con los tests de módulo de `tests/site/visor.test.mjs` (prefijo
«H1135»), con un Leaflet falso. La comprobación en navegador de CA4 queda en la captura de
`docs/diseno/capturas/`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
LEAFLET = ROOT / "site" / "vendor" / "leaflet" / "leaflet.js"
CAPTURA = ROOT / "docs" / "diseno" / "capturas" / "rotulos-1135" / "antes-despues-z14.png"


def test_ca1_a_zoom_14_se_escalan_las_teselas_de_13(tmp_path: Path) -> None:
    """CA1. Dado el fondo ortofoto a zoom 14, los rótulos se pintan con las teselas de zoom 13
    escaladas y no se pide ninguna tesela `IGNBaseOrto` con `tilematrix=14`."""
    assert_node_tests_pass("H1135 CA1", tmp_path)
    # El ajuste se apoya en un método interno de la versión vendorizada de Leaflet.
    assert "_clampZoom:function(" in LEAFLET.read_text(encoding="utf-8")


def test_ca2_los_demas_zooms_como_antes_y_sin_huecos(tmp_path: Path) -> None:
    """CA2. En los demás zooms los rótulos se piden como hoy (desde el 7) y no hay huecos sin
    rótulos al pasar de 13 a 14 y a 15, tampoco con animación de zoom."""
    assert_node_tests_pass("H1135 CA2", tmp_path)


def test_ca3_el_resto_de_fondos_no_cambia(tmp_path: Path) -> None:
    """CA3. La ortofoto, el fondo «Mapa», la comparación de vuelos y las atribuciones no cambian;
    cambiar de fondo quita todas las capas de rótulos."""
    assert_node_tests_pass("H1135 CA3", tmp_path)


def test_ca4_comprobacion_en_navegador_con_capturas() -> None:
    """CA4. Comprobado en el navegador, en al menos tres municipios y a zoom 13, 14 y 15,
    escritorio y móvil, con capturas en la PR. Si aparece el mismo duplicado en otro zoom, se
    trata igual y se anota."""
    assert CAPTURA.read_bytes().startswith(b"\x89PNG")
    assert CAPTURA.stat().st_size < 400_000


def test_ca5_el_hallazgo_queda_en_el_registro() -> None:
    """CA5. El hallazgo queda anotado en `REGISTRY.md` (entrada de `IGNBaseOrto`)."""
    registro = REGISTRY.read_text(encoding="utf-8")
    assert "Nombres duplicados en `IGNBaseOrto` a zoom 14 (historia #1135" in registro
    assert "NIVELES_ROTULOS_DUPLICADOS" in registro
