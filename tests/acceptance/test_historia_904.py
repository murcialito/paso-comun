"""Historia #904: ejes secundarios (ramales y partes) en el eje de la vía y en los tramos
internos (hija A de #902, ADR 0160). Los docstrings copian el criterio literal; los que dicen
«= CAn de #902» copian el de la madre.

Escenarios:
- aristas sintéticas en EPSG:25830 (X ≈ 460 000) con `strip_axis` (CA1, CA6);
- un eje en T construido a mano con `compute_stretches` (CA2, CA7, CA11);
- `tests/fixtures/tramos_indicio/sin_ejes_secundarios.py` con el oráculo de `main` (CA3);
- un caso de Aranjuez SINTÉTICO por la detección real y el caso de uso con el Voronoi (CA4);
- la pasada real de los 7 municipios, local (`integration` + `fuera_de_ci`, CA8).
"""

# ruff: noqa: E501
# Los docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

import copy
import dataclasses
import json
import os
import time
from collections import Counter
from pathlib import Path
from typing import Any, get_args

import pytest
import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient as shapely_orient

from parcel_intel.adapters.indicio_stretch_files.json_reader import parse_stretch_file
from parcel_intel.adapters.indicio_stretch_files.json_writer import report_to_json_text
from parcel_intel.cli import main
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain import piece_withdrawal as pw
from parcel_intel.domain import strip_axis as sa
from parcel_intel.domain.discrepancy_detection import detect_municipal_discrepancies
from parcel_intel.domain.geometry import Geometry, Line, MultiLineGeometry, Ring
from parcel_intel.domain.indicio_stretches import KmInterval
from parcel_intel.domain.infrastructure_crossing import crossing_records
from parcel_intel.domain.withdrawn_pieces import withdrawn_piece_records
from tests.fixtures.tramos_indicio import sin_ejes_secundarios as golden
from tests.fixtures.tramos_indicio import sinteticos as syn
from tests.trail_factories import line_shape, make_layer, make_trail

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
X, Y = syn.X, syn.Y
INE = syn.INE
ROUTE = "vp-2804399"
WORLD: tuple[Ring, ...] = (
    ((X - 5000, Y - 5000), (X + 5000, Y - 5000), (X + 5000, Y + 5000), (X - 5000, Y + 5000)),
)


def _edges(*points: tuple[float, float]) -> list[sa.Segment]:
    return [(a, b) for a, b in zip(points, points[1:], strict=False)]


def _thin_ring() -> Ring:
    """Rectángulo de 1000 × 20 m: anchura media ≈ 19,6 m, umbral de espolón ≈ 39 m."""
    return ((X, Y - 10), (X + 1000, Y - 10), (X + 1000, Y + 10), (X, Y + 10), (X, Y - 10))


def _axis(*edges: sa.Segment) -> sa.StripAxis:
    axis = sa.strip_axis(ROUTE, 1000.0, [(_thin_ring(), list(edges))])
    assert isinstance(axis, sa.StripAxis)
    return axis


