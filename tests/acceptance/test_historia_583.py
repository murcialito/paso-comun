"""Tests de aceptación de la historia #583: ¿el LiDAR deja ver la huella de un camino arado?

Sin red. CA1 y CA2 dependen de las hojas del fundador (pendiente-local): aquí se comprueba lo
que sí se puede (texto de REGISTRY.md, estructura del informe y el script sobre datos sintéticos).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
INFORME = REPO / "docs" / "informes" / "lidar-huella-camino.md"
SCRIPT = REPO / "scripts" / "lidar_huella.py"
INICIO = "## PNOA LiDAR / MDT: resolución, descarga y licencia (historia #583)"


def _seccion() -> str:
    texto = REGISTRY.read_text(encoding="utf-8")
    inicio = texto.index(INICIO)
    fin = texto.find("\n## ", inicio + len(INICIO))
    return texto[inicio : fin if fin != -1 else len(texto)]


def test_ca1_registry_recoge_producto_resolucion_descarga_y_licencia() -> None:
    """Dado el producto LiDAR/MDT usado, cuando se actualiza REGISTRY.md, entonces la entrada
    del LiDAR recoge producto, resolución real en el ámbito, forma de descarga (manual, con
    captcha) y licencia literal leída de la procedencia. La resolución y la licencia no
    confirmadas se marcan asumido."""
    s = _seccion()
    for campo in ("Producto usado", "Resolución real", "Forma de descarga", "Licencia"):
        assert f"| {campo}" in s
    assert "MDT02" in s and "reCAPTCHA" in s
    assert "`asumido`" in s
    # La fila del PNOA LiDAR de la tabla general apunta a la sección.
    assert "historia #583" in REGISTRY.read_text(encoding="utf-8").split(INICIO)[0]


def test_ca2_informe_tiene_metodo_y_tabla_por_caso_y_control() -> None:
    """Dado el conjunto de 3–4 tramos «hubo camino y hoy arado» y 2–3 controles de camino vivo,
    cuando se ejecuta el script de scripts/ sobre data/raw/lidar/, entonces el informe en docs/
    incluye, por cada caso y control, una imagen (sombreado y relieve local) y la medida del
    rastro a lo largo del eje y en perpendicular, y dice si distingue los casos de los controles.
    [pendiente-local: los números reales los pasa el fundador]"""
    t = INFORME.read_text(encoding="utf-8")
    assert "pendiente-local" in t
    assert "hubo camino arado" in t and "control vivo" in t
    assert "¿Distingue casos de controles?" in t
    assert "Rastro" in t and "Constancia" in t and "perpendicular" in t
    assert SCRIPT.is_file()


def test_ca3_informe_recomienda_exactamente_una_opcion() -> None:
    """Dado el informe, cuando se redacta la conclusión, entonces recomienda exactamente una
    opción (señal con esbozo de diseño para el ADR 0039, ayuda visual en el backoffice, o
    descartar), justificada con los casos, con la resolución y el coste de proceso observados."""
    t = INFORME.read_text(encoding="utf-8")
    recomendaciones = re.findall(r"\*\*Recomendación: ([^*]+)\*\*", t)
    assert recomendaciones == ["ayuda visual en el backoffice."]
    assert "resolución" in t.lower() or "5 m" in t
    assert "numpy" in t


def test_ca4_nada_publicado_ni_en_el_motor_y_sale_con_1_si_falta_dato(tmp_path: Path) -> None:
    """Dado el cambio completo, entonces no se publica nada (nada en site/), no se toca
    src/parcel_intel/ y los datos quedan en la caché interna con su procedencia. Si falta algún
    dato en data/raw/lidar/, el script sale con 1 nombrando qué falta, sin descargar nada."""
    casos = tmp_path / "casos.json"
    casos.write_text(
        json.dumps(
            {
                "formato": "lidar_casos@1",
                "casos": [{"id": "a", "rol": "control_vivo", "linea": [[0.0, 0.0], [10.0, 0.0]]}],
            }
        ),
        encoding="utf-8",
    )
    r = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--casos",
            str(casos),
            "--lidar",
            str(tmp_path / "no-existe"),
            "--salida",
            str(tmp_path / "o"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 1
    assert "falta el directorio" in r.stderr
    assert not (tmp_path / "o").exists()
    fuente = SCRIPT.read_text(encoding="utf-8")
    assert "urllib" not in fuente and "requests" not in fuente and "http.client" not in fuente
    assert "parcel_intel" not in fuente.split('"""', 2)[2]
