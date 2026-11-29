"""Caso de uso: publicar las capas de trazados (historia #84) y de superficies (historia
#224, ADR 0067) de uno o varios municipios.

Toda capa con elementos pasa por `PublishableLayer` (ADR 0028) antes de llegar al
sink. Las vacías se omiten antes de la puerta: no publican datos.
Todo o nada: si una capa pedida falla, no se llama al sink y no se escribe nada.
Trazados y superficies pedidos juntos van en una sola llamada al sink.
"""

from collections.abc import Sequence

from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_utility_forest import PublicUtilityForestPiece
from parcel_intel.domain.publication import NotRedistributableError, PublishableLayer
from parcel_intel.domain.published_layers import (
    PUBLISHED_AREA_LAYERS,
    PUBLISHED_LAYERS,
    AreaLayerId,
    AreaLayerPublication,
    LayerPublication,
    PublicationFailure,
    PublicationResult,
    PublishableLayerId,
    PublishedLayerId,
    TrailLayerPublication,
    is_area_layer,
    is_trail_layer,
)
from parcel_intel.domain.trail import Trail
from parcel_intel.ports.errors import (
    PublicUtilityForestLayerUnavailableError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.public_utility_forest_layer import MunicipalPublicUtilityForestLayerPort
from parcel_intel.ports.published_layer_sink import PublishedLayerSink
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort

DEFAULT_LAYERS: tuple[PublishedLayerId, ...] = ("vias_pecuarias", "camino_actual")


def _not_redistributable(provenance: Provenance) -> str:
    return (
        f"no redistribuible: procedencia '{provenance.source}' ({provenance.url}) marcada "
        f"'{provenance.redistribution.value}'"
    )


class PublishLayersUseCase:
    def __init__(
        self,
        layers: MunicipalTrailLayerPort,
        sink: PublishedLayerSink,
        forests: MunicipalPublicUtilityForestLayerPort | None = None,
    ) -> None:
        self._layers = layers
        self._sink = sink
        self._forests = forests

    def execute(
        self,
        municipality_codes: Sequence[str],
        layer_ids: Sequence[PublishableLayerId] = DEFAULT_LAYERS,
    ) -> PublicationResult:
        """Un `TrailLayerFormatError` (o cualquier fallo que no sea "sin capa") se
        propaga sin escribir nada: un fichero corrupto nunca es "ausente"."""
        if self._forests is None and any(is_area_layer(layer_id) for layer_id in layer_ids):
            raise ValueError("se pide una capa de superficies sin lector de montes configurado")
        publications: list[LayerPublication] = []
        empty: list[tuple[PublishableLayerId, str]] = []
        failures: list[PublicationFailure] = []
        for code in municipality_codes:
            for layer_id in layer_ids:
                outcome: LayerPublication | PublicationFailure | None
                if is_area_layer(layer_id):
                    outcome = self._area_layer(layer_id, code)
                elif is_trail_layer(layer_id):
                    outcome = self._trail_layer(layer_id, code)
                else:
                    raise ValueError(f"capa no publicable: {layer_id!r}")
                if isinstance(outcome, PublicationFailure):
                    failures.append(outcome)
                elif outcome is None:
                    empty.append((layer_id, code))
                else:
                    publications.append(outcome)
        if failures:
            return PublicationResult(published=(), empty=tuple(empty), failures=tuple(failures))
        published = self._sink.publish(publications) if publications else ()
        return PublicationResult(published=published, empty=tuple(empty), failures=())

    def _trail_layer(
        self, layer_id: PublishedLayerId, code: str
    ) -> TrailLayerPublication | PublicationFailure | None:
        spec = PUBLISHED_LAYERS[layer_id]
        try:
            layer = self._layers.get_layer(spec.source, code)
        except TrailLayerUnavailableError as error:
            return PublicationFailure(layer_id, code, f"sin capa: {error.reason}")
        if not layer.trails:
            # Una capa sin trazados no publica ningún dato (historia #86): no
            # pasa por la puerta, su procedencia de colección no se redistribuye.
            return None
        try:
            content = PublishableLayer[Trail](
                name=f"{layer_id}/{code}",
                items=layer.trails,
                layer_provenance=layer.provenance,
            )
        except NotRedistributableError as error:
            return PublicationFailure(layer_id, code, _not_redistributable(error.provenance))
        if layer.source != spec.source:
            return PublicationFailure(
                layer_id,
                code,
                f"la capa es de la fuente {layer.source!r}, se esperaba {spec.source!r}",
            )
        if not layer.municipality_name:
            return PublicationFailure(layer_id, code, "capa sin nombre de municipio; regenerarla")
        return TrailLayerPublication(
            spec=spec,
            municipality_code=code,
            municipality_name=layer.municipality_name,
            content=content,
            boundary_provenance=layer.boundary_provenance,
        )

    def _area_layer(
        self, layer_id: AreaLayerId, code: str
    ) -> AreaLayerPublication | PublicationFailure | None:
        assert self._forests is not None  # comprobado en `execute`
        try:
            layer = self._forests.get_layer(code)
        except PublicUtilityForestLayerUnavailableError as error:
            return PublicationFailure(layer_id, code, f"sin capa: {error.reason}")
        if not layer.pieces:
            # Sin montes (#86): la procedencia de la capa vacía es la del límite del IGN,
            # interna; no pasa por la puerta.
            return None
        try:
            content = PublishableLayer[PublicUtilityForestPiece](
                name=f"{layer_id}/{code}",
                items=layer.pieces,
                layer_provenance=layer.provenance,
            )
        except NotRedistributableError as error:
            return PublicationFailure(layer_id, code, _not_redistributable(error.provenance))
        return AreaLayerPublication(
            spec=PUBLISHED_AREA_LAYERS[layer_id],
            municipality_code=code,
            municipality_name=layer.municipality_name,
            content=content,
            boundary_provenance=layer.boundary_provenance,
        )
