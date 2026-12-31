"""Lista de vías por municipio (historia #1132, ADR 0182)."""

import pytest

from parcel_intel.domain.trail_listing import (
    FEATURED_TRAIL_IDS,
    InvalidTrailListingError,
    PublishedTrailPiece,
    PublishedTrailSummary,
    TrailListingInput,
    build_trail_listing,
    km_text,
    sort_key,
)

MESA, GALIANA = FEATURED_TRAIL_IDS


def _trail(
    trail_id: str,
    name: str,
    municipalities: tuple[str, ...],
    pieces: tuple[PublishedTrailPiece, ...] | None = None,
    length: float = 1000.0,
) -> PublishedTrailSummary:
    if pieces is None:
        pieces = tuple(PublishedTrailPiece("2800001", m, False, 1.0) for m in municipalities)
    return PublishedTrailSummary(trail_id, name, "Vereda", municipalities, length, pieces)


def _input(
    *extra: PublishedTrailSummary, relatos: frozenset[str] | None = None
) -> TrailListingInput:
    trails = (
        _trail(MESA, "Vereda de la Mesa", ("28001",)),
        _trail(
            GALIANA,
            "Cordel de la Senda Galiana",
            ("28001", "28002"),
            (
                PublishedTrailPiece("2801301", "28001", False, 0.3),
                PublishedTrailPiece("2801301", "28002", False, 0.7),
                PublishedTrailPiece("2801301", "28003", True, 0.9),
            ),
        ),
        *extra,
    )
    return TrailListingInput(
        trails=trails,
        municipality_names={"28001": "Valle", "28002": "Ábrego", "28003": "Zarza"},
        relato_trail_ids=relatos if relatos is not None else frozenset({MESA, GALIANA}),
    )


def test_cada_via_sale_en_cada_municipio_con_su_trozo() -> None:
    listing = build_trail_listing(_input())
    assert [m.ine for m in listing.municipalities] == ["28002", "28001"]  # Ábrego antes que Valle
    valle = listing.municipalities[1]
    assert [t.name for t in valle.trails] == ["Cordel de la Senda Galiana", "Vereda de la Mesa"]
    galiana = valle.trails[0]
    assert (galiana.link_municipality, galiana.link_piece_id) == ("28001", "2801301")
    assert galiana.municipality_names == ("Valle", "Ábrego")
    assert galiana.has_relato
    assert listing.trail_count == 2


def test_destacadas_con_el_trozo_no_astilla_de_mayor_parte() -> None:
    listing = build_trail_listing(_input())
    assert [t.trail_id for t in listing.featured] == [MESA, GALIANA]
    # La astilla de Zarza tiene más parte pero no cuenta; gana Ábrego (0,7).
    assert listing.featured[1].link_municipality == "28002"


def test_a_igualdad_de_parte_gana_el_primero() -> None:
    data = _input()
    galiana = _trail(
        GALIANA,
        "Cordel",
        ("28002", "28001"),
        (
            PublishedTrailPiece("2801301", "28002", False, 0.5),
            PublishedTrailPiece("2801301", "28001", False, 0.5),
        ),
    )
    listing = build_trail_listing(
        TrailListingInput((data.trails[0], galiana), data.municipality_names, data.relato_trail_ids)
    )
    assert listing.featured[1].link_municipality == "28002"


def test_las_vias_sin_municipio_no_salen_y_el_orden_no_depende_de_tildes() -> None:
    listing = build_trail_listing(
        _input(
            _trail("vp-2800002", "Ébano", ("28001",)),
            _trail("vp-2800003", "élite", ("28001",)),
            _trail(
                "vp-2800004",
                "Solo astilla",
                (),
                (PublishedTrailPiece("2800004", "28001", True, 1),),
            ),
        )
    )
    nombres = [t.name for t in listing.municipalities[1].trails]
    assert nombres == ["Cordel de la Senda Galiana", "Ébano", "élite", "Vereda de la Mesa"]
    assert sort_key("Ébano") == "ebano"
    assert listing.trail_count == 4


def test_km_con_una_cifra_decimal_y_coma() -> None:
    assert km_text(14083.71) == "14,1"
    assert km_text(950) == "0,9"


@pytest.mark.parametrize(
    ("data", "detalle"),
    [
        (_input(_trail("vp-2800002", "X", ("28999",))), "no está en indice.json"),
        (_input(relatos=frozenset({MESA})), "no tiene relato"),
        (
            _input(
                _trail(
                    "vp-2800002",
                    "X",
                    ("28001", "28002"),
                    (PublishedTrailPiece("2800002", "28001", False, 1.0),),
                )
            ),
            "no tiene trozo no astilla",
        ),
        (_input(_trail(MESA, "Otra", ("28001",))), "repetido"),
        (_input(_trail("vp-2800002", "Vereda del dueño", ("28001",))), "palabra vetada"),
        (
            _input(_trail("vp-2800002", "Vereda 9872023VK4797S0001WX", ("28001",))),
            "referencia catastral",
        ),
        (
            _input(
                _trail(
                    "vp-2800002",
                    "X",
                    ("28001",),
                    (PublishedTrailPiece("x/../y", "28001", False, 1),),
                )
            ),
            "forma no válida",
        ),
        (_input(_trail("vp-2800002", "X", ("28001",), length=0)), "no es positivo"),
    ],
)
def test_incoherencias_fallan_sin_repetir_valores(data: TrailListingInput, detalle: str) -> None:
    with pytest.raises(InvalidTrailListingError) as error:
        build_trail_listing(data)
    assert detalle in str(error.value)
    for valor in ("28999", "dueño", "9872023VK4797S0001WX", "x/../y", "Otra"):
        assert valor not in str(error.value)


def test_destacada_que_falta_en_vias_json() -> None:
    data = _input()
    with pytest.raises(InvalidTrailListingError, match="no está en vias.json"):
        build_trail_listing(
            TrailListingInput(data.trails[1:], data.municipality_names, data.relato_trail_ids)
        )


def test_ine_con_forma_no_valida() -> None:
    data = _input()
    with pytest.raises(InvalidTrailListingError, match="campo ine"):
        build_trail_listing(
            TrailListingInput(
                data.trails, {**data.municipality_names, "../x": "X"}, data.relato_trail_ids
            )
        )
