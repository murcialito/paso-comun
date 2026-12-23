"""Paquete de evidencia por indicio publicado para el backoffice de revisión (historia #563,
ADR de #513, que desarrolla para los indicios los ADR 0078, 0080 y 0097).

El elemento revisable es la feature publicada de `site/datos/discrepancias/<ine>.geojson`
(formato `indicios_por_tramo@1`), identificada por su `id` (`tramo_id`). Solo se lee **lo
publicado**: ni el informe interno, ni Catastro, ni SIGPAC, ni el fichero interno de tramos.

- `ReviewableIndicio` es lo que entra en la huella, parseado de las propiedades publicadas con
  motivos de fallo fijos (nunca el valor leído).
- `indicio_fingerprint` (`huella_indicio@1`) es el sha256 de una **lista blanca** de campos
  sustantivos: no caduca por un retoque de texto, una URL, una atribución, una fecha de descarga,
  `ids_anteriores` ni por las claves que añadan historias posteriores; sí por la geometría, los
  km, el tipo, la confianza, las fuentes, los valores de la convergencia, el estado jurídico o el
  vuelo de las imágenes.
- `build_indicio_package` y `build_indicio_index` componen los documentos `paquete_indicio@1` e
  `indice_paquetes_indicios@1`; `indicio_package_problems` es la última barrera sobre el
  documento ya serializado (lista blanca de claves y tipos y, en toda cadena, formas de
  referencia catastral, localizador de parcela, DNI/NIE/NIF, ids internos `ti-…` y palabras
  vetadas). Sus mensajes nombran la ruta, nunca el valor.

Todo en EPSG:4326 tal como se publica; las cajas del entorno son aritmética simple. Solo stdlib.
"""

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final, Literal

from parcel_intel.domain.evidence_package import TAX_ID_RE
from parcel_intel.domain.indicio_images import INDICIO_IMAGE_ALT_TEXT
from parcel_intel.domain.indicio_stretches import STRETCH_ID_RE
from parcel_intel.domain.indicio_union_types import REST_PROPERTY, UNION_PROPERTY, UnionOrigin
from parcel_intel.domain.kit_campo import (
    ALLOWED_PROPERTIES,
    KitGeometry,
    PublishedLayerFile,
    forbidden_property_keys,
)
from parcel_intel.domain.package_marker import marker_point, marker_problems
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.review_imagery import (
    REVIEW_IMAGERY_KEY,
    REVIEW_IMAGERY_METHOD,
    ReviewImagery,
)
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_EVIDENCE_KIND,
    without_approved_street_citation,
)

INDICIO_PACKAGE_SCHEMA: Final = "paquete_indicio@1"
INDICIO_INDEX_SCHEMA: Final = "indice_paquetes_indicios@1"
INDICIO_FINGERPRINT_METHOD: Final = "huella_indicio@1"
INDICIO_INDEX_FILE_NAME: Final = "indice.json"
INDICIO_PACKAGE_MAX_BYTES: Final = 2_000_000
ENTORNO_GRADOS: Final = 0.003
"""Margen, en grados, con el que se amplía la caja del tramo para el entorno (≈ 250-330 m).
Valor inicial a revisar con el fundador (ADR de #513)."""

REVIEW_OUTPUT_KEYS: Final = frozenset({"revision", "campo", "informativo"})
"""Propiedades con el resultado de la revisión o del campo (#735, ADR 0129) y la capa
informativa que sale de la revisión (#825, ADR 0145): fuera del paquete del backoffice, para
que la revisión siga siendo ciega."""
PACKAGE_EXCLUDED_KEYS: Final = REVIEW_OUTPUT_KEYS | {UNION_PROPERTY, REST_PROPERTY, "recorrido"}
"""Propiedades que no van a `propiedades` del paquete: las de #735, el bloque `union` de un
tramo unido (#759, ADR 0133 §5) y el `resto_union` de un resto (#930, ADR 0163 §4), que van al
índice como `origenes`, y el `recorrido` (#880, ADR 0155): la serie de vuelos es del
reproductor del visor, no de la revisión."""

TRAMO_ID_RE: Final = re.compile(r"^[0-9a-f]{16}(-[1-9][0-9]*)?$")
"""Forma de un `tramo_id` (y de un id público de indicio): 16 hex y, si lo lleva, `-N`."""

ENTORNO_LAYERS: Final[tuple[Literal["vias_pecuarias", "camino_actual"], ...]] = (
    "vias_pecuarias",
    "camino_actual",
)
ENTORNO_NO_LAYER: Final = "capa {capa} no publicada para el municipio"

_MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

Scalar = str | int | float | bool | None


class InvalidIndicioError(ValueError):
    """Una feature publicada no se puede revisar. El motivo es fijo: nunca lleva valores."""


@dataclass(frozen=True)
class PublishedIndicioFeature:
    identifier: str | None
    geometry: Mapping[str, object] | None  # GeoJSON EPSG:4326 tal como se publica
    properties: Mapping[str, object]


@dataclass(frozen=True)
class PublishedIndicioFile:
    """`site/datos/discrepancias/<ine>.geojson` con los campos de su colección."""

    municipality_code: str
    municipality_name: str
    format: str | None
    notice: str
    attribution: tuple[str, ...]
    provenance: Mapping[str, object]
    features: tuple[PublishedIndicioFeature, ...]
    # `tramo_id` que vienen solo de la colección revisable interna (#870, ADR 0153): no están
    # publicados. Quien necesite «lo publicado» (cruces, huella de publicación) los filtra.
    retired_by_review: frozenset[str] = frozenset()


# --- Parseo de lo publicado (motivos fijos) -----------------------------------------------