def _summary(axis: sa.StripAxis) -> list[tuple[int, str, int | None, float | None, int]]:
    return [
        (s.number, s.kind, s.parent, s.junction_km_m, round(s.length_m)) for s in axis.secondary
    ]


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_y_peine_y_ramal_de_ramal() -> None:
    """CA1 = CA1 de #902 (descomposición en principal y ramales, km 0 en el empalme, numeración del ADR 0160 §2). Pruebas con aristas sintéticas en «Y», en peine y con un ramal que sale de otro ramal.

    CA1 de #902: Dado el elemento de una vía cuyo esqueleto podado tiene uniones de grado ≥ 3 (`ramificado`), cuando se calcula su eje, entonces se obtiene el eje principal más una lista numerada de ejes secundarios (ramales), cada uno con su km 0 en el empalme, el número y el km del eje del que sale y su longitud, determinista y reproducible byte a byte; ya no se devuelve `sin_eje_no_ordenable/ramificado`. Se prueba con aristas sintéticas en «Y», en peine (varias uniones seguidas sobre el principal) y con un ramal que sale de otro ramal (lección de #458)."""
    assert sa.AXIS_METHOD == "eje_franja_voronoi@2"
    # «Y»: tronco de 600 m al este y dos brazos desde (600, 0): 500 m al nordeste y 250 m al
    # sureste. El principal es el camino más largo entre hojas (tronco + brazo largo).
    y_axis = _axis(
        *_edges((X + 600, Y), (X, Y)),
        *_edges((X + 600, Y), (X + 900, Y + 400)),
        *_edges((X + 600, Y), (X + 800, Y - 150)),
    )
    assert y_axis.line == ((X, Y), (X + 600, Y), (X + 900, Y + 400))
    assert y_axis.length_m == 1100.0
    assert _summary(y_axis) == [(1, "ramal", 0, 600.0, 250)]
    [ramal] = y_axis.secondary
    assert ramal.line[0] == (X + 600, Y)  # km 0 en el empalme
    assert ramal.line[-1] == (X + 800, Y - 150)

    # Peine: tres púas sobre el principal, numeradas por km de empalme.
    comb = _axis(
        *_edges((X, Y), (X + 200, Y), (X + 400, Y), (X + 600, Y), (X + 1000, Y)),
        *_edges((X + 600, Y), (X + 600, Y + 120)),
        *_edges((X + 200, Y), (X + 200, Y + 100)),
        *_edges((X + 400, Y), (X + 400, Y - 150)),
    )
    assert comb.line == ((X, Y), (X + 1000, Y))  # simplificado: el principal es recto
    assert _summary(comb) == [
        (1, "ramal", 0, 200.0, 100),
        (2, "ramal", 0, 400.0, 150),
        (3, "ramal", 0, 600.0, 120),
    ]

    # Ramal de ramal: un ramal de 400 m al norte desde el km 500 con otro de 150 m que sale de
    # su km 200, y una púa en el km 800. Números en anchura: 1 y 2 salen del principal y el 3
    # del 1.
    nested = _axis(
        *_edges((X, Y), (X + 500, Y), (X + 800, Y), (X + 1000, Y)),
        *_edges((X + 500, Y), (X + 500, Y + 200), (X + 500, Y + 400)),
        *_edges((X + 500, Y + 200), (X + 650, Y + 200)),
        *_edges((X + 800, Y), (X + 800, Y + 100)),
    )
    assert _summary(nested) == [
        (1, "ramal", 0, 500.0, 400),
        (2, "ramal", 0, 800.0, 100),
        (3, "ramal", 1, 200.0, 150),
    ]
    assert nested.secondary[2].line == ((X + 500, Y + 200), (X + 650, Y + 200))

    # Determinista y reproducible byte a byte: el orden y el sentido de las aristas no cuentan,
    # y el fichero interno sale igual.
    shuffled = _axis(
        *[(b, a) for a, b in _edges((X + 800, Y), (X + 800, Y + 100))],
        *_edges((X + 500, Y + 200), (X + 650, Y + 200)),
        *reversed(_edges((X + 500, Y), (X + 500, Y + 200), (X + 500, Y + 400))),
        *[(b, a) for a, b in _edges((X, Y), (X + 500, Y), (X + 800, Y), (X + 1000, Y))],
    )
    assert shuffled == nested
    report = st.MunicipalIndicioStretchReport(INE, "discrepancia_trazados@4", (), (nested,), ())
    again = st.MunicipalIndicioStretchReport(INE, "discrepancia_trazados@4", (), (shuffled,), ())
    assert report_to_json_text(report) == report_to_json_text(again)
    [entry] = json.loads(report_to_json_text(report))["ejes"]
    assert entry["eje"] == "si" and entry["detalle"] is None
    assert entry["ejes_secundarios"][2] == {
        "n": 3,
        "tipo": "ramal",
        "sale_de": 1,
        "km_empalme_m": 200.0,
        "longitud_eje_m": 150.0,
    }


def test_ca1_franja_en_y_con_el_voronoi_ya_no_es_ramificada() -> None:
    """CA1 (con el adapter real de Voronoi): la franja en Y de #458 ya no sale `sin_eje_no_ordenable/ramificado`; su indicio tiene tramos."""
    centre = (X + 600.0, Y)
    arms = [
        LineString([(X, Y), centre]),
        LineString([centre, (X + 1100.0, Y + 500.0)]),
        LineString([centre, (X + 1100.0, Y - 500.0)]),
    ]
    union = shapely.union_all([arm.buffer(10.0, cap_style="flat") for arm in arms])
    assert isinstance(union, Polygon)
    ring = tuple((round(x, 2), round(y, 2)) for x, y in union.exterior.coords)
    uc, _ = syn.use_case(
        syn.report(syn.record("a" * 16, syn.lines(((X + 10.0, Y), (X + 500.0, Y))), "2804399")),
        syn.FakeLayers(syn.layer(syn.trail("2804399", [ring]))),
    )
    report = uc.execute(INE)
    assert report is not None
    [axis] = report.axes
    assert isinstance(axis, sa.StripAxis) and len(axis.secondary) == 1
    assert axis.secondary[0].kind == "ramal" and axis.secondary[0].parent == 0
    [indicio] = report.indicios
    assert indicio.no_axis_reason is None and indicio.no_axis_detail is None
    # El camino más largo entre hojas es el de los dos brazos (unos 1414 m): el tronco de 600 m
    # es el ramal, y el indicio, que va por el tronco, es un tramo del ramal.
    assert axis.length_m > 1300.0 and axis.secondary[0].length_m < 700.0
    assert [s.axis for s in indicio.stretches] == [1]


