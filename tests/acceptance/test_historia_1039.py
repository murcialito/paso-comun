"""Historia #1039: regla del ángulo en la cobertura de las vías pecuarias, dentro del criterio
`discrepancia_trazados@5` (hija C de #1020, hermana de #1033, ADR 0172). Los docstrings copian el
criterio literal.

Decisiones del fundador (2026-12-25): umbral 60°, misma versión @5, también en la convergencia,
filtro solo en el criterio actual (el @4 anterior y los antecesores no lo aplican).
"""

# ruff: noqa: E501

import dataclasses
import math

import pytest

from parcel_intel.domain.convergence import ConvergenceStretch, appears
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    SourceRef,
    TrailRef,
    compare_trail,
    compare_trail_versions,
)
from parcel_intel.domain.discrepancy_criterion import (
    COVER_ANGLE_SUBJECTS,
    COVER_MAX_ANGLE_DEG,
    CRITERION,
    PREVIOUS_CRITERION,
    SourceKind,
)
from tests.trail_factories import MUNICIPALITY, line_shape, make_provenance, strip_shape

pytestmark = pytest.mark.acceptance


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(kind=kind, provenance=make_provenance(kind), data_date=None)


VIA = _source("via_pecuaria_oficial")
IGN = _source("ign_red_transporte")
CATASTRO = _source("catastro_vt")


def _strip() -> ComparableTrail:
    """Franja de vía pecuaria de 400 × 30 m: su eje corre en x."""
    return ComparableTrail(TrailRef("VP-1", VIA), strip_shape(0.0, 0.0, 400.0, 30.0))


def _ign(ident: str, *points: tuple[float, float]) -> ComparableTrail:
    return ComparableTrail(TrailRef(ident, IGN), line_shape(*points))


def _crossing(angle_deg: float, x: float = 350.0) -> ComparableTrail:
    """Camino de 70 m que cruza la franja por (x, 15) con `angle_deg` respecto al eje."""
    dx = 35.0 * math.cos(math.radians(angle_deg))
    dy = 35.0 * math.sin(math.radians(angle_deg))
    return _ign("IGN-X", (x - dx, 15.0 - dy), (x + dx, 15.0 + dy))


ALONG = _ign("IGN-P", (0.0, 14.0), (300.0, 14.0))  # recorre el eje de x = 0 a 300


def test_ca1_cruce_perpendicular_no_cubre() -> None:
    """CA1. Dado un sujeto vía pecuaria cuya muestra del eje solo está cubierta por un segmento de la contraparte que forma más de 60° con la dirección local del eje (casi perpendicular), cuando se compara, entonces esa muestra no cuenta como cubierta en el criterio actual (`current`): un SOLAPE se alarga (más `longitud_no_coincidente_m`, menos `fraccion_solapada`) y la zona crece, y un SOLAPE solo cubierto por cruces pasa a AUSENTE_EN_FUENTE."""
    assert COVER_MAX_ANGLE_DEG == 60.0
    assert COVER_ANGLE_SUBJECTS == {"via_pecuaria_oficial"}
    result = compare_trail_versions(_strip(), IGN, [ALONG, _crossing(90.0)])
    current, previous = result.current, result.previous
    assert current is not None and previous is not None
    assert current.kind == previous.kind == "SOLAPE"
    assert (
        current.measurement("longitud_no_coincidente_m")
        > previous.measurement("longitud_no_coincidente_m") + 10.0
    )
    assert current.measurement("fraccion_solapada") < previous.measurement("fraccion_solapada")
    # Un SOLAPE solo cubierto por el cruce pasa a ausencia.
    only_cross = compare_trail_versions(_strip(), IGN, [_crossing(90.0)])
    assert only_cross.previous is not None and only_cross.previous.kind == "SOLAPE"
    assert only_cross.current is not None
    assert only_cross.current.kind == "AUSENTE_EN_FUENTE"
    # Con Catastro como contraparte pasa igual.
    catastro = ComparableTrail(TrailRef("9001", CATASTRO), _crossing(90.0).shape)
    versus = compare_trail_versions(_strip(), CATASTRO, [catastro])
    assert versus.current is not None and versus.current.kind == "AUSENTE_EN_FUENTE"


