"""Regla `tramo_contenido@1` (historia #1024, ADR 0170): pares, umbrales y ambigüedad."""

import pytest

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_containment import contained_pairs, contrast_counterparts
from tests.indicio_containment_support import metric_line, reviewable, tramo_id


def _pairs(built: list, shapes: list) -> tuple[tuple[str, str], ...]:  # type: ignore[type-arg]
    result = contained_pairs("28043", built, shapes)
    return tuple((p.long_id, p.short_id) for p in result.pairs)


def test_el_corto_dentro_del_largo_da_el_par_con_sus_medidas() -> None:
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    result = contained_pairs("28043", items, [metric_line(0, 400), metric_line(50, 350, x=3.0)])
    assert [(p.long_id, p.short_id) for p in result.pairs] == [(tramo_id(1), tramo_id(2))]
    pair = result.pairs[0]
    assert pair.fraction == 1.0
    assert pair.long_m == pytest.approx(400) and pair.short_m == pytest.approx(300)
    assert result.ambiguous == 0


def test_el_largo_es_el_de_mayor_longitud_aunque_vaya_despues_en_el_indice() -> None:
    items = [reviewable(1), reviewable(2, counterparts=("IGN",))]
    result = contained_pairs("28043", items, [metric_line(50, 350), metric_line(0, 400)])
    assert [(p.long_id, p.short_id) for p in result.pairs] == [(tramo_id(2), tramo_id(1))]


def test_con_la_misma_longitud_gana_el_primero_del_indice() -> None:
    items = [reviewable(1), reviewable(2, counterparts=("IGN",))]
    result = contained_pairs("28043", items, [metric_line(0, 200), metric_line(0, 200, x=2.0)])
    assert [(p.long_id, p.short_id) for p in result.pairs] == [(tramo_id(1), tramo_id(2))]


@pytest.mark.parametrize(
    ("motivo", "first", "second"),
    [
        ("otra vía", {}, {"via": "vp-0000002", "counterparts": ("IGN",)}),
        ("vía nula", {"via": None}, {"via": None, "counterparts": ("IGN",)}),
        ("misma contraparte", {}, {"counterparts": ("Catastro",)}),
        (
            "una unión con las dos",
            {"counterparts": ("Catastro", "IGN")},
            {"counterparts": ("IGN",)},
        ),
        ("sin contraparte", {"counterparts": ()}, {"counterparts": ("IGN",)}),
        ("un polígono", {}, {"counterparts": ("IGN",), "polygons": True}),
    ],
)
def test_no_se_agrupa_si_falla_una_condicion_de_identidad(
    motivo: str, first: dict[str, object], second: dict[str, object]
) -> None:
    items = [reviewable(1, **first), reviewable(2, **second)]  # type: ignore[arg-type]
    shapes: list[MultiLineGeometry | None] = [metric_line(0, 400), metric_line(50, 350)]
    assert _pairs(items, shapes) == (), motivo


def test_una_geometria_sin_linea_no_se_agrupa() -> None:
    items = [reviewable(1), reviewable(2, counterparts=("IGN",))]
    assert _pairs(items, [metric_line(0, 400), None]) == ()


@pytest.mark.parametrize(
    ("short", "agrupa"),
    [
        ((100.0, 150.0), False),  # 50 m exactos pero 12,5 % del largo
        ((0.0, 49.0), False),  # 49 m
        ((0.0, 50.0), True),  # 50 m y 50 % de un largo de 100 m (más abajo)
    ],
)
def test_umbral_de_longitud_del_corto(short: tuple[float, float], agrupa: bool) -> None:
    long_end = 100.0 if short == (0.0, 50.0) else 400.0
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    shapes: list[MultiLineGeometry | None] = [metric_line(0, long_end), metric_line(*short, x=1.0)]
    assert bool(_pairs(items, shapes)) is agrupa


def test_49_m_no_agrupa_aunque_sea_mas_del_50_por_ciento() -> None:
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    assert _pairs(items, [metric_line(0, 90), metric_line(0, 49, x=1.0)]) == ()


def test_49_por_ciento_del_largo_no_agrupa_y_50_si() -> None:
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    assert _pairs(items, [metric_line(0, 200), metric_line(0, 98, x=1.0)]) == ()
    assert _pairs(items, [metric_line(0, 200), metric_line(0, 100, x=1.0)]) != ()


def test_el_89_por_ciento_a_menos_de_10_m_no_agrupa_y_el_90_si() -> None:
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    long_line = metric_line(0, 400)

    # El corto mide 200 m: los últimos 22 m (11 %) se salen a 30 m; 18 m (9 %) a 30 m.
    def short(outside: float) -> MultiLineGeometry:
        return MultiLineGeometry(
            lines=(((0.0, 0.0), (0.0, 200.0 - outside)), ((30.0, 200.0 - outside), (30.0, 200.0))),
            srid=25830,
        )

    assert _pairs(items, [long_line, short(22.0)]) == ()
    assert _pairs(items, [long_line, short(18.0)]) != ()


def test_a_mas_de_10_m_no_cuenta_y_a_10_o_menos_si() -> None:
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    assert _pairs(items, [metric_line(0, 400), metric_line(50, 350, x=11.0)]) == ()
    assert _pairs(items, [metric_line(0, 400), metric_line(50, 350, x=9.5)]) != ()


def test_un_tramo_en_dos_pares_invalida_ambos_y_se_cuenta() -> None:
    items = [
        reviewable(1, counterparts=("IGN",)),
        reviewable(2, counterparts=("Catastro",)),
        reviewable(3, counterparts=("Otra",)),
    ]
    shapes: list[MultiLineGeometry | None] = [
        metric_line(0, 400),
        metric_line(50, 350, x=2.0),
        metric_line(60, 340, x=4.0),
    ]
    result = contained_pairs("28043", items, shapes)
    assert result.pairs == ()
    assert result.ambiguous == 3


def test_los_pares_salen_en_el_orden_del_indice_del_largo() -> None:
    items = [
        reviewable(1, via="vp-0000009"),
        reviewable(2, via="vp-0000009", counterparts=("IGN",)),
        reviewable(3),
        reviewable(4, counterparts=("IGN",)),
    ]
    shapes: list[MultiLineGeometry | None] = [
        metric_line(100, 350, x=1000.0),
        metric_line(0, 400, x=1000.0),
        metric_line(0, 400),
        metric_line(50, 350, x=3.0),
    ]
    result = contained_pairs("28043", items, shapes)
    assert [p.long_id for p in result.pairs] == [tramo_id(2), tramo_id(3)]


def test_contrapartes_son_el_origen_de_la_evidencia_con_papel_de_contraparte() -> None:
    assert contrast_counterparts(reviewable(1, counterparts=("IGN", "Catastro"))) == {
        "IGN",
        "Catastro",
    }
    assert contrast_counterparts(reviewable(1, counterparts=())) == frozenset()


def test_una_geometria_por_tramo() -> None:
    with pytest.raises(ValueError):
        contained_pairs("28043", [reviewable(1)], [])