# --- CA2 -----------------------------------------------------------------------------------


def _t_axis() -> sa.StripAxis:
    """Principal recto de 1000 m y un ramal de 300 m al norte desde su km 500."""
    return sa.StripAxis(
        route_id=ROUTE,
        line=((X, Y), (X + 1000.0, Y)),
        length_m=1000.0,
        parts_used=1,
        parts_discarded=0,
        gaps_m=(),
        idem_length_m=2000.0,
        secondary=(
            sa.SecondaryAxis(1, "ramal", 0, 500.0, ((X + 500.0, Y), (X + 500.0, Y + 300.0)), 300.0),
        ),
    )


def _compute(*pieces: Line, kind: Any = "SOLAPE", record: str = "a" * 16) -> st.IndicioStretches:
    return st.compute_stretches(
        record, kind, "ign_red_transporte", pieces, _t_axis(), 10.0, INE, (INE,), WORLD
    )


def test_ca2_proyeccion_al_eje_mas_cercano_fusion_y_descarte_por_eje() -> None:
    """CA2 = CA2 de #902 (proyección al eje más cercano, zona de empalme del §3, fusión y descarte por eje). Incluye una franja recta con un ramal en T y sin indicio en el ramal, que no da ningún tramo de ramal.

    CA2 de #902: Dado un indicio sobre esa vía, cuando se calculan sus tramos, entonces cada pieza de 1 m se proyecta sobre el eje más cercano que la admite (distancia y salto como hoy, con la regla de la zona de empalme de §3 del ADR), los intervalos se funden solo dentro del mismo eje, ningún tramo pasa de un eje a otro y cada tramo, cada intervalo de trozo y cada grupo descartado lleva su número de eje."""
    # Franja recta con un ramal en T y sin indicio en el ramal: los dos bordes del principal
    # (a ± 5 m) pasan por el empalme y no dan ningún tramo de ramal (zona de empalme).
    borders = _compute(
        ((X + 100.0, Y - 5.0), (X + 900.0, Y - 5.0)), ((X + 100.0, Y + 5.0), (X + 900.0, Y + 5.0))
    )
    assert [(s.axis, s.km_start, s.km_end) for s in borders.stretches] == [(0, 100.0, 900.0)]
    assert borders.discarded_km == ()
    assert all(i.axis == 0 for p in borders.pieces for i in p.km_intervals)
    # La regla, pieza a pieza: un extremo a 3 m del km 0 del ramal y el padre candidato.
    projector = st.AxisSetProjector(_t_axis())
    near_a = projector.project((X + 497.0, Y + 3.0), 10.0)
    near_b = projector.project((X + 497.0, Y + 8.0), 10.0)
    assert near_a[1][1] < near_b[0][1]  # el ramal está más cerca: sin la regla, ganaría
    assert projector.choose(near_a, near_b, 10.0) == 0
    far_a = projector.project((X + 503.0, Y + 50.0), 10.0)
    far_b = projector.project((X + 503.0, Y + 51.0), 10.0)
    assert projector.choose(far_a, far_b, 10.0) == 1
    assert projector.choose(projector.project((X, Y + 50), 10.0), far_b, 10.0) is None

    # Proyección al eje más cercano, fusión dentro de cada eje y un tramo por eje: el principal
    # y el ramal en los mismos km (100–200) son dos tramos con ids distintos.
    same_km = _compute(
        ((X + 100.0, Y + 2.0), (X + 200.0, Y + 2.0)),
        ((X + 503.0, Y + 100.0), (X + 503.0, Y + 200.0)),
    )
    assert [(s.axis, s.km_start, s.km_end) for s in same_km.stretches] == [
        (0, 100.0, 200.0),
        (1, 100.0, 200.0),
    ]
    main_stretch, branch = same_km.stretches
    assert main_stretch.stretch_id == st.stretch_id("a" * 16, ROUTE, 100.0, 200.0)
    assert branch.stretch_id == st.stretch_id("a" * 16, f"{ROUTE}~1", 100.0, 200.0)
    assert branch.line == ((X + 500.0, Y + 100.0), (X + 500.0, Y + 200.0))
    assert [p.km_intervals for p in same_km.pieces] == [
        (KmInterval(0, 100.0, 200.0),),
        (KmInterval(1, 100.0, 200.0),),
    ]

    # Ningún tramo pasa de un eje a otro: un trozo que va por el principal y sube por el ramal
    # da un tramo en cada eje; el trozo va al de más peso y lleva intervalos de los dos.
    turn = _compute(((X + 300.0, Y + 2.0), (X + 497.0, Y + 2.0), (X + 497.0, Y + 250.0)))
    assert [(s.axis, s.km_start, s.km_end) for s in turn.stretches] == [
        (0, 300.0, 497.0),
        (1, 10.0, 250.0),
    ]
    [piece] = turn.pieces
    assert piece.stretch_id == turn.stretches[1].stretch_id
    assert piece.other_stretch_ids == (turn.stretches[0].stretch_id,)
    assert [i.axis for i in piece.km_intervals] == [0, 1]

    # Descarte por eje: 6 m sobre el ramal se descartan con su eje; el principal se queda.
    short = _compute(
        ((X + 100.0, Y), (X + 400.0, Y)), ((X + 502.0, Y + 100.0), (X + 502.0, Y + 106.0))
    )
    assert [(s.axis, s.km_start, s.km_end) for s in short.stretches] == [(0, 100.0, 400.0)]
    assert short.discarded_km == (KmInterval(1, 100.0, 106.0),)
    assert short.pieces[1].reason == "tramo_no_significativo"
    # Fusión solo dentro del mismo eje: dos piezas del ramal a 20 m se funden y la del
    # principal a 20 m de ellas en km no se mezcla.
    merge = _compute(
        ((X + 502.0, Y + 100.0), (X + 502.0, Y + 150.0)),
        ((X + 502.0, Y + 170.0), (X + 502.0, Y + 200.0)),
        ((X + 220.0, Y + 2.0), (X + 300.0, Y + 2.0)),
    )
    assert [(s.axis, s.km_start, s.km_end) for s in merge.stretches] == [
        (0, 220.0, 300.0),
        (1, 100.0, 200.0),
    ]


