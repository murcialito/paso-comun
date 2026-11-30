"""Marca de zona edificada: muestreo, rachas, encadenado y entidades (historia #414)."""

import math
from datetime import date

import pytest

from parcel_intel.domain.built_zone import (
    BUILT_ZONE_MIN_RUN_M,
    BuiltZoneAssessment,
    ConstructionFootprint,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
    assess_indicio,
    index_footprints,
    is_near,
    line_length,
    longest_runs,
    piece_samples,
)
from parcel_intel.domain.geometry import Geometry, Line
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.provenance import Provenance

X, Y = 460000.0, 4436000.0


def rect(x0: float, y0: float, x1: float, y1: float) -> Geometry:
    return Geometry(rings=(((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)),), srid=25830)


def footprint(geometry: Geometry) -> ConstructionFootprint:
    return ConstructionFootprint("edificio", geometry)


# --- piece_samples -----------------------------------------------------------------------


def test_piece_samples_trocea_cada_segmento_en_piezas_iguales() -> None:
    samples = piece_samples(((X, Y), (X + 2.5, Y)))
    assert len(samples) == 3  # ceil(2,5 / 1)
    assert [length for _, length in samples] == pytest.approx([2.5 / 3] * 3)
    assert samples[0][0] == pytest.approx((X + 2.5 / 6, Y))


def test_piece_samples_ignora_segmentos_de_longitud_cero() -> None:
    line: Line = ((X, Y), (X + 2.0, Y), (X + 2.0, Y), (X + 4.0, Y))
    samples = piece_samples(line)
    assert len(samples) == 4
    assert math.fsum(length for _, length in samples) == pytest.approx(line_length(line))


def test_piece_samples_rechaza_paso_no_positivo() -> None:
    with pytest.raises(ValueError):
        piece_samples(((X, Y), (X + 1.0, Y)), step_m=0.0)


def test_piece_samples_de_un_punto_no_tiene_piezas() -> None:
    assert piece_samples(((X, Y),)) == ()
    assert line_length(((X, Y),)) == 0.0


# --- longest_runs ------------------------------------------------------------------------


def test_longest_runs_abierta() -> None:
    flags = [True, True, False, True, False, True, True, True]
    assert longest_runs(flags, [1.0] * 8, circular=False) == (2, 2, 0, 1, 0, 3, 3, 3)


def test_longest_runs_circular_une_el_final_con_el_principio() -> None:
    flags = [True, True, False, True, False, True, True, True]
    assert longest_runs(flags, [1.0] * 8, circular=True) == (5, 5, 0, 1, 0, 5, 5, 5)


def test_longest_runs_todo_cercano_es_el_total() -> None:
    assert longest_runs([True] * 3, [1.0, 2.0, 0.5], circular=True) == (3.5, 3.5, 3.5)
    assert longest_runs([True] * 3, [1.0, 2.0, 0.5], circular=False) == (3.5, 3.5, 3.5)


def test_longest_runs_vacio_y_longitudes_distintas() -> None:
    assert longest_runs([], [], circular=True) == ()
    with pytest.raises(ValueError):
        longest_runs([True], [1.0, 2.0], circular=False)


# --- índice y cercanía -------------------------------------------------------------------


def test_index_descarta_huellas_sin_segmentos_y_deduplica() -> None:
    a = footprint(rect(X, Y, X + 10.0, Y + 10.0))
    empty = ConstructionFootprint("edificio", Geometry((), 25830))
    other_kind = ConstructionFootprint("otra_construccion", a.geometry)
    index = index_footprints([a, empty, a, other_kind])
    assert len(index) == 2


def test_is_near_dentro_de_la_huella_es_cero_y_frontera_inclusiva() -> None:
    index = index_footprints([footprint(rect(X, Y, X + 10.0, Y + 10.0))])
    assert is_near((X + 5.0, Y + 5.0), index)
    assert is_near((X + 20.0, Y + 5.0), index)  # exactamente a 10 m
    assert not is_near((X + 20.5, Y + 5.0), index)


def test_is_near_mira_todos_los_anillos() -> None:
    two = Geometry(
        rect(X + 500.0, Y, X + 510.0, Y + 10.0).rings + rect(X, Y, X + 10.0, Y + 10.0).rings,
        25830,
    )
    assert is_near((X + 15.0, Y + 5.0), index_footprints([footprint(two)]))


# --- encadenado --------------------------------------------------------------------------


def _strip_building(x0: float, x1: float) -> ConstructionFootprint:
    return footprint(rect(x0, Y - 5.0, x1, Y + 5.0))


