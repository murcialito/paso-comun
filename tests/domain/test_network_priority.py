"""Dominio de la prioridad de red (historia #212, ADR 0064). Todo sintético."""

import dataclasses

import pytest

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.network_priority import (
    CLOSING_SENTENCE,
    NETWORK_PRIORITY_METHOD,
    NETWORK_PRIORITY_WEIGHTS,
    AppliedWeight,
    IsolatedPart,
    MunicipalNetworkPriorityReport,
    NetworkLayerSummary,
    NetworkPriority,
    NetworkTrailRef,
    build_network_graph,
    describe_priority,
    is_network_trail,
    network_priority,
    no_data_priority,
)
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.trail import Trail
from tests import network_priority_support as s
from tests.trail_factories import make_provenance, make_trail


def _compute(trails: list[Trail], candidate: CutCandidate) -> NetworkPriority:
    return network_priority(build_network_graph(trails, s.boundary()), candidate)


# --- Lista blanca de campos (ADR 0064, como ADR 0039 §5) ------------------------


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        (NetworkTrailRef, ["source", "trail_id"]),
        (IsolatedPart, ["length_m", "has_exit", "dead_end", "trails", "nodes"]),
        (AppliedWeight, ["key", "weight", "count"]),
        (
            NetworkPriority,
            [
                "candidate_id",
                "municipality_code",
                "method",
                "status",
                "outcome",
                "score",
                "weights",
                "main_part_length_m",
                "isolated_parts",
                "discarded_parts",
                "evidence",
                "reason",
            ],
        ),
        (NetworkLayerSummary, ["source", "trail_count", "provenance"]),
        (
            MunicipalNetworkPriorityReport,
            [
                "municipality_code",
                "method",
                "candidates_method",
                "status",
                "reason",
                "layers",
                "boundary_provenance",
                "priorities",
            ],
        ),
    ],
)
def test_campos_fijos_sin_titularidad(cls: type, expected: list[str]) -> None:
    names = [f.name for f in dataclasses.fields(cls)]
    assert names == expected
    forbidden = ("titular", "propietari", "owner", "parcel", "referencia", "cadastr")
    assert not [n for n in names if any(w in n for w in forbidden)]


def test_metodo_y_pesos() -> None:
    assert NETWORK_PRIORITY_METHOD.identifier == "prioridad_red"
    assert NETWORK_PRIORITY_METHOD.version == 1
    assert dict(NETWORK_PRIORITY_WEIGHTS) == {"une_partes": 2, "fondo_de_saco": 1}


# --- Algoritmo --------------------------------------------------------------------


def test_trozo_corto_se_descarta_y_se_cuenta() -> None:
    """Un camino de 20 m que solo toca el bloqueo forma un trozo < 25 m: se descarta."""
    short = s.ign("S", (0.0, 15.0), (0.0, 35.0))
    priority = _compute([*s.e1_trails(), short], s.candidate(s.vp1_stretch()))
    assert priority.discarded_parts == 1
    assert priority.outcome == "une_partes"
    assert priority.score == 2
    assert all("S" not in [t.trail_id for t in p.trails] for p in priority.isolated_parts)


def test_sin_conexion_si_el_tramo_no_toca_la_red() -> None:
    far = s.ign("Z", (-1000.0, -900.0), (1000.0, -900.0))
    priority = _compute([far], s.e5_candidate())
    assert priority.outcome == "sin_conexion"
    assert priority.score == 0
    assert priority.isolated_parts == () and priority.weights == ()
    assert "no toca ningún otro trazado público" in describe_priority(priority)


def test_red_vacia_es_sin_conexion() -> None:
    graph = build_network_graph([], s.boundary())
    assert len(graph) == 0
    assert network_priority(graph, s.e5_candidate()).outcome == "sin_conexion"


def test_franja_multiparte_cuenta_todas_sus_partes() -> None:
    """Lección 0001: una vía pecuaria de dos anillos; el segundo anillo forma parte del
    trozo del lado este (200 + 220 + 500 + 60 = 980 m)."""
    two_rings = Geometry(
        rings=(
            ((-100.0, -10.0), (100.0, -10.0), (100.0, 10.0), (-100.0, 10.0), (-100.0, -10.0)),
            ((300.0, -10.0), (500.0, -10.0), (500.0, 10.0), (300.0, 10.0), (300.0, -10.0)),
        ),
        srid=25830,
    )
    trails = [
        make_trail("VP-1", s.VIA, two_rings),
        s.w_road(),
        s.ign("E1", (100.0, 0.0), (300.0, 0.0)),
        s.ign("E2", (500.0, 0.0), (1000.0, 0.0)),
    ]
    priority = _compute(trails, s.candidate(s.vp1_stretch()))
    assert priority.outcome == "une_partes"
    assert priority.main_part_length_m == 980.0
    assert [p.length_m for p in priority.isolated_parts] == [960.0]
    assert priority.score == 2


