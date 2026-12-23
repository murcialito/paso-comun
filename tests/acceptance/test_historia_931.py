"""Historia #931: límites conocidos del pseudo-eje de franja (ADR 0147), documentados y fijados
con geometrías sintéticas."""

import re
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.discrepancy import trail_samples
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.geometry import (
    distance_point_to_shape,
    point_in_any_ring,
    ring_perimeter,
    ring_signed_area,
)
from tests.domain.test_strip_pseudo_axis import CABECERA_AGUDA, franja_con_perimetro_inflado

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
ADR = next((RAIZ / "docs" / "adr").glob("0147-*.md")).read_text(encoding="utf-8")
LECCIONES = (RAIZ / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")


def _limites() -> str:
    return ADR.split("## Límites conocidos", 1)[1]


def test_ca1_la_enmienda_931_recoge_causas_cotas_y_cifras() -> None:
    """Dado el ADR 0147, cuando se lee, entonces una enmienda fechada (#931) en «Límites
    conocidos» recoge las tres causas, su cota, las cifras del piloto y dice que es esperable y
    que no cambia ninguna versión ni ningún id."""
    limites = _limites()
    assert re.search(r"#931.*2026-12-2\d", limites)
    for texto in (
        "semiancho local",
        "h",
        "cabecera",
        "punta",
        "picos",
        "6/73",
        "17/73",
        "1,6 %",
        "6,1 %",
        "esperable",
        "ningún id",
    ):
        assert texto.lower() in limites.lower(), texto
    assert "32 m" in limites
    assert "10 m" in limites


def test_ca2_cabecera_aguda_dentro_de_la_franja_y_con_pieza_pegada_al_borde() -> None:
    """Dada una franja sintética recta de 70 m de ancho cortada en un extremo por un borde
    oblicuo agudo, cuando se calculan las muestras de `trail_samples` (pseudo-eje), entonces
    todas quedan dentro de la franja (tolerancia 1 m) y a no más de la semianchura + 1 m del eje
    central, y las de la cabecera incluyen al menos una pieza transversal o pegada al borde."""
    samples = trail_samples(CABECERA_AGUDA)
    for s in samples:
        assert distance_point_to_shape(s.point, CABECERA_AGUDA) <= 1.0
        assert abs(s.point[1]) <= 36.0
    cabecera = [s for s in samples if max(s.start[0], s.end[0]) > 385.0]
    assert any(
        distance_point_to_shape(s.start, CABECERA_AGUDA) <= 1.0
        and distance_point_to_shape(s.end, CABECERA_AGUDA) <= 1.0
        for s in cabecera
    )


def test_ca3_cuerpo_con_perimetro_inflado_se_desplaza_semiancho_menos_h() -> None:
    """Dada una pieza sintética cuyo ancho local es mayor que 2·h, cuando se calculan las
    muestras, entonces el desplazamiento al eje central es `semiancho − h` ± 0,5 m y todas las
    muestras siguen dentro de la franja."""
    shape = franja_con_perimetro_inflado()
    ring = shape.rings[0]
    h = abs(ring_signed_area(ring)) / ring_perimeter(ring)
    samples = trail_samples(shape)
    assert all(point_in_any_ring(s.point, shape.rings) for s in samples)
    superior = [s for s in samples if s.start[1] == s.end[1] and s.point[1] > 15.0]
    assert superior
    assert all(abs(s.point[1] - (40.0 - h)) <= 0.5 for s in superior)


def test_ca4_no_toca_src_curated_ni_site_y_el_criterio_sigue_en_4() -> None:
    """Dado el cambio completo, entonces `git diff` no toca `src/`, `curated/` ni `site/`;
    `CRITERION` sigue en `discrepancia_trazados@4` y no cambia ningún id."""
    assert (CRITERION.identifier, CRITERION.version) == ("discrepancia_trazados", 4)
    base = subprocess.run(
        ["git", "merge-base", "HEAD", "origin/main"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if not base:
        pytest.skip("sin origin/main para comparar")
    cambiados = subprocess.run(
        ["git", "diff", "--name-only", base, "HEAD"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert not [f for f in cambiados if f.startswith(("src/", "curated/", "site/"))]


def test_ca5_leccion_con_el_metodo_de_la_medida() -> None:
    """Una entrada en `docs/lessons/LESSONS.md` guarda el método de la medida (muestras cada 2 m
    del candidato contra la unión de los tramos del indicio; clasificación por distancia al borde
    del sujeto) y que no se mide candidato–tramo como criterio de calidad sin separar las tres
    causas."""
    m = re.search(r"## \[[\d-]+\] Historia #931 .*?(?=\n## |\Z)", LECCIONES, re.S)
    assert m
    texto = m.group(0)
    for clave in (
        "cada 2 m",
        "unión de los tramos",
        "borde del sujeto",
        "cuerpo",
        "transversal",
        "pegado al borde",
        "criterio de calidad",
    ):
        assert clave in texto, clave
