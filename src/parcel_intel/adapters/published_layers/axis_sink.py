"""Sink del eje aproximado de cada vía: `site/datos/ejes.json` (historia #1148, ADR 0184).

Una `FeatureCollection` con una `LineString` por eje (principal `n = 0`, ramales y partes con
el `n` de `vias.json`), en EPSG:4326 con 6 decimales, con el km de cada vértice y los huecos
como intervalos de km. Compacto, determinista, sin fecha de generación y con lista blanca de
claves en todos los niveles; ninguna cadena con forma de referencia catastral. Tope de peso
`AXES_MAX_BYTES`: por encima no se escribe. Todo o nada: los dos ficheros se escriben en
temporales antes de colocar ninguno con `os.replace`.
"""

import math
import os
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PROVENANCE_SUFFIX, PublishedLayerError
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.domain.livestock_trail import (
    LIVESTOCK_TRAIL_CHARACTER,
    LIVESTOCK_TRAIL_LICENSE,
)
from parcel_intel.domain.livestock_trail_route import PublishedAxisFile, RouteSet
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.published_axis import (
    NO_PUBLISHED_AXIS_REASONS,
    PUBLISHED_AXIS_FORMAT,
    PUBLISHED_AXIS_METHOD,
    PUBLISHED_AXIS_NOTICE,
    PUBLISHED_AXIS_SIMPLIFY_M,
    PublishedAxisError,
    PublishedAxisLine,
    check_published_axis_texts,
)
from parcel_intel.domain.published_type_text import public_text_problem
from parcel_intel.domain.strip_axis import (
    AXIS_DENSIFY_STEP_M,
    AXIS_METHOD,
    AXIS_ORIGIN_TIE_M,
    AXIS_PART_MAX_GAP_M,
    AXIS_SIMPLIFY_M,
)

FILENAME = "ejes.json"
AXES_MAX_BYTES = 300_000
"""Tope de `ejes.json` sin comprimir (CA6 de #1148)."""
LAYER_ID = "ejes"
SOURCE = "idem"
IDEM_LAYER = "Zonas:IDEM_MA_VIAS_PECUARIAS"

ROOT_KEYS = frozenset({"formato", "metodo", "aviso", "type", "features"})
FEATURE_KEYS = frozenset({"type", "geometry", "properties"})
GEOMETRY_KEYS = frozenset({"type", "coordinates"})
PROPERTY_KEYS = frozenset(
    {"via", "n", "tipo", "sale_de", "km_empalme_m", "longitud_eje_m", "km", "huecos"}
)
SIDECAR_KEYS = frozenset(
    {
        "fuente",
        "url",
        "capa_idem",
        "fecha_descarga",
        "procedencias",
        "licencia",
        "atribucion",
        "caracter",
        "redistribucion",
        "capa",
        "metodo",
        "metodo_eje",
        "transformacion",
        "aviso",
        "sin_eje",
        "textos",
    }
)


def _base_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _check_line(route_id: str, line: PublishedAxisLine) -> None:
    where = f"eje {route_id}~{line.number}"
    if len(line.points) < 2 or len(line.points) != len(line.km_m):
        raise PublishedLayerError(f"{where}: puntos y km no casan")
    if not (math.isfinite(line.length_m) and 0 < line.length_m < 1e6):
        raise PublishedLayerError(f"{where}: longitud no válida")
    if line.km_m[0] != 0.0 or abs(line.km_m[-1] - line.length_m) > 0.1:
        raise PublishedLayerError(f"{where}: el km no va de 0 a la longitud")
    if any(b < a for a, b in zip(line.km_m, line.km_m[1:], strict=False)):
        raise PublishedLayerError(f"{where}: km no creciente")
    for start, end in line.gaps_km_m:
        if not 0.0 <= start <= end <= line.km_m[-1]:
            raise PublishedLayerError(f"{where}: hueco fuera de la línea")


def _feature(route_id: str, line: PublishedAxisLine) -> dict[str, object]:
    _check_line(route_id, line)
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": to_lonlat(line.points)},
        "properties": {
            "via": route_id,
            "n": line.number,
            "tipo": line.kind,
            "sale_de": line.parent,
            "km_empalme_m": None
            if line.junction_km_m is None
            else round(float(line.junction_km_m), 2),
            "longitud_eje_m": round(float(line.length_m), 2),
            "km": list(line.km_m),
            "huecos": [[start, end] for start, end in line.gaps_km_m],
        },
    }


def _check_keys(document: dict[str, object]) -> None:
    if set(document) != ROOT_KEYS:
        raise PublishedLayerError(f"{FILENAME}: claves de la colección no admitidas")
    features = document["features"]
    if not isinstance(features, list):  # pragma: no cover - lo construye este módulo
        raise PublishedLayerError(f"{FILENAME}: features no es una lista")
    for feature in features:
        if (
            set(feature) != FEATURE_KEYS
            or set(feature["geometry"]) != GEOMETRY_KEYS
            or feature["geometry"]["type"] != "LineString"
            or set(feature["properties"]) != PROPERTY_KEYS
        ):
            raise PublishedLayerError(f"{FILENAME}: claves de un eje no admitidas")