# --- CA3 -----------------------------------------------------------------------------------


def _as_main(document: dict[str, Any]) -> dict[str, Any]:
    """El documento de hoy sin lo que la historia añade a una vía sin ejes secundarios."""
    data = copy.deepcopy(document)
    assert data["metodo_eje"] == "eje_franja_voronoi@2"
    data["metodo_eje"] = "eje_franja_voronoi@1"
    for entry in data["ejes"]:
        assert entry.pop("ejes_secundarios") == []
    for key in ("vias_con_ejes_secundarios", "ejes_secundarios", "tramos_en_ejes_secundarios"):
        assert data["resumen"].pop(key) == 0
    for indicio in data["indicios"]:
        for stretch in indicio["tramos"]:
            assert stretch.pop("eje") == 0
        for piece in indicio["trozos"]:
            assert all(axis == 0 for axis, _, _ in piece["intervalos_km"])
            piece["intervalos_km"] = [[a, b] for _, a, b in piece["intervalos_km"]]
        assert all(axis == 0 for axis, _, _ in indicio["tramos_descartados_km"])
        indicio["tramos_descartados_km"] = [[a, b] for _, a, b in indicio["tramos_descartados_km"]]
    return data


def test_ca3_vias_sin_ejes_secundarios_como_en_main() -> None:
    """CA3 (interno). Las fixtures actuales de vías sin ejes secundarios dan los mismos tramos, km, ids `ti-…`, intervalos y grupos descartados que `main`. Solo cambian `metodo_eje`, `eje: 0`, las ternas de los intervalos y las claves nuevas de `resumen`."""
    document = json.loads(golden.golden_text())
    expected = json.loads(golden.GOLDEN.read_text("utf-8"))
    assert expected["metodo_eje"] == "eje_franja_voronoi@1"  # el oráculo es de `main`
    assert _as_main(document) == expected
    # El oráculo cubre los casos de #458, #793 y #843.
    reasons = Counter(i["motivo"] for i in expected["indicios"])
    assert reasons == {None: 6, "sin_tramos_significativos": 1, "sin_tramos_en_municipio": 1}
    assert any(len(i["tramos"]) == 2 for i in expected["indicios"])
    assert any(i["tramos_descartados_km"] for i in expected["indicios"])


# --- CA4 -----------------------------------------------------------------------------------

ARANJUEZ_Y = Y - 2000.0


def _aranjuez_ring() -> Ring:
    """Forma SINTÉTICA a partir de la del caso de Aranjuez: un eje de 1300 m por el que va
    una carretera desde su km 600 y, en ese punto, un ramal de unos 350 m al nordeste por donde
    se desvía el camino. Franja de 20 m."""
    y = ARANJUEZ_Y
    arms = [LineString([(X, y), (X + 1300, y)]), LineString([(X + 600, y), (X + 850, y + 250)])]
    union = shapely.union_all([arm.buffer(10.0, cap_style="flat") for arm in arms])
    assert isinstance(union, Polygon)
    return tuple(
        (round(x, 2), round(yy, 2)) for x, yy in shapely_orient(union, 1.0).exterior.coords
    )


