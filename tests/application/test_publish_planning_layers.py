"""`PublishLayersUseCase` con la capa de planeamiento (historia #401, ADR 0118). SINTÉTICO."""

from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.publish_layers import PublishLayersUseCase
from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.domain.planning_zone import DerivedPlanningLayer, PlanningZone
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_layers import (
    LayerPublication,
    PlanningLayerPublication,
    PublishedFile,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import PlanningLayerUnavailableError, TrailLayerUnavailableError

_RING = ((455000.0, 4436000.0), (455010.0, 4436000.0), (455010.0, 4436010.0), (455000.0, 4436000.0))
_PUBLIC = Provenance(
    "idem",
    "https://example.invalid",
    date(2026, 12, 6),
    "CC BY 4.0 Comunidad de Madrid",
    Redistribution.PUBLIC,
)
_INTERNAL = Provenance(
    "idem", "https://example.invalid", date(2026, 12, 6), "CC BY 4.0 Comunidad de Madrid"
)


class _NoTrails:
    def get_layer(self, source: SourceKind, municipality_code: str) -> TrailLayer:
        raise TrailLayerUnavailableError(source, municipality_code, "sin fichero")


class _Sink:
    def __init__(self) -> None:
        self.calls: list[tuple[LayerPublication, ...]] = []

    def publish(self, publications: Sequence[LayerPublication]) -> tuple[PublishedFile, ...]:
        self.calls.append(tuple(publications))
        return tuple(
            PublishedFile(p.spec.layer_id, p.municipality_code, "x", 1, None, False)
            for p in publications
        )


def _layer(
    code: str, provenance: Provenance = _PUBLIC, empty: bool = False
) -> DerivedPlanningLayer:
    zones = (
        ()
        if empty
        else (
            PlanningZone(
                "1",
                PlanningCategory.URBANO,
                "Suelo Urbano",
                "NORMAS",
                date(1985, 1, 30),
                (PolygonPart(_RING),),
                provenance,
            ),
        )
    )
    return DerivedPlanningLayer(code, "M", provenance, None, zones)


class _Planning:
    def __init__(self, layers: dict[str, DerivedPlanningLayer]) -> None:
        self._layers = layers

    def get_layer(self, municipality_code: str) -> DerivedPlanningLayer:
        if municipality_code not in self._layers:
            raise PlanningLayerUnavailableError(municipality_code, "sin fichero")
        return self._layers[municipality_code]


def test_sin_su_lector_es_error() -> None:
    use_case = PublishLayersUseCase(_NoTrails(), _Sink())
    with pytest.raises(ValueError, match="planeamiento sin su lector"):
        use_case.execute(["28043"], ["planeamiento"])


def test_publica_la_capa_y_omite_la_vacia() -> None:
    sink = _Sink()
    planning = _Planning({"28043": _layer("28043"), "28052": _layer("28052", empty=True)})
    result = PublishLayersUseCase(_NoTrails(), sink, planning=planning).execute(
        ["28043", "28052"], ["planeamiento"]
    )
    assert result.failures == ()
    assert result.empty == (("planeamiento", "28052"),)
    ((publication,),) = sink.calls
    assert isinstance(publication, PlanningLayerPublication)
    assert publication.spec.layer_id == "planeamiento"
    assert publication.spec.attribution == "CC BY 4.0 Comunidad de Madrid"


@pytest.mark.parametrize(
    ("layers", "reason"),
    [
        ({}, "sin capa: sin fichero"),
        ({"28043": _layer("28013")}, "la capa declara otro municipio"),
        ({"28043": _layer("28043", provenance=_INTERNAL)}, "no redistribuible"),
    ],
)
def test_fallos_no_llaman_al_sink(layers: dict[str, DerivedPlanningLayer], reason: str) -> None:
    sink = _Sink()
    result = PublishLayersUseCase(_NoTrails(), sink, planning=_Planning(layers)).execute(
        ["28043"], ["planeamiento"]
    )
    (failure,) = result.failures
    assert failure.layer_id == "planeamiento" and failure.municipality_code == "28043"
    assert failure.reason.startswith(reason)
    assert sink.calls == []
