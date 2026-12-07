"""Señal `barrera_osm` (historia #644, ADR 0121): distancias, pesos, confianza de revisión."""

from collections.abc import Sequence

import pytest

from parcel_intel.domain.barrier_signal import (
    BAND_M,
    BARRIER_SIGNAL_ACTIVE,
    BARRIER_SIGNAL_METHOD,
    NEAR_M,
    BarrierReading,
    barrier_distance,
    read_barriers,
    review_confidence,
    strip_half_width,
)
from parcel_intel.domain.geometry import BBox, Geometry, MultiLineGeometry, shape_segments
from parcel_intel.domain.physical_barrier import BarrierKind, PhysicalBarrier
from tests import barrier_signal_support as s

STRETCH = s.line((1000.0, 0.0), (1200.0, 0.0))


def _read(
    barriers: Sequence[PhysicalBarrier],
    stretch: MultiLineGeometry = STRETCH,
    half_width: float = 0.0,
    box: BBox = s.BOX,
    missing: Sequence[BarrierKind] = (),
) -> BarrierReading:
    downloads = s.downloads(barriers, box=box, missing=missing)
    return read_barriers(s.candidate(stretch), half_width, downloads)


def test_constantes_del_adr() -> None:
    assert (NEAR_M, BAND_M) == (10.0, 25.0)
    assert BARRIER_SIGNAL_ACTIVE is False
    assert (BARRIER_SIGNAL_METHOD.identifier, BARRIER_SIGNAL_METHOD.version) == ("barrera_osm", 1)


@pytest.mark.parametrize(
    ("weight", "expected"), [(0.3, 0.498), (0.1, 0.443), (0.15, 0.456), (0.0, 0.415)]
)
def test_review_confidence_ejemplo_trabajado(weight: float, expected: float) -> None:
    assert review_confidence(0.415, 0.691, weight) == expected


def test_review_confidence_sin_base_devuelve_la_confianza() -> None:
    assert review_confidence(0.4, 0.0, 0.3) == 0.4


@pytest.mark.parametrize("weight", [0.0, 0.1, 0.15, 0.3])
@pytest.mark.parametrize("confidence", [0.0, 0.2, 0.415, 0.691])
def test_review_confidence_cota_entre_c_y_d(weight: float, confidence: float) -> None:
    value = review_confidence(confidence, 0.691, weight)
    assert confidence <= value <= 0.691


def test_a_mayor_peso_mayor_confianza() -> None:
    values = [review_confidence(0.415, 0.691, w) for w in (0.0, 0.1, 0.15, 0.3)]
    assert values == sorted(values)


def test_semianchura_de_linea_es_cero_y_de_franja_area_sobre_perimetro() -> None:
    assert strip_half_width(STRETCH) == 0.0
    strip = Geometry(rings=(((0, 0), (400, 0), (400, 40), (0, 40), (0, 0)),), srid=25830)
    assert strip_half_width(strip) == pytest.approx(16000 / 880)


def test_semianchura_ignora_anillos_invalidos_y_toma_el_maximo() -> None:
    strip = Geometry(
        rings=(
            ((0, 0), (1, 1)),
            ((0, 0), (10, 0), (20, 0)),
            ((0, 0), (100, 0), (100, 10), (0, 10), (0, 0)),
        ),
        srid=25830,
    )
    assert strip_half_width(strip) == pytest.approx(1000 / 220)


def test_distancia_de_nodo_y_via_que_cruza_sin_vertices_cerca() -> None:
    node = s.barrier("gate", (1100.0, 4.0))
    assert barrier_distance(node, shape_segments(STRETCH), 0.0) == pytest.approx(4.0)
    crossing = s.barrier("fence", (1100.0, -300.0), (1100.0, 300.0))
    assert barrier_distance(crossing, shape_segments(STRETCH), 0.0) == 0.0


def test_distancia_descuenta_semianchura_y_no_baja_de_cero() -> None:
    node = s.barrier("gate", (1100.0, 20.0))
    segments = shape_segments(STRETCH)
    assert barrier_distance(node, segments, 18.0) == pytest.approx(2.0)
    assert barrier_distance(node, segments, 30.0) == 0.0


def test_tramo_multiparte_mide_a_la_parte_mas_cercana() -> None:
    stretch = MultiLineGeometry(
        lines=(((1000.0, 0.0), (1100.0, 0.0)), ((1500.0, 0.0), (1600.0, 0.0))), srid=25830
    )
    node = s.barrier("gate", (1550.0, 5.0))
    assert barrier_distance(node, shape_segments(stretch), 0.0) == pytest.approx(5.0)


