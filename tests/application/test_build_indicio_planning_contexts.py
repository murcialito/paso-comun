"""Tests de `BuildIndicioPlanningContextsUseCase` (historia #403, ADR 0124)."""

import dataclasses
from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyLineAreaLength
from parcel_intel.application.build_indicio_planning_contexts import (
    BuildIndicioPlanningContextsUseCase,
    PlanningContextError,
)
from parcel_intel.domain.geometry import MultiLineGeometry, PolygonPart
from parcel_intel.domain.indicio_planning_context import (
    PLANNING_CONTEXT_TEXT_VALIDATION,
    LineAreaLengths,
)
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_zone import DerivedPlanningLayer, PlanningZone
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.ports.errors import PlanningLayerUnavailableError

INE = "28043"
X0, Y0 = 465000.0, 4440000.0
IDEM = Provenance(
    "idem",
    "https://example.invalid/idem",
    date(2026, 12, 6),
    "CC BY 4.0 Comunidad de Madrid",
    Redistribution.PUBLIC,
)


def _square(x: float, side: float) -> PolygonPart:
    x0, y0 = X0 + x, Y0
    return PolygonPart(
        ((x0, y0), (x0 + side, y0), (x0 + side, y0 + side), (x0, y0 + side), (x0, y0))
    )


def _zone(identifier: str, x: float, category: PlanningCategory) -> PlanningZone:
    return PlanningZone(
        identifier, category, "texto", "NORMAS", date(1985, 1, 1), (_square(x, 100),), IDEM
    )


def _layer(*zones: PlanningZone, code: str = INE) -> DerivedPlanningLayer:
    return DerivedPlanningLayer(code, "Municipio", IDEM, None, zones)


class _Layers:
    def __init__(self, value: DerivedPlanningLayer | Exception) -> None:
        self.value = value
        self.calls: list[str] = []

    def get_layer(self, municipality_code: str) -> DerivedPlanningLayer:
        self.calls.append(municipality_code)
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class _Untouchable:
    def lengths_inside(
        self,
        lines: Sequence[MultiLineGeometry],
        zones: Sequence[tuple[PolygonPart, ...]],
        srid: int,
    ) -> tuple[LineAreaLengths, ...]:
        raise AssertionError("no se debía medir")


def _features() -> dict[str, tuple[MultiLineGeometry, ...]]:
    def line(x0: float, x1: float) -> MultiLineGeometry:
        return MultiLineGeometry((((X0 + x0, Y0 + 50), (X0 + x1, Y0 + 50)),), 25830)

    # r1: dos tramos, uno cruza 100 m y otro 5 m; r2: cruza 100 m pero no es de vía pecuaria.
    return {"r1": (line(-50, 150), line(95, 200)), "r2": (line(-50, 150),)}


def test_disponible_con_bloques_por_debajo_y_sin_via_pecuaria() -> None:
    layer = _layer(
        _zone("1", 0, PlanningCategory.PARCELACION_CATALOGADA),
        _zone("2", 300, PlanningCategory.URBANO),
    )
    use_case = BuildIndicioPlanningContextsUseCase(_Layers(layer), ShapelyLineAreaLength())
    result = use_case.execute(INE, _features(), frozenset({"r1"}))
    first, second = result.contexts["r1"]
    assert first is not None and first.metres_inside == 100 and second is None
    assert result.contexts["r2"] == (None,)
    notes = result.notes
    assert (notes.status, notes.with_block, notes.below_threshold) == ("disponible", 1, 1)
    assert notes.without_livestock_trail == 1
    assert notes.validation == PLANNING_CONTEXT_TEXT_VALIDATION
    assert notes.layer_provenance == IDEM


@pytest.mark.parametrize(
    "validation", [None, TextValidation(date(2026, 12, 8), "https://example.invalid", "0" * 64)]
)
def test_sin_marca_no_lee_la_capa(validation: TextValidation | None) -> None:
    layers = _Layers(AssertionError("no se debía leer"))
    use_case = BuildIndicioPlanningContextsUseCase(layers, _Untouchable(), validation)
    result = use_case.execute(INE, _features(), frozenset({"r1"}))
    assert layers.calls == []
    assert result.notes.status == "sin_marca" and result.notes.validation is None
    assert result.contexts == {"r1": (None, None), "r2": (None,)}


def test_sin_capa_vacia_no_redistribuible_y_sin_parcelacion() -> None:
    def run(value: DerivedPlanningLayer | Exception) -> tuple[str, Provenance | None]:
        use_case = BuildIndicioPlanningContextsUseCase(_Layers(value), _Untouchable())
        notes = use_case.execute(INE, _features(), frozenset({"r1"})).notes
        return notes.status, notes.layer_provenance

    assert run(PlanningLayerUnavailableError(INE, "sin fichero")) == ("sin_capa", None)
    assert run(_layer()) == ("disponible", None)
    internal = dataclasses.replace(IDEM, redistribution=Redistribution.INTERNAL_ONLY)
    zone = dataclasses.replace(
        _zone("1", 0, PlanningCategory.PARCELACION_CATALOGADA), provenance=internal
    )
    hidden = DerivedPlanningLayer(INE, "Municipio", internal, None, (zone,))
    assert run(hidden) == ("no_redistribuible", internal)
    assert run(_layer(_zone("2", 0, PlanningCategory.URBANO))) == ("disponible", IDEM)


def test_capa_de_otro_municipio_falla() -> None:
    use_case = BuildIndicioPlanningContextsUseCase(_Layers(_layer(code="28013")), _Untouchable())
    with pytest.raises(PlanningContextError, match="otro municipio"):
        use_case.execute(INE, _features(), frozenset())
