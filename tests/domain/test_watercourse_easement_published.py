"""Entidades de la capa de servidumbre publicada (historia #354, ADR 0072). Datos SINTÉTICOS."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.watercourse_easement import (
    WATERCOURSE_EASEMENT_ATTRIBUTION,
    WATERCOURSE_EASEMENT_CARD,
    WATERCOURSE_EASEMENT_LINEAGE,
    DerivedWatercourseEasementLayer,
    InvalidWatercourseEasementPieceError,
    WatercourseEasementPiece,
    WidthUsed,
)

_PROV = Provenance("sintética", "https://example.invalid", date(2026, 11, 29), "CC BY 4.0")
_RING = ((455000.0, 4436000.0), (455010.0, 4436000.0), (455010.0, 4436010.0), (455000.0, 4436000.0))


def _piece(identifier: str = "28043-1") -> WatercourseEasementPiece:
    return WatercourseEasementPiece(
        identifier=identifier,
        name=None,
        width=WidthUsed(2.0, "ancho_max"),
        geometry=Geometry(rings=(_RING,), srid=25830),
        provenance=_PROV,
    )


def test_constantes_publicas() -> None:
    assert WATERCOURSE_EASEMENT_ATTRIBUTION.startswith("Obra derivada de ")
    assert WATERCOURSE_EASEMENT_ATTRIBUTION in WATERCOURSE_EASEMENT_LINEAGE
    assert WATERCOURSE_EASEMENT_CARD.endswith("no un deslinde.")


def test_capa_valida_con_ids_del_municipio() -> None:
    layer = DerivedWatercourseEasementLayer(
        "28043", "Colmenar", _PROV, None, (_piece("28043-1"), _piece("28043-12"))
    )
    assert len(layer.pieces) == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"identifier": ""},
        {"width": WidthUsed(float("nan"), "ancho_max")},
        {"width": WidthUsed(-1.0, "ancho_max")},
        {"width": WidthUsed(3.0, "ninguna")},
        {"geometry": Geometry(rings=(_RING,), srid=4326)},
        {"geometry": Geometry(rings=(), srid=25830)},
        {"geometry": Geometry(rings=(_RING[:3],), srid=25830)},
        {"geometry": Geometry(rings=(((float("inf"), 0.0), *_RING[1:]),), srid=25830)},
    ],
)
def test_pieza_invalida(changes: dict[str, object]) -> None:
    with pytest.raises(InvalidWatercourseEasementPieceError):
        replace(_piece(), **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "identifiers",
    [["28043-0"], ["28043-01"], ["28013-1"], ["28043-1", "28043-1"], ["28043-"], ["28043-x"]],
)
def test_capa_con_ids_invalidos(identifiers: list[str]) -> None:
    with pytest.raises(InvalidWatercourseEasementPieceError):
        DerivedWatercourseEasementLayer(
            "28043", "Colmenar", _PROV, None, tuple(_piece(i) for i in identifiers)
        )


def test_capa_con_franjas_exige_licencia_y_la_vacia_no() -> None:
    no_license = Provenance("ign", "https://example.invalid", date(2026, 11, 29))
    with pytest.raises(InvalidWatercourseEasementPieceError):
        DerivedWatercourseEasementLayer("28043", "Colmenar", no_license, None, (_piece(),))
    assert DerivedWatercourseEasementLayer("28043", "Colmenar", no_license, None, ()).pieces == ()


def test_capa_con_codigo_o_nombre_invalidos() -> None:
    with pytest.raises(InvalidWatercourseEasementPieceError):
        DerivedWatercourseEasementLayer("2804", "Colmenar", _PROV, None, ())
    with pytest.raises(InvalidWatercourseEasementPieceError):
        DerivedWatercourseEasementLayer("28043", "", _PROV, None, ())
