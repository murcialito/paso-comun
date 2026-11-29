"""Entidad de montes de utilidad pública (historia #220): sin ningún campo de titularidad."""

import dataclasses
from datetime import date
from typing import Any

import pytest

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_utility_forest import (
    PUBLIC_UTILITY_FOREST_LICENSE,
    DerivedPublicUtilityForestLayer,
    InvalidPublicUtilityForestPieceError,
    PublicUtilityForest,
    PublicUtilityForestPiece,
)

_PROV = Provenance("idem", "https://example.org", date(2026, 11, 27))


def test_la_entidad_no_tiene_donde_guardar_la_titularidad() -> None:
    names = {field.name for field in dataclasses.fields(PublicUtilityForest)}

    assert names == {"forest_code", "name", "municipality_name", "geometry", "provenance"}


def test_es_inmutable() -> None:
    forest = PublicUtilityForest("1", "A", "X", Geometry((), 25830), _PROV)

    with pytest.raises(dataclasses.FrozenInstanceError):
        forest.name = "B"  # type: ignore[misc]


def test_licencia_literal() -> None:
    assert PUBLIC_UTILITY_FOREST_LICENSE == "CC BY 4.0 Comunidad de Madrid"


# --- Historia #224: pieza publicable y capa derivada ---------------------------------------

_SQUARE = (
    (455_000.0, 4_436_000.0),
    (455_010.0, 4_436_000.0),
    (455_010.0, 4_436_010.0),
    (455_000.0, 4_436_000.0),
)


def _piece(identifier: str = "182", **changes: Any) -> PublicUtilityForestPiece:
    values: dict[str, Any] = {
        "identifier": identifier,
        "forest_code": "182",
        "name": "Monte SINTÉTICO",
        "geometry": Geometry((_SQUARE,), 25830),
        "provenance": _PROV,
        "data_date": None,
    }
    values.update(changes)
    return PublicUtilityForestPiece(**values)


def test_la_pieza_no_tiene_donde_guardar_titularidad_ni_area() -> None:
    names = {field.name for field in dataclasses.fields(PublicUtilityForestPiece)}

    assert names == {"identifier", "forest_code", "name", "geometry", "provenance", "data_date"}


@pytest.mark.parametrize("identifier", ["182", "182-1", "182-12"])
def test_id_casa_con_el_codigo_o_con_sufijo(identifier: str) -> None:
    assert _piece(identifier).identifier == identifier


@pytest.mark.parametrize("identifier", ["183", "182-0", "182-", "182-a", "182-1-2", "1821"])
def test_id_que_no_casa_con_el_codigo(identifier: str) -> None:
    with pytest.raises(InvalidPublicUtilityForestPieceError):
        _piece(identifier)


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"geometry": Geometry((_SQUARE,), 4326)},
        {"geometry": Geometry((), 25830)},
        {"geometry": Geometry((_SQUARE[:3],), 25830)},
        {"geometry": Geometry((((float("nan"), 0.0), *_SQUARE[1:]),), 25830)},
    ],
    ids=["sin_nombre", "otro_srid", "sin_anillos", "anillo_corto", "no_finita"],
)
def test_pieza_no_valida(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidPublicUtilityForestPieceError):
        _piece(**changes)


def test_capa_derivada_valida_codigo_nombre_e_ids_unicos() -> None:
    layer = DerivedPublicUtilityForestLayer("28157", "Valdelaguna", _PROV, None, (_piece(),))
    assert layer.pieces == (_piece(),)

    with pytest.raises(InvalidPublicUtilityForestPieceError):
        DerivedPublicUtilityForestLayer("2815", "Valdelaguna", _PROV, None, ())
    with pytest.raises(InvalidPublicUtilityForestPieceError):
        DerivedPublicUtilityForestLayer("28157", "", _PROV, None, ())
    with pytest.raises(InvalidPublicUtilityForestPieceError):
        DerivedPublicUtilityForestLayer("28157", "V", _PROV, None, (_piece(), _piece()))
