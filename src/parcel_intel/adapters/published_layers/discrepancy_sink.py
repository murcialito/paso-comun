"""Sink de indicios publicados: `site/datos/discrepancias/<ine>.geojson` (historias #94 y
#316, ADR 0044 y 0057).

Mismo formato que las capas de trazados (ADR 0036): GeoJSON RFC 7946 en EPSG:4326,
compacto y determinista, con su `.procedencia.json`, e índice regenerado entero. Lista
blanca cerrada: de cada indicio solo salen la zona, la ficha pública de #16, su tabla de
convergencia de fuentes (`convergencia`, #316), sus imágenes «antes y ahora»
(`imagenes_comparacion`, #456, ADR 0092: un objeto con el aviso aprobado, cero o una ventana
con la forma de los tramos a verificar y «Imagen no disponible» si no hay ventana; con su
bloque `comparacion` en la colección y `imagenes_comparacion` en el `.procedencia.json`) y,
si toca vías pecuarias, su estado jurídico (`estado_juridico`, #399; con su bloque en el
`.procedencia.json`). Ninguna imagen se aloja en el sitio: son enlaces al WMS. Sin
simplificación (las zonas son trozos de trazados ya publicados). Todo o nada, y nunca
borra lo publicado. Un fichero por encima del umbral de peso no se escribe (ADR 0057 §8).
Última barrera: si algún texto del fichero, su `.procedencia.json`, el índice o su
procedencia casa con la forma de una referencia catastral o de un localizador de parcela,
o lleva una palabra vetada, no se escribe nada; antes, cada tabla pasa
`check_published_convergence`, cada bloque de imágenes `check_indicio_images` y la lista
cerrada de sus claves, y cada estado jurídico `check_published_legal_status`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.adapters.published_layers.comparison import (
    IMAGE_KEYS,
    OMISSION_KEYS,
    OPTIONAL_IMAGE_KEYS,
    WINDOW_KEYS,
    image_sources,
    server_of,
    window_document,
)
from parcel_intel.adapters.published_layers.convergence import (
    convergence_document,
    convergence_sidecar,
)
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
from parcel_intel.adapters.published_layers.legal_status import (
    legal_status_document,
    legal_status_sidecar,
)
from parcel_intel.adapters.published_layers.projection import DECIMALS, SOURCE_CRS, TARGET_CRS
from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain.indicio_images import (
    INDICIO_IMAGE_SLOTS,
    IndicioImages,
    IndicioImagesNotes,
    check_indicio_images,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import WARNING, PublicSource, banned_words_in
from parcel_intel.domain.published_comparison import (
    ComparisonNotPublishableError,
    PublishedImage,
)
from parcel_intel.domain.published_convergence import (
    ConvergenceNotPublishableError,
    check_published_convergence,
)
from parcel_intel.domain.published_discrepancy import (
    CADASTRAL_REFERENCE_RE,
    DISCREPANCY_LAYER_ID,
    DISCREPANCY_LAYER_LICENSE,
    DISCREPANCY_LAYER_SOURCE,
    PARCEL_LOCATOR_RE,
    DiscrepancyLayerPublication,
    PublishedDiscrepancy,
)
from parcel_intel.domain.published_layers import PublishedFile
from parcel_intel.domain.published_legal_status import (
    LegalStatusNotPublishableError,
    check_published_legal_status,
)


def _criterion_label(criterion_id: str) -> str:
    """`discrepancia_trazados@1` → `discrepancia_trazados v1`, como la ficha."""
    identifier, _, version = criterion_id.partition("@")
    return f"{identifier} v{version}"


def evidence_document(source: PublicSource) -> dict[str, object]:
    """Evidencia de una ficha en el fichero publicado; la comparten #94 y #170."""
    return {
        "papel": source.role,
        "fuente": source.label,
        "anio": source.data_year,
        "origen": source.source,
        "url": source.url,
        "fecha_descarga": source.retrieved_at.isoformat(),
        "licencia": source.license,
        "atribucion": source.attribution,
    }


