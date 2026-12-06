"""Caso de uso de la cita del callejero (historia #625): marca antes de leer, motivos fijos,
capa vacía sin cita y prefiltro por caja."""

import dataclasses

import pytest

from parcel_intel.application.build_street_citations import (
    STREET_LAYER_MISSING,
    STREET_LAYER_OTHER_MUNICIPALITY,
    StreetCitationError,
)
from parcel_intel.domain import street_directory_citation as module
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory_citation import CitableStreetRoad, LineProximity
from parcel_intel.ports.errors import StreetRoadLayerInvalidError, StreetRoadLayerUnavailableError
from tests.convergence_support import (
    INE,
    FakeStreetRoadLayers,
    empty_street_layer,
    street_citations_use_case,
)

STRETCH = MultiLineGeometry((((0.0, 0.0), (200.0, 0.0)),), 25830)


def _road(cdvial: str, y: float) -> CitableStreetRoad:
    return CitableStreetRoad(
        cdvial,
        f"Camino {cdvial}",
        RoadCriterion.NAME,
        MultiLineGeometry((((0.0, y), (200.0, y)),), 25830),
    )


def _layers(*roads: CitableStreetRoad) -> FakeStreetRoadLayers:
    return FakeStreetRoadLayers({INE: dataclasses.replace(empty_street_layer(), roads=roads)})


def test_una_por_feature_en_su_orden() -> None:
    use_case = street_citations_use_case(_layers(_road("04300001", 3.0)))
    far = MultiLineGeometry((((0.0, 500.0), (200.0, 500.0)),), 25830)
    result = use_case.execute(INE, {"r1": (STRETCH, far), "r2": (far,)})
    first, second = result.matches["r1"]
    assert first is not None and second is None
    assert result.matches["r2"] == (None,)
    assert result.snapshot.municipality_code == INE


def test_capa_vacia_sin_cita_y_sin_llamar_al_port() -> None:
    class _Untouchable:
        def lengths_near(self, *args: object) -> LineProximity:
            raise AssertionError("no se debía medir")

    from parcel_intel.application.build_street_citations import BuildStreetCitationsUseCase

    use_case = BuildStreetCitationsUseCase(FakeStreetRoadLayers(), _Untouchable())
    assert use_case.execute(INE, {"r": (STRETCH,)}).matches == {"r": (None,)}
    # Viales lejos: la caja no toca, el port no se llama.
    far = BuildStreetCitationsUseCase(_layers(_road("04300001", 900.0)), _Untouchable())
    assert far.execute(INE, {"r": (STRETCH,)}).matches == {"r": (None,)}


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (StreetRoadLayerUnavailableError(INE, "sin fichero /ruta"), STREET_LAYER_MISSING),
        (
            StreetRoadLayerInvalidError(INE, "features[0].id"),
            "capa del callejero no válida (features[0].id); regenera con "
            "callejero-caminos-municipios",
        ),
        (
            StreetRoadLayerInvalidError(INE, "properties.municipio", other_municipality=True),
            STREET_LAYER_OTHER_MUNICIPALITY,
        ),
    ],
)
def test_motivos_fijos(error: Exception, expected: str) -> None:
    use_case = street_citations_use_case(FakeStreetRoadLayers({INE: error}))
    with pytest.raises(StreetCitationError) as raised:
        use_case.execute(INE, {"r": (STRETCH,)})
    assert raised.value.reason == expected


def test_capa_con_otro_codigo_es_de_otro_municipio() -> None:
    layers = FakeStreetRoadLayers({INE: empty_street_layer("28045")})
    with pytest.raises(StreetCitationError) as raised:
        street_citations_use_case(layers).execute(INE, {})
    assert raised.value.reason == STREET_LAYER_OTHER_MUNICIPALITY


def test_sin_marca_falla_antes_de_leer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "STREET_CITATION_TEXT_VALIDATION", None)
    layers = FakeStreetRoadLayers()
    with pytest.raises(StreetCitationError, match="visto bueno"):
        street_citations_use_case(layers).execute(INE, {"r": (STRETCH,)})
    assert layers.calls == []
