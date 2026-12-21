"""Sink de tramos a verificar: `site/datos/candidatos/<ine>.geojson` (historias #170 y
#172, ADR 0048 y 0049).

Copia estructural del sink de indicios (#94, ADR 0044): GeoJSON RFC 7946 en EPSG:4326,
compacto y determinista, con su `.procedencia.json`, e índice regenerado entero. Lista
blanca cerrada: de cada tramo solo salen su geometría (la del trazado A), la ficha de
#169 y sus imágenes de comparación (enlaces al WMS del IGN o de la IDEM con el trazo en
píxeles, #172 y #208) y su tabla de convergencia de fuentes (`convergencia`, #315, ADR
0057), sin el id interno. Cada tramo lleva su `revision` (simple, doble o desempate; #244) y la
colección y el sidecar el recuento por modalidad.
La colección lleva el resumen de la medición ya redactado, «revisado a mano» y el bloque
`comparacion`. Sin simplificación. Todo o nada, y nunca borra lo publicado. Un fichero
por encima del umbral de peso no se escribe (ADR 0049 §7). Última barrera: si algún
texto (URL incluidas) casa con la forma de una referencia catastral o de un localizador
de parcela, o lleva una palabra vetada, no se escribe nada; antes, cada tabla pasa
`check_published_convergence`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from parcel_intel.adapters.published_layers.comparison import (
    check_recorrido_feature,
    check_recorrido_table,
    image_sources,
    recorrido_document,
    recorrido_published_images,
    recorrido_sidecar,
    recorrido_table_document,
    server_of,
)
from parcel_intel.adapters.published_layers.comparison import (
    images_document as images_document,
)
from parcel_intel.adapters.published_layers.convergence import (
    convergence_document,
    convergence_sidecar,
)
from parcel_intel.adapters.published_layers.discrepancy_sink import (
    check_no_banned_words,
    check_no_parcel_identifiers,
    evidence_document,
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
from parcel_intel.adapters.published_layers.projection import DECIMALS, SOURCE_CRS, TARGET_CRS
from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain.disappearance import PublishedDisappearance, PublishedIntervalEnd
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_candidate_card import CANDIDATE_LAYER_NAME
from parcel_intel.domain.public_card import WARNING, PublicSource
from parcel_intel.domain.published_candidate import (
    CANDIDATE_LAYER_ID,
    CANDIDATE_LAYER_LICENSE,
    CANDIDATE_LAYER_SOURCE,
    REVIEW_MODE_TEXTS,
    REVIEWED_BY_HAND,
    CandidateLayerPublication,
    MeasurementSummary,
    PublishedCandidate,
)
from parcel_intel.domain.published_comparison import ComparisonNotes, PublishedImage
from parcel_intel.domain.published_convergence import (
    ConvergenceNotPublishableError,
    check_published_convergence,
)
from parcel_intel.domain.published_layers import PublishedFile


def _comparison_notes(notes: ComparisonNotes) -> dict[str, object]:
    return {
        "politica": notes.policy,
        "huecos": [
            {"desde": gap.from_year, "hasta": gap.to_year, "texto": gap.text} for gap in notes.gaps
        ],
        "servidas_por": notes.served_by,
        "no_disponible": notes.not_available,
    }


def _interval_end(end: PublishedIntervalEnd) -> dict[str, object]:
    return {
        "periodo": end.period,
        "franja": end.slot,
        "atribucion": end.attribution,
        "urls": list(end.urls),
    }


def disappearance_document(block: PublishedDisappearance) -> dict[str, object]:
    return {
        "politica": block.policy,
        "desde_ano": block.from_year,
        "hasta_ano": block.to_year,
        "texto": block.text,
        "visible": _interval_end(block.visible),
        "no_visible": _interval_end(block.not_visible),
    }


def _review_mode(item: PublishedCandidate) -> str:
    """La modalidad, de un conjunto cerrado (CA5 de #244): nunca quién revisó."""
    if item.review_mode not in REVIEW_MODE_TEXTS:
        raise PublishedLayerError(
            f"tramo {item.public_id!r}: modalidad de revisión no válida; no se publica nada"
        )
    return item.review_mode


def _review_counts(publication: CandidateLayerPublication) -> dict[str, object]:
    items = publication.content.items
    return {
        "revision_simple": sum(1 for i in items if i.review_mode == "simple"),
        "doble_revision": sum(1 for i in items if i.review_mode == "doble"),
        "revision_desempate": sum(1 for i in items if i.review_mode == "desempate"),
    }


def _feature(item: PublishedCandidate) -> dict[str, object]:
    card = item.card
    properties: dict[str, object] = {
        "etiqueta": card.label,
        "texto": card.text,
        "aviso": card.warning,
        "confianza": card.confidence_level,
        "evidencia": [evidence_document(source) for source in card.sources],
        "aviso_omision": card.omission_notice,
        "revision": _review_mode(item),
        "imagenes_comparacion": images_document(item.comparison),
    }
    if item.disappearance is not None:
        properties["desaparicion"] = disappearance_document(item.disappearance)
    properties["convergencia"] = convergence_document(item.convergence)
    if item.recorrido is not None:
        properties["recorrido"] = recorrido_document(item.recorrido)
    return {
        "type": "Feature",
        "id": item.public_id,
        "geometry": shape_to_geojson(item.stretch, f"tramo {item.public_id!r}"),
        "properties": properties,
    }


def measurement_document(summary: MeasurementSummary) -> dict[str, object]:
    return {
        "fecha": summary.run_date.isoformat(),
        "conjunto": summary.validation_label,
        "metodo": summary.method,
        "casos_en_ambito": summary.cases_in_scope,
        "casos_evaluables": summary.evaluable_cases,
        "casos_senalados": summary.flagged_cases,
        "candidatos_evaluables": summary.evaluable_candidates,
        "candidatos_que_casan": summary.hit_candidates,
        "cobertura": summary.coverage_text,
        "precision_cota_inferior": summary.precision_text,
        "texto": list(summary.texts),
    }


def _sources(publication: CandidateLayerPublication) -> list[PublicSource]:
    return [source for item in publication.content.items for source in item.card.sources]


def _published_images(publication: CandidateLayerPublication) -> list[PublishedImage]:
    return [image for item in publication.content.items for image in item.comparison.images()]


def _recorrido_images(publication: CandidateLayerPublication) -> list[PublishedImage]:
    notes = publication.recorrido_notes
    if notes is None:
        return []
    return [
        image
        for item in publication.content.items
        if item.recorrido is not None
        for image in recorrido_published_images(item.recorrido, notes)
    ]


def layer_provenance(publication: CandidateLayerPublication, repository_url: str) -> Provenance:
    """Procedencia de la capa publicada: Paso Común, CC BY 4.0 (ADR 0035 §2), con la
    fecha de descarga más reciente de la evidencia citada y de las imágenes."""
    sources = _sources(publication)
    if not sources:
        raise PublishedLayerError(
            f"{CANDIDATE_LAYER_ID}/{publication.municipality_code}: tramos sin evidencia"
        )
    dates = [source.retrieved_at for source in sources]
    dates += [image.retrieved_at for image in _published_images(publication)]
    dates += [image.retrieved_at for image in _recorrido_images(publication)]
    return Provenance(
        source=CANDIDATE_LAYER_SOURCE,
        url=repository_url,
        retrieved_at=max(dates),
        license=CANDIDATE_LAYER_LICENSE,
        redistribution=Redistribution.PUBLIC,
    )


def _attributions(publication: CandidateLayerPublication) -> list[str]:
    found = {source.attribution for source in _sources(publication) if source.attribution}
    found |= {image.attribution for image in _published_images(publication)}
    found |= {image.attribution for image in _recorrido_images(publication)}
    return sorted(found)


def _image_block(publication: CandidateLayerPublication) -> dict[str, object]:
    images = _published_images(publication)
    return {
        "servidores": sorted({server_of(image.url) for image in images}),
        "alojadas_en_el_sitio": False,
        "politica": publication.comparison_notes.policy,
        "atribucion": sorted({image.attribution for image in images}),
    }


def layer_document(
    publication: CandidateLayerPublication, provenance: Provenance
) -> dict[str, object]:
    properties: dict[str, object] = {
        "capa": CANDIDATE_LAYER_ID,
        "nombre_capa": CANDIDATE_LAYER_NAME,
        "municipio": publication.municipality_code,
        "nombre_municipio": publication.municipality_name,
        "metodo": publication.method,
        "aviso": WARNING,
        "revisado_a_mano": REVIEWED_BY_HAND,
        "revision": _review_counts(publication),
        "medicion": measurement_document(publication.measurement),
        "comparacion": _comparison_notes(publication.comparison_notes),
        "atribucion": _attributions(publication),
        "procedencia": provenance_document(provenance),
    }
    if publication.recorrido_notes is not None:
        properties["recorrido"] = recorrido_table_document(publication.recorrido_notes)
    return {
        "type": "FeatureCollection",
        "properties": properties,
        "features": [_feature(item) for item in publication.content.items],
    }


def sidecar_document(
    publication: CandidateLayerPublication, provenance: Provenance
) -> dict[str, object]:
    sources = {
        (s.source, s.url, s.retrieved_at.isoformat(), s.license, s.attribution)
        for s in _sources(publication)
    }
    summary = publication.measurement
    recorrido: dict[str, object] = {}
    if publication.recorrido_notes is not None:
        recorrido["recorrido"] = recorrido_sidecar(publication.recorrido_notes)
    intervals = sum(1 for item in publication.content.items if item.disappearance is not None)
    disappearance: dict[str, object] = {}
    if intervals:
        disappearance["desaparicion"] = {
            "politica": next(
                item.disappearance.policy
                for item in publication.content.items
                if item.disappearance is not None
            ),
            "tramos_con_intervalo": intervals,
            "observaciones": (
                f"a mano, en curated/candidatos/{publication.municipality_code}/observaciones.json"
            ),
        }
    return {
        **provenance_document(provenance),
        "capa": CANDIDATE_LAYER_ID,
        "municipio": publication.municipality_code,
        "metodo": publication.method,
        "aviso": WARNING,
        "revisado_a_mano": REVIEWED_BY_HAND,
        "revision": _review_counts(publication),
        "medicion": {
            "fecha": summary.run_date.isoformat(),
            "conjunto": summary.validation_label,
            "metodo": summary.method,
        },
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
        + image_sources(_published_images(publication) + _recorrido_images(publication)),
        "imagenes_comparacion": _image_block(publication),
        **recorrido,
        **disappearance,
        "convergencia": convergence_sidecar(publication.convergence_notes),
        "transformacion": {
            "crs_origen": SOURCE_CRS,
            "crs_destino": TARGET_CRS,
            "decimales": DECIMALS,
            "simplificacion": None,
        },
    }


def _check_recorrido(publication: CandidateLayerPublication, document: dict[str, object]) -> None:
    """Última barrera del bloque `recorrido` (ADR 0155 §7), sobre lo que se va a escribir."""
    notes = publication.recorrido_notes
    if notes is None:
        return
    properties = cast(dict[str, object], document["properties"])
    table = cast(dict[str, object], properties["recorrido"])
    check_recorrido_table(table, notes)
    flights = cast(list[dict[str, object]], table["vuelos"])
    features = cast(list[dict[str, object]], document["features"])
    for item, feature in zip(publication.content.items, features, strict=True):
        feature_properties = cast(dict[str, object], feature["properties"])
        if item.recorrido is None:
            raise PublishedLayerError("recorrido: falta en un tramo; no se publica nada")
        check_recorrido_feature(
            feature_properties.get("recorrido"),
            item.recorrido,
            notes,
            flights,
            cast(list[dict[str, object]], feature_properties["imagenes_comparacion"]),
        )


@dataclass(frozen=True)
class _Serialized:
    file: PublishedFile
    text: str
    sidecar: str
    entry: IndexEntry


class GeoJsonPublishedCandidateSink:
    """Implementa `PublishedCandidateSink` sobre `directory` (normalmente `site/datos`)."""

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
        self, publications: Sequence[CandidateLayerPublication]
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

    def _serialize(self, publication: CandidateLayerPublication) -> _Serialized:
        code = publication.municipality_code
        label = f"{CANDIDATE_LAYER_ID}/{code}"
        for item in publication.content.items:
            try:
                check_published_convergence(item.convergence)
            except ConvergenceNotPublishableError as error:
                raise PublishedLayerError(
                    f"{label}: tabla de convergencia: {error.reason}"
                ) from error
        provenance = layer_provenance(publication, self._repository_url)
        document = layer_document(publication, provenance)
        _check_recorrido(publication, document)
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
            entry = entry_from_document(CANDIDATE_LAYER_ID, code, document)
        except PublishedLayerError as error:
            raise PublishedLayerError(f"{label}: {error}") from error
        return _Serialized(
            file=PublishedFile(
                layer_id=CANDIDATE_LAYER_ID,
                municipality_code=code,
                path=f"{CANDIDATE_LAYER_ID}/{code}.geojson",
                size_bytes=size,
                simplification=None,
                over_threshold=False,  # por encima del umbral falla (ADR 0049 §7)
            ),
            text=text,
            sidecar=sidecar,
            entry=entry,
        )
