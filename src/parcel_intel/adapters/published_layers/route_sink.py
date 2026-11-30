"""Sink de las vías pecuarias unidas: `site/datos/vias.json` (historia #404, ADR 0083).

Sin geometría (la ficha la toma de `vias_pecuarias/`), con listas blancas cerradas de claves
de la colección, de cada vía y de cada trozo, y su `vias.json.procedencia.json`. Compacto,
determinista y sin fecha de generación. Todo o nada: los dos ficheros se serializan y se
escriben en temporales antes de colocar ninguno con `os.replace`.
"""

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PROVENANCE_SUFFIX, PublishedLayerError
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
from parcel_intel.domain.provenance import Provenance, Redistribution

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
    }
)
PIECE_KEYS = frozenset({"municipio", "id", "area_m2", "parte_del_tramo", "astilla", "procedencia"})
PIECE_PROVENANCE_KEYS = frozenset({"fuente", "url", "fecha_descarga", "licencia"})
FORBIDDEN_RE = re.compile(r"catastr|titular|propietari|refcat|referencia_catastral", re.IGNORECASE)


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
    }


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