IMAGES_BLOCK_KEYS = ("aviso", "ventanas", "no_disponible")
"""Lista cerrada del bloque `imagenes_comparacion` de un indicio (ADR 0092 §3)."""
_INVALID_KEYS = "claves fuera de la lista cerrada"
_INVALID_SLOT = "franja fuera de las dos épocas"


def indicio_images_document(images: IndicioImages) -> dict[str, object]:
    return {
        "aviso": images.warning,
        "ventanas": [window_document(images.window)] if images.window is not None else [],
        "no_disponible": images.not_available,
    }


def _check_images_document(document: dict[str, object]) -> None:
    """Última barrera del bloque publicado: claves cerradas y solo las dos franjas. Lanza
    `ValueError` con un motivo fijo."""
    if set(document) != set(IMAGES_BLOCK_KEYS):
        raise ValueError(_INVALID_KEYS)
    windows = document["ventanas"]
    assert isinstance(windows, list)
    for window in windows:
        if set(window) != set(WINDOW_KEYS):
            raise ValueError(_INVALID_KEYS)
        for image in window["imagenes"]:
            if not set(IMAGE_KEYS) <= set(image) <= set(IMAGE_KEYS + OPTIONAL_IMAGE_KEYS):
                raise ValueError(_INVALID_KEYS)
            if image["franja"] not in INDICIO_IMAGE_SLOTS:
                raise ValueError(_INVALID_SLOT)
        for omitted in window["omitidas"]:
            if set(omitted) != set(OMISSION_KEYS):
                raise ValueError(_INVALID_KEYS)
            if omitted["franja"] not in INDICIO_IMAGE_SLOTS:
                raise ValueError(_INVALID_SLOT)


def _feature(item: PublishedDiscrepancy) -> dict[str, object]:
    card = item.card
    properties: dict[str, object] = {
        "tipo": card.kind,
        "etiqueta": card.label,
        "texto": card.text,
        "aviso": card.warning,
        "confianza": card.confidence_level,
        "evidencia": [evidence_document(source) for source in card.sources],
        "criterio": card.criterion,
        "descripcion_criterio": card.criterion_description,
        "aviso_omision": card.omission_notice,
        "convergencia": convergence_document(item.convergence),
        "imagenes_comparacion": indicio_images_document(item.images),
    }
    if item.legal_status:  # solo si el indicio toca vías pecuarias (#399)
        properties["estado_juridico"] = legal_status_document(item.legal_status)
    return {
        "type": "Feature",
        "id": item.public_id,
        "geometry": shape_to_geojson(item.zone, f"indicio {item.public_id!r}"),
        "properties": properties,
    }


def _sources(publication: DiscrepancyLayerPublication) -> list[PublicSource]:
    return [source for item in publication.content.items for source in item.card.sources]


def _published_images(publication: DiscrepancyLayerPublication) -> list[PublishedImage]:
    return [image for item in publication.content.items for image in item.images.images()]


def layer_provenance(publication: DiscrepancyLayerPublication, repository_url: str) -> Provenance:
    """Procedencia de la capa publicada: Parcel Intel, CC BY 4.0 (ADR 0035 §2), con la
    fecha de descarga más reciente de la evidencia citada y de las imágenes publicadas."""
    sources = _sources(publication)
    if not sources:
        raise PublishedLayerError(
            f"{DISCREPANCY_LAYER_ID}/{publication.municipality_code}: indicios sin evidencia"
        )
    dates = [source.retrieved_at for source in sources]
    dates += [image.retrieved_at for image in _published_images(publication)]
    return Provenance(
        source=DISCREPANCY_LAYER_SOURCE,
        url=repository_url,
        retrieved_at=max(dates),
        license=DISCREPANCY_LAYER_LICENSE,
        redistribution=Redistribution.PUBLIC,
    )


def _attributions(publication: DiscrepancyLayerPublication) -> list[str]:
    """Las de las fichas, las de las filas de la tabla de convergencia (todas de la lista
    cerrada `ROW_ATTRIBUTIONS`) y las de las imágenes publicadas (#456), ordenadas y sin
    repetir."""
    found = {source.attribution for source in _sources(publication) if source.attribution}
    for _, attributions, _ in publication.convergence_notes.sources:
        found.update(attributions)
    found |= {image.attribution for image in _published_images(publication)}
    return sorted(found)