def test_trazado_sin_partes_y_anejos_quedan_fuera() -> None:
    """Lección 0006: `rings=()` no rompe el grafo; los anejos no forman red."""
    empty = make_trail("VP-9", s.VIA, Geometry(rings=(), srid=25830))
    annex = make_trail("VP-8", s.VIA, s.strip_shape(-30, 20, 30, 60), role="anejo")
    assert not is_network_trail(empty)
    assert not is_network_trail(annex)
    graph = build_network_graph([*s.e1_trails(), empty, annex], s.boundary())
    assert graph.trail_count(s.VIA) == 1
    assert graph.trail_count(s.IGN) == 2
    plain = _compute(s.e1_trails(), s.candidate(s.vp1_stretch()))
    assert network_priority(graph, s.candidate(s.vp1_stretch())) == plain


def test_errores_de_entrada() -> None:
    catastro = make_trail("VT-1", s.CATASTRO, s.line_shape((0.0, 0.0), (10.0, 0.0)))
    with pytest.raises(ValueError, match="fuera de la red"):
        build_network_graph([catastro], s.boundary())
    with pytest.raises(ValueError, match="otro municipio"):
        build_network_graph(s.with_code(s.e1_trails(), "28013"), s.boundary())
    no_rings = dataclasses.replace(s.boundary(), geometry=Geometry(rings=(), srid=25830))
    with pytest.raises(ValueError, match="segmento"):
        build_network_graph(s.e1_trails(), no_rings)
    other_crs = dataclasses.replace(
        s.boundary(), geometry=Geometry(rings=s.boundary().geometry.rings, srid=4326)
    )
    with pytest.raises(ValueError, match="25830"):
        build_network_graph(s.e1_trails(), other_crs)
    graph = build_network_graph(s.e1_trails(), s.boundary())
    with pytest.raises(ValueError, match="otro municipio"):
        network_priority(graph, s.candidate(s.vp1_stretch(), code="28013"))


def test_el_grafo_no_cambia_entre_candidatos() -> None:
    graph = build_network_graph(s.e1_trails(), s.boundary())
    size = len(graph)
    first = network_priority(graph, s.candidate(s.vp1_stretch()))
    network_priority(graph, s.e5_candidate())
    assert len(graph) == size
    assert network_priority(graph, s.candidate(s.vp1_stretch())) == first


# --- Invariantes de las entidades --------------------------------------------------


def _part(**changes: object) -> IsolatedPart:
    base: dict[str, object] = {
        "length_m": 100.0,
        "has_exit": False,
        "dead_end": True,
        "trails": (NetworkTrailRef("ign_red_transporte", "E"),),
        "nodes": ((1.0, 2.0),),
    }
    base.update(changes)
    return IsolatedPart(**base)  # type: ignore[arg-type]


def _evidence() -> tuple[Measurement, ...]:
    return tuple(
        Measurement(name, 0.0, "m")
        for name in (
            "distancia_bloqueo_m",
            "pieza_m",
            "parte_minima_m",
            "longitud_tramo_m",
            "longitud_aislada_m",
        )
    )


def _priority(**changes: object) -> NetworkPriority:
    base: dict[str, object] = {
        "candidate_id": "0123456789abcdef",
        "municipality_code": "28043",
        "method": NETWORK_PRIORITY_METHOD,
        "status": "calculada",
        "outcome": "une_partes",
        "score": 3,
        "weights": (AppliedWeight("une_partes", 2, 1), AppliedWeight("fondo_de_saco", 1, 1)),
        "main_part_length_m": 500.0,
        "isolated_parts": (_part(),),
        "discarded_parts": 0,
        "evidence": _evidence(),
        "reason": None,
    }
    base.update(changes)
    return NetworkPriority(**base)  # type: ignore[arg-type]


def test_entidades_validas_de_referencia() -> None:
    assert _priority().score == 3
    assert _part().dead_end


