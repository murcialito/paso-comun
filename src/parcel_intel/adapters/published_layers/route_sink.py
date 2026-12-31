"""Sink de las vías pecuarias unidas: `site/datos/vias.json` (historia #404, ADR 0083).

Sin geometría (la ficha la toma de `vias_pecuarias/`), con listas blancas cerradas de claves
de la colección, de cada vía y de cada trozo, y su `vias.json.procedencia.json`. Compacto,
determinista y sin fecha de generación. Todo o nada: los dos ficheros se serializan y se
escriben en temporales antes de colocar ninguno con `os.replace`.

Desde #469 (ADR 0093) cada vía lleva `anchura_legal` (resultado, texto aprobado y anchuras con
la cita de su orden) y la procedencia, el bloque `anchura_legal` con las órdenes citadas. Última
barrera: listas blancas cerradas de la anchura, de cada valor y de cada cita, y ningún texto
con titularidad, referencias, localizadores, palabras vetadas ni la fórmula excluida.

Desde #523 (ADR 0103) cada vía lleva `estado_juridico` (la lista de ADR 0088 §1, siempre un
elemento) y la procedencia, el bloque `estado_juridico` con las disposiciones citadas. Última
barrera: `check_published_legal_status` por elemento, listas blancas del elemento, del acto y
del bloque, y la misma comprobación de texto público que la anchura.

Desde #522 (ADR 0100) cada vía lleva `divulgacion_tipo` ({tipo, texto, fuente}) y la
procedencia, el bloque `divulgacion_tipo` (método, marca de los textos y la cita del art. 4
completa). Última barrera: listas blancas cerradas, texto igual al aprobado de su clase, clase
coherente con el tipo de la vía, fuente igual a la cita del catálogo y ningún texto con
titularidad, referencias, localizadores ni palabras vetadas.

Desde #865 (modo Ruta del visor) cada vía lleva `longitud_eje_m`: la longitud del eje calculado
por `tramos-indicio` (ADR 0091), en metros con 2 decimales, o `null` si la vía no tiene eje. La
da el composition root (lector de los ficheros internos de `tramos-indicio`), sin recalcular. No
es `longitud_idem_m`, que es el perímetro del polígono de la IDEM.

Desde #906 (ADR 0160 §6 y §8) una vía con ejes secundarios (ramales y partes separadas) lleva
además `ejes_secundarios: [{n, tipo, sale_de, km_empalme_m, longitud_eje_m}]`, por número, tal
cual del fichero interno y sin recalcular. La clave solo existe en esas vías: el resto no cambia
de bytes.
`longitud_eje_m` sigue siendo la del eje principal.

Desde #1148 (ADR 0184) los dos datos salen de cada `LivestockTrailRoute` (`axis_length_m` y
`secondary_axes`), que rellena `publicar-vias` con el mismo cálculo que `tramos-indicio`; la
geometría del eje va aparte, en `ejes.json`. Las claves y la forma no cambian.
"""

import math
import re
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PROVENANCE_SUFFIX, PublishedLayerError
from parcel_intel.adapters.published_layers.legal_status import (
    ACT_KEYS,
    ITEM_KEYS,
    check_legal_status_sidecar_block,
    legal_status_document,
    legal_status_sidecar,
)
from parcel_intel.adapters.published_layers.staged_files import StagedFiles, stage
from parcel_intel.domain.livestock_trail import (
    LIVESTOCK_TRAIL_CHARACTER,
    LIVESTOCK_TRAIL_LICENSE,
)
from parcel_intel.domain.livestock_trail_route import (
    SLIVER_MEASURE,
    LivestockTrailRoute,
    PublishedRouteFile,
    RoutePiece,
    RouteSet,
)
from parcel_intel.domain.normative_citation import NormativeCitation, citation_payload
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_legal_status import (
    ROUTE_LEGAL_STATUS_METHOD,
    LegalStatusNotPublishableError,
    check_published_legal_status,
)
from parcel_intel.domain.published_legal_width import (
    PUBLISHED_LEGAL_WIDTH_METHOD,
    PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION,
    PublishedLegalWidth,
    PublishedOrderCitation,
    PublishedWidthValue,
)
from parcel_intel.domain.published_type_text import (
    PUBLISHED_TYPE_TEXT_METHOD,
    PUBLISHED_TYPE_TEXT_VALIDATION,
    TYPE_TEXT_CITATION_ID,
    PublishedTypeSource,
    PublishedTypeText,
    public_text_problem,
    published_type_text,
    render_type_text,
)
from parcel_intel.domain.strip_axis import AXIS_METHOD, SecondaryAxisSummary