def _comparison_notes(notes: IndicioImagesNotes) -> dict[str, object]:
    """Bloque `comparacion` de la colección (#456): sin huecos, que con dos épocas los
    explica el aviso."""
    return {
        "politica": notes.policy,
        "seleccion": notes.selection,
        "servidas_por": notes.served_by,
        "no_disponible": notes.not_available,
    }


def _images_sidecar(publication: DiscrepancyLayerPublication) -> dict[str, object]:
    notes = publication.images_notes
    images = _published_images(publication)
    return {
        "seleccion": notes.selection,
        "criterio": notes.criterion,
        "franjas": list(notes.slots),
        "periodos": list(notes.periods),
        "politica": notes.policy,
        "aviso": notes.warning,
        "servidores": sorted({server_of(image.url) for image in images}),
        "alojadas_en_el_sitio": False,
        "atribucion": sorted({image.attribution for image in images}),
    }


def layer_document(
    publication: DiscrepancyLayerPublication, provenance: Provenance
) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "properties": {
            "capa": DISCREPANCY_LAYER_ID,
            "municipio": publication.municipality_code,
            "nombre_municipio": publication.municipality_name,
            "criterio": _criterion_label(publication.criterion_id),
            "aviso": WARNING,
            "comparacion": _comparison_notes(publication.images_notes),
            "atribucion": _attributions(publication),
            "procedencia": provenance_document(provenance),
        },
        "features": [_feature(item) for item in publication.content.items],
    }


def sidecar_document(
    publication: DiscrepancyLayerPublication, provenance: Provenance
) -> dict[str, object]:
    sources = {
        (s.source, s.url, s.retrieved_at.isoformat(), s.license, s.attribution)
        for s in _sources(publication)
    }
    document: dict[str, object] = {
        **provenance_document(provenance),
        "capa": DISCREPANCY_LAYER_ID,
        "municipio": publication.municipality_code,
        "criterio": _criterion_label(publication.criterion_id),
        "aviso": WARNING,
        "atribucion": _attributions(publication),
        "fuentes": [
            {
                "origen": origin,
                "url": url,
                "fecha_descarga": retrieved_at,
                "licencia": license,
                "atribucion": attribution,
            }
            for origin, url, retrieved_at, license, attribution in sorted(sources)
        ]
        + image_sources(_published_images(publication)),
        "imagenes_comparacion": _images_sidecar(publication),
        "convergencia": convergence_sidecar(publication.convergence_notes),
        "transformacion": {
            "crs_origen": SOURCE_CRS,
            "crs_destino": TARGET_CRS,
            "decimales": DECIMALS,
            "simplificacion": None,
        },
    }
    if publication.legal_status_notes is not None:  # solo si algún indicio lo lleva (#399)
        document["estado_juridico"] = legal_status_sidecar(publication.legal_status_notes)
    return document


def check_no_parcel_identifiers(label: str, text: str) -> None:
    """Última barrera de los sinks de #94 y #170: `PublishedLayerError` si `text` tiene
    algo con forma de referencia catastral o de localizador de parcela."""
    for pattern in (CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE):
        match = pattern.search(text)
        if match is not None:
            raise PublishedLayerError(
                f"{label}: contiene algo con forma de referencia o localizador de parcela "
                f"({match.group(0)!r}); no se publica nada"
            )


def check_no_banned_words(label: str, text: str) -> None:
    """Última barrera de los sinks de #170 y #316: `PublishedLayerError` si `text` lleva
    una palabra vetada de la lista de #16."""
    found = banned_words_in(text)
    if found:
        raise PublishedLayerError(
            f"{label}: contiene palabras vetadas ({', '.join(found)}); no se publica nada"
        )


@dataclass(frozen=True)
class _Serialized:
    file: PublishedFile
    text: str
    sidecar: str
    entry: IndexEntry


