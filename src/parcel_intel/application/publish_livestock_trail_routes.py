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
7. Ejes (historia #1148, ADR 0184): por vía, `anejo` o `tipo_desconocido` según
   `LIVESTOCK_TRAIL_TYPE_ROLE`; si no, `element_axis` del elemento completo de la IDEM (el
   mismo cálculo que `tramos-indicio`). Rellena `axis_length_m`, `secondary_axes` y los ejes
   publicables. Si hay ficheros internos de `tramos-indicio` (`recorded_axes`), cada vía que
   traigan debe dar la misma longitud y los mismos ejes secundarios a 0,01 m; si no,
   `RouteAxisMismatchError`. Después, los contactos entre vías (historia #1151, ADR 0185):
   `trail_contacts` sobre la franja completa de la IDEM y el eje publicado de cada vía con
   eje (los anejos y las vías sin eje no entran).
8. Puerta de redistribución (`PublishableLayer`, ADR 0028).
9. Solo entonces escribe: primero `ejes.json`, después `vias.json`. Antes de ese punto no se
   escribe nada.
"""

import unicodedata
from collections.abc import Sequence
from dataclasses import replace

from parcel_intel.application.associate_legal_statuses import (
    AssociateLegalStatusesUseCase,
    MunicipalLegalStatusFailure,
)
from parcel_intel.application.route_axes import element_axis
from parcel_intel.domain.axis_scope import ScopeIndex, axes_out_of_scope
from parcel_intel.domain.legal_status import TrailLegalStatus
from parcel_intel.domain.legal_width import (
    InvalidLegalWidthError,
    LegalWidthCatalog,
    match_idem_section,
)
from parcel_intel.domain.livestock_trail import (
    LIVESTOCK_TRAIL_TYPE_ROLE,
    LivestockTrail,
    UnknownLivestockTrailTypeError,
)
from parcel_intel.domain.livestock_trail_route import (
    LivestockTrailRoute,
    PublishedAxisFile,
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
from parcel_intel.domain.published_axis import (
    NoPublishedAxisReason,
    PublishedRouteAxis,
    RecordedAxes,
    RouteAxisMismatchError,
    check_published_axis_texts,
    no_axis_reason,
    published_axis,
    secondary_summaries,
)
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
from parcel_intel.domain.strip_axis import AxisFailure, SecondaryAxisSummary
from parcel_intel.domain.trail_contacts import ContactStrip, trail_contacts
from parcel_intel.ports.errors import LegalWidthCatalogFileError, NormativeCatalogFileError
from parcel_intel.ports.legal_width_catalog import LegalWidthCatalogPort
from parcel_intel.ports.livestock_trail_axis_sink import LivestockTrailAxisSink
from parcel_intel.ports.livestock_trail_route_sink import LivestockTrailRouteSink
from parcel_intel.ports.normative_catalog_source import NormativeCatalogSource
from parcel_intel.ports.published_trail_layers import PublishedTrailLayerSource
from parcel_intel.ports.strip_skeleton import StripSkeletonPort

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
        skeleton: StripSkeletonPort,
        axis_sink: LivestockTrailAxisSink,
        recorded_axes: Sequence[RecordedAxes] = (),
    ) -> None:
        self._published = published
        self._sink = sink
        self._legal_widths = legal_widths
        self._legal_statuses = legal_statuses
        self._normative = normative
        self._skeleton = skeleton
        self._axis_sink = axis_sink
        self._recorded_axes = tuple(recorded_axes)

    def _with_axes(
        self, route_set: RouteSet, layers: Sequence[MunicipalLivestockTrailLayer]
    ) -> RouteSet:
        sources: dict[str, LivestockTrail] = {}
        for layer in layers:
            for piece in layer.trails:
                sources.setdefault(piece.source.trail_code, piece.source)
        routes: list[LivestockTrailRoute] = []
        axes: list[PublishedRouteAxis] = []
        failures: list[tuple[str, NoPublishedAxisReason]] = []
        scope = ScopeIndex(
            tuple(ring for layer in layers for ring in layer.municipality.geometry.rings)
        )
        for route in route_set.routes:
            trail_type = unicodedata.normalize("NFC", route.trail_type.strip())
            role = LIVESTOCK_TRAIL_TYPE_ROLE.get(trail_type)
            if role is None or role == "anejo":
                failures.append((route.route_id, "anejo" if role else "tipo_desconocido"))
                routes.append(route)
                continue
            axis = element_axis(sources[route.trail_code], self._skeleton)
            if isinstance(axis, AxisFailure):
                failures.append((route.route_id, no_axis_reason(axis)))
                routes.append(route)
                continue
            published = published_axis(axis)
            routes.append(
                replace(
                    route,
                    axis_length_m=axis.length_m,
                    secondary_axes=secondary_summaries(axis),
                    out_of_scope_km_m=axes_out_of_scope(published.lines, scope),
                )
            )
            axes.append(published)
        by_route = {route.route_id: route for route in routes}
        contacts, summary = trail_contacts(
            [
                ContactStrip(
                    axis.route_id, sources[by_route[axis.route_id].trail_code].geometry, axis
                )
                for axis in axes
            ]
        )
        with_axes = replace(
            route_set,
            routes=tuple(routes),
            axes=tuple(axes),
            axis_failures=tuple(failures),
            contacts=contacts,
            contact_summary=summary,
        )
        self._check_recorded(with_axes)
        return with_axes

    def _check_recorded(self, route_set: RouteSet) -> None:
        """CA2 de #1148: lo calculado, a 0,01 m, frente a los ficheros de `tramos-indicio`."""
        by_id = {route.route_id: route for route in route_set.routes}
        for recorded in self._recorded_axes:
            secondary = dict(recorded.secondary)
            for via, length in recorded.lengths:
                route = by_id.get(via)
                if route is None:
                    raise RouteAxisMismatchError(recorded.municipality_code)
                computed = route.axis_length_m
                if (None if computed is None else _cm(computed)) != length or _rounded(
                    route.secondary_axes
                ) != _rounded(secondary.get(via, ())):
                    raise RouteAxisMismatchError(recorded.municipality_code)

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
    ) -> tuple[RouteSet, PublishedRouteFile, PublishedAxisFile]:
        route_set = build_routes(layers)
        self._check_published(route_set)
        route_set = self._with_legal_widths(route_set)
        route_set = self._with_legal_statuses(route_set)
        route_set = self._with_type_texts(route_set)
        check_published_axis_texts()
        route_set = self._with_axes(route_set, layers)
        PublishableLayer[RoutePiece](
            name=ROUTE_LAYER_NAME,
            items=tuple(piece for route in route_set.routes for piece in route.pieces),
        )
        # #1156: los cuatro ficheros se serializan, validan y escriben en temporales antes de
        # colocar ninguno; si falla uno, se borran todos y lo publicado no cambia.
        axes = self._axis_sink.prepare(route_set)
        try:
            routes = self._sink.prepare(route_set)
        except BaseException:
            axes.discard()
            raise
        try:
            axis_file = axes.commit()
        except BaseException:
            routes.discard()
            raise
        return route_set, routes.commit(), axis_file


def _cm(value: float) -> float:
    return round(value, 2) + 0.0


def _rounded(
    axes: Sequence[SecondaryAxisSummary],
) -> tuple[tuple[int, str, int | None, float | None, float], ...]:
    return tuple(
        (
            a.number,
            a.kind,
            a.parent,
            None if a.junction_km_m is None else _cm(a.junction_km_m),
            _cm(a.length_m),
        )
        for a in axes
    )
