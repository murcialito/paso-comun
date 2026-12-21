"""Historia #886: una sola frase de atribución para indicios y tramos a verificar."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"


@pytest.mark.parametrize("ca", ["CA1", "CA2", "CA3", "CA5"])
def test_ca_en_node(ca: str, tmp_path: Path) -> None:
    assert_node_tests_pass(f"^H886 {ca}:", tmp_path)


def test_ca4_kit_y_gpx_no_usan_la_frase_unida() -> None:
    """CA4. Cada kit y cada GPX cita una sola capa: siguen con su frase suelta."""
    for nombre in ("gpx.js", "kit.js"):
        f = SITE / nombre
        if f.exists():
            assert "atribucionUnida" not in f.read_text(encoding="utf-8")
    ctl = (SITE / "controlador.js").read_text(encoding="utf-8")
    assert len(re.findall(r"atribucionUnida", ctl)) == 1
