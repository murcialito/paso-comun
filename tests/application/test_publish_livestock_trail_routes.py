"""Caso de uso de #404: comprobación con lo publicado y puerta, antes de escribir."""

from dataclasses import replace

import pytest

from parcel_intel.application.publish_livestock_trail_routes import (
    PublishLivestockTrailRoutesUseCase,
)
from parcel_intel.domain.inventory_connections import ConnectionLayerElement, ConnectionLayerId
from parcel_intel.domain.livestock_trail_route import (
    PublishedRouteFile,
    RouteConsistencyError,
    RouteSet,
)
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.publication import NotRedistributableError
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError
from tests.domain.test_livestock_trail_route import PROVENANCE, WIDE, layer, piece


class FakePublished:
    def __init__(self, layers: dict[str, list[tuple[str, str, str]]] | None = None) -> None:
        self.layers = layers or {}
        self.reads: list[tuple[str, str]] = []
        self.error: Exception | None = None

    def read(
        self, layer_id: ConnectionLayerId, municipality_code: str
    ) -> tuple[ConnectionLayerElement, ...] | None:
        self.reads.append((layer_id, municipality_code))
        if self.error is not None:
            raise self.error
        if municipality_code not in self.layers:
            return None
        return tuple(
            ConnectionLayerElement(
                layer="vias_pecuarias",
                identifier=identifier,
                name=name,
                trail_type=trail_type,
                shape=WIDE,
            )
            for identifier, name, trail_type in self.layers[municipality_code]
        )


class RecordingSink:
    def __init__(self) -> None:
        self.published: list[RouteSet] = []

    def publish(self, routes: RouteSet) -> PublishedRouteFile:
        self.published.append(routes)
        return PublishedRouteFile(path="vias.json", size_bytes=1)


LAYERS = [
    layer("28013", piece("2801301", WIDE), piece("2804302", WIDE)),
    layer("28019"),
    layer("28043", piece("2801301", WIDE)),
]
PUBLISHED = {
    "28013": [("2801301", "Vereda Sintética", "Vereda"), ("2804302", "Vereda Sintética", "Vereda")],
    "28043": [("2801301", "Vereda Sintética", "Vereda")],
}


def _use_case(
    published: FakePublished,
) -> tuple[PublishLivestockTrailRoutesUseCase, RecordingSink]:
    sink = RecordingSink()
    return PublishLivestockTrailRoutesUseCase(published=published, sink=sink), sink


def test_publica_si_lo_publicado_coincide_y_lee_todos_los_municipios() -> None:
    published = FakePublished(PUBLISHED)
    use_case, sink = _use_case(published)
    routes, file = use_case.execute(LAYERS)
    assert file.path == "vias.json"
    assert sink.published == [routes]
    assert published.reads == [
        ("vias_pecuarias", "28013"),
        ("vias_pecuarias", "28019"),
        ("vias_pecuarias", "28043"),
    ]


@pytest.mark.parametrize(
    ("layers", "detail"),
    [
        ({**PUBLISHED, "28043": []}, "faltan: 2801301"),
        (
            {**PUBLISHED, "28043": [*PUBLISHED["28043"], ("9", "x", "Vereda")]},
            "sobran: 9",
        ),
        (
            {**PUBLISHED, "28043": [("2801301", "Otro", "Vereda")]},
            "cambian nombre o tipo: 2801301",
        ),
        (
            {**PUBLISHED, "28043": [("2801301", "Vereda Sintética", "Cañada")]},
            "cambian nombre o tipo: 2801301",
        ),
        ({**PUBLISHED, "28019": [("2801301", "x", "Vereda")]}, "sobran: 2801301"),
        (
            {**PUBLISHED, "28043": [*PUBLISHED["28043"], *PUBLISHED["28043"]]},
            "id publicado repetido: 2801301",
        ),
    ],
)
def test_lo_publicado_no_corresponde(
    layers: dict[str, list[tuple[str, str, str]]], detail: str
) -> None:
    use_case, sink = _use_case(FakePublished(layers))
    with pytest.raises(RouteConsistencyError) as info:
        use_case.execute(LAYERS)
    assert detail in info.value.reason
    assert sink.published == []


def test_municipio_con_trozos_sin_capa_publicada() -> None:
    use_case, sink = _use_case(FakePublished({"28013": PUBLISHED["28013"]}))
    with pytest.raises(RouteConsistencyError) as info:
        use_case.execute(LAYERS)
    assert (info.value.municipality_code, info.value.reason) == ("28043", "sin capa publicada")
    assert sink.published == []


def test_fichero_publicado_no_valido_se_propaga() -> None:
    published = FakePublished(PUBLISHED)
    published.error = PublishedLayerFileError("roto")
    use_case, sink = _use_case(published)
    with pytest.raises(PublishedLayerFileError):
        use_case.execute(LAYERS)
    assert sink.published == []


def test_trozo_no_redistribuible_no_pasa_la_puerta() -> None:
    internal = replace(PROVENANCE, redistribution=Redistribution.INTERNAL_ONLY)
    layers = [layer("28013", piece("2801301", WIDE, provenance=internal))]
    use_case, sink = _use_case(FakePublished({"28013": [PUBLISHED["28013"][0]]}))
    with pytest.raises(NotRedistributableError):
        use_case.execute(layers)
    assert sink.published == []