def _fail(position: int, reason: str) -> InvalidIndicioError:
    return InvalidIndicioError(f"elemento {position}: {reason}")


def _object(value: object, position: int, reason: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise _fail(position, reason)
    return value


def _array(value: object, position: int, reason: str) -> list[object]:
    if not isinstance(value, list):
        raise _fail(position, reason)
    return value


def _string(value: object, position: int, reason: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _fail(position, reason)
    return value


def _string_or_none(value: object, position: int, reason: str) -> str | None:
    if value is None:
        return None
    return _string(value, position, reason)


def _number(value: object, position: int, reason: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise _fail(position, reason)
    return float(value)


def _number_or_none(value: object, position: int, reason: str) -> float | None:
    return None if value is None else _number(value, position, reason)


def _scalar(value: object, position: int, reason: str) -> Scalar:
    if value is None or isinstance(value, str | bool):
        return value
    if isinstance(value, int | float) and math.isfinite(value):
        return value
    raise _fail(position, reason)


Coordinate = tuple[float, float]


def _coordinates(value: object, depth: int, position: int) -> list[object]:
    """Convierte coordenadas GeoJSON a listas `[lon, lat]` (profundidad `depth` de listas)."""
    if depth == 0:
        if (
            not isinstance(value, list)
            or len(value) < 2
            or not all(
                not isinstance(n, bool) and isinstance(n, int | float) and math.isfinite(n)
                for n in value[:2]
            )
        ):
            raise _fail(position, "coordenada no válida")
        return [value[0], value[1]]
    if not isinstance(value, list) or not value:
        raise _fail(position, "geometría vacía o no válida")
    return [_coordinates(item, depth - 1, position) for item in value]


def geometry_parts(
    geometry: Mapping[str, object] | None, position: int
) -> tuple[list[object], list[object]]:
    """`(líneas, polígonos)` de una geometría publicada, como listas de `[lon, lat]`."""
    if geometry is None:
        raise _fail(position, "sin geometría")
    kind = geometry.get("type")
    raw = geometry.get("coordinates")
    if kind == "LineString":
        return [_coordinates(raw, 1, position)], []
    if kind == "MultiLineString":
        return list(_coordinates(raw, 2, position)), []
    if kind == "Polygon":
        return [], [_coordinates(raw, 2, position)]
    if kind == "MultiPolygon":
        return [], list(_coordinates(raw, 3, position))
    raise _fail(position, "tipo de geometría no admitido")


@dataclass(frozen=True)
class ReviewableIndicio:
    """Lo que entra en la huella: la feature publicada, parseada. Los textos, URL,
    atribuciones y fechas quedan fuera a propósito."""

    municipality_code: str
    tramo_id: str
    indicio: str
    lines: tuple[object, ...]
    polygons: tuple[object, ...]
    kind: str
    confidence: str
    criterion: str
    evidence: tuple[tuple[str | None, str | None, Scalar], ...]  # (papel, origen, anio)
    stretch: Mapping[str, Scalar]
    convergence_method: str
    convergence_criterion: str
    convergence_rows: tuple[tuple[str, str, str, Scalar], ...]  # fuente, tipo, valor, año
    legal_status: tuple[Mapping[str, object], ...] | None
    images: tuple[tuple[str, str], ...]  # (franja, periodo)
    feature: PublishedIndicioFeature = field(compare=False)
    # Orígenes de un tramo unido por fuente de contraste (#759, ADR 0133); () si no lo es. No
    # entra en la huella.
    origins: tuple[UnionOrigin, ...] = ()

    def bbox(self) -> tuple[float, float, float, float]:
        points = list(_points(self.lines)) + list(_points(self.polygons))
        lons = [p[0] for p in points]
        lats = [p[1] for p in points]
        return (min(lons), min(lats), max(lons), max(lats))


def _points(value: object) -> Sequence[Coordinate]:
    found: list[Coordinate] = []
    if isinstance(value, list | tuple):
        if len(value) == 2 and all(isinstance(n, int | float) for n in value):
            return [(float(value[0]), float(value[1]))]
        for item in value:
            found.extend(_points(item))
    return found


def _stretch(properties: Mapping[str, object], position: int) -> Mapping[str, Scalar]:
    block = _object(properties.get("tramo"), position, "falta el bloque tramo")
    state = _string(block.get("estado"), position, "tramo sin estado")
    if state == "con_eje":
        found: dict[str, Scalar] = {
            "estado": state,
            "via": _string_or_none(block.get("via"), position, "tramo con vía no válida"),
            "km_inicio": _number(block.get("km_inicio"), position, "tramo sin km_inicio"),
            "km_fin": _number(block.get("km_fin"), position, "tramo sin km_fin"),
            "muy_corto": _bool(block.get("muy_corto"), position),
        }
        if "eje" in block:  # solo en un eje secundario (ADR 0160 §6): sin él, la huella no cambia
            axis = _object(block.get("eje"), position, "tramo con eje no válido")
            found["eje_n"] = _number(axis.get("n"), position, "tramo con eje sin n")
            found["eje_tipo"] = _string(axis.get("tipo"), position, "tramo con eje sin tipo")
            found["eje_sale_de"] = _number_or_none(
                axis.get("sale_de"), position, "tramo con eje no válido"
            )
            found["eje_km_empalme_m"] = _number_or_none(
                axis.get("km_empalme_m"), position, "tramo con eje no válido"
            )
        return found
    if state == "sin_eje":
        return {
            "estado": state,
            "via": _string_or_none(block.get("via"), position, "tramo con vía no válida"),
            "motivo": _string(block.get("motivo"), position, "tramo sin motivo"),
            "detalle": _string_or_none(block.get("detalle"), position, "tramo con detalle"),
        }
    raise _fail(position, "estado de tramo no admitido")


def _bool(value: object, position: int) -> bool:
    if not isinstance(value, bool):
        raise _fail(position, "tramo sin muy_corto")
    return value


def _origin(value: object, position: int, what: str) -> UnionOrigin:
    item = _object(value, position, f"{what} no válido")
    tramo, indicio, sha = item.get("tramo"), item.get("indicio"), item.get("huella_sha256")
    if not isinstance(tramo, str) or TRAMO_ID_RE.fullmatch(tramo) is None:
        raise _fail(position, f"{what} sin la forma de un id de tramo")
    if not isinstance(indicio, str) or TRAMO_ID_RE.fullmatch(indicio) is None:
        raise _fail(position, f"{what} sin la forma de un id de indicio")
    if not isinstance(sha, str) or _SHA256_RE.fullmatch(sha) is None:
        raise _fail(position, f"{what} sin una huella de 64 hex")
    return UnionOrigin(tramo, indicio, sha)


def _origins(
    properties: Mapping[str, object], tramo_id: str, position: int
) -> tuple[UnionOrigin, ...]:
    """`union.origenes` de una feature unida (#759): ids con `TRAMO_ID_RE`, huella de 64 hex, el
    primero es la propia feature y sin repetidos. Motivos fijos, sin valores."""
    if properties.get(UNION_PROPERTY) is None:
        return ()
    if properties.get(REST_PROPERTY) is not None:
        raise _fail(position, "unión y resto de unión a la vez")
    block = _object(properties[UNION_PROPERTY], position, "unión no válida")
    raw = _array(block.get("origenes"), position, "unión sin orígenes")
    origins = [
        _origin(value, position, f"unión: origen {index}") for index, value in enumerate(raw)
    ]
    if len(origins) < 2:
        raise _fail(position, "unión con menos de dos orígenes")
    if origins[0].tramo_id != tramo_id:
        raise _fail(position, "unión cuyo primer origen no es el tramo")
    if len({o.tramo_id for o in origins}) != len(origins):
        raise _fail(position, "unión con orígenes repetidos")
    return tuple(origins)


def _rest_origin(
    properties: Mapping[str, object], tramo_id: str, indicio: str, position: int
) -> UnionOrigin | None:
    """`resto_union.origen` de un resto de unión (#930, ADR 0163 §4): mismas validaciones que
    un origen de `union`; el origen no es la propia feature y es del mismo indicio."""
    if properties.get(REST_PROPERTY) is None:
        return None
    block = _object(properties[REST_PROPERTY], position, "resto de unión no válido")
    origin = _origin(block.get("origen"), position, "resto de unión: origen")
    if origin.tramo_id == tramo_id:
        raise _fail(position, "resto de unión cuyo origen es el propio tramo")
    if origin.indicio_id != indicio:
        raise _fail(position, "resto de unión con el origen de otro indicio")
    return origin


def parse_reviewable_indicio(
    feature: PublishedIndicioFeature, municipality_code: str, position: int
) -> ReviewableIndicio:
    """Parsea una feature publicada. `InvalidIndicioError` con un motivo fijo si no se puede."""
    tramo_id = feature.identifier
    if not isinstance(tramo_id, str) or TRAMO_ID_RE.fullmatch(tramo_id) is None:
        raise _fail(position, "id sin la forma de un id público de tramo")
    properties = feature.properties
    indicio = properties.get("indicio")
    if not isinstance(indicio, str) or TRAMO_ID_RE.fullmatch(indicio) is None:
        raise _fail(position, "indicio sin la forma de un id público")
    lines, polygons = geometry_parts(feature.geometry, position)
    evidence_raw = _array(properties.get("evidencia"), position, "evidencia no es una lista")
    evidence = tuple(
        (
            _string_or_none(item.get("papel"), position, "evidencia con papel no válido"),
            _string_or_none(item.get("origen"), position, "evidencia con origen no válido"),
            _scalar(item.get("anio"), position, "evidencia con año no válido"),
        )
        for item in (_object(raw, position, "evidencia no válida") for raw in evidence_raw)
    )
    convergence = _object(properties.get("convergencia"), position, "falta la convergencia")
    rows_raw = _array(convergence.get("filas"), position, "convergencia sin filas")
    rows: list[tuple[str, str, str, Scalar]] = []
    for raw in rows_raw:
        row = _object(raw, position, "fila de convergencia no válida")
        kind = _string(row.get("tipo_evidencia"), position, "fila sin tipo de evidencia")
        if kind == STREET_CITATION_EVIDENCE_KIND:
            # Fila informativa (cita del callejero, #625; enmienda del ADR 0107 §2): no es
            # sustantiva y no entra en la huella, así las aprobaciones no caducan por ella.
            continue
        rows.append(
            (
                _string(row.get("fuente"), position, "fila sin fuente"),
                _string(row.get("tipo_evidencia"), position, "fila sin tipo de evidencia"),
                _string(row.get("valor"), position, "fila sin valor"),
                _scalar(row.get("anio"), position, "fila con año no válido"),
            )
        )
    legal: tuple[Mapping[str, object], ...] | None = None
    if "estado_juridico" in properties and properties["estado_juridico"] is not None:
        items = _array(properties["estado_juridico"], position, "estado jurídico no es una lista")
        parsed: list[Mapping[str, object]] = []
        for raw in items:
            item = _object(raw, position, "estado jurídico no válido")
            acts_raw = _array(item.get("actos"), position, "estado jurídico sin actos")
            acts = []
            for raw_act in acts_raw:
                act = _object(raw_act, position, "acto no válido")
                acts.append(
                    {
                        "tipo": _string_or_none(act.get("tipo"), position, "acto sin tipo"),
                        "fecha": _scalar(act.get("fecha"), position, "acto con fecha no válida"),
                        "cita": _string_or_none(act.get("cita"), position, "acto sin cita"),
                    }
                )
            parsed.append(
                {
                    "via": _string_or_none(item.get("via"), position, "estado sin vía"),
                    "estado": _string(item.get("estado"), position, "estado sin estado"),
                    "actos": acts,
                }
            )
        legal = tuple(parsed)
    images_block = _object(
        properties.get("imagenes_comparacion"), position, "falta imagenes_comparacion"
    )
    windows = _array(images_block.get("ventanas"), position, "imágenes sin ventanas")
    images: list[tuple[str, str]] = []
    for raw_window in windows:
        window = _object(raw_window, position, "ventana no válida")
        for raw_image in _array(window.get("imagenes"), position, "ventana sin imágenes"):
            image = _object(raw_image, position, "imagen no válida")
            images.append(
                (
                    _string(image.get("franja"), position, "imagen sin franja"),
                    _string(image.get("periodo"), position, "imagen sin periodo"),
                )
            )
    reviewable = ReviewableIndicio(
        municipality_code=municipality_code,
        tramo_id=tramo_id,
        indicio=indicio,
        lines=tuple(lines),
        polygons=tuple(polygons),
        kind=_string(properties.get("tipo"), position, "indicio sin tipo"),
        confidence=_string(properties.get("confianza"), position, "indicio sin confianza"),
        criterion=_string(properties.get("criterio"), position, "indicio sin criterio"),
        evidence=evidence,
        stretch=_stretch(properties, position),
        convergence_method=_string(convergence.get("metodo"), position, "convergencia sin método"),
        convergence_criterion=_string(
            convergence.get("criterio"), position, "convergencia sin criterio"
        ),
        convergence_rows=tuple(rows),
        legal_status=legal,
        images=tuple(images),
        feature=feature,
        origins=_origins(properties, tramo_id, position),
    )
    rest_origin = _rest_origin(properties, tramo_id, indicio, position)
    if rest_origin is None:
        return reviewable
    # Un resto de unión (#930, ADR 0163 §4): sus orígenes son él mismo y el origen absorbido del
    # que sale, para que reconciliación, importación, marca e índice lo traten como una unión.
    own = UnionOrigin(tramo_id, indicio, indicio_fingerprint(reviewable))
    return replace(reviewable, origins=(own, rest_origin))


def reviewable_indicios(file: PublishedIndicioFile) -> tuple[ReviewableIndicio, ...]:
    """Todas las features del fichero, en su orden. Un `tramo_id` repetido es un fallo."""
    items: list[ReviewableIndicio] = []
    seen: set[str] = set()
    for position, feature in enumerate(file.features):
        item = parse_reviewable_indicio(feature, file.municipality_code, position)
        if item.tramo_id in seen:
            raise _fail(position, "id repetido en el fichero publicado")
        seen.add(item.tramo_id)
        items.append(item)
    return tuple(items)


# --- Huella --------------------------------------------------------------------------------


def _canonical(document: object) -> str:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def fingerprint_document(item: ReviewableIndicio) -> dict[str, object]:
    """La lista blanca que entra en `huella_indicio@1` (ADR de #513 §2)."""
    return {
        "metodo": INDICIO_FINGERPRINT_METHOD,
        "municipio": item.municipality_code,
        "tramo_id": item.tramo_id,
        "indicio": item.indicio,
        "geometria": {"lineas": list(item.lines), "poligonos": list(item.polygons)},
        "tipo": item.kind,
        "confianza": item.confidence,
        "criterio": item.criterion,
        "evidencia": [{"papel": p, "origen": o, "anio": a} for p, o, a in item.evidence],
        "tramo": dict(item.stretch),
        "convergencia": {
            "metodo": item.convergence_method,
            "criterio": item.convergence_criterion,
            "filas": [
                {"fuente": f, "tipo_evidencia": t, "valor": v, "anio": a}
                for f, t, v, a in item.convergence_rows
            ],
        },
        "estado_juridico": (
            None if item.legal_status is None else [dict(entry) for entry in item.legal_status]
        ),
        "imagenes": [{"franja": f, "periodo": p} for f, p in item.images],
    }


def indicio_fingerprint(item: ReviewableIndicio) -> str:
    """sha256 (64 hex) del JSON canónico de `fingerprint_document`."""
    return hashlib.sha256(_canonical(fingerprint_document(item)).encode("utf-8")).hexdigest()


# --- Entorno por cajas ---------------------------------------------------------------------

BBox = tuple[float, float, float, float]


def expanded_box(box: BBox, margin: float = ENTORNO_GRADOS) -> BBox:
    return (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)


def boxes_touch(a: BBox, b: BBox) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _kit_geometry_box(geometry: KitGeometry) -> BBox | None:
    points = [p for line in geometry.lines for p in line]
    points += [p for polygon in geometry.polygons for ring in polygon for p in ring]
    if not points:
        return None
    return (
        min(p[0] for p in points),
        min(p[1] for p in points),
        max(p[0] for p in points),
        max(p[1] for p in points),
    )


def _kit_geometry_document(geometry: KitGeometry) -> dict[str, object] | None:
    if geometry.lines and not geometry.polygons:
        lines = [[[lon, lat] for lon, lat in line] for line in geometry.lines]
        if len(lines) == 1:
            return {"type": "LineString", "coordinates": lines[0]}
        return {"type": "MultiLineString", "coordinates": lines}
    if geometry.polygons and not geometry.lines:
        polygons = [
            [[[lon, lat] for lon, lat in ring] for ring in polygon] for polygon in geometry.polygons
        ]
        if len(polygons) == 1:
            return {"type": "Polygon", "coordinates": polygons[0]}
        return {"type": "MultiPolygon", "coordinates": polygons}
    return None


def entorno_block(
    layer: Literal["vias_pecuarias", "camino_actual"],
    file: PublishedLayerFile | None,
    tramo_box: BBox,
) -> dict[str, object]:
    """Las features publicadas de la capa cuya caja toca la del tramo ampliada
    `ENTORNO_GRADOS`, enteras y con las propiedades de `ALLOWED_PROPERTIES`; o «sin datos»."""
    if file is None:
        return {"estado": "sin_datos", "motivo": ENTORNO_NO_LAYER.format(capa=layer)}
    allowed = ALLOWED_PROPERTIES[layer]
    window = expanded_box(tramo_box)
    features: list[dict[str, object]] = []
    for feature in file.features:
        box = _kit_geometry_box(feature.geometry)
        geometry = _kit_geometry_document(feature.geometry)
        if box is None or geometry is None or not boxes_touch(box, window):
            continue
        features.append(
            {
                "geometria": geometry,
                "propiedades": {k: v for k, v in feature.properties.items() if k in allowed},
            }
        )
    return {
        "estado": "con_datos",
        "fuente": file.source,
        "licencia": file.license,
        "atribucion": list(file.attribution),
        "aviso": file.notice,
        "features": features,
    }


# --- Constructores -------------------------------------------------------------------------


def _coordinate_lists(value: object) -> list[list[tuple[float, float]]]:
    """Líneas (o anillos) de `[lon, lat]` como tuplas, para el marcador y el plan de imágenes."""
    found: list[list[tuple[float, float]]] = []
    if isinstance(value, list | tuple):
        for line in value:
            if isinstance(line, list | tuple):
                found.append([(float(p[0]), float(p[1])) for p in _points(line)])
    return found


def indicio_lines(item: ReviewableIndicio) -> list[list[tuple[float, float]]]:
    """Las líneas publicadas del indicio, como listas de `(lon, lat)`."""
    return _coordinate_lists(item.lines)


def indicio_polygons(item: ReviewableIndicio) -> list[list[list[tuple[float, float]]]]:
    """Los polígonos publicados del indicio (anillos de `(lon, lat)`)."""
    return [_coordinate_lists(polygon) for polygon in item.polygons]


def has_published_windows(item: ReviewableIndicio) -> bool:
    """Si la feature publicada trae alguna ventana en `imagenes_comparacion.ventanas` (#760)."""
    block = item.feature.properties.get("imagenes_comparacion")
    windows = block.get("ventanas") if isinstance(block, dict) else None
    return isinstance(windows, list) and len(windows) > 0


def review_imagery_document(imagery: ReviewImagery) -> dict[str, object]:
    """El bloque `imagenes_revision@1` (misma forma por ventana que `imagenes_comparacion`)."""
    windows: list[dict[str, object]] = []
    for window in imagery.windows:
        images: list[dict[str, object]] = []
        for image in window.images:
            document: dict[str, object] = {
                "url": image.url,
                "franja": image.slot,
                "periodo": image.period,
                "resolucion_m": image.resolution_m,
                "atribucion": image.attribution,
                "texto_alternativo": INDICIO_IMAGE_ALT_TEXT.format(periodo=image.period),
            }
            if image.notice is not None:
                document["aviso_fuente"] = image.notice
            images.append(document)
        windows.append(
            {
                "ancho_px": window.width_px,
                "alto_px": window.height_px,
                "trazo_px": [[[x, y] for x, y in part] for part in window.stroke_px],
                "imagenes": images,
                "omitidas": [],
            }
        )
    return {"metodo": REVIEW_IMAGERY_METHOD, "recortado": imagery.truncated, "ventanas": windows}


def build_indicio_package(
    file: PublishedIndicioFile,
    item: ReviewableIndicio,
    entorno: Mapping[str, Mapping[str, object]],
    imagery: ReviewImagery | None = None,
) -> dict[str, object]:
    """El documento `paquete_indicio@1` de una feature publicada. Con `imagery` (#760), el
    bloque de primer nivel `imagenes_revision`, fuera de `propiedades` y de la huella."""
    document: dict[str, object] = {
        "esquema": INDICIO_PACKAGE_SCHEMA,
        "municipio": file.municipality_code,
        "nombre_municipio": file.municipality_name,
        "tramo_id": item.tramo_id,
        "indicio": item.indicio,
        "tramo_sha256": indicio_fingerprint(item),
        "metodo_huella": INDICIO_FINGERPRINT_METHOD,
        "aviso": file.notice,
        "atribucion": list(file.attribution),
        "procedencia": dict(file.provenance),
        "geometria": dict(item.feature.geometry or {}),
        "propiedades": {
            k: v for k, v in item.feature.properties.items() if k not in PACKAGE_EXCLUDED_KEYS
        },
        "entorno": {key: dict(value) for key, value in entorno.items()},
    }
    if imagery is not None:
        document[REVIEW_IMAGERY_KEY] = review_imagery_document(imagery)
    return document


def build_indicio_index(
    file: PublishedIndicioFile, items: Sequence[ReviewableIndicio]
) -> dict[str, object]:
    """El documento `indice_paquetes_indicios@1`, en el orden del fichero publicado."""
    entries: list[dict[str, object]] = []
    for item in items:
        stretch = item.feature.properties.get("tramo")
        block = stretch if isinstance(stretch, dict) else {}
        entry: dict[str, object] = {
            "tramo_id": item.tramo_id,
            "indicio": item.indicio,
            "tramo_sha256": indicio_fingerprint(item),
            "fichero": f"{item.tramo_id}.json",
            "tipo": item.kind,
            "confianza": item.confidence,
            "estado_tramo": block.get("estado"),
            "via": block.get("via"),
            "km_inicio": block.get("km_inicio"),
            "km_fin": block.get("km_fin"),
            "longitud_m": block.get("longitud_m"),
            "muy_corto": block.get("muy_corto"),
            "rotulo": block.get("rotulo"),
        }
        centre = marker_point(indicio_lines(item), indicio_polygons(item), lonlat=True)
        if centre is not None:  # #760, ADR 0134 §2: solo marcador, fuera de toda huella
            entry["centro"] = [centre[0], centre[1]]
        if item.origins:  # solo en las entradas unidas (#759, ADR 0133 §5)
            entry["origenes"] = [
                {"tramo_id": o.tramo_id, "tramo_sha256": o.fingerprint} for o in item.origins
            ]
        entries.append(entry)
    return {
        "esquema": INDICIO_INDEX_SCHEMA,
        "municipio": file.municipality_code,
        "nombre_municipio": file.municipality_name,
        "indicios": entries,
    }


# --- Última barrera: lista blanca del documento serializado --------------------------------
# Esquema: un `dict` es un objeto de claves cerradas (todas opcionales), `[x]` una lista de x,
# una cadena un tipo hoja, `_Block(x)` un bloque con/sin datos y `_Free` un objeto de escalares.


@dataclass(frozen=True)
class _Block:
    with_data: object


@dataclass(frozen=True)
class _Free:
    """Objeto de escalares con claves libres (la procedencia de una capa de trazados)."""


_LEAVES: Final[Mapping[str, frozenset[str]]] = {
    "s": frozenset({"str"}),
    "sn": frozenset({"str", "null"}),
    "n": frozenset({"num", "int"}),
    "nn": frozenset({"num", "int", "null"}),
    "b": frozenset({"bool"}),
    "any": frozenset({"str", "num", "int", "bool", "null"}),
    "geom": frozenset(),
}

_PROVENANCE: Final = {
    "fuente": "s",
    "url": "s",
    "fecha_descarga": "s",
    "licencia": "sn",
    "redistribucion": "s",
}
_WINDOW: Final = {
    "ancho_px": "n",
    "alto_px": "n",
    "trazo_px": [[["n"]]],
    "imagenes": [
        {
            "url": "s",
            "franja": "s",
            "periodo": "s",
            "resolucion_m": "n",
            "atribucion": "s",
            "texto_alternativo": "s",
            "aviso_fuente": "s",
        }
    ],
    "omitidas": [{"franja": "s", "texto": "s"}],
}
_PROPERTIES: Final = {
    "tipo": "s",
    "etiqueta": "s",
    "texto": "s",
    "aviso": "s",
    "confianza": "s",
    "evidencia": [
        {
            "papel": "s",
            "fuente": "s",
            "anio": "any",
            "origen": "s",
            "url": "s",
            "fecha_descarga": "s",
            "licencia": "sn",
            "atribucion": "sn",
        }
    ],
    "criterio": "s",
    "descripcion_criterio": "sn",
    "aviso_omision": "sn",
    "convergencia": {
        "titulo": "s",
        "filas": [
            {
                "fuente": "s",
                "rotulo": "s",
                "tipo_evidencia": "s",
                "valor": "s",
                "texto": "s",
                "anio": "any",
                "fecha_consulta": "sn",
                "enlaces": ["s"],
                "atribucion": ["s"],
            }
        ],
        "imagenes": "any",
        "aviso": "s",
        "metodo": "s",
        "criterio": "s",
    },
    "imagenes_comparacion": {"aviso": "s", "ventanas": [_WINDOW], "no_disponible": "any"},
    "indicio": "s",
    "ids_anteriores": ["s"],
    "tramo": {
        "estado": "s",
        "via": "sn",
        "km_inicio": "n",
        "km_fin": "n",
        "longitud_m": "n",
        "muy_corto": "b",
        "rotulo": "s",
        "aviso": "s",
        "motivo": "s",
        "detalle": "sn",
        # Solo en un tramo de eje secundario (ADR 0160 §6, #905).
        "eje": {"n": "n", "tipo": "s", "sale_de": "nn", "km_empalme_m": "nn"},
    },
    "estado_juridico": [
        {
            "via": "sn",
            "estado": "s",
            "texto": "s",
            "actos": [{"tipo": "s", "fecha": "any", "cita": "s", "url": "s"}],
        }
    ],
    # Contexto de planeamiento (#403, ADR 0124): opcional; `huella_indicio@1` no cambia.
    "planeamiento": {
        "categoria": "s",
        "metros_dentro": "n",
        "texto": "s",
        "instrumentos": [{"instrumento": "s", "fecha_instrumento": "s"}],
        "fecha_consulta": "s",
    },
}
_ENTORNO_FEATURE: Final = {
    "geometria": "geom",
    "propiedades": {"nombre": "sn", "tipo": "sn", "fecha_dato": "sn", "procedencia": _Free()},
}
_ENTORNO_BLOCK: Final = _Block(
    {
        "estado": "s",
        "fuente": "s",
        "licencia": "s",
        "atribucion": ["s"],
        "aviso": "s",
        "features": [_ENTORNO_FEATURE],
    }
)

INDICIO_PACKAGE_KEYS: Final = {
    "esquema": "s",
    "municipio": "s",
    "nombre_municipio": "s",
    "tramo_id": "s",
    "indicio": "s",
    "tramo_sha256": "s",
    "metodo_huella": "s",
    "aviso": "s",
    "atribucion": ["s"],
    "procedencia": _PROVENANCE,
    "geometria": "geom",
    "propiedades": _PROPERTIES,
    "entorno": {"vias_pecuarias": _ENTORNO_BLOCK, "camino_actual": _ENTORNO_BLOCK},
    # Imágenes de revisión (#760, ADR 0134 §4): solo si la feature no trae ventanas.
    REVIEW_IMAGERY_KEY: {"metodo": "s", "recortado": "b", "ventanas": [_WINDOW]},
}
"""Árbol de lista blanca de `paquete_indicio@1`."""

INDICIO_INDEX_KEYS: Final = {
    "esquema": "s",
    "municipio": "s",
    "nombre_municipio": "s",
    "indicios": [
        {
            "tramo_id": "s",
            "indicio": "s",
            "tramo_sha256": "s",
            "fichero": "s",
            "tipo": "s",
            "confianza": "s",
            "estado_tramo": "sn",
            "via": "sn",
            "km_inicio": "nn",
            "km_fin": "nn",
            "longitud_m": "nn",
            "muy_corto": "any",
            "rotulo": "sn",
            "origenes": [{"tramo_id": "s", "tramo_sha256": "s"}],  # #759: solo en las unidas
            "centro": ["n"],  # #760: marcador [lon, lat], opcional
        }
    ],
}
"""Árbol de lista blanca de `indice_paquetes_indicios@1`."""

_GEOMETRY_TYPES: Final = frozenset({"LineString", "MultiLineString", "Polygon", "MultiPolygon"})
_GEOMETRY_DEPTH: Final = {"LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}


def _kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "num" if math.isfinite(value) else "no_finito"
    if isinstance(value, str):
        return "str"
    return type(value).__name__


def _text_problems(text: str, path: str) -> list[str]:
    problems: list[str] = []
    if CADASTRAL_REFERENCE_RE.search(text) is not None:
        problems.append(f"{path}: tiene la forma de una referencia catastral")
    if PARCEL_LOCATOR_RE.search(text) is not None:
        problems.append(f"{path}: lleva un localizador de parcela")
    if TAX_ID_RE.search(text) is not None:
        problems.append(f"{path}: tiene la forma de un DNI, NIE o NIF")
    if STRETCH_ID_RE.search(text) is not None:
        problems.append(f"{path}: lleva un id interno de tramo")
    # Única excepción: el literal aprobado de la cita del callejero, con la marca vigente (#625).
    if banned_words_in(without_approved_street_citation(text)):
        problems.append(f"{path}: lleva una palabra vetada")
    return problems


def _coordinates_ok(value: object, depth: int) -> bool:
    if depth == 0:
        return (
            isinstance(value, list)
            and len(value) == 2
            and all(_kind(v) in ("num", "int") for v in value)
        )
    return isinstance(value, list) and all(_coordinates_ok(v, depth - 1) for v in value)


def _geometry_problems(value: object, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path}: la geometría debe ser un objeto"]
    extra = sorted(set(value) - {"type", "coordinates"}, key=str)
    if extra:
        return [f"{path}.{key}: clave fuera de la lista blanca" for key in extra]
    kind = value.get("type")
    if not isinstance(kind, str) or kind not in _GEOMETRY_TYPES:
        return [f"{path}.type: tipo de geometría no admitido"]
    if not _coordinates_ok(value.get("coordinates"), _GEOMETRY_DEPTH[kind]):
        return [f"{path}.coordinates: coordenadas no válidas"]
    return []


def _problems(value: object, schema: object, path: str) -> list[str]:
    if isinstance(schema, str):
        if schema == "geom":
            return _geometry_problems(value, path)
        kind = _kind(value)
        if kind == "int" and "num" in _LEAVES[schema]:
            kind = "num"
        if kind not in _LEAVES[schema]:
            return [f"{path}: tipo no admitido"]
        return _text_problems(value, path) if isinstance(value, str) else []
    if isinstance(schema, _Free):
        if not isinstance(value, dict):
            return [f"{path}: debe ser un objeto"]
        found: list[str] = []
        for key in sorted(value, key=str):
            where = f"{path}.{key}"
            if not isinstance(key, str) or forbidden_property_keys({key: None}):
                found.append(f"{where}: clave fuera de la lista blanca")
                continue
            found += _text_problems(key, where)
            found += _problems(value[key], "any", where)
        return found
    if isinstance(schema, list):
        if not isinstance(value, list):
            return [f"{path}: debe ser una lista"]
        found = []
        for position, item in enumerate(value):
            found += _problems(item, schema[0], f"{path}[{position}]")
        return found
    if isinstance(schema, _Block):
        if not isinstance(value, dict):
            return [f"{path}: debe ser un objeto"]
        state = value.get("estado")
        if state not in ("con_datos", "sin_datos"):
            return [f"{path}.estado: debe ser con_datos o sin_datos"]
        if state == "sin_datos":
            found = [
                f"{path}.{key}: clave fuera de la lista blanca"
                for key in sorted(set(value) - {"estado", "motivo"}, key=str)
            ]
            reason = value.get("motivo")
            if not isinstance(reason, str) or not reason.strip():
                return [*found, f"{path}.motivo: un bloque sin datos necesita su motivo"]
            return found + _text_problems(reason, f"{path}.motivo")
        return _problems(value, schema.with_data, path)
    assert isinstance(schema, dict)
    if not isinstance(value, dict):
        return [f"{path}: debe ser un objeto"]
    found = []
    for key in sorted(value, key=str):
        where = f"{path}.{key}" if path else str(key)
        if not isinstance(key, str) or key not in schema:
            found.append(f"{where}: clave fuera de la lista blanca")
            continue
        found += _problems(value[key], schema[key], where)
    return found


def _identity_problems(document: Mapping[str, object], path: str) -> list[str]:
    found: list[str] = []
    municipality = document.get("municipio")
    if not isinstance(municipality, str) or _MUNICIPALITY_RE.fullmatch(municipality) is None:
        found.append(f"{path}municipio: no es un código de municipio de 5 dígitos")
    return found


def _id_problems(value: object, path: str) -> list[str]:
    if not isinstance(value, str) or TRAMO_ID_RE.fullmatch(value) is None:
        return [f"{path}: no tiene la forma de un id público de tramo"]
    return []


def _hash_problems(value: object, path: str) -> list[str]:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        return [f"{path}: no es un sha256 de 64 hexadecimales"]
    return []


def indicio_package_problems(
    document: Mapping[str, object], kind: Literal["paquete", "indice"]
) -> tuple[str, ...]:
    """Problemas del documento ya serializado (dict de JSON) frente a la lista blanca de
    `paquete_indicio@1` o `indice_paquetes_indicios@1`, y en todas sus cadenas: referencia
    catastral, localizador de parcela, DNI/NIE/NIF, id interno `ti-…` y palabras vetadas.
    Cada problema es `"<ruta.de.claves>: <motivo>"`, sin repetir nunca el valor. Vacío = vale."""
    schema = INDICIO_PACKAGE_KEYS if kind == "paquete" else INDICIO_INDEX_KEYS
    expected = INDICIO_PACKAGE_SCHEMA if kind == "paquete" else INDICIO_INDEX_SCHEMA
    found = _problems(dict(document), schema, "")
    if document.get("esquema") != expected:
        found.append("esquema: no es el esquema esperado")
    found += _identity_problems(document, "")
    if kind == "paquete":
        found += _id_problems(document.get("tramo_id"), "tramo_id")
        found += _id_problems(document.get("indicio"), "indicio")
        found += _hash_problems(document.get("tramo_sha256"), "tramo_sha256")
        review = document.get(REVIEW_IMAGERY_KEY)
        if isinstance(review, dict) and review.get("metodo") != REVIEW_IMAGERY_METHOD:
            found.append(f"{REVIEW_IMAGERY_KEY}.metodo: no es el método esperado")
        properties = document.get("propiedades")
        if isinstance(properties, dict):
            found += [
                f"propiedades.{key}: resultado de la revisión fuera del paquete"
                for key in sorted(REVIEW_OUTPUT_KEYS & set(properties))
            ]
            extra = set(properties) - set(ALLOWED_PROPERTIES["discrepancias"]) - REVIEW_OUTPUT_KEYS
            found += [
                f"propiedades.{key}: clave fuera de ALLOWED_PROPERTIES" for key in sorted(extra)
            ]
    else:
        entries = document.get("indicios")
        if isinstance(entries, list):
            for position, entry in enumerate(entries):
                if isinstance(entry, dict):
                    where = f"indicios[{position}]"
                    found += _id_problems(entry.get("tramo_id"), f"{where}.tramo_id")
                    found += _id_problems(entry.get("indicio"), f"{where}.indicio")
                    found += _hash_problems(entry.get("tramo_sha256"), f"{where}.tramo_sha256")
                    if "centro" in entry:
                        found += marker_problems(entry["centro"], f"{where}.centro")
                    origins = entry.get("origenes")
                    if isinstance(origins, list):
                        for index, origin in enumerate(origins):
                            if isinstance(origin, dict):
                                at = f"{where}.origenes[{index}]"
                                found += _id_problems(origin.get("tramo_id"), f"{at}.tramo_id")
                                found += _hash_problems(
                                    origin.get("tramo_sha256"), f"{at}.tramo_sha256"
                                )
    return tuple(dict.fromkeys(found))


def index_indicio_package_problems(
    index: Mapping[str, object], packages: Mapping[str, Mapping[str, object] | None]
) -> tuple[str, ...]:
    """Casa el índice de un municipio con sus paquetes (como `index_package_problems`).

    `packages` trae, por nombre de fichero, el documento ya leído de cada fichero del
    directorio salvo `indice.json` (`None` si no era un JSON legible). Comprueba que cada
    `fichero` existe, que no sobra ninguno y que `tramo_id`, `municipio` y `tramo_sha256`
    casan. Cada problema es `"<fichero>: <ruta>: <motivo>"`, sin valores."""
    problems: list[str] = []
    entries = index.get("indicios")
    if not isinstance(entries, list):
        return (f"{INDICIO_INDEX_FILE_NAME}: indicios: debe ser una lista",)
    listed: set[str] = set()
    for position, entry in enumerate(entries):
        where = f"{INDICIO_INDEX_FILE_NAME}: indicios[{position}]"
        if not isinstance(entry, dict):
            problems.append(f"{where}: debe ser un objeto")
            continue
        name = entry.get("fichero")
        if not isinstance(name, str):
            problems.append(f"{where}.fichero: debe ser una cadena")
            continue
        if name in listed:
            problems.append(f"{where}.fichero: repetido en el índice")
        listed.add(name)
        if name not in packages:
            problems.append(f"{where}.fichero: el fichero no existe")
            continue
        document = packages[name]
        if document is None:
            problems.append(f"{name}: no es un JSON legible")
            continue
        if entry.get("tramo_id") != document.get("tramo_id"):
            problems.append(f"{name}: tramo_id: no casa con el del índice")
        if name != f"{entry.get('tramo_id')}.json":
            problems.append(f"{where}.fichero: no corresponde a su tramo_id")
        if index.get("municipio") != document.get("municipio"):
            problems.append(f"{name}: municipio: no casa con el del índice")
        if entry.get("tramo_sha256") != document.get("tramo_sha256"):
            problems.append(f"{name}: tramo_sha256: no casa con el del índice")
    problems += [f"{name}: sobra: no está en el índice" for name in sorted(set(packages) - listed)]
    return tuple(problems)