AXIS_ORIGIN = (
    "calculado por publicar-vias desde la caché de la IDEM (mismo cálculo que tramos-indicio)"
)
AXIS_FILE = "ejes.json"
FILENAME = "vias.json"
LAYER_ID = "vias"
SOURCE = "idem"
ATTRIBUTION = LIVESTOCK_TRAIL_LICENSE

COLLECTION_KEYS = frozenset(
    {"metodo", "criterio_astilla", "aviso", "atribucion", "municipios_ambito", "vias"}
)
ROUTE_KEYS = frozenset(
    {
        "id",
        "codigo_via",
        "nombre",
        "tipo",
        "longitud_idem_m",
        "longitud_eje_m",
        "parte_en_ambito",
        "fuera_ambito_km_m",
        "municipios",
        "trozos",
        "anchura_legal",
        "estado_juridico",
        "divulgacion_tipo",
    }
)
SECONDARY_AXES_KEY = "ejes_secundarios"
SECONDARY_AXIS_KEYS = frozenset(
    {"n", "tipo", "sale_de", "km_empalme_m", "longitud_eje_m", "fuera_ambito_km_m"}
)
OUT_OF_SCOPE_KEY = "fuera_ambito_km_m"
TYPE_TEXT_KEYS = frozenset({"tipo", "texto", "fuente"})
TYPE_SOURCE_KEYS = frozenset({"norma", "articulo", "url"})
TYPE_TEXT_SIDECAR_KEYS = frozenset({"metodo", "textos", "cita"})
LEGAL_WIDTH_KEYS = frozenset({"resultado", "texto", "anchuras"})
LEGAL_WIDTH_VALUE_KEYS = frozenset({"tramo_orden", "estado", "metros", "minimo_m", "orden"})
ORDER_CITATION_KEYS = frozenset(
    {
        "identificador",
        "tipo",
        "fecha",
        "boletin",
        "url",
        "url_pdf",
        "fecha_descarga",
        "licencia",
        "atribucion",
    }
)
LEGAL_WIDTH_SIDECAR_KEYS = frozenset({"metodo", "textos", "municipios_con_orden", "ordenes"})
LEGAL_STATUS_SIDECAR_KEYS = frozenset(
    {"metodo", "textos", "uso", "municipios_con_fichero", "disposiciones"}
)
LEGAL_WIDTH_LABEL = "anchura legal"
LEGAL_STATUS_LABEL = "estado jurídico"
PIECE_KEYS = frozenset({"municipio", "id", "area_m2", "parte_del_tramo", "astilla", "procedencia"})
PIECE_PROVENANCE_KEYS = frozenset({"fuente", "url", "fecha_descarga", "licencia"})
FORBIDDEN_RE = re.compile(r"catastr|titular|propietari|refcat|referencia_catastral", re.IGNORECASE)
FORMULA_RE = re.compile(r"miteco|aproximativ", re.IGNORECASE)


def _piece_provenance(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
    }


def _piece(piece: RoutePiece) -> dict[str, object]:
    if (
        piece.provenance.source != SOURCE
        or piece.provenance.license != LIVESTOCK_TRAIL_LICENSE
        or piece.provenance.redistribution is not Redistribution.PUBLIC
    ):
        raise PublishedLayerError(
            f"trozo {piece.piece_id} de {piece.municipality_code}: procedencia no publicable"
        )
    return {
        "municipio": piece.municipality_code,
        "id": piece.piece_id,
        "area_m2": round(piece.area_m2, 2),
        "parte_del_tramo": round(piece.share_of_source, 4),
        "astilla": piece.sliver,
        "procedencia": _piece_provenance(piece.provenance),
    }