def test_varios_trozos_apuntan_al_mismo_solo_el_menor_lo_conserva() -> None:
    # Los trozos 0 y 1 terminan donde empieza el 2: solo el 0 se encadena con él.
    pieces: list[Line] = [
        ((X - 60.0, Y), (X, Y)),
        ((X - 60.0, Y + 300.0), (X, Y)),
        ((X, Y), (X + 50.0, Y)),
    ]
    index = index_footprints([_strip_building(X - 60.0, X + 50.0)])
    first, second, third = assess_indicio(pieces, index, [None] * 3)
    assert first.longest_run_m == pytest.approx(110.0)  # 60 + 50: la cadena 0 → 2 entera
    assert third.longest_run_m == pytest.approx(110.0)
    assert second.longest_run_m is not None
    assert second.longest_run_m < 100.0


def test_ciclo_de_dos_trozos_es_circular() -> None:
    a: Line = ((X, Y), (X + 100.0, Y), (X + 100.0, Y + 2.0))
    b: Line = ((X + 100.0, Y + 2.0), (X, Y + 2.0), (X, Y))
    # Construcción en la esquina (X, Y): la racha cruza la unión de b con a.
    index = index_footprints([footprint(rect(X - 5.0, Y - 5.0, X + 40.0, Y + 7.0))])
    result = assess_indicio([a, b], index, [None, None])
    assert [r.mark for r in result] == ["si", "si"]
    alone = assess_indicio([a], index, [None])
    assert alone[0].mark == "no"


def test_trozo_vacio_no_rompe_el_calculo() -> None:
    (result,) = assess_indicio([()], index_footprints([]), [None])
    assert (result.mark, result.length_m, result.longest_run_m) == ("no", 0.0, 0.0)


def test_unavailable_debe_tener_un_elemento_por_trozo() -> None:
    with pytest.raises(ValueError):
        assess_indicio([((X, Y), (X + 1.0, Y))], index_footprints([]), [])


def test_franja_sin_loops_parte_la_racha_en_el_arranque_del_anillo() -> None:
    strip = rect(X, Y, X + 400.0, Y + 20.0)
    pieces = indicio_pieces(strip)
    index = index_footprints([footprint(rect(X, Y + 2.0, X + 40.0, Y + 18.0))])
    assert assess_indicio(pieces, index, [None], loops=True)[0].mark == "si"
    assert assess_indicio(pieces, index, [None], loops=False)[0].mark == "no"


# --- entidades ---------------------------------------------------------------------------


def test_assessment_valida_su_coherencia() -> None:
    BuiltZoneAssessment("si", 10.0, BUILT_ZONE_MIN_RUN_M, None)
    BuiltZoneAssessment("no", 10.0, 99.99, None)
    BuiltZoneAssessment("sin_datos", 10.0, None, "motivo")
    for bad in (
        ("si", 10.0, 99.0, None),
        ("no", 10.0, 100.0, None),
        ("sin_datos", 10.0, 0.0, "motivo"),
        ("sin_datos", 10.0, None, " "),
        ("no", 10.0, 1.0, "motivo"),
        ("no", -1.0, 1.0, None),
        ("no", 10.0, None, None),
        ("quizas", 10.0, 1.0, None),
    ):
        with pytest.raises(ValueError):
            BuiltZoneAssessment(*bad)


def test_footprint_y_stretch_validan() -> None:
    with pytest.raises(ValueError):
        ConstructionFootprint("edificio", Geometry(rect(0, 0, 1, 1).rings, 4326))
    with pytest.raises(ValueError):
        ConstructionFootprint("piscina", rect(0, 0, 1, 1))  # type: ignore[arg-type]
    ok = BuiltZoneAssessment("no", 1.0, 0.0, None)
    StretchBuiltZone("0123456789abcdef", 0, ok)
    for record_id, index in (("r1", 0), ("0123456789ABCDEF", 0), ("0123456789abcdef", -1)):
        with pytest.raises(ValueError):
            StretchBuiltZone(record_id, index, ok)


def test_report_valida_municipio_y_teselas() -> None:
    provenance = Provenance("x", "https://example.invalid", date(2026, 11, 30))
    MunicipalBuiltZoneReport("28043", "zona_edificada@1", "c@1", 0, (provenance,), 2, 1, ())
    with pytest.raises(ValueError):
        MunicipalBuiltZoneReport("2804", "zona_edificada@1", "c@1", 0, (), 0, 0, ())
    with pytest.raises(ValueError):
        MunicipalBuiltZoneReport("28043", "zona_edificada@1", "c@1", 0, (), 1, 2, ())
