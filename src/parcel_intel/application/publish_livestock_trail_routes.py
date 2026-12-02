"""Caso de uso: unir las vías pecuarias por `CD_VP` y publicarlas (historia #404, ADR 0083),
con la anchura legal de cada vía (historia #469, ADR 0093), su estado jurídico (historia #523,
ADR 0103) y la divulgación de su tipo (historia #522, ADR 0100).

1. `build_routes` sobre las capas municipales de la caché cruda (#36).
2. Comprueba, municipio a municipio, que lo publicado en `vias_pecuarias` tiene exactamente los
   mismos `(id, nombre, tipo)` que los trozos: si no, `RouteConsistencyError` (un trozo
   apuntaría a un id que no está en el mapa).
3. Comprueba la marca de los textos de la anchura legal y lee el dato curado de los 7
   municipios del ámbito (uno no válido falla aunque ninguna vía lo use).
4. Anchura legal por vía, con el `CD_MUNI` de su elemento de la IDEM: fuera del ámbito, «sin
   dato» sin clasificar el tipo; dentro, `match_idem_section` exacta. Cualquier fallo es
   `RouteLegalWidthError` con el municipio, el campo y el motivo.
5. Estado jurídico por vía (historia #523, ADR 0103): marca de los textos aprobados, dato
   curado de los 7 municipios del ámbito (uno no válido falla aunque ninguna vía lo use) y
   `route_legal_statuses` con el `CD_MUNI` del tramo. Cualquier fallo es
   `RouteLegalStatusError`. El orden anchura → estado es fijo.
6. Divulgación del tipo (#522): comprueba la marca de sus textos, lee el catálogo normativo
   y comprueba la cita del art. 4 (líneas literales y cifras); por vía, el texto de su clase
   (`sin_dato` si el tipo es ausente o desconocido, sin fallar). Cualquier fallo es
   `RouteTypeTextError` con el campo y el motivo.
7. Puerta de redistribución (`PublishableLayer`, ADR 0028).
8. Solo entonces escribe. Antes de ese punto no se escribe nada.
"""

from collections.abc import Sequence
from dataclasses import replace

