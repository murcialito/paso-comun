"""Tests del dominio de planeamiento por trozo (historia #415)."""

from datetime import date

import pytest

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import (
    PlanningCategory,
    UnknownPlanningClassificationError,
)
from parcel_intel.domain.planning_stretch import (
    CATEGORY_ORDER,
    MunicipalPlanningStretchReport,
    PlanningContextCategory,
    PlanningCoverInconsistentError,
    PlanningLayerPolygon,
    PlanningLayerSnapshot,
    PlanningZone,
    StretchPlanning,
    is_infrastructure_polygon,
    planning_context_category,
    planning_zones,
    stretch_planning,
    stretch_planning_unavailable,
    zone_cover_order,
)
from parcel_intel.domain.provenance import Provenance

C = PlanningContextCategory
RID = "0123456789abcdef"
PROV = Provenance("idem", "https://example.invalid", date(2026, 12, 2))


def square(x: float, side: float) -> tuple[PolygonPart, ...]:
    return (PolygonPart(((x, 0.0), (x + side, 0.0), (x + side, side), (x, side), (x, 0.0))),)


def test_orden_de_categorias() -> None:
    assert [c.value for c in CATEGORY_ORDER] == [
        "parcelacion_catalogada",
        "suelo_urbano",
        "suelo_urbanizable_sectorizado",
        "suelo_urbanizable_sin_precisar",
        "suelo_urbanizable_no_sectorizado",
        "no_urbanizable",
        "sin_clasificar",
    ]


@pytest.mark.parametrize(
    ("general", "detail", "expected"),
    [
        (
            "Urbanizable No Programado",
            "Urbanizable No Programado",
            C.SUELO_URBANIZABLE_NO_SECTORIZADO,
        ),
        ("Urbanizable Programado", "Suelo Urbanizable", C.SUELO_URBANIZABLE_SECTORIZADO),
        ("Suelo Urbanizable", "Urbanizable No Programado", C.SUELO_URBANIZABLE_NO_SECTORIZADO),
        ("Urbanizable No Programado", "Programado", C.SUELO_URBANIZABLE_SIN_PRECISAR),
        ("URBANIZABLE  PROGRAMADO", "   ", C.SUELO_URBANIZABLE_SECTORIZADO),
        ("Urbanizable", "", C.SUELO_URBANIZABLE_SIN_PRECISAR),
    ],
)
def test_sectorizacion_de_general_y_detalle(general: str, detail: str, expected: C) -> None:
    assert planning_context_category(PlanningCategory.URBANIZABLE, general, detail) is expected


def test_detalle_fuera_de_la_tabla_falla_sin_repetir_el_valor() -> None:
    with pytest.raises(UnknownPlanningClassificationError) as raised:
        planning_context_category(PlanningCategory.URBANIZABLE, "Urbanizable Programado", "Zzz")
    assert "Zzz" not in str(raised.value)


def test_menor_area_primero_y_empate_por_id() -> None:
    zones = [
        PlanningZone("b", C.NO_URBANIZABLE, square(0, 10)),
        PlanningZone("c", C.SUELO_URBANO, square(0, 5)),
        PlanningZone("a", C.NO_URBANIZABLE, square(100, 10)),
    ]
    assert [z.record_id for z in zone_cover_order(zones)] == ["c", "a", "b"]
    assert [z.record_id for z in zone_cover_order(list(reversed(zones)))] == ["c", "a", "b"]


def test_planning_zones_clasifica_y_ordena() -> None:
    polygons = [
        PlanningLayerPolygon(
            "x", PlanningCategory.NO_URBANIZABLE, "Suelo No Urbanizable", "", square(0, 10)
        ),
        PlanningLayerPolygon("y", PlanningCategory.URBANO, "Suelo Urbano", "", square(0, 2)),
    ]
    zones = planning_zones(polygons)
    assert [(z.record_id, z.category) for z in zones] == [
        ("y", C.SUELO_URBANO),
        ("x", C.NO_URBANIZABLE),
    ]


def test_resto_sin_clasificar_y_predominante() -> None:
    result = stretch_planning(RID, 0, 10.0, {C.SUELO_URBANO: 3.0, C.NO_URBANIZABLE: 4.0})
    assert result.metres_of(C.SIN_CLASIFICAR) == pytest.approx(3.0)
    assert result.predominant is C.NO_URBANIZABLE
    assert [c for c, _ in result.metres or ()] == list(CATEGORY_ORDER)


def test_empate_exacto_por_orden_de_categorias() -> None:
    result = stretch_planning(RID, 0, 10.0, {C.NO_URBANIZABLE: 5.0, C.SUELO_URBANO: 5.0})
    assert result.predominant is C.SUELO_URBANO
    rest = stretch_planning(RID, 0, 10.0, {C.NO_URBANIZABLE: 5.0})
    assert rest.predominant is C.NO_URBANIZABLE  # empata con sin_clasificar, que va al final


def test_exceso_mayor_que_el_limite_falla() -> None:
    with pytest.raises(PlanningCoverInconsistentError):
        stretch_planning(RID, 0, 10.0, {C.SUELO_URBANO: 6.0, C.NO_URBANIZABLE: 4.02})


