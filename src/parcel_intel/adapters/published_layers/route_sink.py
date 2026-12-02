"""Sink de las vías pecuarias unidas: `site/datos/vias.json` (historia #404, ADR 0083).

Sin geometría (la ficha la toma de `vias_pecuarias/`), con listas blancas cerradas de claves
de la colección, de cada vía y de cada trozo, y su `vias.json.procedencia.json`. Compacto,
determinista y sin fecha de generación. Todo o nada: los dos ficheros se serializan y se
escriben en temporales antes de colocar ninguno con `os.replace`.

Desde #469 (ADR 0093) cada vía lleva `anchura_legal` (resultado, texto aprobado y anchuras con
la cita de su orden) y la procedencia, el bloque `anchura_legal` con las órdenes citadas. Última
barrera: listas blancas cerradas de la anchura, de cada valor y de cada cita, y ningún texto
con titularidad, referencias, localizadores, palabras vetadas ni la fórmula excluida.

Desde #523 (ADR 0099) cada vía lleva `estado_juridico` (la lista de ADR 0088 §1, siempre un
elemento) y la procedencia, el bloque `estado_juridico` con las disposiciones citadas. Última
barrera: `check_published_legal_status` por elemento, listas blancas del elemento, del acto y
del bloque, y la misma comprobación de texto público que la anchura.
"""

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PROVENANCE_SUFFIX, PublishedLayerError
from parcel_intel.adapters.published_layers.legal_status import (
    ACT_KEYS,
    ITEM_KEYS,
    SIDECAR_DISPOSITION_KEYS,
    legal_status_document,
    legal_status_sidecar,
)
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
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import banned_words_in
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
        "parte_en_ambito",
        "municipios",
        "trozos",
        "anchura_legal",
        "estado_juridico",
    }
)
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


def _route(route: LivestockTrailRoute) -> dict[str, object]:
    return {
        "id": route.route_id,
        "codigo_via": route.trail_code,
        "nombre": route.name,
        "tipo": route.trail_type,
        "longitud_idem_m": round(route.idem_length_m, 2),
        "parte_en_ambito": round(route.share_in_scope, 4),
        "municipios": list(route.municipalities),
        "trozos": [_piece(piece) for piece in route.pieces],
        "anchura_legal": _legal_width(route),
        "estado_juridico": _legal_status(route),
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


def _check_keys(document: dict[str, object]) -> None:
    if set(document) != COLLECTION_KEYS:
        raise PublishedLayerError("claves de la colección fuera de la lista blanca")
    vias = document["vias"]
    assert isinstance(vias, list)
    for via in vias:
        if set(via) != ROUTE_KEYS:
            raise PublishedLayerError(f"vía {via.get('id')}: claves fuera de la lista blanca")
        for trozo in via["trozos"]:
            if set(trozo) != PIECE_KEYS or set(trozo["procedencia"]) != PIECE_PROVENANCE_KEYS:
                raise PublishedLayerError(
                    f"vía {via['id']}: claves de un trozo fuera de la lista blanca"
                )
        _check_legal_width(via["id"], via["anchura_legal"])
        _check_legal_status(via["id"], via["estado_juridico"])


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
    folded = text.casefold()
    if banned_words_in(text) or any(term in folded for term in OWNERSHIP_TERMS):
        raise PublishedLayerError(f"{where}: {label} con una palabra vetada")
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise PublishedLayerError(
            f"{where}: {label} con algo con forma de referencia o localizador de parcela"
        )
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
    if set(block) != LEGAL_STATUS_SIDECAR_KEYS:
        raise PublishedLayerError("claves del bloque estado_juridico fuera de la lista blanca")
    dispositions = block["disposiciones"]
    assert isinstance(dispositions, list)
    for disposition in dispositions:
        if set(disposition) != set(SIDECAR_DISPOSITION_KEYS):
            raise PublishedLayerError("claves de una disposición citada fuera de la lista blanca")
    _check_public_text("procedencia", dump_compact(block), LEGAL_STATUS_LABEL)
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
    }


def routes_to_texts(routes: RouteSet) -> tuple[str, str]:
    """(`vias.json`, `vias.json.procedencia.json`) serializados, sin escribir nada."""
    document: dict[str, object] = {
        "metodo": routes.method,
        "criterio_astilla": _criterion(routes),
        "aviso": LIVESTOCK_TRAIL_CHARACTER,
        "atribucion": ATTRIBUTION,
        "municipios_ambito": list(routes.municipality_codes),
        "vias": [_route(route) for route in routes.routes],
    }
    _check_keys(document)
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
        text, sidecar = routes_to_texts(routes)
        self._root.mkdir(parents=True, exist_ok=True)
        temporaries: list[tuple[str, Path]] = []
        try:
            for content, name in ((text, FILENAME), (sidecar, FILENAME + PROVENANCE_SUFFIX)):
                fd, tmp_name = tempfile.mkstemp(dir=self._root, suffix=".tmp")
                temporaries.append((tmp_name, self._root / name))
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(content.encode("utf-8"))
            for tmp_name, target in temporaries:
                os.replace(tmp_name, target)
        finally:
            for tmp_name, _ in temporaries:
                Path(tmp_name).unlink(missing_ok=True)
        return PublishedRouteFile(path=FILENAME, size_bytes=len(text.encode("utf-8")))
