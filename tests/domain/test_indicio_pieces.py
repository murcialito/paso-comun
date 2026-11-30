"""Trozos de un indicio: las líneas de `image_axis` (historia #414)."""

import ast
from pathlib import Path

from parcel_intel.domain.convergence import image_axis
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.indicio_pieces import indicio_pieces

SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel" / "domain"


def test_una_multilinea_da_sus_lineas_en_orden_y_sin_filtrar() -> None:
    lines = (((0.0, 0.0), (10.0, 0.0)), ((5.0, 5.0),), ((20.0, 0.0), (30.0, 0.0)))
    assert indicio_pieces(MultiLineGeometry(lines, 25830)) == lines


def test_una_franja_da_el_pseudo_eje_de_cada_anillo() -> None:
    strip = Geometry(
        (
            ((0.0, 0.0), (100.0, 0.0), (100.0, 10.0), (0.0, 10.0), (0.0, 0.0)),
            ((0.0, 50.0), (100.0, 50.0), (100.0, 60.0), (0.0, 60.0), (0.0, 50.0)),
        ),
        25830,
    )
    pieces = indicio_pieces(strip)
    assert pieces == image_axis(strip).lines
    assert len(pieces) == 2


def test_convergence_no_importa_este_modulo() -> None:
    """Lección de #316: sin ciclos de importación entre `convergence` e `indicio_pieces`."""
    tree = ast.parse((SRC / "convergence.py").read_text("utf-8"))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert "parcel_intel.domain.indicio_pieces" not in modules