def test_longitud_cero() -> None:
    result = stretch_planning(RID, 0, 0.0, {})
    assert result.predominant is C.SIN_CLASIFICAR
    assert all(m == 0.0 for _, m in result.metres or ())


def test_sin_clasificar_no_se_mide() -> None:
    with pytest.raises(ValueError, match="resto"):
        stretch_planning(RID, 0, 10.0, {C.SIN_CLASIFICAR: 1.0})


def test_sin_datos_exige_motivo_y_no_lleva_metros() -> None:
    item = stretch_planning_unavailable(RID, 2, 5.0, "sin capa")
    assert (item.status, item.metres, item.predominant, item.reason) == (
        "sin_datos",
        None,
        None,
        "sin capa",
    )
    with pytest.raises(ValueError):
        stretch_planning_unavailable(RID, 0, 5.0, " ")
    with pytest.raises(ValueError):
        item.metres_of(C.SUELO_URBANO)


def test_validaciones_del_trozo() -> None:
    with pytest.raises(ValueError):
        StretchPlanning("NO-HEX", 0, 1.0, "sin_datos", None, None, "x")
    with pytest.raises(ValueError):
        StretchPlanning(RID, -1, 1.0, "sin_datos", None, None, "x")
    with pytest.raises(ValueError):
        StretchPlanning(RID, 0, 1.0, "calculado", ((C.SUELO_URBANO, 1.0),), C.SUELO_URBANO, None)


def test_instantanea_y_informe_validan() -> None:
    polygon = PlanningLayerPolygon("x", PlanningCategory.URBANO, "Suelo Urbano", "", square(0, 1))
    with pytest.raises(ValueError, match="repetidos"):
        PlanningLayerSnapshot("28043", (polygon, polygon), PROV, "0" * 64)
    with pytest.raises(ValueError):
        PlanningLayerPolygon("x", PlanningCategory.URBANO, "Suelo Urbano", "", ())
    with pytest.raises(ValueError):
        MunicipalPlanningStretchReport("28043", "m", "c", 0, "disponible", None, 0, None, None, ())
    with pytest.raises(ValueError):
        MunicipalPlanningStretchReport("28043", "m", "c", 0, "sin_datos", None, 0, None, None, ())


# --- Suelo de infraestructuras (#706). ------------------------------------------------------


def _polygon(category: PlanningCategory, general: str, detail: str) -> PlanningLayerPolygon:
    return PlanningLayerPolygon("p", category, general, detail, square(0.0, 10.0))


def test_lista_cerrada_de_infraestructuras() -> None:
    nu = PlanningCategory.NO_URBANIZABLE
    general = "Suelo No Urbanizable Protegido"
    assert is_infrastructure_polygon(
        _polygon(nu, general, "Suelo No Urbanizable Protegido. Infraestructuras")
    )
    assert is_infrastructure_polygon(
        _polygon(nu, general, "suelo  no urbanizable protegido. INFRAESTRUCTURAS (aplazado)")
    )
    assert not is_infrastructure_polygon(
        _polygon(nu, general, "Sistema General de Infraestructura E.D.A.R")
    )
    assert not is_infrastructure_polygon(_polygon(nu, general, "Infraestructuras viarias"))
    assert not is_infrastructure_polygon(
        _polygon(nu, "Suelo No Urbanizable Protegido. Infraestructuras", "")
    )
    assert not is_infrastructure_polygon(
        _polygon(
            PlanningCategory.URBANO,
            "Suelo Urbano",
            "Suelo No Urbanizable Protegido. Infraestructuras",
        )
    )
    zones = planning_zones(
        [_polygon(nu, general, "Suelo No Urbanizable Protegido. Infraestructuras")]
    )
    assert zones[0].infrastructure and zones[0].category is C.NO_URBANIZABLE


def test_intervalos_normalizados() -> None:
    item = stretch_planning(
        RID,
        0,
        100.0,
        {C.NO_URBANIZABLE: 100.0},
        [(50.0, 60.004), (-1e-9, 10.0), (60.01, 70.0), (80.0, 80.0), (95.0, 120.0)],
    )
    assert item.infrastructure == ((0.0, 10.0), (50.0, 70.0), (95.0, 100.0))


def test_infraestructura_acotada_por_el_no_urbanizable() -> None:
    with pytest.raises(PlanningCoverInconsistentError):
        stretch_planning(RID, 0, 100.0, {C.NO_URBANIZABLE: 10.0}, [(0.0, 20.0)])
    ok = stretch_planning(RID, 0, 100.0, {C.NO_URBANIZABLE: 10.0}, [(0.0, 10.04)])
    assert ok.infrastructure == ((0.0, 10.04),)
    with pytest.raises(ValueError):
        StretchPlanning(RID, 0, 5.0, "sin_datos", None, None, "motivo", ((0.0, 1.0),))
    with pytest.raises(ValueError):
        StretchPlanning(
            RID,
            0,
            5.0,
            "calculado",
            tuple((c, 5.0 if c is C.NO_URBANIZABLE else 0.0) for c in CATEGORY_ORDER),
            C.NO_URBANIZABLE,
            None,
            ((2.0, 3.0), (1.0, 1.5)),
        )