def _order(citation: PublishedOrderCitation) -> dict[str, object]:
    return {
        "identificador": citation.identifier,
        "tipo": citation.kind,
        "fecha": citation.order_date.isoformat(),
        "boletin": citation.bulletin,
        "url": citation.record_url,
        "url_pdf": citation.pdf_url,
        "fecha_descarga": citation.retrieved_at.isoformat(),
        "licencia": citation.license,
        "atribucion": citation.attribution,
    }


def _width_value(value: PublishedWidthValue) -> dict[str, object]:
    return {
        "tramo_orden": value.section,
        "estado": value.status,
        "metros": value.metres,
        "minimo_m": value.minimum_m,
        "orden": _order(value.order),
    }


def _legal_width(route: LivestockTrailRoute) -> dict[str, object]:
    width = route.legal_width
    if not isinstance(width, PublishedLegalWidth):
        raise PublishedLayerError(f"vía {route.route_id}: sin anchura legal")
    return {
        "resultado": width.outcome,
        "texto": width.text,
        "anchuras": [_width_value(value) for value in width.values],
    }


def _type_source(source: PublishedTypeSource) -> dict[str, object]:
    return {"norma": source.norm, "articulo": source.article, "url": source.url}


def _type_text(route: LivestockTrailRoute) -> dict[str, object]:
    """Serializa `divulgacion_tipo` y vuelve a comprobar (contra una entidad fabricada sin
    `__post_init__`) la barrera de texto y que el texto es el aprobado de su clase."""
    where = f"vía {route.route_id}: divulgación del tipo"
    type_text = route.type_text
    if not isinstance(type_text, PublishedTypeText):
        raise PublishedLayerError(f"vía {route.route_id}: sin divulgación del tipo")
    if not isinstance(type_text.text, str):
        raise PublishedLayerError(f"{where}: texto no válido")
    problem = public_text_problem(type_text.text)
    if problem is not None:
        raise PublishedLayerError(f"{where}: {problem}")
    try:
        approved = render_type_text(type_text.text_class)
    except ValueError:
        raise PublishedLayerError(f"{where}: clase no reconocida") from None
    if type_text.text != approved:
        raise PublishedLayerError(f"{where}: texto distinto del aprobado para su clase")
    source = type_text.source
    if source is not None and not isinstance(source, PublishedTypeSource):
        raise PublishedLayerError(f"{where}: fuente no válida")
    return {
        "tipo": type_text.trail_type,
        "texto": type_text.text,
        "fuente": None if source is None else _type_source(source),
    }


