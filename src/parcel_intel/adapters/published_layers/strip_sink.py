"""Sink de la capa `franjas`: `site/datos/franjas/<ine>.geojson` (historia #538, ADR 0104).

GeoJSON RFC 7946 en EPSG:4326, compacto y determinista (sin fecha de generación), con su
`.procedencia.json`, e índice regenerado entero con `INDEXED_LAYER_IDS`. La geometría de
cada pieza sale por `shape_to_geojson`, la misma función con la que `publicar-capas`
escribe `vias_pecuarias`: los bytes de la geometría son los mismos.

Todo o nada (como `candidate_sink`): se serializa y se valida todo en memoria antes de
escribir el primer fichero. Un municipio que se queda sin indicios aprobados retira su
fichero anterior y su procedencia. Última barrera, con mensajes que no repiten el valor:
listas blancas cerradas de claves (feature, `senales[*]`, colección y procedencia), formas
de referencia catastral o de localizador, palabras vetadas, términos de persona dueña, y,
con la puerta de SIGPAC cerrada, ninguna mención a esa fuente; tope de 3.000.000 bytes.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.adapters.published_layers.geojson_sink import (
    DEFAULT_SIZE_THRESHOLD_BYTES,
    dump_compact,
    dump_provenance,
    provenance_document,
)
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
from parcel_intel.adapters.published_layers.projection import DECIMALS, SOURCE_CRS, TARGET_CRS
from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_SLIVER_M
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import WARNING
from parcel_intel.domain.published_layers import PublishedFile
from parcel_intel.domain.published_strip import (
    STRIP_FORMAT,
    STRIP_INDICIO_TEXT_VALIDATION,
    STRIP_LAYER_ID,
    STRIP_LAYER_LICENSE,
    STRIP_LAYER_SOURCE,
    PublishedStrip,
    PublishedStripSignal,
    StripLayerPublication,
    StripSignalNotes,
    sigpac_gate_open,
    text_problem,
)
from parcel_intel.domain.strip_parcel_sources import public_strip_parcel_section_properties
from parcel_intel.domain.strip_withdrawal_cut import (
    STRIP_CUT_METHOD,
    STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M,
    StripCutNotes,
)

FEATURE_KEYS = frozenset({"type", "id", "geometry", "properties"})
FEATURE_PROPERTY_KEYS = frozenset(
    {
        "via",
        "nombre",
        "tipo",
        "etiqueta",
        "texto",
        "aviso",
        "aviso_medida",
        "senales",
        "fuentes_parcelas",
    }
)
PARCEL_SECTION_KEYS = frozenset(
    {"titulo", "valor", "texto", "cita", "atribucion", "aviso", "metodo"}
)
SIGNAL_KEYS = frozenset({"senal", "confianza", "evidencia", "cita", "atribucion", "revision"})
COLLECTION_KEYS = frozenset({"type", "properties", "features"})
COLLECTION_PROPERTY_KEYS = frozenset(
    {"capa", "formato", "metodo", "municipio", "nombre_municipio", "revision", "procedencia"}
)
PROVENANCE_KEYS = frozenset({"fuente", "url", "fecha_descarga", "licencia", "redistribucion"})
SIDECAR_KEYS = PROVENANCE_KEYS | frozenset(
    {
        "capa",
        "municipio",
        "formato",
        "metodo",
        "aviso",
        "geometria",
        "senales",
        "textos",
        "revision",
        "transformacion",
        "retirada",
    }
)
CUT_KEYS = frozenset(
    {
        "metodo",
        "semiancho_pasillo_m",
        "residuo_m",
        "metodo_trozos",
        "huella_trozos",
        "trozos_retirados",
        "piezas_recortadas",
        "piezas_retiradas",
        "partes_con_hueco_descartadas",
    }
)
SIDECAR_SIGNAL_KEYS = frozenset({"senal", "metodo", "umbrales", "fuentes"})
REVIEW_COUNT_KEYS = frozenset({"revision_simple", "doble_revision", "revision_desempate"})
TEXTS_KEYS = frozenset({"validado_por_fundador", "url", "sha256"})


def _signal_document(signal: PublishedStripSignal) -> dict[str, object]:
    return {
        "senal": signal.signal,
        "confianza": signal.confidence,
        "evidencia": signal.evidence,
        "cita": signal.citation,
        "atribucion": signal.attribution,
        "revision": signal.review_mode,
    }


def feature_document(item: PublishedStrip) -> dict[str, object]:
    card = item.card
    properties: dict[str, object] = {
        "via": item.via,
        "nombre": item.name,
        "tipo": item.trail_type,
        "etiqueta": card.label,
        "texto": card.text,
        "aviso": card.warning,
        "aviso_medida": card.measure_warning,
        "senales": [_signal_document(signal) for signal in item.signals],
    }
    if item.parcel_section is not None:  # #446: la sección de #467 de la señal de parcelas
        properties["fuentes_parcelas"] = public_strip_parcel_section_properties(item.parcel_section)
    return {
        "type": "Feature",
        "id": item.public_id,
        "geometry": shape_to_geojson(item.geometry, f"franja {item.public_id!r}"),
        "properties": properties,
    }


def layer_provenance(publication: StripLayerPublication, repository_url: str) -> Provenance:
    """Paso Común, CC BY 4.0, con la fecha de descarga más reciente de lo citado."""
    dates = [publication.geometry_provenance.retrieved_at]
    dates += [p.retrieved_at for note in publication.signal_notes for p in note.provenance]
    return Provenance(
        source=STRIP_LAYER_SOURCE,
        url=repository_url,
        retrieved_at=max(dates),
        license=STRIP_LAYER_LICENSE,
        redistribution=Redistribution.PUBLIC,
    )


def layer_document(publication: StripLayerPublication, provenance: Provenance) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "properties": {
            "capa": STRIP_LAYER_ID,
            "formato": STRIP_FORMAT,
            "metodo": publication.method,
            "municipio": publication.municipality_code,
            "nombre_municipio": publication.municipality_name,
            "revision": publication.review_counts(),
            "procedencia": provenance_document(provenance),
        },
        "features": [feature_document(item) for item in publication.items],
    }


def _signal_notes_document(note: StripSignalNotes) -> dict[str, object]:
    return {
        "senal": note.signal,
        "metodo": note.method,
        "umbrales": {**dict(note.thresholds), "validados": False},
        "fuentes": [provenance_document(p) for p in note.provenance],
    }


def _cut_document(notes: StripCutNotes) -> dict[str, object]:
    """Bloque `retirada` de la procedencia (#772, ADR 0136): método, parámetros, método y huella
    del fichero de trozos retirados y recuentos. Ni km, ni ids, ni geometrías."""
    return {
        "metodo": STRIP_CUT_METHOD,
        "semiancho_pasillo_m": STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M,
        "residuo_m": WITHDRAWAL_SLIVER_M,
        "metodo_trozos": notes.file_method,
        "huella_trozos": notes.file_fingerprint,
        "trozos_retirados": notes.withdrawn_pieces,
        "piezas_recortadas": notes.cut,
        "piezas_retiradas": notes.removed,
        "partes_con_hueco_descartadas": notes.holed_parts,
    }


def sidecar_document(
    publication: StripLayerPublication, provenance: Provenance
) -> dict[str, object]:
    validation = STRIP_INDICIO_TEXT_VALIDATION
    document: dict[str, object] = {
        **provenance_document(provenance),
        "capa": STRIP_LAYER_ID,
        "municipio": publication.municipality_code,
        "formato": STRIP_FORMAT,
        "metodo": publication.method,
        "aviso": WARNING,
        "geometria": provenance_document(publication.geometry_provenance),
        "senales": [_signal_notes_document(note) for note in publication.signal_notes],
        "textos": {
            "validado_por_fundador": validation.validated_by_founder.isoformat(),
            "url": validation.validation_url,
            "sha256": validation.text_hash,
        },
        "revision": publication.review_counts(),
        "transformacion": {
            "crs_origen": SOURCE_CRS,
            "crs_destino": TARGET_CRS,
            "decimales": DECIMALS,
            "simplificacion": None,
        },
    }
    if publication.cut_notes is not None:
        document["retirada"] = _cut_document(publication.cut_notes)
    return document


def _keys(label: str, value: object, allowed: frozenset[str]) -> dict[str, object]:
    if not isinstance(value, dict) or not set(value) <= allowed:
        raise PublishedLayerError(f"{label}: clave fuera de la lista blanca; no se publica nada")
    return value


def check_layer_keys(label: str, document: dict[str, object]) -> None:
    _keys(label, document, COLLECTION_KEYS)
    properties = _keys(f"{label} colección", document.get("properties"), COLLECTION_PROPERTY_KEYS)
    _keys(f"{label} revisión", properties.get("revision"), REVIEW_COUNT_KEYS)
    _keys(f"{label} procedencia", properties.get("procedencia"), PROVENANCE_KEYS)
    features = document.get("features")
    if not isinstance(features, list):
        raise PublishedLayerError(f"{label}: sin features; no se publica nada")
    for feature in features:
        _keys(f"{label} feature", feature, FEATURE_KEYS)
        props = _keys(f"{label} feature", feature.get("properties"), FEATURE_PROPERTY_KEYS)
        signals = props.get("senales")
        if not isinstance(signals, list) or not signals:
            raise PublishedLayerError(f"{label} feature: sin señales; no se publica nada")
        for signal in signals:
            _keys(f"{label} señal", signal, SIGNAL_KEYS)
        if "fuentes_parcelas" in props:
            _keys(f"{label} sección de parcelas", props["fuentes_parcelas"], PARCEL_SECTION_KEYS)


def check_sidecar_keys(label: str, document: dict[str, object]) -> None:
    _keys(label, document, SIDECAR_KEYS)
    _keys(f"{label} geometría", document.get("geometria"), PROVENANCE_KEYS)
    _keys(f"{label} textos", document.get("textos"), TEXTS_KEYS)
    _keys(f"{label} revisión", document.get("revision"), REVIEW_COUNT_KEYS)
    if "retirada" in document:
        _keys(f"{label} retirada", document["retirada"], CUT_KEYS)
    signals = document.get("senales")
    if not isinstance(signals, list):
        raise PublishedLayerError(f"{label}: sin señales; no se publica nada")
    for signal in signals:
        checked = _keys(f"{label} señal", signal, SIDECAR_SIGNAL_KEYS)
        sources = checked.get("fuentes")
        if not isinstance(sources, list):
            raise PublishedLayerError(f"{label} señal: sin fuentes; no se publica nada")
        for source in sources:
            _keys(f"{label} fuente", source, PROVENANCE_KEYS)


def check_index_keys(label: str, document: dict[str, object]) -> None:
    _keys(label, document, frozenset({"municipios"}))
    municipalities = document.get("municipios")
    if not isinstance(municipalities, list):
        raise PublishedLayerError(f"{label}: sin municipios; no se publica nada")
    for municipality in municipalities:
        _keys(label, municipality, frozenset({"ine", "nombre", "bbox", "capas"}))


def check_text(label: str, text: str) -> None:
    """Barrera de texto sobre el fichero entero: el motivo es fijo, nunca el valor."""
    problem = text_problem(text, internal_sources_closed=not sigpac_gate_open())
    if problem is not None:
        raise PublishedLayerError(f"{label}: {problem}; no se publica nada")


@dataclass(frozen=True)
class _Serialized:
    file: PublishedFile
    text: str
    sidecar: str
    entry: IndexEntry


class GeoJsonPublishedStripSink:
    """Implementa `PublishedStripSink` sobre `directory` (normalmente `site/datos`)."""

    def __init__(
        self,
        directory: Path,
        repository_url: str,
        size_threshold_bytes: int = DEFAULT_SIZE_THRESHOLD_BYTES,
    ) -> None:
        self._directory = directory
        self._repository_url = repository_url
        self._threshold = size_threshold_bytes

    def _path(self, code: str) -> Path:
        return self._directory / STRIP_LAYER_ID / f"{code}.geojson"

    def publish(
        self, publications: Sequence[StripLayerPublication], retire: Sequence[str]
    ) -> tuple[tuple[PublishedFile, ...], tuple[str, ...]]:
        published_codes = {publication.municipality_code for publication in publications}
        if published_codes & set(retire):
            raise PublishedLayerError("un municipio no se puede publicar y retirar a la vez")
        retired = tuple(sorted(code for code in set(retire) if self._path(code).is_file()))
        if not publications and not retired:
            return (), ()
        serialized = [self._serialize(publication) for publication in publications]
        skip = {(STRIP_LAYER_ID, code) for code in published_codes | set(retired)}
        entries = [item.entry for item in serialized]
        entries += read_existing_entries(self._directory, skip=skip)
        index, index_provenance = build_index(entries, self._repository_url)
        check_index_keys(INDEX_FILENAME, index)
        index_text = dump_compact(index)
        index_provenance_text = dump_provenance(index_provenance)
        for label, text in (
            (INDEX_FILENAME, index_text),
            (INDEX_FILENAME + PROVENANCE_SUFFIX, index_provenance_text),
        ):
            check_text(label, text)

        for item in serialized:
            relative = Path(item.file.path)
            directory = self._directory / relative.parent
            write_atomic(directory, relative.name, item.text)
            write_atomic(directory, relative.name + PROVENANCE_SUFFIX, item.sidecar)
        write_atomic(self._directory, INDEX_FILENAME, index_text)
        write_atomic(self._directory, INDEX_FILENAME + PROVENANCE_SUFFIX, index_provenance_text)
        for code in retired:
            path = self._path(code)
            path.unlink()
            sidecar = path.with_name(path.name + PROVENANCE_SUFFIX)
            if sidecar.is_file():
                sidecar.unlink()
        return tuple(item.file for item in serialized), retired

    def _serialize(self, publication: StripLayerPublication) -> _Serialized:
        code = publication.municipality_code
        label = f"{STRIP_LAYER_ID}/{code}"
        provenance = layer_provenance(publication, self._repository_url)
        document = layer_document(publication, provenance)
        sidecar_doc = sidecar_document(publication, provenance)
        check_layer_keys(label, document)
        check_sidecar_keys(label + PROVENANCE_SUFFIX, sidecar_doc)
        text = dump_compact(document)
        sidecar = dump_provenance(sidecar_doc)
        for name, content in ((label, text), (label + PROVENANCE_SUFFIX, sidecar)):
            check_text(name, content)
        size = len(text.encode("utf-8"))
        if size > self._threshold:
            raise PublishedLayerError(
                f"{label}: pesa más que el umbral de {self._threshold} bytes; no se publica nada"
            )
        try:
            entry = entry_from_document(STRIP_LAYER_ID, code, json.loads(text))
        except PublishedLayerError as error:
            raise PublishedLayerError(f"{label}: {error}") from error
        return _Serialized(
            file=PublishedFile(
                layer_id="franjas",
                municipality_code=code,
                path=f"{STRIP_LAYER_ID}/{code}.geojson",
                size_bytes=size,
                simplification=None,
                over_threshold=False,
            ),
            text=text,
            sidecar=sidecar,
            entry=entry,
        )
