"""Zona de planeamiento publicable (historia #401, ADR 0119). Datos SINTÉTICOS."""

from datetime import date

import pytest

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_zone import (
    PUBLISHED_PLANNING_PROPERTIES,
    DerivedPlanningLayer,
    InvalidPlanningZoneError,
    PlanningZone,
    official_text,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

X, Y = 455_000.0, 4_436_000.0
RING = ((X, Y), (X + 10, Y), (X + 10, Y + 10), (X, Y + 10), (X, Y))
PROV = Provenance("idem", "https://x.invalid", date(2026, 12, 6), "CC BY 4.0 Comunidad de Madrid")


def _zone(changes: dict[str, object] | None = None, identifier: str = "1") -> PlanningZone:
    values: dict[str, object] = {
        "identifier": identifier,
        "category": PlanningCategory.URBANO,
        "official_text": "Suelo Urbano",
        "instrument": "NORMAS",
        "instrument_date": date(1985, 1, 30),
        "parts": (PolygonPart(RING),),
        "provenance": PROV,
    }
    values.update(changes or {})
    return PlanningZone(**values)  # type: ignore[arg-type]


def test_texto_oficial_literal_detalle_o_general() -> None:
    assert official_text("Suelo Urbano", None) == "Suelo Urbano"
    assert official_text("Suelo Urbano", "") == "Suelo Urbano"
    assert official_text("Suelo Urbano", " ") == " "  # sin strip
    assert official_text("G", "  Detalle  RARO ") == "  Detalle  RARO "


def test_lista_blanca_publicada() -> None:
    assert PUBLISHED_PLANNING_PROPERTIES == (
        "categoria",
        "texto_oficial",
        "instrumento",
        "fecha_instrumento",
        "fecha_consulta",
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"identifier": ""}, "sin identificador"),
        ({"official_text": ""}, "texto_oficial vacío"),
        ({"instrument": ""}, "instrumento vacío"),
        ({"parts": ()}, "sin geometría"),
        (
            {"parts": (PolygonPart(((X, Y), (X + 1, Y), (float("nan"), Y), (X, Y))),)},
            "no finita",
        ),
    ],
)
def test_zona_no_valida(change: dict[str, object], message: str) -> None:
    with pytest.raises(InvalidPlanningZoneError, match=message):
        _zone(change)


def test_capa_valida_y_sus_invariantes() -> None:
    layer = DerivedPlanningLayer(
        "28043", "Colmenar", PROV, None, (_zone(identifier="1"), _zone(identifier="2"))
    )
    assert [zone.identifier for zone in layer.zones] == ["1", "2"]
    assert DerivedPlanningLayer("28043", "Colmenar", PROV, None, ()).zones == ()
    with pytest.raises(InvalidPlanningZoneError, match="repetidos"):
        DerivedPlanningLayer(
            "28043", "C", PROV, None, (_zone(identifier="1"), _zone(identifier="1"))
        )
    with pytest.raises(InvalidPlanningZoneError, match="5 dígitos"):
        DerivedPlanningLayer("2804", "C", PROV, None, ())
    with pytest.raises(InvalidPlanningZoneError, match="nombre"):
        DerivedPlanningLayer("28043", "", PROV, None, ())
    no_license = Provenance("idem", "u", date(2026, 12, 6), None, Redistribution.PUBLIC)
    with pytest.raises(InvalidPlanningZoneError, match="licencia"):
        DerivedPlanningLayer("28043", "C", no_license, None, (_zone(identifier="1"),))