class GeoJsonPublishedDiscrepancySink:
    """Implementa `PublishedDiscrepancySink` sobre `directory` (normalmente `site/datos`)."""

    def __init__(
        self,
        directory: Path,
        repository_url: str,
        size_threshold_bytes: int = DEFAULT_SIZE_THRESHOLD_BYTES,
    ) -> None:
        self._directory = directory
        self._repository_url = repository_url
        self._threshold = size_threshold_bytes

    def publish(
        self, publications: Sequence[DiscrepancyLayerPublication]
    ) -> tuple[PublishedFile, ...]:
        if not publications:
            return ()
        serialized = [self._serialize(publication) for publication in publications]
        new_keys = {(item.entry.layer_id, item.entry.municipality_code) for item in serialized}
        entries = [item.entry for item in serialized]
        entries += read_existing_entries(self._directory, skip=new_keys)
        index, index_provenance = build_index(entries, self._repository_url)
        index_text = dump_compact(index)
        index_provenance_text = dump_provenance(index_provenance)
        for label, text in (
            (INDEX_FILENAME, index_text),
            (INDEX_FILENAME + PROVENANCE_SUFFIX, index_provenance_text),
        ):
            check_no_parcel_identifiers(label, text)
            check_no_banned_words(label, text)

        for item in serialized:
            relative = Path(item.file.path)
            directory = self._directory / relative.parent
            write_atomic(directory, relative.name, item.text)
            write_atomic(directory, relative.name + PROVENANCE_SUFFIX, item.sidecar)
        write_atomic(self._directory, INDEX_FILENAME, index_text)
        write_atomic(self._directory, INDEX_FILENAME + PROVENANCE_SUFFIX, index_provenance_text)
        return tuple(item.file for item in serialized)

    def _serialize(self, publication: DiscrepancyLayerPublication) -> _Serialized:
        code = publication.municipality_code
        label = f"{DISCREPANCY_LAYER_ID}/{code}"
        for item in publication.content.items:
            try:
                check_published_convergence(item.convergence)
            except ConvergenceNotPublishableError as error:
                raise PublishedLayerError(
                    f"{label}: tabla de convergencia: {error.reason}"
                ) from error
            try:
                check_indicio_images(item.images)
                _check_images_document(indicio_images_document(item.images))
            except ComparisonNotPublishableError as error:
                raise PublishedLayerError(
                    f"{label}: imágenes de comparación: {error.reason}"
                ) from error
            except ValueError as error:
                raise PublishedLayerError(f"{label}: imágenes de comparación: {error}") from error
            for status in item.legal_status:
                try:
                    check_published_legal_status(status)
                except LegalStatusNotPublishableError as error:
                    raise PublishedLayerError(
                        f"{label}: estado jurídico: {error.reason}"
                    ) from error
        provenance = layer_provenance(publication, self._repository_url)
        document = layer_document(publication, provenance)
        text = dump_compact(document)
        sidecar = dump_provenance(sidecar_document(publication, provenance))
        for name, content in ((label, text), (label + PROVENANCE_SUFFIX, sidecar)):
            check_no_parcel_identifiers(name, content)
            check_no_banned_words(name, content)
        size = len(text.encode("utf-8"))
        if size > self._threshold:
            raise PublishedLayerError(
                f"{label}: pesa {size} bytes, por encima del umbral de {self._threshold}; "
                "no se publica nada"
            )
        try:
            entry = entry_from_document(DISCREPANCY_LAYER_ID, code, document)
        except PublishedLayerError as error:
            raise PublishedLayerError(f"{label}: {error}") from error
        return _Serialized(
            file=PublishedFile(
                layer_id=DISCREPANCY_LAYER_ID,
                municipality_code=code,
                path=f"{DISCREPANCY_LAYER_ID}/{code}.geojson",
                size_bytes=size,
                simplification=None,
                over_threshold=False,  # por encima del umbral falla (ADR 0049 §7, ADR 0057 §8)
            ),
            text=text,
            sidecar=sidecar,
            entry=entry,
        )