def test_gate_a_4_m_pesa_03() -> None:
    reading = _read([s.barrier("gate", (1100.0, 4.0))])
    assert (reading.status, reading.weight, reading.review_confidence) == (
        "con_barrera",
        0.3,
        0.498,
    )
    assert [(b.kind, b.distance_m) for b in reading.barriers] == [("gate", 4.0)]
    assert reading.confidence == s.CONF and reading.base_confidence == s.BASE


def test_access_private_a_4_m_pesa_01() -> None:
    reading = _read([s.barrier("access_private", (1100.0, 4.0))])
    assert (reading.weight, reading.review_confidence) == (0.1, 0.443)


def test_fence_a_18_m_pesa_015_en_banda() -> None:
    reading = _read([s.barrier("fence", (1100.0, 18.0))])
    assert (reading.status, reading.weight, reading.review_confidence) == (
        "con_barrera",
        0.15,
        0.456,
    )


def test_access_no_a_18_m_es_sin_barrera_y_la_confianza_no_cambia() -> None:
    reading = _read([s.barrier("access_no", (1100.0, 18.0))])
    assert (reading.status, reading.weight, reading.review_confidence) == (
        "sin_barrera",
        0.0,
        0.415,
    )
    assert [(b.kind, b.distance_m) for b in reading.barriers] == [("access_no", 18.0)]


def test_se_aplica_el_mayor_peso_no_se_suman() -> None:
    barriers = [s.barrier("gate", (1100.0, 4.0))] + [
        s.barrier("access_private", (1100.0 + i, 2.0)) for i in range(10)
    ]
    reading = _read(barriers)
    assert (reading.weight, reading.review_confidence) == (0.3, 0.498)
    assert len(reading.barriers) == 11
    assert reading.barriers[0].distance_m == 2.0  # por distancia y tipo


def test_barrera_fuera_de_banda_no_cuenta_ni_se_lista() -> None:
    reading = _read([s.barrier("gate", (1100.0, 25.5))])
    assert reading.status == "sin_barrera"
    assert reading.barriers == ()


def test_limites_exactos_de_las_bandas() -> None:
    assert _read([s.barrier("gate", (1100.0, 10.0))]).weight == 0.3
    assert _read([s.barrier("gate", (1100.0, 25.0))]).weight == 0.15


def test_sin_barreras_con_cobertura_completa_es_sin_barrera() -> None:
    reading = _read([])
    assert (reading.status, reading.reason, reading.review_confidence) == (
        "sin_barrera",
        None,
        0.415,
    )


def test_franja_gate_en_el_borde_y_a_15_m_fuera() -> None:
    strip = Geometry(rings=(((0, 0), (400, 0), (400, 40), (0, 40), (0, 0)),), srid=25830)
    h = strip_half_width(strip)
    axis = s.line((1000.0, 0.0), (1400.0, 0.0))
    inside = _read([s.barrier("gate", (1200.0, h))], axis, h)
    assert inside.barriers[0].distance_m == pytest.approx(0.0, abs=0.5)
    outside = _read([s.barrier("gate", (1200.0, h + 15.0))], axis, h)
    assert outside.barriers[0].distance_m == pytest.approx(15.0, abs=0.5)
    assert outside.weight == 0.15


def test_falta_un_tipo_es_sin_datos_con_motivo_nunca_sin_barrera() -> None:
    reading = _read([], missing=("access_no",))
    assert reading.status == "sin_datos"
    assert reading.reason == (
        "sin caché de OSM de access_no; ejecuta osm-barreras-municipios en local"
    )
    assert reading.review_confidence == reading.confidence == 0.415


def test_tramo_fuera_de_la_caja_es_sin_datos_pero_una_barrera_cercana_si_cuenta() -> None:
    small = (900.0, -100.0, 1100.0, 100.0)  # el tramo 1000-1200 sale de la caja
    empty = _read([], box=small)
    assert empty.status == "sin_datos"
    assert empty.reason is not None and "sale de la caja" in empty.reason
    assert empty.review_confidence == empty.confidence
    found = _read([s.barrier("gate", (1100.0, 4.0))], box=small)
    assert found.status == "con_barrera"


def test_candidato_sin_confianza_base_es_sin_datos() -> None:
    reading = read_barriers(s.candidate(STRETCH, base=None), 0.0, s.downloads())
    assert reading.status == "sin_datos"
    assert reading.review_confidence == reading.confidence


def test_el_indice_reutilizable_da_lo_mismo() -> None:
    from parcel_intel.domain.barrier_signal import BarrierIndex

    downloads = s.downloads([s.barrier("gate", (1100.0, 4.0))])
    candidate = s.candidate(STRETCH)
    assert read_barriers(candidate, 0.0, downloads, BarrierIndex(downloads)) == read_barriers(
        candidate, 0.0, downloads
    )