from parcel_intel.application.associate_legal_statuses import (
    AssociateLegalStatusesUseCase,
    MunicipalLegalStatusFailure,
)
from parcel_intel.domain.legal_status import TrailLegalStatus
from parcel_intel.domain.legal_width import (
    InvalidLegalWidthError,
    LegalWidthCatalog,
    match_idem_section,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.livestock_trail_route import (
    LivestockTrailRoute,
    PublishedRouteFile,
    RouteConsistencyError,
    RouteLegalStatusError,
    RouteLegalWidthError,
    RoutePiece,
    RouteSet,
    RouteTypeTextError,
    build_routes,
)
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_legal_status import (
    LegalStatusNotPublishableError,
    check_published_legal_status_texts,
    legal_status_notes,
    route_legal_statuses,
)
from parcel_intel.domain.published_legal_width import (
    NO_LEGAL_WIDTH,
    PublishedLegalWidth,
    PublishedLegalWidthError,
    check_published_legal_width_texts,
    published_legal_width,
)
from parcel_intel.domain.published_type_text import (
    PublishedTypeTextError,
    check_published_type_texts,
    check_type_text_citation,
    published_type_text,
    type_text_citation,
)
from parcel_intel.ports.errors import LegalWidthCatalogFileError, NormativeCatalogFileError
from parcel_intel.ports.legal_width_catalog import LegalWidthCatalogPort
from parcel_intel.ports.livestock_trail_route_sink import LivestockTrailRouteSink
from parcel_intel.ports.normative_catalog_source import NormativeCatalogSource
from parcel_intel.ports.published_trail_layers import PublishedTrailLayerSource

ROUTE_LAYER_NAME = "vias"


def _ids(values: set[str]) -> str:
    return ", ".join(sorted(values)) if values else "ninguno"


REASON_UNKNOWN_TYPE = "un tramo de la IDEM tiene un DS_TIPO desconocido"
REASON_NO_LEGAL_STATUS = "ninguna vía con estado jurídico"


class PublishLivestockTrailRoutesUseCase:
    def __init__(
        self,
        published: PublishedTrailLayerSource,
        sink: LivestockTrailRouteSink,
        legal_widths: LegalWidthCatalogPort,
        legal_statuses: AssociateLegalStatusesUseCase,
        normative: NormativeCatalogSource,
    ) -> None:
        self._published = published
        self._sink = sink
        self._legal_widths = legal_widths
        self._legal_statuses = legal_statuses
        self._normative = normative

    def _with_legal_statuses(self, route_set: RouteSet) -> RouteSet:
        try:
            check_published_legal_status_texts()
        except LegalStatusNotPublishableError as error:
            raise RouteLegalStatusError(None, error.reason) from error
        loaded: dict[str, tuple[TrailLegalStatus, ...] | None] = {}
        for code in HITO_MUNICIPALITY_CODES:
            result = self._legal_statuses.load_statuses(code)
            if isinstance(result, MunicipalLegalStatusFailure):
                raise RouteLegalStatusError(code, result.reason)
            loaded[code] = result
        routes: list[LivestockTrailRoute] = []
        for route in route_set.routes:
            code = route.idem_municipality_code
            try:
                status = route_legal_statuses(
                    route.route_id,
                    route.trail_code,
                    route.name,
                    route.trail_type,
                    code,
                    loaded.get(code),
                )
            except UnknownLivestockTrailTypeError as error:
                raise RouteLegalStatusError(code, REASON_UNKNOWN_TYPE) from error
            except LegalStatusNotPublishableError as error:
                raise RouteLegalStatusError(code, error.reason) from error
            routes.append(replace(route, legal_status=status))
        notes = legal_status_notes([route.legal_status or () for route in routes])
        if notes is None:
            raise RouteLegalStatusError(None, REASON_NO_LEGAL_STATUS)
        with_file = tuple(sorted(code for code, value in loaded.items() if value is not None))
        return replace(
            route_set,
            routes=tuple(routes),
            municipalities_with_legal_status=with_file,
            legal_status_notes=notes,
        )

    def _catalogs(self) -> dict[str, LegalWidthCatalog | None]:
        catalogs: dict[str, LegalWidthCatalog | None] = {}
        for code in HITO_MUNICIPALITY_CODES:
            try:
                catalogs[code] = self._legal_widths.get_catalog(code)
            except LegalWidthCatalogFileError as error:
                raise RouteLegalWidthError(code, error.detail) from error
        return catalogs

    @staticmethod
    def _legal_width(
        route: LivestockTrailRoute, catalogs: dict[str, LegalWidthCatalog | None]
    ) -> PublishedLegalWidth:
        code = route.idem_municipality_code
        if code not in catalogs:
            return NO_LEGAL_WIDTH
        catalog = catalogs[code]
        try:
            match = match_idem_section(
                code, route.trail_code, route.name, route.trail_type, catalog
            )
            return published_legal_width(match, catalog)
        except UnknownLivestockTrailTypeError as error:
            raise RouteLegalWidthError(code, REASON_UNKNOWN_TYPE) from error
        except InvalidLegalWidthError as error:
            raise RouteLegalWidthError(code, str(error)) from error
        except PublishedLegalWidthError as error:
            raise RouteLegalWidthError(code, error.reason) from error

    def _with_legal_widths(self, route_set: RouteSet) -> RouteSet:
        try:
            check_published_legal_width_texts()
        except PublishedLegalWidthError as error:
            raise RouteLegalWidthError(None, error.reason) from error
        catalogs = self._catalogs()
        routes = tuple(
            replace(route, legal_width=self._legal_width(route, catalogs))
            for route in route_set.routes
        )
        with_order = tuple(sorted(code for code, catalog in catalogs.items() if catalog))
        return replace(route_set, routes=routes, municipalities_with_order=with_order)

    def _with_type_texts(self, route_set: RouteSet) -> RouteSet:
        try:
            check_published_type_texts()
        except PublishedTypeTextError as error:
            raise RouteTypeTextError(error.reason) from error
        try:
            catalog = self._normative.catalog()
        except NormativeCatalogFileError as error:
            raise RouteTypeTextError(str(error)) from error
        try:
            source = check_type_text_citation(catalog)
            citation = type_text_citation(catalog)
            routes = tuple(
                replace(route, type_text=published_type_text(route.trail_type, source))
                for route in route_set.routes
            )
        except PublishedTypeTextError as error:
            raise RouteTypeTextError(error.reason) from error
        return replace(route_set, routes=routes, type_text_source=citation)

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
        route_set = self._with_legal_widths(route_set)
        route_set = self._with_legal_statuses(route_set)
        route_set = self._with_type_texts(route_set)
        PublishableLayer[RoutePiece](
            name=ROUTE_LAYER_NAME,
            items=tuple(piece for route in route_set.routes for piece in route.pieces),
        )
        return route_set, self._sink.publish(route_set)