def _provenances(routes: RouteSet) -> dict[str, dict[str, object]]:
    found: dict[str, set[tuple[str, str]]] = {}
    for route in routes.routes:
        for piece in route.pieces:
            found.setdefault(piece.municipality_code, set()).add(
                (_base_url(piece.provenance.url), piece.provenance.retrieved_at.isoformat())
            )
    result: dict[str, dict[str, object]] = {}
    for code in sorted(found):
        values = found[code]
        if len(values) != 1:
            raise PublishedLayerError(f"los trozos de {code} tienen procedencias distintas")
        [(url, retrieved)] = values
        result[code] = {"url": url, "fecha_descarga": retrieved}
    return result


def _sidecar(routes: RouteSet) -> dict[str, object]:
    validation = check_published_axis_texts()
    per_municipality = _provenances(routes)
    urls = {str(value["url"]) for value in per_municipality.values()}
    if len(urls) != 1:
        raise PublishedLayerError(f"{FILENAME}: los ejes salen de más de un servicio")
    [url] = urls
    reasons = Counter(reason for _, reason in routes.axis_failures)
    return {
        "fuente": SOURCE,
        "url": url,
        "capa_idem": IDEM_LAYER,
        "fecha_descarga": max(str(v["fecha_descarga"]) for v in per_municipality.values()),
        "procedencias": per_municipality,
        "licencia": LIVESTOCK_TRAIL_LICENSE,
        "atribucion": LIVESTOCK_TRAIL_LICENSE,
        "caracter": LIVESTOCK_TRAIL_CHARACTER,
        "redistribucion": Redistribution.PUBLIC.value,
        "capa": LAYER_ID,
        "metodo": PUBLISHED_AXIS_METHOD,
        "metodo_eje": {
            "metodo": AXIS_METHOD,
            "densificado_m": AXIS_DENSIFY_STEP_M,
            "simplificado_m": AXIS_SIMPLIFY_M,
            "encadenado_max_m": AXIS_PART_MAX_GAP_M,
            "origen": "calculado por publicar-vias desde el elemento completo de la IDEM de la "
            "caché (mismo cálculo que tramos-indicio)",
        },
        "transformacion": {
            "calculo": "esqueleto, km y huecos en EPSG:25830",
            "simplificado_publicacion_m": PUBLISHED_AXIS_SIMPLIFY_M,
            "simplificado_metodo": "Douglas-Peucker sobre el eje simplificado a "
            f"{AXIS_SIMPLIFY_M} m",
            "crs_publicado": "EPSG:4326, 6 decimales",
            "km": "metros sobre el eje sin simplificar a la tolerancia de publicación, 1 decimal",
            "sentido": "km 0 en el extremo oeste; si |ΔX| < "
            f"{AXIS_ORIGIN_TIE_M} m, en el de menor Y; en un ramal, en el empalme",
            "huecos": "tramos sin franja entre partes encadenadas, como segmento recto; "
            "cuentan en el km",
        },
        "aviso": PUBLISHED_AXIS_NOTICE,
        "sin_eje": {reason: reasons.get(reason, 0) for reason in NO_PUBLISHED_AXIS_REASONS},
        "textos": {
            "validado_por_fundador": validation.validated_by_founder.isoformat(),
            "url_validacion": validation.validation_url,
            "huella": validation.text_hash,
        },
    }


def axes_to_texts(routes: RouteSet) -> tuple[str, str]:
    """(`ejes.json`, `ejes.json.procedencia.json`) serializados, sin escribir nada."""
    try:
        check_published_axis_texts()
    except PublishedAxisError as error:
        raise PublishedLayerError(f"{FILENAME}: {error}") from error
    problem = public_text_problem(PUBLISHED_AXIS_NOTICE)
    if problem is not None:
        raise PublishedLayerError(f"{FILENAME}: aviso: {problem}")
    features = [
        _feature(axis.route_id, line)
        for axis in sorted(routes.axes, key=lambda a: a.route_id)
        for line in sorted(axis.lines, key=lambda line: line.number)
    ]
    if not features:
        raise PublishedLayerError(f"{FILENAME}: ningún eje que publicar")
    document: dict[str, object] = {
        "formato": PUBLISHED_AXIS_FORMAT,
        "metodo": PUBLISHED_AXIS_METHOD,
        "aviso": PUBLISHED_AXIS_NOTICE,
        "type": "FeatureCollection",
        "features": features,
    }
    _check_keys(document)
    sidecar = _sidecar(routes)
    if set(sidecar) != SIDECAR_KEYS:  # pragma: no cover - lo construye este módulo
        raise PublishedLayerError(f"{FILENAME}: claves de la procedencia no admitidas")
    text, sidecar_text = dump_compact(document), dump_provenance(sidecar)
    for content in (text, sidecar_text):
        if CADASTRAL_REFERENCE_RE.search(content):
            raise PublishedLayerError(f"{FILENAME}: un valor con forma de referencia catastral")
    return text, sidecar_text


class JsonLivestockTrailAxisSink:
    """Implementa `LivestockTrailAxisSink` sobre `root` (normalmente `site/datos`)."""

    def __init__(self, root: Path, size_limit_bytes: int = AXES_MAX_BYTES) -> None:
        self._root = root
        self._size_limit = size_limit_bytes

    def publish(self, routes: RouteSet) -> PublishedAxisFile:
        text, sidecar = axes_to_texts(routes)
        size = len(text.encode("utf-8"))
        if size > self._size_limit:
            raise PublishedLayerError(
                f"{FILENAME}: {size} bytes, por encima del tope de {self._size_limit}"
            )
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
        return PublishedAxisFile(
            path=FILENAME,
            size_bytes=size,
            axes=len(routes.axes),
            lines=sum(len(axis.lines) for axis in routes.axes),
        )