def _aranjuez(with_road: bool) -> st.IndicioStretches:
    y = ARANJUEZ_Y
    ring = _aranjuez_ring()
    layers = [
        make_layer(
            "via_pecuaria_oficial",
            [make_trail("2804399", "via_pecuaria_oficial", Geometry((ring,), 25830))],
        ),
        make_layer(
            "catastro_vt", [make_trail("9001", "catastro_vt", line_shape((X, y), (X + 600, y)))]
        ),
    ]
    if with_road:
        road = make_trail("IGN-R", "ign_red_transporte", line_shape((X + 600, y), (X + 1300, y)))
        layers.append(
            make_layer("ign_red_transporte", [dataclasses.replace(road, counterpart_only=True)])
        )
    discrepancies = detect_municipal_discrepancies(INE, layers, [])
    uc, _ = syn.use_case(discrepancies, syn.FakeLayers(syn.layer(syn.trail("2804399", [ring]))))
    report = uc.execute(INE)
    assert report is not None
    [axis] = report.axes
    assert isinstance(axis, sa.StripAxis)
    assert axis.length_m == pytest.approx(1300.0, abs=30.0)  # el principal va por la carretera
    assert [(s.kind, s.parent) for s in axis.secondary] == [("ramal", 0)]
    assert axis.secondary[0].junction_km_m == pytest.approx(600.0, abs=20.0)
    [indicio] = [
        i
        for i in report.indicios
        if i.route_id == "vp-2804399" and i.counterpart_source == "catastro_vt"
    ]
    return indicio


def test_ca4_aranjuez_la_carretera_no_da_tramo_y_el_desvio_es_un_tramo_del_ramal() -> None:
    """CA4 (interno). Fixture sintética de Aranjuez (ver CA4 de #902): el trozo que cubre la carretera no da tramo y el desvío sale como tramo del ramal.

    CA4 de #902: Dado el caso de Aranjuez con fixture sintética recortada a partir de la forma real (eje principal por el que va una carretera asfaltada del IGN frente a Catastro y un ramal donde el camino se desvía), cuando se calculan los tramos con `discrepancia_trazados@4` (cobertura del ADR 0151) y el descarte de #843, entonces el trozo cubierto por la carretera no da ningún tramo y el desvío sale como un tramo del ramal, separado de cualquier tramo del principal; publicado, lleva su propia etiqueta de ramal."""
    # Sin la carretera: un tramo del principal (la parte sin Catastro) y otro del ramal.
    before = _aranjuez(with_road=False)
    assert before.kind == "SOLAPE"
    assert [s.axis for s in before.stretches] == [0, 1]
    # Con la carretera (ADR 0151): lo que cubre no da tramo; lo que queda del principal son
    # restos de menos de 10 m que se descartan (#843) y el desvío es un tramo del ramal.
    after = _aranjuez(with_road=True)
    assert [s.axis for s in after.stretches] == [1]
    [desvio] = after.stretches
    assert desvio.length_m > 250.0
    assert desvio.stretch_id == st.stretch_id(
        after.record_id, "vp-2804399~1", desvio.km_start, desvio.km_end
    )
    assert after.discarded_km and all(i.axis == 0 for i in after.discarded_km)
    assert all(i.end - i.start < st.STRETCH_DISCARD_BELOW_M for i in after.discarded_km)


# --- CA6 -----------------------------------------------------------------------------------


def _rect(x0: float, x1: float, y: float = Y) -> Ring:
    return ((x0, y - 10), (x1, y - 10), (x1, y + 10), (x0, y + 10), (x0, y - 10))


