"""Caso de uso: unir las vías pecuarias por `CD_VP` y publicarlas (historia #404, ADR 0083).

1. `build_routes` sobre las capas municipales de la caché cruda (#36).
2. Comprueba, municipio a municipio, que lo publicado en `vias_pecuarias` tiene exactamente los
   mismos `(id, nombre, tipo)` que los trozos: si no, `RouteConsistencyError` (un trozo
   apuntaría a un id que no está en el mapa).
3. Puerta de redistribución (`PublishableLayer`, ADR 0028).
4. Solo entonces escribe. Antes de ese punto no se escribe nada.
"""

from collections.abc import Sequence

from parcel_intel.domain.livestock_trail_route import (
    PublishedRouteFile,
    RouteConsistencyError,
    RoutePiece,
    RouteSet,
    build_routes,
)
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.ports.livestock_trail_route_sink import LivestockTrailRouteSink
from parcel_intel.ports.published_trail_layers import PublishedTrailLayerSource

ROUTE_LAYER_NAME = "vias"


def _ids(values: set[str]) -> str:
    return ", ".join(sorted(values)) if values else "ninguno"


class PublishLivestockTrailRoutesUseCase:
    def __init__(self, published: PublishedTrailLayerSource, sink: LivestockTrailRouteSink) -> None:
        self._published = published
        self._sink = sink

    def _check_published(self, route_set: RouteSet) -> None:
        pieces_by_municipality: dict[str, dict[str, tuple[str, str]]] = {
            code: {} for code in route_set.municipality_codes
        }
        for route in route_set.routes:
            for piece in route.pieces:
                pieces_by_municipality[piece.municipality_code][piece.piece_id] = (
                    piece.name,
                    piece.trail_type,
                )
        for code in route_set.municipality_codes:
            expected = pieces_by_municipality[code]
            published = self._published.read("vias_pecuarias", code)
            if published is None:
                if expected:
                    raise RouteConsistencyError(code, "sin capa publicada")
                continue
            actual: dict[str, tuple[str | None, str | None]] = {}
            for element in published:
                if element.identifier is None:
                    raise RouteConsistencyError(code, "un elemento publicado no tiene id")
                if element.identifier in actual:
                    raise RouteConsistencyError(
                        code, f"id publicado repetido: {element.identifier}"
                    )
                actual[element.identifier] = (element.name, element.trail_type)
            extra = set(actual) - set(expected)
            missing = set(expected) - set(actual)
            changed = {
                identifier
                for identifier in set(actual) & set(expected)
                if actual[identifier] != expected[identifier]
            }
            if extra or missing or changed:
                raise RouteConsistencyError(
                    code,
                    f"sobran: {_ids(extra)}; faltan: {_ids(missing)}; "
                    f"cambian nombre o tipo: {_ids(changed)}",
                )

    def execute(
        self, layers: Sequence[MunicipalLivestockTrailLayer]
    ) -> tuple[RouteSet, PublishedRouteFile]:
        route_set = build_routes(layers)
        self._check_published(route_set)
        PublishableLayer[RoutePiece](
            name=ROUTE_LAYER_NAME,
            items=tuple(piece for route in route_set.routes for piece in route.pieces),
        )
        return route_set, self._sink.publish(route_set)
