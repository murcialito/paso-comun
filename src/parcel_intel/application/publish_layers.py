"""Caso de uso: publicar las capas de trazados (historia #84) y de superficies (historias
#224, #251 y #401, ADR 0067, 0072 y 0118) de uno o varios municipios.

Toda capa con elementos pasa por `PublishableLayer` (ADR 0028) antes de llegar al
sink. Las vacías se omiten antes de la puerta: no publican datos.
Todo o nada: si una capa pedida falla, no se llama al sink y no se escribe nada.
Trazados y superficies pedidos juntos van en una sola llamada al sink.
"""

from collections.abc import Sequence

from parcel_intel.domain.named_place import (
    PublishableNamedPlace,
    compute_named_place_text_hash,
    named_place_texts_approved,
)
from parcel_intel.domain.planning_zone import PlanningZone
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_utility_forest import PublicUtilityForestPiece
from parcel_intel.domain.publication import NotRedistributableError, PublishableLayer
from parcel_intel.domain.published_layers import (
    PUBLISHED_AREA_LAYERS,
    PUBLISHED_LAYERS,
    PUBLISHED_POINT_LAYERS,
    AreaLayerId,
    AreaLayerPublication,
    LayerPublication,
    NamedPlaceLayerPublication,
    PlanningLayerPublication,
    PointLayerId,
    PublicationFailure,
    PublicationResult,
    PublishableLayerId,
    PublishedLayerId,
    TrailLayerPublication,
    WatercourseEasementLayerPublication,
    is_area_layer,
    is_point_layer,
    is_trail_layer,
)
from parcel_intel.domain.trail import Trail
from parcel_intel.domain.watercourse_easement import WatercourseEasementPiece
from parcel_intel.ports.errors import (
    NamedPlaceLayerUnavailableError,
    NamedPlaceTextsNotApprovedError,
    PlanningLayerUnavailableError,
    PublicUtilityForestLayerUnavailableError,
    TrailLayerUnavailableError,
    WatercourseEasementLayerUnavailableError,
)
from parcel_intel.ports.named_place_layer import MunicipalNamedPlaceLayerPort
from parcel_intel.ports.planning_layer import MunicipalPlanningLayerPort
from parcel_intel.ports.public_utility_forest_layer import MunicipalPublicUtilityForestLayerPort
from parcel_intel.ports.published_layer_sink import PublishedLayerSink
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort
from parcel_intel.ports.watercourse_easement_layer import MunicipalWatercourseEasementLayerPort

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
        easements: MunicipalWatercourseEasementLayerPort | None = None,
        named_places: MunicipalNamedPlaceLayerPort | None = None,
        planning: MunicipalPlanningLayerPort | None = None,
    ) -> None:
        self._layers = layers
        self._sink = sink
        self._forests = forests
        self._easements = easements
        self._named_places = named_places
        self._planning = planning

    def execute(
        self,
        municipality_codes: Sequence[str],
        layer_ids: Sequence[PublishableLayerId] = DEFAULT_LAYERS,
    ) -> PublicationResult:
        """Un `TrailLayerFormatError` (o cualquier fallo que no sea "sin capa") se
        propaga sin escribir nada: un fichero corrupto nunca es "ausente"."""
        if self._forests is None and "montes_utilidad_publica" in layer_ids:
            raise ValueError("se pide una capa de superficies sin lector de montes configurado")
        if self._easements is None and "servidumbre_cauces" in layer_ids:
            raise ValueError("se pide la capa servidumbre_cauces sin su lector configurado")
        if self._planning is None and "planeamiento" in layer_ids:
            raise ValueError("se pide la capa planeamiento sin su lector configurado")
        if self._named_places is None and "nomenclator_ngbe" in layer_ids:
            raise ValueError("se pide la capa nomenclator_ngbe sin su lector configurado")
        if "nomenclator_ngbe" in layer_ids and not named_place_texts_approved():
            # Antes de leer ningún derivado (historia #632).
            raise NamedPlaceTextsNotApprovedError(compute_named_place_text_hash())
        publications: list[LayerPublication] = []
        empty: list[tuple[PublishableLayerId, str]] = []
        failures: list[PublicationFailure] = []
        for code in municipality_codes:
            for layer_id in layer_ids:
                outcome: LayerPublication | PublicationFailure | None
                if is_area_layer(layer_id):
                    outcome = self._area_layer(layer_id, code)
                elif is_point_layer(layer_id):
                    outcome = self._named_place_layer(layer_id, code)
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
    ) -> (
        AreaLayerPublication
        | WatercourseEasementLayerPublication
        | PlanningLayerPublication
        | PublicationFailure
        | None
    ):
        if layer_id == "servidumbre_cauces":
            return self._easement_layer(layer_id, code)
        if layer_id == "planeamiento":
            return self._planning_layer(layer_id, code)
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

    def _easement_layer(
        self, layer_id: AreaLayerId, code: str
    ) -> WatercourseEasementLayerPublication | PublicationFailure | None:
        assert self._easements is not None  # comprobado en `execute`
        try:
            layer = self._easements.get_layer(code)
        except WatercourseEasementLayerUnavailableError as error:
            return PublicationFailure(layer_id, code, f"sin capa: {error.reason}")
        if layer.municipality_code != code:
            return PublicationFailure(layer_id, code, "la capa declara otro municipio")
        if not layer.pieces:
            # Sin cauces (#128, #86): colección vacía explícita; su procedencia es la del
            # límite del IGN, interna; no pasa por la puerta.
            return None
        try:
            content = PublishableLayer[WatercourseEasementPiece](
                name=f"{layer_id}/{code}",
                items=layer.pieces,
                layer_provenance=layer.provenance,
            )
        except NotRedistributableError as error:
            return PublicationFailure(layer_id, code, _not_redistributable(error.provenance))
        return WatercourseEasementLayerPublication(
            spec=PUBLISHED_AREA_LAYERS[layer_id],
            municipality_code=code,
            municipality_name=layer.municipality_name,
            content=content,
            boundary_provenance=layer.boundary_provenance,
        )

    def _planning_layer(
        self, layer_id: AreaLayerId, code: str
    ) -> PlanningLayerPublication | PublicationFailure | None:
        assert self._planning is not None  # comprobado en `execute`
        try:
            layer = self._planning.get_layer(code)
        except PlanningLayerUnavailableError as error:
            return PublicationFailure(layer_id, code, f"sin capa: {error.reason}")
        if layer.municipality_code != code:
            return PublicationFailure(layer_id, code, "la capa declara otro municipio")
        if not layer.zones:
            # Sin planeamiento (#86): su procedencia es la del límite del IGN, interna; no
            # pasa por la puerta.
            return None
        try:
            content = PublishableLayer[PlanningZone](
                name=f"{layer_id}/{code}",
                items=layer.zones,
                layer_provenance=layer.provenance,
            )
        except NotRedistributableError as error:
            return PublicationFailure(layer_id, code, _not_redistributable(error.provenance))
        return PlanningLayerPublication(
            spec=PUBLISHED_AREA_LAYERS[layer_id],
            municipality_code=code,
            municipality_name=layer.municipality_name,
            content=content,
            boundary_provenance=layer.boundary_provenance,
        )

    def _named_place_layer(
        self, layer_id: PointLayerId, code: str
    ) -> NamedPlaceLayerPublication | PublicationFailure | None:
        assert self._named_places is not None  # comprobado en `execute`
        spec = PUBLISHED_POINT_LAYERS[layer_id]
        try:
            layer = self._named_places.get_layer(code)
        except NamedPlaceLayerUnavailableError as error:
            return PublicationFailure(layer_id, code, f"sin capa: {error.reason}")
        if layer.municipality_code != code:
            return PublicationFailure(layer_id, code, "la capa declara otro municipio")
        if layer.method != spec.method:
            return PublicationFailure(layer_id, code, "la capa es de otro método")
        if not layer.points:
            # Sin puntos: colección vacía explícita; no pasa por la puerta (#86).
            return None
        try:
            content = PublishableLayer[PublishableNamedPlace](
                name=f"{layer_id}/{code}",
                items=tuple(PublishableNamedPlace(p, layer.provenance) for p in layer.points),
                layer_provenance=layer.provenance,
            )
        except NotRedistributableError as error:
            return PublicationFailure(layer_id, code, _not_redistributable(error.provenance))
        return NamedPlaceLayerPublication(
            spec=spec,
            municipality_code=code,
            municipality_name=layer.municipality_name,
            content=content,
            boundary_provenance=None,
            threshold_m=layer.threshold_m,
        )