def test_ca6_partes_no_encadenables_un_eje_por_grupo_y_los_demas_motivos_igual() -> None:
    """CA6 = CA6 de #902 (`partes_no_encadenables` → un eje por grupo; `bucle`, `esqueleto_no_disponible` y `sin_geometria` sin cambio).

    CA6 de #902: Las vías con `bucle`, `esqueleto_no_disponible` o sin geometría siguen sin eje con su motivo. Las `partes_no_encadenables` dan un eje por grupo de partes encadenables (el más largo es el principal; los demás, ejes secundarios de tipo `parte` con km 0 en su extremo oeste) y ya no se devuelve ese detalle."""
    # Tres partes: dos a 100 m (un grupo de 900 m con su hueco) y otra a 400 m al oeste, de
    # 300 m, escrita de este a oeste. La segunda tiene un ramal.
    parts: list[tuple[Ring, list[sa.Segment] | None]] = [
        (_rect(X + 1000, X + 1500), _edges((X + 1000, Y), (X + 1500, Y))),
        (
            _rect(X + 1600, X + 2000),
            [
                *_edges((X + 1600, Y), (X + 1800, Y), (X + 2000, Y)),
                *_edges((X + 1800, Y), (X + 1800, Y + 120)),
            ],
        ),
        (_rect(X + 300, X + 600), _edges((X + 600, Y), (X + 300, Y))),
    ]
    axis = sa.strip_axis(ROUTE, 5000.0, parts)
    assert isinstance(axis, sa.StripAxis)
    assert axis.line == ((X + 1000, Y), (X + 2000, Y))  # simplificado: es recto
    assert axis.gaps_m == (100.0,) and axis.parts_used == 3
    assert _summary(axis) == [(1, "ramal", 0, 800.0, 120), (2, "parte", None, None, 300)]
    assert axis.secondary[1].line == ((X + 300, Y), (X + 600, Y))  # km 0 al oeste
    # Una vía que solo era `partes_no_encadenables` (la de #458): ya no lo es.
    unchained = sa.strip_axis(
        ROUTE,
        1.0,
        [
            (_rect(X, X + 800), _edges((X, Y), (X + 800, Y))),
            (_rect(X + 1100, X + 1900), _edges((X + 1100, Y), (X + 1900, Y))),
        ],
    )
    assert isinstance(unchained, sa.StripAxis)
    assert _summary(unchained) == [(1, "parte", None, None, 800)]
    assert unchained.line == ((X, Y), (X + 800, Y))  # empate de longitud: el de km 0 menor

    # Sin cambio: bucle, esqueleto no disponible y sin geometría.
    loop = _edges((X, Y), (X + 100, Y), (X + 100, Y + 100), (X, Y + 100), (X, Y))
    assert sa.strip_axis(ROUTE, 1.0, [(_thin_ring(), loop)]) == sa.AxisFailure(ROUTE, "bucle")
    assert sa.strip_axis(ROUTE, 1.0, [(_thin_ring(), None)]) == sa.AxisFailure(
        ROUTE, "esqueleto_no_disponible"
    )
    sliver = ((X, Y), (X + 200, Y), (X + 200, Y + 0.2), (X, Y + 0.2), (X, Y))
    assert sa.strip_axis(ROUTE, 1.0, [(sliver, [])]) == sa.AxisFailure(ROUTE, "sin_geometria")
    # Los detalles antiguos siguen siendo legibles (lo publicado antes los lleva).
    assert {"ramificado", "partes_no_encadenables"} <= set(get_args(sa.AxisDetail))


# --- CA7 -----------------------------------------------------------------------------------


def _file_text() -> str:
    pieces = (
        ((X + 100.0, Y + 2.0), (X + 300.0, Y + 2.0)),
        ((X + 503.0, Y + 100.0), (X + 503.0, Y + 200.0)),
    )
    indicio = _compute(*pieces)
    report = st.MunicipalIndicioStretchReport(
        INE, "discrepancia_trazados@4", (indicio,), (_t_axis(),), (syn.IDEM,)
    )
    return report_to_json_text(report)


def _check(document: dict[str, Any]) -> str | None:
    file = parse_stretch_file(json.dumps(document), INE)
    try:
        st.check_stretch_file(
            file, INE, "discrepancia_trazados@4", [("a" * 16, "SOLAPE", "ign_red_transporte", 2)]
        )
    except st.StretchFileMismatchError as error:
        return error.reason
    return None


def test_ca7_fichero_interno_con_el_esquema_y_rechazos() -> None:
    """CA7 (interno). Fichero interno con el esquema del ADR 0160 §5. El lector rechaza con `STRETCH_FILE_METHOD` un fichero con `eje_franja_voronoi@1`, y con `STRETCH_FILE_INVALID` un tramo o intervalo de un eje que no existe, o tramos que se solapan dentro del mismo eje."""
    document = json.loads(_file_text())
    assert document["metodo"] == "tramos_indicio@4"
    assert document["metodo_eje"] == "eje_franja_voronoi@2"
    [entry] = document["ejes"]
    assert entry["ejes_secundarios"] == [
        {"n": 1, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 500.0, "longitud_eje_m": 300.0}
    ]
    [indicio] = document["indicios"]
    assert [t["eje"] for t in indicio["tramos"]] == [0, 1]
    assert [p["intervalos_km"] for p in indicio["trozos"]] == [
        [[0, 100.0, 300.0]],
        [[1, 100.0, 200.0]],
    ]
    assert document["resumen"]["vias_con_ejes_secundarios"] == 1
    assert document["resumen"]["ejes_secundarios"] == 1
    assert document["resumen"]["tramos_en_ejes_secundarios"] == 1
    assert _check(document) is None
    file = parse_stretch_file(json.dumps(document), INE)
    assert file.secondary_axes == ((ROUTE, (1,)),)
    assert [s.axis for s in file.indicios[0].stretches] == [0, 1]

    old = copy.deepcopy(document)
    old["metodo_eje"] = "eje_franja_voronoi@1"
    assert _check(old) == st.STRETCH_FILE_METHOD

    no_axis = copy.deepcopy(document)
    no_axis["indicios"][0]["tramos"][1]["eje"] = 2
    assert _check(no_axis) == st.STRETCH_FILE_INVALID
    no_axis_interval = copy.deepcopy(document)
    no_axis_interval["indicios"][0]["trozos"][1]["intervalos_km"] = [[2, 100.0, 200.0]]
    assert _check(no_axis_interval) == st.STRETCH_FILE_INVALID
    wrong_axis_interval = copy.deepcopy(document)  # km del principal (100–300) en el ramal
    wrong_axis_interval["indicios"][0]["trozos"][0]["intervalos_km"] = [[1, 150.0, 250.0]]
    assert _check(wrong_axis_interval) == st.STRETCH_FILE_INVALID
    without_secondary = copy.deepcopy(document)
    without_secondary["ejes"][0]["ejes_secundarios"] = []
    assert _check(without_secondary) == st.STRETCH_FILE_INVALID

    overlap = copy.deepcopy(document)
    stretches = overlap["indicios"][0]["tramos"]
    stretches[1]["eje"] = 0  # el tramo 100–200 del ramal, ahora en el principal: se solapa
    assert _check(overlap) == st.STRETCH_FILE_INVALID
    # En ejes distintos, los mismos km no se solapan (es el caso válido de arriba).
    assert (
        indicio["tramos"][0]["km_inicio"]
        <= indicio["tramos"][1]["km_inicio"]
        < indicio["tramos"][0]["km_fin"]
    )