def test_ca2_umbral_de_60_grados() -> None:
    """CA2. El umbral es 60° entre rectas (0° paralelo, 90° perpendicular) y es inclusivo hacia la cobertura: con 59° el segmento sigue cubriendo y con 61° no; un camino que recorre el eje en una curva suave (30°) cubre."""

    def pair(angle: float, x: float = 350.0) -> tuple[float, float]:
        result = compare_trail_versions(_strip(), IGN, [ALONG, _crossing(angle, x)])
        assert result.current is not None and result.previous is not None
        return (
            result.current.measurement("longitud_no_coincidente_m"),
            result.previous.measurement("longitud_no_coincidente_m"),
        )

    for angle in (0.0, 30.0, 59.0):  # cubre: el @5 es igual que el @4
        now, before = pair(angle)
        assert now == before
    now, before = pair(61.0)
    assert now > before + 10.0
    # El sentido de la recta no importa.
    flipped = _ign("IGN-X", *reversed(_crossing(61.0).shape.lines[0]))  # type: ignore[union-attr]
    again = compare_trail_versions(_strip(), IGN, [ALONG, flipped])
    assert again.current is not None
    assert again.current.measurement("longitud_no_coincidente_m") == now


def test_ca3_solo_el_criterio_actual() -> None:
    """CA3. La regla solo cambia `current` (@5): `previous` (@4) y `ancestors` (@3, @2, @1) se calculan sin ella, exactamente como antes."""
    with_cross = compare_trail_versions(_strip(), IGN, [ALONG, _crossing(90.0)])
    aligned = compare_trail_versions(_strip(), IGN, [ALONG, _crossing(0.0, 350.0)])
    assert with_cross.previous is not None and with_cross.previous.criterion == PREVIOUS_CRITERION
    assert with_cross.current is not None and with_cross.current.criterion == CRITERION
    # El @4 ve el cruce como cobertura (más solapada que el @5 que lo descarta).
    assert with_cross.previous.measurement("fraccion_solapada") > with_cross.current.measurement(
        "fraccion_solapada"
    )
    # Y es el mismo @4 que da la comparación sin cruce que cubre igual (misma fracción cubierta
    # por el cruce y por un camino alineado de su longitud).
    assert aligned.previous is not None
    assert (
        with_cross.ancestors
        == compare_trail_versions(_strip(), IGN, [ALONG, _crossing(90.0)]).ancestors
    )
    assert all(a is None or a.criterion.version < 4 for a in with_cross.ancestors)


def test_ca4_solo_vias_pecuarias() -> None:
    """CA4. Solo se aplica a los sujetos de `COVER_ANGLE_SUBJECTS` (vías pecuarias): un sujeto de otra fuente (p. ej. la red del IGN frente a Catastro) cuyo eje cruza el segmento de la contraparte conserva el `current` del @4 con la etiqueta @5."""
    subject = ComparableTrail(TrailRef("IGN-S", IGN), line_shape((0.0, 0.0), (100.0, 0.0)))
    other = ComparableTrail(TrailRef("9001", CATASTRO), line_shape((50.0, -50.0), (50.0, 50.0)))
    result = compare_trail_versions(subject, CATASTRO, [other])
    assert result.previous is not None and result.current is not None
    assert result.current == dataclasses.replace(result.previous, criterion=CRITERION)


def test_ca5_sin_cruces_el_v5_es_el_v4() -> None:
    """CA5. Sin cruces, un sujeto vía pecuaria da el mismo resultado que el @4 con otra etiqueta (misma zona, contrapartes, cobertura, confianza y evidencia)."""
    result = compare_trail_versions(_strip(), IGN, [ALONG])
    assert result.previous is not None and result.current is not None
    assert result.current == dataclasses.replace(result.previous, criterion=CRITERION)
    clean = compare_trail_versions(_strip(), IGN, [_ign("IGN-F", (-5.0, 14.0), (405.0, 14.0))])
    assert clean.current is None and clean.previous is None


def test_ca6_convergencia_tambien() -> None:
    """CA6. La convergencia aplica la misma regla: un tramo de vía pecuaria que solo cruza en perpendicular un camino de la fuente da «No» en `appears` (antes «Sí»), y un tramo que lo recorre sigue dando «Sí»."""
    crossing = _ign("IGN-X", (5.0, -20.0), (5.0, 20.0))
    stretch = ConvergenceStretch(
        "0123456789abcdef", MUNICIPALITY, VIA, line_shape((0.0, 0.0), (10.0, 0.0))
    )
    subject = ComparableTrail(TrailRef(stretch.stretch_id, VIA), stretch.shape)
    before = compare_trail_versions(subject, IGN, [crossing]).previous
    assert before is None  # el @4 lo daba por cubierto
    assert appears(stretch, IGN, [crossing]) is False
    parallel = _ign("IGN-P", (-5.0, 1.0), (15.0, 1.0))
    assert appears(stretch, IGN, [parallel]) is True
    assert compare_trail(subject, IGN, [parallel], displacement_floor=False) is None
