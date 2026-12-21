"""Sink de capas publicadas: `site/datos/<capa>/<ine>.geojson` (historia #84, ADR 0036).

GeoJSON RFC 7946 en EPSG:4326 (`[lon, lat]`, 6 decimales, sin miembro `crs`),
compacto y determinista, con una lista blanca cerrada de propiedades. Cada fichero
de datos lleva su `<fichero>.procedencia.json`, que es lo que exige
`scripts/construir_sitio.py`. Todo o nada: capas, procedencias e índice se
serializan y validan en memoria antes de escribir el primer fichero. Nunca borra
lo ya publicado.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.adapters.published_layers.geometry import shape_to_geojson
from parcel_intel.adapters.published_layers.index import (
    INDEX_FILENAME,
    PROVENANCE_SUFFIX,
    IndexEntry,
    PublishedLayerError,
    build_index,
    entry_from_document,
    read_existing_entries,
)
from parcel_intel.adapters.published_layers.polygons import (
    drop_repeated_vertices,
    valid_polygon_geojson,
    valid_polygon_parts_geojson,
)
from parcel_intel.adapters.published_layers.projection import (
    DECIMALS,
    SOURCE_CRS,
    TARGET_CRS,
    to_lonlat,
)
from parcel_intel.adapters.published_layers.simplification import (
    simplify_layer,
    simplify_pieces,
    simplify_polygon_parts,
)
from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain.named_place import ADMITTED_CLASSES, LEADING_TERMS, PublishableNamedPlace
from parcel_intel.domain.planning_zone import OFFICIAL_TEXT_RULE, PlanningZone
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_utility_forest import PublicUtilityForestPiece
from parcel_intel.domain.published_layers import (
    AreaLayerPublication,
    AreaLayerSpec,
    LayerPublication,
    NamedPlaceLayerPublication,
    PlanningLayerPublication,
    PointLayerSpec,
    PublishedFile,
    Simplification,
    TrailLayerPublication,
    WatercourseEasementLayerPublication,
)
from parcel_intel.domain.trail import Trail
from parcel_intel.domain.watercourse_easement import (
    WATERCOURSE_EASEMENT_LINEAGE,
    WatercourseEasementPiece,
)

DEFAULT_SIZE_THRESHOLD_BYTES = 3_000_000
DEFAULT_SIMPLIFY_TOLERANCE_M = 2.0


def dump_compact(document: object) -> str:
    """GeoJSON e índice: lo que descarga el visitante."""
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def dump_provenance(document: object) -> str:
    return (
        json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1, separators=(",", ": "))
        + "\n"
    )


def provenance_document(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }


def _geometry(trail: Trail) -> dict[str, object]:
    return shape_to_geojson(trail.geometry, f"trazado {trail.identifier!r}")


LAYERS_WITHOUT_FEATURE_PROVENANCE = frozenset({"camino_actual"})
"""Capas cuyo rasgo no repite la procedencia (historia #877): va en la colección y en el
`.procedencia.json`, que es lo que leen el visor, el GPX y el kit de campo."""


def _feature(trail: Trail, with_provenance: bool = True) -> dict[str, object]:
    properties: dict[str, object] = {
        "nombre": trail.name,
        "tipo": trail.trail_type,
        "fecha_dato": trail.data_date.isoformat() if trail.data_date is not None else None,
    }
    if with_provenance:
        properties["procedencia"] = provenance_document(trail.provenance)
    return {
        "type": "Feature",
        "id": trail.identifier,
        "geometry": _geometry(trail),
        "properties": properties,
    }


def _piece_feature(
    piece: PublicUtilityForestPiece, geometry: dict[str, object]
) -> dict[str, object]:
    """Feature de una pieza de monte (historia #224): propiedades construidas campo a
    campo, nunca copiadas. Sin `area_m2` ni municipio (va en la colección)."""
    return {
        "type": "Feature",
        "id": piece.identifier,
        "geometry": geometry,
        "properties": {
            "codigo_monte": piece.forest_code,
            "nombre": piece.name,
            "fecha_dato": piece.data_date.isoformat() if piece.data_date is not None else None,
            "procedencia": provenance_document(piece.provenance),
        },
    }


def _easement_feature(
    piece: WatercourseEasementPiece, geometry: dict[str, object], card: str
) -> dict[str, object]:
    """Feature de una franja de servidumbre (historia #251): lista blanca `nombre`,
    `anchura_usada`, `ancho_m` y `ficha`, construida campo a campo. Sin procedencia por
    feature (va en la colección y en el sidecar), sin área ni nada de Catastro."""
    return {
        "type": "Feature",
        "id": piece.identifier,
        "geometry": geometry,
        "properties": {
            "nombre": piece.name,
            "anchura_usada": piece.width.basis,
            "ancho_m": round(piece.width.width_m, 2),
            "ficha": card,
        },
    }


def _planning_feature(zone: PlanningZone, geometry: dict[str, object]) -> dict[str, object]:
    """Feature de una zona de planeamiento (historia #401): lista blanca `categoria`,
    `texto_oficial` (literal de IDEM), `instrumento`, `fecha_instrumento` y `fecha_consulta`,
    construida campo a campo. Sin procedencia por feature (va en la colección y en el
    sidecar), sin área ni nada de titularidad."""
    return {
        "type": "Feature",
        "id": zone.identifier,
        "geometry": geometry,
        "properties": {
            "categoria": zone.category.value,
            "texto_oficial": zone.official_text,
            "instrumento": zone.instrument,
            "fecha_instrumento": zone.instrument_date.isoformat(),
            "fecha_consulta": zone.provenance.retrieved_at.isoformat(),
        },
    }


def _named_place_feature(item: PublishableNamedPlace, layer: str, card: str) -> dict[str, object]:
    """Feature de un punto del NGBE (historia #632): lista blanca `subtipo`, `fecha_dato` y
    `ficha`, construida campo a campo. Sin etiqueta, código de clase, fuente del NGBE ni
    distancia: nada que pueda llevar el nombre de una persona."""
    point = item.point
    coordinates = to_lonlat((point.point,))
    if len(coordinates) != 1:  # pragma: no cover - to_lonlat devuelve un punto por punto
        raise PublishedLayerError(f"{layer} feature {point.identifier!r}: punto no válido")
    return {
        "type": "Feature",
        "id": point.identifier,
        "geometry": {"type": "Point", "coordinates": coordinates[0]},
        "properties": {
            "subtipo": point.subtype,
            "fecha_dato": point.record_date.isoformat(),
            "ficha": card,
        },
    }


def named_place_layer_document(publication: NamedPlaceLayerPublication) -> dict[str, object]:
    """Documento de la capa del NGBE de un municipio (historia #632)."""
    layer = f"{publication.spec.layer_id}/{publication.municipality_code}"
    return {
        "type": "FeatureCollection",
        "properties": _collection_properties(publication),
        "features": [
            _named_place_feature(item, layer, publication.spec.card)
            for item in publication.content.items
        ],
    }


NAMED_PLACE_FILTER_LAYERS = ("vias_pecuarias", "camino_actual")


def _named_place_filter(publication: NamedPlaceLayerPublication) -> dict[str, object]:
    return {
        "metodo": publication.spec.method,
        "clases": [f"{code} {name}" for code, name in ADMITTED_CLASSES.items()],
        "palabras": {code: list(terms) for code, terms in LEADING_TERMS.items()},
        "umbral_m": publication.threshold_m,
        "umbral_validado": False,
        "capas": list(NAMED_PLACE_FILTER_LAYERS),
    }


def _layer_provenance(publication: LayerPublication) -> Provenance:
    provenance = publication.content.layer_provenance
    if provenance is None:
        raise PublishedLayerError(
            f"{publication.spec.layer_id}/{publication.municipality_code}: "
            "capa sin procedencia de colección"
        )
    return provenance


def _collection_properties(publication: LayerPublication) -> dict[str, object]:
    spec = publication.spec
    properties: dict[str, object] = {
        "capa": spec.layer_id,
        "municipio": publication.municipality_code,
        "nombre_municipio": publication.municipality_name,
        "atribucion": spec.attribution,
        "aviso": spec.notice,
        "procedencia": provenance_document(_layer_provenance(publication)),
    }
    if isinstance(spec, AreaLayerSpec | PointLayerSpec) and spec.method is not None:
        properties["metodo"] = spec.method
    return properties


def layer_document(
    publication: TrailLayerPublication, trails: tuple[Trail, ...]
) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "properties": _collection_properties(publication),
        "features": [
            _feature(
                trail,
                with_provenance=publication.spec.layer_id not in LAYERS_WITHOUT_FEATURE_PROVENANCE,
            )
            for trail in trails
        ],
    }


def area_layer_document(
    publication: AreaLayerPublication, pieces: tuple[PublicUtilityForestPiece, ...]
) -> tuple[dict[str, object], tuple[str, ...]]:
    """Documento de una capa de superficies y los ids de las piezas reparadas tras
    reproyectar y redondear (historia #224, ADR 0067)."""
    layer = f"{publication.spec.layer_id}/{publication.municipality_code}"
    features: list[dict[str, object]] = []
    repaired: list[str] = []
    for piece in pieces:
        geometry, was_repaired = valid_polygon_geojson(
            piece.geometry, f"{layer} feature {piece.identifier!r}"
        )
        if was_repaired:
            repaired.append(piece.identifier)
        features.append(_piece_feature(piece, geometry))
    document: dict[str, object] = {
        "type": "FeatureCollection",
        "properties": _collection_properties(publication),
        "features": features,
    }
    return document, tuple(repaired)


def easement_layer_document(
    publication: WatercourseEasementLayerPublication,
    pieces: tuple[WatercourseEasementPiece, ...],
) -> tuple[dict[str, object], tuple[str, ...]]:
    """Documento de la capa de servidumbre y los ids de las franjas reparadas tras
    reproyectar y redondear (historia #251, ADR 0072)."""
    layer = f"{publication.spec.layer_id}/{publication.municipality_code}"
    card = publication.spec.card
    if card is None:
        raise PublishedLayerError(f"{layer}: capa sin texto de ficha")
    features: list[dict[str, object]] = []
    repaired: list[str] = []
    for piece in pieces:
        geometry, was_repaired = valid_polygon_geojson(
            piece.geometry, f"{layer} feature {piece.identifier!r}"
        )
        if was_repaired:
            repaired.append(piece.identifier)
        features.append(_easement_feature(piece, drop_repeated_vertices(geometry), card))
    document: dict[str, object] = {
        "type": "FeatureCollection",
        "properties": _collection_properties(publication),
        "features": features,
    }
    return document, tuple(repaired)


def planning_layer_document(
    publication: PlanningLayerPublication, zones: tuple[PlanningZone, ...]
) -> tuple[dict[str, object], tuple[str, ...]]:
    """Documento de la capa de planeamiento, con sus huecos, y los ids de las zonas
    reparadas tras reproyectar y redondear (historia #401, ADR 0119)."""
    layer = f"{publication.spec.layer_id}/{publication.municipality_code}"
    features: list[dict[str, object]] = []
    repaired: list[str] = []
    for zone in zones:
        geometry, was_repaired = valid_polygon_parts_geojson(
            zone.parts, f"{layer} feature {zone.identifier!r}"
        )
        if was_repaired:
            repaired.append(zone.identifier)
        features.append(_planning_feature(zone, drop_repeated_vertices(geometry)))
    document: dict[str, object] = {
        "type": "FeatureCollection",
        "properties": _collection_properties(publication),
        "features": features,
    }
    return document, tuple(repaired)


def sidecar_document(
    publication: LayerPublication,
    simplification: dict[str, object] | None,
    repaired_ids: tuple[str, ...] = (),
) -> dict[str, object]:
    """Procedencia del fichero. Solo las capas de superficies llevan
    `transformacion.poligonos_reparados` (las de trazados no cambian, #84)."""
    spec = publication.spec
    boundary = publication.boundary_provenance
    transformation: dict[str, object] = {
        "crs_origen": SOURCE_CRS,
        "crs_destino": TARGET_CRS,
        "decimales": DECIMALS,
        "simplificacion": simplification,
    }
    extra: dict[str, object] = {}
    if isinstance(
        publication,
        AreaLayerPublication | WatercourseEasementLayerPublication | PlanningLayerPublication,
    ):
        transformation["poligonos_reparados"] = list(repaired_ids)
    if isinstance(publication, PlanningLayerPublication):
        extra = {"texto_oficial": OFFICIAL_TEXT_RULE}
    if isinstance(publication, WatercourseEasementLayerPublication):
        # Licencia del IGN, punto 5: la atribución va en resumen, linaje y restricciones.
        easement = publication.spec
        extra = {
            "metodo": easement.method,
            "ficha": easement.card,
            "metadatos_licencia": {
                "resumen": f"{easement.card} {easement.attribution}",
                "linaje": WATERCOURSE_EASEMENT_LINEAGE,
                "restricciones_acceso": easement.attribution,
            },
        }
    if isinstance(publication, NamedPlaceLayerPublication):
        named = publication.spec
        extra = {
            "metodo": named.method,
            "ficha": named.card,
            "filtro": _named_place_filter(publication),
        }
    return {
        **extra,
        **provenance_document(_layer_provenance(publication)),
        "atribucion": spec.attribution,
        "aviso": spec.notice,
        "capa": spec.layer_id,
        "municipio": publication.municipality_code,
        "procedencia_limite": (
            {
                "fuente": boundary.source,
                "url": boundary.url,
                "fecha_descarga": boundary.retrieved_at.isoformat(),
                "licencia": boundary.license,
            }
            if boundary is not None
            else None
        ),
        "transformacion": transformation,
    }


@dataclass(frozen=True)
class _Serialized:
    file: PublishedFile
    text: str
    sidecar: str
    entry: IndexEntry


class GeoJsonPublishedLayerSink:
    """Implementa `PublishedLayerSink` sobre `directory` (normalmente `site/datos`)."""

    def __init__(
        self,
        directory: Path,
        repository_url: str,
        size_threshold_bytes: int = DEFAULT_SIZE_THRESHOLD_BYTES,
        simplify_tolerance_m: float = DEFAULT_SIMPLIFY_TOLERANCE_M,
    ) -> None:
        self._directory = directory
        self._repository_url = repository_url
        self._threshold = size_threshold_bytes
        self._tolerance = simplify_tolerance_m

    def publish(self, publications: Sequence[LayerPublication]) -> tuple[PublishedFile, ...]:
        if not publications:
            return ()
        serialized = [self._serialize(publication) for publication in publications]
        new_keys = {(item.entry.layer_id, item.entry.municipality_code) for item in serialized}
        entries = [item.entry for item in serialized]
        entries += read_existing_entries(self._directory, skip=new_keys)
        index, index_provenance = build_index(entries, self._repository_url)
        index_text = dump_compact(index)
        index_provenance_text = dump_provenance(index_provenance)

        for item in serialized:
            relative = Path(item.file.path)
            directory = self._directory / relative.parent
            write_atomic(directory, relative.name, item.text)
            write_atomic(directory, relative.name + PROVENANCE_SUFFIX, item.sidecar)
        write_atomic(self._directory, INDEX_FILENAME, index_text)
        write_atomic(self._directory, INDEX_FILENAME + PROVENANCE_SUFFIX, index_provenance_text)
        return tuple(item.file for item in serialized)

    def _document(
        self, publication: LayerPublication, simplified: bool
    ) -> tuple[dict[str, object], tuple[str, ...]]:
        """Trazados por el camino de #84 sin ningún cambio de bytes; superficies con
        comprobación de validez (historia #224)."""
        if isinstance(publication, AreaLayerPublication):
            pieces = publication.content.items
            if simplified:
                pieces = simplify_pieces(pieces, self._tolerance)
            return area_layer_document(publication, pieces)
        if isinstance(publication, WatercourseEasementLayerPublication):
            strips = publication.content.items
            if simplified:
                strips = simplify_pieces(strips, self._tolerance)
            return easement_layer_document(publication, strips)
        if isinstance(publication, PlanningLayerPublication):
            zones = publication.content.items
            if simplified:
                zones = simplify_polygon_parts(zones, self._tolerance)
            return planning_layer_document(publication, zones)
        if isinstance(publication, NamedPlaceLayerPublication):
            return named_place_layer_document(publication), ()
        trails = publication.content.items
        if simplified:
            trails = simplify_layer(trails, self._tolerance)
        return layer_document(publication, trails), ()

    def _serialize(self, publication: LayerPublication) -> _Serialized:
        document, repaired = self._document(publication, simplified=False)
        text = dump_compact(document)
        size = len(text.encode("utf-8"))
        if isinstance(publication, NamedPlaceLayerPublication) and size > self._threshold:
            # Un punto no se simplifica: si no cabe, no se publica nada (historia #632).
            raise PublishedLayerError(
                f"{publication.spec.layer_id}/{publication.municipality_code}: "
                f"el fichero pasa de {self._threshold} bytes"
            )
        simplification: Simplification | None = None
        simplification_doc: dict[str, object] | None = None
        if size > self._threshold:
            before = size
            document, repaired = self._document(publication, simplified=True)
            text = dump_compact(document)
            size = len(text.encode("utf-8"))
            simplification = Simplification(tolerance_m=self._tolerance, bytes_before=before)
            simplification_doc = {
                "tolerancia_m": self._tolerance,
                "bytes_antes": before,
                "bytes_despues": size,
            }
        layer_id = publication.spec.layer_id
        code = publication.municipality_code
        try:
            entry = entry_from_document(layer_id, code, document)
        except PublishedLayerError as error:
            raise PublishedLayerError(f"{layer_id}/{code}: {error}") from error
        return _Serialized(
            file=PublishedFile(
                layer_id=layer_id,
                municipality_code=code,
                path=f"{layer_id}/{code}.geojson",
                size_bytes=size,
                simplification=simplification,
                over_threshold=size > self._threshold,
                repaired_ids=repaired,
            ),
            text=text,
            sidecar=dump_provenance(sidecar_document(publication, simplification_doc, repaired)),
            entry=entry,
        )
