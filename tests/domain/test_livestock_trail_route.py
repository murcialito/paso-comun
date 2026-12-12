"""Unión de vías pecuarias por CD_VP (historia #404). Datos sintéticos etiquetados."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain.geometry import Geometry, polygon_area
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_LICENSE, LivestockTrail
from parcel_intel.domain.livestock_trail_route import (
    ROUTE_ID_RE,
    RouteBuildError,
    build_routes,
    is_sliver,
    mean_width_m,
    route_id,
)
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    DuplicateLivestockTrailPieceIdError,
    MunicipalLivestockTrailLayer,
    livestock_trail_piece_ids,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance, Redistribution

PROVENANCE = Provenance(
    source="idem",
    url="https://idem.example/wfs?bbox=1",
    retrieved_at=date(2026, 11, 26),
    license=LIVESTOCK_TRAIL_LICENSE,
    redistribution=Redistribution.PUBLIC,
)
BOUNDARY_PROVENANCE = Provenance(
    source="ign", url="https://ign.example", retrieved_at=date(2026, 11, 26)
)


def rect(x: float, y: float, w: float, h: float) -> Geometry:
    return Geometry(rings=(((x, y), (x + w, y), (x + w, y + h), (x, y + h)),), srid=25830)


def piece(
    code: str,
    geometry: Geometry,
    name: str = "Vereda Sintética",
    share: float = 0.5,
    **source_changes: object,
) -> ClippedLivestockTrail:
    source = LivestockTrail(
        trail_type="Vereda",
        name=name,
        municipality_code="00000",
        municipality_name="x",
        trail_code=code,
        length_m=1234.5,
        area_m2=999.0,
        geometry=geometry,
        provenance=PROVENANCE,
    )
    source = replace(source, **source_changes)  # type: ignore[arg-type]
    return ClippedLivestockTrail(
        source=source, geometry=geometry, area_m2=polygon_area(geometry), share_of_source=share
    )


def layer(ine: str, *pieces: ClippedLivestockTrail) -> MunicipalLivestockTrailLayer:
    boundary = MunicipalBoundary(
        ine_code=ine, name=f"M{ine}", geometry=rect(0, 0, 1, 1), provenance=BOUNDARY_PROVENANCE
    )
    return MunicipalLivestockTrailLayer(municipality=boundary, trails=tuple(pieces))


WIDE = rect(0, 0, 100, 10)
SLIVER = rect(0, 0, 100, 0.2)


def test_route_id_cambia_la_coma_por_guion() -> None:
    assert route_id("2805203,2") == "vp-2805203-2"
    assert route_id("280430C") == "vp-280430C"
    assert ROUTE_ID_RE.fullmatch(route_id("2805203,12"))


@pytest.mark.parametrize("code", ["280520", "2805203,0", "2805203-1", "2805203,", "28052o3"])
def test_route_id_rechaza_codigos_sin_la_forma(code: str) -> None:
    with pytest.raises(RouteBuildError) as info:
        route_id(code)
    assert code not in str(info.value)


def test_anchura_media_y_umbral_estricto() -> None:
    square = rect(0, 0, 2, 2)
    assert mean_width_m(square) == 1.0
    assert not is_sliver(square)
    assert is_sliver(rect(0, 0, 1.99, 1.99))
    assert mean_width_m(Geometry(rings=(), srid=25830)) == 0.0
    assert is_sliver(Geometry(rings=(), srid=25830))


def test_anchura_media_de_varias_partes_suma_area_y_perimetro() -> None:
    two = Geometry(rings=(rect(0, 0, 2, 2).rings[0], rect(10, 0, 4, 4).rings[0]), srid=25830)
    assert mean_width_m(two) == pytest.approx(2 * (4 + 16) / (8 + 16))
    # Por separado, una sería astilla y la otra no; juntas se miden como una pieza.
    many_slivers = Geometry(
        rings=tuple(rect(i * 10, 0, 50, 0.1).rings[0] for i in range(6)), srid=25830
    )
    assert is_sliver(many_slivers)


def test_une_por_codigo_y_astillas_fuera_de_municipios() -> None:
    routes = build_routes(
        [
            layer("28043", piece("2801301", WIDE, share=0.3)),
            layer("28013", piece("2801301", WIDE, share=0.8), piece("2804302", SLIVER)),
            layer("28170", piece("2804302", WIDE)),
        ]
    )
    assert [r.route_id for r in routes.routes] == ["vp-2801301", "vp-2804302"]
    first, second = routes.routes
    assert first.municipalities == ("28013", "28043")
    assert [p.municipality_code for p in first.pieces] == ["28013", "28043"]
    assert first.share_in_scope == 1.0  # min(1, 1,1)
    assert first.idem_length_m == 1234.5
    assert second.municipalities == ("28170",)
    assert [(p.municipality_code, p.sliver) for p in second.pieces] == [
        ("28013", True),
        ("28170", False),
    ]
    assert routes.municipality_codes == ("28013", "28043", "28170")
    assert [code for code, _ in routes.boundary_provenances] == ["28013", "28043", "28170"]


def test_via_solo_con_astillas_no_tiene_municipios() -> None:
    routes = build_routes([layer("28157", piece("2811010", SLIVER))])
    assert routes.routes[0].municipalities == ()


def test_misma_via_con_un_trozo_astilla_y_otro_no_en_el_mismo_municipio() -> None:
    routes = build_routes([layer("28013", piece("2801301", SLIVER), piece("2801301", WIDE))])
    (route,) = routes.routes
    assert route.municipalities == ("28013",)
    assert [p.piece_id for p in route.pieces] == ["2801301-1", "2801301-2"]


def test_mismo_nombre_y_codigo_distinto_no_se_funden() -> None:
    routes = build_routes(
        [
            layer("28052", piece("2813201", WIDE, name="Cordel de la Galiana")),
            layer("28013", piece("2814701", WIDE, name="CORDEL  de la galiana.")),
            layer("28043", piece("2801301", WIDE, name="Otra")),
        ]
    )
    assert len(routes.routes) == 3
    (group,) = routes.same_name_groups
    assert group.normalized_name == "cordel de la galiana"
    assert group.trail_codes == ("2813201", "2814701")
    assert group.municipalities == ("28013", "28052")


def test_municipio_repetido() -> None:
    with pytest.raises(RouteBuildError, match="repetido"):
        build_routes([layer("28013"), layer("28013")])


def test_codigo_sin_forma_da_la_posicion_y_no_el_valor() -> None:
    with pytest.raises(RouteBuildError) as info:
        build_routes([layer("28013", piece("2801301", WIDE), piece("XX-SECRETO", WIDE))])
    assert "municipio 28013, pieza 1" in info.value.reason
    assert "SECRETO" not in str(info.value)


@pytest.mark.parametrize(
    "change",
    [{"name": "Otra"}, {"trail_type": "Cañada"}, {"length_m": 1.0}, {"area_m2": 1.0}],
)
def test_datos_de_la_idem_distintos_entre_municipios(change: dict[str, object]) -> None:
    other = piece("2801301", WIDE)
    other = replace(other, source=replace(other.source, **change))  # type: ignore[arg-type]
    with pytest.raises(RouteBuildError) as info:
        build_routes([layer("28013", piece("2801301", WIDE)), layer("28043", other)])
    assert info.value.reason == (
        "CD_VP 2801301: datos de la IDEM distintos entre 28013 y 28043; "
        "vuelve a descargar con vias-pecuarias-municipios"
    )


def test_licencia_distinta() -> None:
    other = replace(PROVENANCE, license="CC BY-NC")
    with pytest.raises(RouteBuildError, match="licencia distinta"):
        build_routes([layer("28013", piece("2801301", WIDE, provenance=other))])


def test_ids_de_pieza_repetidos_fallan() -> None:
    pieces = (piece("2801301", WIDE), piece("2801301", WIDE), piece("2801301-1", WIDE))
    with pytest.raises(DuplicateLivestockTrailPieceIdError):
        livestock_trail_piece_ids(pieces)
    with pytest.raises(RouteBuildError, match="municipio 28013"):
        build_routes([layer("28013", *pieces)])


@pytest.mark.parametrize(
    ("piece", "source", "expected"),
    [
        (0.99, None, "absoluta"),
        (0.99, 100.0, "absoluta"),
        (1.0, None, None),  # estricto: 1,0 m exactos no es astilla absoluta
        (5.1, None, None),  # sin anchura de la vía solo cuenta la absoluta
        (5.1, 18.9, "relativa"),  # 5,1 < 0,35 × 18,9 = 6,615
        (3.15, 19.5, "relativa"),
        (8.0, 1000.0, None),  # estricto: 8,0 exactos no es astilla relativa
        (7.99, 1000.0, "relativa"),
        (7.0, 20.0, None),  # 0,35 × 20 = 7,0: cociente exacto no es astilla
        (22.75, 38.9, None),  # pieza legítima recortada (cociente 0,58)
        (5.6, 5.6, None),  # vía estrecha real (cociente 1,0)
        (9.0, 100.0, None),  # por encima del tope absoluto de la relativa
    ],
)
def test_sliver_kind(piece: float, source: float | None, expected: str | None) -> None:
    from parcel_intel.domain.livestock_trail_route import sliver_kind

    assert sliver_kind(piece, source) == expected


def test_constantes_de_la_astilla_del_limite_no_validadas() -> None:
    from parcel_intel.domain import livestock_trail_route as module

    assert module.BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M == 8.0
    assert module.BOUNDARY_SLIVER_MAX_WIDTH_RATIO == 0.35
    assert module.SLIVER_MAX_MEAN_WIDTH_M == 1.0  # el criterio absoluto de #404 no cambia