def _axis_length(route_id: str, value: float | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 < value < 1e6:
        raise PublishedLayerError(f"vía {route_id}: longitud del eje no válida")
    return round(float(value), 2)


def _out_of_scope(
    route: LivestockTrailRoute, number: int, length: float | None
) -> list[list[float]]:
    """#1156: km (m) del eje `number` fuera de la zona analizada, crecientes y dentro del eje."""
    intervals = dict(route.out_of_scope_km_m).get(number, ())
    if intervals and length is None:
        raise PublishedLayerError(f"vía {route.route_id}: tramos fuera de la zona sin eje")
    result: list[list[float]] = []
    previous = 0.0
    for a, b in intervals:
        if not (
            all(isinstance(v, float) and math.isfinite(v) for v in (a, b))
            and previous <= a < b
            and length is not None
            and b <= length + 0.1
        ):
            raise PublishedLayerError(f"vía {route.route_id}: tramos fuera de la zona no válidos")
        result.append([round(a, 1), round(b, 1)])
        previous = b
    return result


def _secondary_axes(
    route: LivestockTrailRoute, axes: Sequence[SecondaryAxisSummary], main_length: float | None
) -> list[dict[str, object]]:
    """`ejes_secundarios` de una vía: por número 1…n, un ramal con padre anterior (0 = principal)
    y km de empalme dentro del eje padre, una parte sin ellos. Los mensajes no repiten valores."""
    route_id = route.route_id
    where = f"vía {route_id}: ejes secundarios"
    if main_length is None:
        raise PublishedLayerError(f"{where} sin eje principal")
    lengths = {0: main_length}
    result: list[dict[str, object]] = []
    for expected, axis in enumerate(axes, start=1):
        if axis.number != expected or axis.kind not in ("ramal", "parte"):
            raise PublishedLayerError(f"{where}: numeración o tipo no válidos")
        length = axis.length_m
        if (
            isinstance(length, bool)
            or not isinstance(length, int | float)
            or not (math.isfinite(length) and 0 < length < 1e6)
        ):
            raise PublishedLayerError(f"{where}: longitud no válida")
        junction = axis.junction_km_m
        if axis.kind == "ramal":
            parent = axis.parent
            if (
                parent is None
                or isinstance(parent, bool)
                or not 0 <= parent < expected
                or junction is None
                or isinstance(junction, bool)
                or not math.isfinite(junction)
                or not 0 <= junction <= lengths[parent] + 0.01
            ):
                raise PublishedLayerError(f"{where}: empalme no válido")
            entry: dict[str, object] = {
                "n": axis.number,
                "tipo": axis.kind,
                "sale_de": parent,
                "km_empalme_m": round(float(junction), 2),
            }
        else:
            if axis.parent is not None or junction is not None:
                raise PublishedLayerError(f"{where}: una parte separada no sale de otro eje")
            entry = {"n": axis.number, "tipo": axis.kind, "sale_de": None, "km_empalme_m": None}
        entry["longitud_eje_m"] = round(float(length), 2)
        entry[OUT_OF_SCOPE_KEY] = _out_of_scope(route, axis.number, float(length))
        lengths[axis.number] = float(length)
        result.append(entry)
    return result


def _route(route: LivestockTrailRoute) -> dict[str, object]:
    document = _route_base(route)
    if route.secondary_axes:
        document[SECONDARY_AXES_KEY] = _secondary_axes(
            route,
            route.secondary_axes,
            _axis_length(route.route_id, route.axis_length_m),
        )
    return document


def _route_base(route: LivestockTrailRoute) -> dict[str, object]:
    return {
        "id": route.route_id,
        "codigo_via": route.trail_code,
        "nombre": route.name,
        "tipo": route.trail_type,
        "longitud_idem_m": round(route.idem_length_m, 2),
        "longitud_eje_m": _axis_length(route.route_id, route.axis_length_m),
        "parte_en_ambito": round(route.share_in_scope, 4),
        OUT_OF_SCOPE_KEY: _out_of_scope(route, 0, route.axis_length_m),
        "municipios": list(route.municipalities),
        "trozos": [_piece(piece) for piece in route.pieces],
        "anchura_legal": _legal_width(route),
        "estado_juridico": _legal_status(route),
        "divulgacion_tipo": _type_text(route),
    }


def _legal_status(route: LivestockTrailRoute) -> list[dict[str, object]]:
    items = route.legal_status
    if not items:
        raise PublishedLayerError(f"vía {route.route_id}: sin estado jurídico")
    for item in items:
        try:
            check_published_legal_status(item)
        except LegalStatusNotPublishableError as error:
            raise PublishedLayerError(
                f"vía {route.route_id}: {LEGAL_STATUS_LABEL}: {error.reason}"
            ) from error
    return legal_status_document(items)


def _base_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _criterion(routes: RouteSet) -> dict[str, object]:
    return {"anchura_media_max_m": routes.sliver_max_mean_width_m, "medida": SLIVER_MEASURE}


def _check_keys(document: dict[str, object], routes: RouteSet) -> None:
    if set(document) != COLLECTION_KEYS:
        raise PublishedLayerError("claves de la colección fuera de la lista blanca")
    vias = document["vias"]
    assert isinstance(vias, list)
    for via in vias:
        keys = set(via) - {SECONDARY_AXES_KEY}
        secondary = via.get(SECONDARY_AXES_KEY)
        if keys != ROUTE_KEYS or (
            SECONDARY_AXES_KEY in via
            and (
                not isinstance(secondary, list)
                or not secondary
                or any(set(axis) != SECONDARY_AXIS_KEYS for axis in secondary)
            )
        ):
            raise PublishedLayerError(f"vía {via.get('id')}: claves fuera de la lista blanca")
        for trozo in via["trozos"]:
            if set(trozo) != PIECE_KEYS or set(trozo["procedencia"]) != PIECE_PROVENANCE_KEYS:
                raise PublishedLayerError(
                    f"vía {via['id']}: claves de un trozo fuera de la lista blanca"
                )
        _check_legal_width(via["id"], via["anchura_legal"])
        _check_legal_status(via["id"], via["estado_juridico"])
    by_id = {route.route_id: route for route in routes.routes}
    source = _expected_type_source(routes)
    for via in vias:
        _check_type_text(via["id"], via["divulgacion_tipo"], by_id[via["id"]].trail_type, source)


def _check_legal_status(route_id: str, items: list[dict[str, object]]) -> None:
    """Listas blancas de cada elemento y de cada acto del estado jurídico, y última barrera del
    texto. Los mensajes nombran la vía y la clave, nunca el valor."""
    where = f"vía {route_id}: {LEGAL_STATUS_LABEL}"
    if not items:
        raise PublishedLayerError(f"{where}: sin elementos")
    for item in items:
        if set(item) != set(ITEM_KEYS):
            raise PublishedLayerError(f"{where}: claves de un elemento fuera de la lista blanca")
        acts = item["actos"]
        assert isinstance(acts, list)
        for act in acts:
            if set(act) != set(ACT_KEYS):
                raise PublishedLayerError(f"{where}: claves de un acto fuera de la lista blanca")
    _check_public_text(f"vía {route_id}", dump_compact(items), LEGAL_STATUS_LABEL)


def _type_citation(routes: RouteSet) -> NormativeCitation:
    citation = routes.type_text_source
    if not isinstance(citation, NormativeCitation) or citation.citation_id != TYPE_TEXT_CITATION_ID:
        raise PublishedLayerError(f"divulgación del tipo: sin la cita {TYPE_TEXT_CITATION_ID}")
    return citation


def _expected_type_source(routes: RouteSet) -> PublishedTypeSource:
    return PublishedTypeSource.from_citation(_type_citation(routes))


def _check_type_text(
    route_id: str, block: dict[str, object], trail_type: str, source: PublishedTypeSource
) -> None:
    """Listas blancas de `divulgacion_tipo` y de su fuente, clase coherente con el tipo de la
    vía y fuente igual a la cita del catálogo. Los mensajes nunca repiten el valor."""
    where = f"vía {route_id}: divulgación del tipo"
    if set(block) != TYPE_TEXT_KEYS:
        raise PublishedLayerError(f"{where}: claves fuera de la lista blanca")
    fuente = block["fuente"]
    if fuente is not None and (not isinstance(fuente, dict) or set(fuente) != TYPE_SOURCE_KEYS):
        raise PublishedLayerError(f"{where}: claves de la fuente fuera de la lista blanca")
    expected = published_type_text(trail_type, source)
    if (block["tipo"], block["texto"]) != (expected.trail_type, expected.text):
        raise PublishedLayerError(f"{where}: no corresponde al tipo de la vía")
    if fuente != (None if expected.source is None else _type_source(source)):
        raise PublishedLayerError(f"{where}: fuente distinta de la cita del catálogo")
    problem = public_text_problem(dump_compact(block))
    if problem is not None:
        raise PublishedLayerError(f"{where}: {problem}")


def _check_legal_width(route_id: str, block: dict[str, object]) -> None:
    """Listas blancas de la anchura legal, de cada valor y de cada cita, y última barrera del
    texto. Los mensajes nombran la vía y la clave, nunca el valor."""
    if set(block) != LEGAL_WIDTH_KEYS:
        raise PublishedLayerError(
            f"vía {route_id}: claves de anchura_legal fuera de la lista blanca"
        )
    values = block["anchuras"]
    assert isinstance(values, list)
    for value in values:
        if set(value) != LEGAL_WIDTH_VALUE_KEYS:
            raise PublishedLayerError(
                f"vía {route_id}: claves de una anchura fuera de la lista blanca"
            )
        if set(value["orden"]) != ORDER_CITATION_KEYS:
            raise PublishedLayerError(
                f"vía {route_id}: claves de una orden fuera de la lista blanca"
            )
    _check_public_text(f"vía {route_id}", dump_compact(block), LEGAL_WIDTH_LABEL)


def _check_public_text(where: str, text: str, label: str) -> None:
    problem = public_text_problem(text)
    if problem is not None:
        # «texto con …» → «anchura legal con …» (mensajes de #469, CA11, sin cambios) o
        # «estado jurídico con …» (#523).
        raise PublishedLayerError(f"{where}: {label} {problem.removeprefix('texto ')}")
    if FORMULA_RE.search(text):
        raise PublishedLayerError(f"{where}: {label} con una fuente no admitida")


def _legal_width_sidecar(routes: RouteSet) -> dict[str, object]:
    orders: dict[str, dict[str, object]] = {}
    for route in routes.routes:
        width = route.legal_width
        if width is None:
            raise PublishedLayerError(f"vía {route.route_id}: sin anchura legal")
        for value in width.values:
            citation = _order(value.order)
            previous = orders.setdefault(value.order.identifier, citation)
            if previous != citation:
                raise PublishedLayerError("una misma orden citada con datos distintos")
    validation = PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION
    cited = [orders[key] for key in sorted(orders)]
    for order in cited:
        if set(order) != ORDER_CITATION_KEYS:
            raise PublishedLayerError("claves de una orden citada fuera de la lista blanca")
    block: dict[str, object] = {
        "metodo": PUBLISHED_LEGAL_WIDTH_METHOD,
        "textos": {
            "validado_por_fundador": validation.validated_by_founder.isoformat(),
            "url_validacion": validation.validation_url,
            "huella": validation.text_hash,
        },
        "municipios_con_orden": list(routes.municipalities_with_order),
        "ordenes": cited,
    }
    if set(block) != LEGAL_WIDTH_SIDECAR_KEYS:
        raise PublishedLayerError("claves del bloque anchura_legal fuera de la lista blanca")
    _check_public_text("procedencia", dump_compact(block), LEGAL_WIDTH_LABEL)
    return block


def _legal_status_sidecar(routes: RouteSet) -> dict[str, object]:
    notes = routes.legal_status_notes
    if notes is None:
        raise PublishedLayerError("sin bloque de procedencia del estado jurídico")
    # `textos`, `uso` y `disposiciones`, tal cual de la serialización de los indicios (#399).
    block: dict[str, object] = {
        "metodo": ROUTE_LEGAL_STATUS_METHOD,
        **legal_status_sidecar(notes),
        "municipios_con_fichero": list(routes.municipalities_with_legal_status),
    }
    try:
        check_legal_status_sidecar_block(block, LEGAL_STATUS_SIDECAR_KEYS)
    except ValueError as error:
        raise PublishedLayerError(str(error)) from error
    _check_public_text("procedencia", dump_compact(block), LEGAL_STATUS_LABEL)
    return block


def _type_text_sidecar(routes: RouteSet) -> dict[str, object]:
    citation = _type_citation(routes)
    validation = PUBLISHED_TYPE_TEXT_VALIDATION
    if validation is None:
        raise PublishedLayerError("divulgación del tipo: textos sin marca de validación")
    block: dict[str, object] = {
        "metodo": PUBLISHED_TYPE_TEXT_METHOD,
        "textos": {
            "validado_por_fundador": validation.validated_by_founder.isoformat(),
            "url_validacion": validation.validation_url,
            "huella": validation.text_hash,
        },
        "cita": citation_payload(citation),
    }
    if set(block) != TYPE_TEXT_SIDECAR_KEYS:
        raise PublishedLayerError("claves del bloque divulgacion_tipo fuera de la lista blanca")
    problem = public_text_problem(dump_compact(block))
    if problem is not None:
        raise PublishedLayerError(f"procedencia: divulgación del tipo: {problem}")
    return block


def _municipality_provenances(routes: RouteSet) -> dict[str, dict[str, object]]:
    by_municipality: dict[str, set[tuple[str, str]]] = {}
    for route in routes.routes:
        for piece in route.pieces:
            by_municipality.setdefault(piece.municipality_code, set()).add(
                (piece.provenance.url, piece.provenance.retrieved_at.isoformat())
            )
    result: dict[str, dict[str, object]] = {}
    for code in sorted(by_municipality):
        values = by_municipality[code]
        if len(values) != 1:
            raise PublishedLayerError(f"los trozos de {code} tienen procedencias distintas")
        [(url, retrieved)] = values
        result[code] = {"url": url, "fecha_descarga": retrieved}
    return result


def _sidecar(routes: RouteSet) -> dict[str, object]:
    pieces = [piece for route in routes.routes for piece in route.pieces]
    if not pieces:
        raise PublishedLayerError("ninguna vía que publicar")
    bases = {_base_url(piece.provenance.url) for piece in pieces}
    if len(bases) != 1:
        raise PublishedLayerError("los trozos salen de más de un servicio")
    [base] = bases
    return {
        "fuente": SOURCE,
        "url": base,
        "fecha_descarga": max(piece.provenance.retrieved_at for piece in pieces).isoformat(),
        "licencia": LIVESTOCK_TRAIL_LICENSE,
        "atribucion": ATTRIBUTION,
        "aviso": LIVESTOCK_TRAIL_CHARACTER,
        "redistribucion": Redistribution.PUBLIC.value,
        "capa": LAYER_ID,
        "metodo": routes.method,
        "criterio_astilla": _criterion(routes),
        "procedencias": _municipality_provenances(routes),
        "procedencia_limites": {
            code: _piece_provenance(provenance) for code, provenance in routes.boundary_provenances
        },
        "anchura_legal": _legal_width_sidecar(routes),
        "estado_juridico": _legal_status_sidecar(routes),
        "divulgacion_tipo": _type_text_sidecar(routes),
        # #865 y #1148: de dónde sale `longitud_eje_m` y dónde está la geometría del eje.
        "longitud_eje": {"metodo": AXIS_METHOD, "origen": AXIS_ORIGIN, "fichero": AXIS_FILE},
    }


def routes_to_texts(routes: RouteSet) -> tuple[str, str]:
    """(`vias.json`, `vias.json.procedencia.json`) serializados, sin escribir nada. La
    longitud del eje y los ejes secundarios salen de cada vía (#1148)."""
    document: dict[str, object] = {
        "metodo": routes.method,
        "criterio_astilla": _criterion(routes),
        "aviso": LIVESTOCK_TRAIL_CHARACTER,
        "atribucion": ATTRIBUTION,
        "municipios_ambito": list(routes.municipality_codes),
        "vias": [_route(route) for route in routes.routes],
    }
    _check_keys(document, routes)
    sidecar = _sidecar(routes)
    text, sidecar_text = dump_compact(document), dump_provenance(sidecar)
    if FORBIDDEN_RE.search(text) or FORBIDDEN_RE.search(sidecar_text):
        raise PublishedLayerError(f"{FILENAME}: una clave o un valor no admitido")
    if FORMULA_RE.search(text) or FORMULA_RE.search(sidecar_text):
        raise PublishedLayerError(f"{FILENAME}: una fuente no admitida")
    return text, sidecar_text


class JsonLivestockTrailRouteSink:
    """Implementa `LivestockTrailRouteSink` sobre `root` (normalmente `site/datos`)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def publish(self, routes: RouteSet) -> PublishedRouteFile:
        return self.prepare(routes).commit()

    def prepare(self, routes: RouteSet) -> StagedFiles[PublishedRouteFile]:
        """Serializa, valida y escribe los dos ficheros en temporales, sin colocarlos (#1156)."""
        text, sidecar = routes_to_texts(routes)
        summary = PublishedRouteFile(path=FILENAME, size_bytes=len(text.encode("utf-8")))
        return stage(
            self._root, ((text, FILENAME), (sidecar, FILENAME + PROVENANCE_SUFFIX)), summary
        )