@pytest.mark.parametrize(
    "changes",
    [
        {"score": -1},
        {"score": 2},  # no es la suma de los pesos
        {"score": None},
        {"reason": "motivo"},
        {"isolated_parts": ()},
        {"main_part_length_m": None},
        {"weights": (AppliedWeight("une_partes", 2, 1),), "score": 2},  # falta el fondo de saco
        {"weights": (AppliedWeight("fondo_de_saco", 1, 1), AppliedWeight("une_partes", 2, 1))},
        {"weights": (AppliedWeight("une_partes", 5, 1), AppliedWeight("fondo_de_saco", 1, 1))},
        {"evidence": ()},
        {"discarded_parts": -1},
        {"outcome": "alternativa"},
        {"outcome": "sin_conexion", "score": 0, "weights": (), "isolated_parts": ()},
        {"status": "sin_datos"},
        {"status": "otro"},
    ],
)
def test_prioridad_incoherente_se_rechaza(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _priority(**changes)


def test_alternativa_y_sin_conexion_validas() -> None:
    for outcome in ("alternativa", "sin_conexion"):
        priority = _priority(
            outcome=outcome, score=0, weights=(), main_part_length_m=None, isolated_parts=()
        )
        assert priority.score == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"dead_end": False},
        {"trails": ()},
        {"length_m": -1.0},
        {
            "trails": (
                NetworkTrailRef("via_pecuaria_oficial", "VP"),
                NetworkTrailRef("ign_red_transporte", "E"),
            )
        },
        {"nodes": ((3.0, 0.0), (1.0, 0.0))},
    ],
)
def test_trozo_incoherente_se_rechaza(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _part(**changes)


def test_referencia_de_red_solo_con_fuentes_de_red() -> None:
    for source in ("catastro_vt", "planimetria_historica", "mtn50_historico"):
        with pytest.raises(ValueError):
            NetworkTrailRef(source, "x")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        NetworkTrailRef("ign_red_transporte", " ")
    with pytest.raises(ValueError):
        AppliedWeight("une_partes", 2, 0)


def test_sin_datos_nunca_es_cero() -> None:
    priority = no_data_priority(s.e5_candidate(), "sin capa de camino actual: x")
    assert priority.status == "sin_datos"
    assert priority.score is None and priority.outcome is None
    with pytest.raises(ValueError):
        no_data_priority(s.e5_candidate(), " ")
    with pytest.raises(ValueError):
        dataclasses.replace(priority, score=0)


def test_informe_incoherente_se_rechaza() -> None:
    layer = NetworkLayerSummary("ign_red_transporte", 1, make_provenance(s.IGN))
    via = NetworkLayerSummary("via_pecuaria_oficial", 1, make_provenance(s.VIA))
    base = MunicipalNetworkPriorityReport(
        municipality_code="28043",
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=NETWORK_PRIORITY_METHOD,
        status="calculada",
        reason=None,
        layers=(layer, via),
        boundary_provenance=s.BOUNDARY_PROVENANCE,
        priorities=(_priority(),),
    )
    for changes in (
        {"layers": (layer,)},
        {"layers": (via, layer)},
        {"boundary_provenance": None},
        {"reason": "x"},
        {"status": "sin_datos"},  # con motivo vacío y una prioridad calculada
        {"status": "sin_datos", "reason": "x"},  # con una prioridad calculada
        {"priorities": (_priority(), _priority())},
        {"priorities": (_priority(municipality_code="28013"),)},
    ):
        with pytest.raises(ValueError):
            dataclasses.replace(base, **changes)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        NetworkLayerSummary("catastro_vt", 1, make_provenance(s.CATASTRO))


# --- Descripción -----------------------------------------------------------------


def test_descripciones_sin_palabras_vetadas_y_con_cierre() -> None:
    priorities = [
        _compute(s.e1_trails(), s.candidate(s.vp1_stretch())),
        _compute(s.e2_trails(), s.candidate(s.vp1_stretch())),
        _compute(s.e3_trails(), s.candidate(s.vp1_stretch())),
        _compute([], s.e5_candidate()),
        no_data_priority(s.e5_candidate(), "sin límite municipal: x"),
    ]
    texts = [describe_priority(p) for p in priorities]
    for text in texts:
        assert text.endswith(CLOSING_SENTENCE)
        assert banned_words_in(text) == ()
    assert texts[0].startswith(
        "Si el tramo no se pudiera usar, 1 parte(s) de la red pública (960 m)"
    )
    assert "0 sin otra salida" in texts[0]
    assert "1 sin otra salida" in texts[1]
    assert texts[4].startswith("Prioridad de red sin datos: sin límite municipal: x.")
