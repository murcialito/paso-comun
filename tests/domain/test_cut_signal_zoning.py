"""Tests unitarios de la señal `limite_poligono_catastral` (historia #218, ADR 0062)."""

import pytest

from parcel_intel.domain.cut_signal_zoning import (
    MARGIN_EVIDENCE,
    ZONING_SIGNAL,
    boundary_segments,
    index_boundary_segments,
    read_zoning_signal,
    zoning_verdict,
)
from parcel_intel.domain.discrepancy import trail_samples
from parcel_intel.domain.geometry import Geometry
from tests.cut_signal_support import line, rect


def test_la_senal_es_una_corroboracion_de_version_1() -> None:
    assert ZONING_SIGNAL.identifier == "limite_poligono_catastral"
    assert ZONING_SIGNAL.version == 1
    assert ZONING_SIGNAL.condition == "existencia_previa"


def test_segmentos_de_todos_los_anillos_sin_duplicados_ni_longitud_cero() -> None:
    # Anillo cerrado con el primer punto repetido: el segmento de cierre de longitud 0 no entra.
    square = rect(0.0, 0.0, 10.0, 10.0)
    assert len(boundary_segments([square])) == 4
    # Dos anillos (multiparte, lección 0001): cuentan los dos.
    two = Geometry(rings=(square.rings[0], rect(20.0, 0.0, 30.0, 10.0).rings[0]), srid=25830)
    assert len(boundary_segments([two])) == 8
    # El mismo borde compartido por dos polígonos (en sentidos opuestos) sale una vez.
    neighbour = rect(10.0, 0.0, 20.0, 10.0)
    shared = boundary_segments([square, neighbour])
    assert len(shared) == 7
    assert list(shared) == sorted(shared)
    assert all(a <= b for a, b in shared)


def test_geometria_sin_anillos_o_degenerada_no_da_segmentos() -> None:
    assert boundary_segments([Geometry(rings=(), srid=25830)]) == ()
    assert boundary_segments([Geometry(rings=(((1.0, 1.0),),), srid=25830)]) == ()
    assert boundary_segments([]) == ()


def test_veredicto_en_el_margen_exacto_apoya() -> None:
    segment = ((0.0, 10.0), (100.0, 10.0))
    assert zoning_verdict((50.0, 0.0), [segment], 10.0) == "apoya"
    assert zoning_verdict((50.0, 0.0), [segment], 9.999) == "no_apoya"
    assert zoning_verdict((50.0, 0.0), [], 10.0) == "no_apoya"


def test_el_borde_cuenta_aunque_la_muestra_este_dentro_del_poligono() -> None:
    # Dentro del polígono pero lejos de su borde: no apoya (la señal mira el borde, no el área).
    samples = trail_samples(line((0.0, 0.0), (100.0, 0.0)))
    big = rect(-500.0, -500.0, 500.0, 500.0)
    index = index_boundary_segments(boundary_segments([big]))
    reading = read_zoning_signal(samples, index, 11.18, [False] * len(samples))
    assert set(reading.verdicts) == {"no_apoya"}


def test_sin_dato_y_evidencia_y_procedencia() -> None:
    samples = trail_samples(line((0.0, 0.0), (20.0, 0.0)))
    index = index_boundary_segments(boundary_segments([rect(-5.0, 2.0, 30.0, 5.0)]))
    reading = read_zoning_signal(samples, index, 11.18, [True, False, False, False])
    assert reading.verdicts == ("sin_dato", "apoya", "apoya", "apoya")
    assert [(m.name, m.value, m.unit) for m in reading.evidence] == [(MARGIN_EVIDENCE, 11.18, "m")]
    assert reading.provenance == ()


def test_marcas_de_sin_dato_de_otra_longitud_es_error() -> None:
    samples = trail_samples(line((0.0, 0.0), (20.0, 0.0)))
    with pytest.raises(ValueError, match="no_data"):
        read_zoning_signal(samples, index_boundary_segments(()), 11.18, [False])