# --- CA8 -----------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_medida_con_la_cache_real_de_los_7_municipios(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8 [integración] = CA8 de #902. La tabla va a «Medida» del ADR 0160.

    CA8 de #902: Con la caché real de los 7 municipios, el resumen de `tramos-indicio` cuenta cuántas vías pasan de `sin_eje_no_ordenable` a tener ejes secundarios, cuántos ejes secundarios y cuántos tramos sobre ellos salen y cuántos indicios cambian de motivo; la tabla, sin identificadores, se añade a la sección «Medida» del ADR 0160.

    En local (pendiente-local), tras `discrepancias --ambito`: `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_904.py -k ca8 -s`. Con `PASO_COMUN_904_ANTES=<directorio de tramos_indicio de antes>` cuenta además los indicios que cambian de motivo."""
    interno = ROOT / "data" / "derived" / "discrepancias" / "interno"
    raw = ROOT / "data" / "raw"
    if not (interno / f"{INE}.geojson").exists():
        pytest.skip("pendiente-local: falta data/derived/discrepancias/interno")
    argv = ["tramos-indicio", "--ambito", "--entrada", str(interno), "--cache", str(raw)]
    started = time.monotonic()
    args = main._build_parser().parse_args([*argv, "--salida", str(tmp_path)])
    code = args.func(args)
    elapsed = time.monotonic() - started
    out = capsys.readouterr().out
    assert code == 0
    before_dir = os.environ.get("PASO_COMUN_904_ANTES")
    print(
        "municipio | vías con ejes secundarios | ramales | partes | tramos en ejes secundarios | indicios que cambian de motivo"
    )
    for path in sorted(tmp_path.glob("*.json")):
        data = json.loads(path.read_text("utf-8"))
        routes = {e["via"] for e in data["ejes"] if e["ejes_secundarios"]}
        kinds = Counter(s["tipo"] for e in data["ejes"] for s in e["ejes_secundarios"])
        changed: str = "—"
        if before_dir:
            before_path = Path(before_dir) / path.name
            if before_path.exists():
                before = {
                    i["indicio"]: i["motivo"]
                    for i in json.loads(before_path.read_text("utf-8"))["indicios"]
                }
                changed = str(
                    sum(
                        1
                        for i in data["indicios"]
                        if i["indicio"] in before and before[i["indicio"]] != i["motivo"]
                    )
                )
        print(
            f"{path.stem} | {len(routes)} | {kinds['ramal']} | {kinds['parte']} | {data['resumen']['tramos_en_ejes_secundarios']} | {changed}"
        )
        assert data["resumen"]["vias_con_ejes_secundarios"] == len(routes)
        assert data["resumen"]["ejes_secundarios"] == sum(kinds.values())
        assert all(
            i["detalle"] not in ("ramificado", "partes_no_encadenables") for i in data["indicios"]
        )
    print(f"tiempo: {elapsed:.0f} s")
    assert "ejes secundarios (#904)" in out


# --- CA11 ----------------------------------------------------------------------------------


def _withdrawal_entry() -> st.IndicioStretches:
    """Un indicio con un tramo del principal (0–1000) y otro del ramal (0–300), con trozos:
    0 en el principal, 1 en el ramal (100–200) y 2 en el ramal (0–300)."""
    record = "b" * 16
    main_stretch = st.IndicioStretch(
        st.stretch_id(record, ROUTE, 0.0, 1000.0),
        0.0,
        1000.0,
        1000.0,
        False,
        INE,
        (INE,),
        ((X, Y), (X + 1000.0, Y)),
    )
    branch = st.IndicioStretch(
        st.stretch_id(record, f"{ROUTE}~1", 0.0, 300.0),
        0.0,
        300.0,
        300.0,
        False,
        INE,
        (INE,),
        ((X + 500.0, Y), (X + 500.0, Y + 300.0)),
        axis=1,
    )
    pieces = (
        st.PieceMapping(
            0, 1000.0, main_stretch.stretch_id, (), None, (KmInterval(0, 0.0, 1000.0),)
        ),
        st.PieceMapping(1, 100.0, branch.stretch_id, (), None, (KmInterval(1, 100.0, 200.0),)),
        st.PieceMapping(2, 300.0, branch.stretch_id, (), None, (KmInterval(1, 0.0, 300.0),)),
    )
    return st.IndicioStretches(
        record, "SOLAPE", "ign_red_transporte", ROUTE, None, None, (main_stretch, branch), pieces
    )


def _piece(k: int, length: float, reason: Any = None) -> pw.PieceWithdrawal:
    return pw.PieceWithdrawal(k, length, reason, False, False)


def test_ca11_retirada_y_cruce_en_un_ramal_solo_recortan_el_ramal() -> None:
    """CA11. Un trozo retirado por #416 y un cruce de #706 en un ramal recortan solo los tramos de ese ramal, nunca los del principal en los mismos km (`piece_withdrawal`, `withdrawn_pieces`, `infrastructure_crossing`)."""
    entry = _withdrawal_entry()
    main_stretch, branch = entry.stretches
    # #416: el trozo 1 (km 100–200 del ramal) se retira; el principal pasa por esos km y sigue
    # intacto (el mismo objeto).
    retired = pw.IndicioWithdrawal(
        entry.record_id, (_piece(0, 1000.0), _piece(1, 100.0, "suelo_urbano"), _piece(2, 300.0))
    )
    remaining = pw.remaining_stretches(entry, retired)
    assert remaining[0].stretch is main_stretch and remaining[0].original is None
    assert [(r.stretch.axis, r.stretch.km_start, r.stretch.km_end) for r in remaining] == [
        (0, 0.0, 1000.0),
        (1, 0.0, 100.0),
        (1, 200.0, 300.0),
    ]
    assert remaining[1].stretch.stretch_id == st.stretch_id(
        entry.record_id, f"{ROUTE}~1", 0.0, 100.0
    )
    assert remaining[1].original is branch
    assert remaining[1].stretch.line == ((X + 500.0, Y), (X + 500.0, Y + 100.0))

    # #706: un cruce de 50 m en el ramal (km 50–100 del trozo 2, que va por el ramal).
    zone = MultiLineGeometry(
        (
            ((X, Y + 1.0), (X + 1000.0, Y + 1.0)),
            ((X + 501.0, Y + 100.0), (X + 501.0, Y + 200.0)),
            ((X + 501.0, Y), (X + 501.0, Y + 300.0)),
        ),
        25830,
    )
    km = pw.crossing_km_intervals(entry, 2, zone.lines[2], ((50.0, 100.0),))
    assert km == (KmInterval(1, 50.0, 100.0),)
    crossing = pw.InfrastructureCrossing(2, ((50.0, 100.0),), 50.0, km)
    crossed = pw.IndicioWithdrawal(
        entry.record_id, (_piece(0, 1000.0), _piece(1, 100.0), _piece(2, 300.0)), (crossing,)
    )
    after = pw.remaining_stretches(entry, crossed)
    assert after[0].stretch is main_stretch
    assert [(r.stretch.axis, r.stretch.km_start, r.stretch.km_end) for r in after] == [
        (0, 0.0, 1000.0),
        (1, 0.0, 50.0),
        (1, 100.0, 300.0),
    ]
    notes = pw.withdrawal_notes({entry.record_id: crossed}, {entry.record_id: entry}, _sources())
    assert notes.infrastructure_crossings == 1 and notes.infrastructure_metres == 50

    # Los ficheros internos de revisión llevan la clave del eje: `vp-…~1`, nunca la vía sola.
    [piece_record] = withdrawn_piece_records(
        {entry.record_id: entry}, {entry.record_id: retired}, {entry.record_id: zone}
    )
    assert (piece_record.via, piece_record.km) == (f"{ROUTE}~1", ((100.0, 200.0),))
    [crossing_record] = crossing_records(
        [(entry.record_id, "0123456789abcdef-1")],
        {entry.record_id: entry},
        {entry.record_id: crossed},
        {entry.record_id: zone},
    )
    assert (crossing_record.route_id, crossing_record.km) == (f"{ROUTE}~1", ((50.0, 100.0),))
    assert crossing_record.point == (X + 500.0, Y + 75.0)  # sobre el ramal, no sobre el principal


def _sources() -> pw.WithdrawalSources:
    return pw.WithdrawalSources("zona_edificada@1", "planeamiento@1", (), None, None, None)
