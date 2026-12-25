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
`.procedencia.json`). Desde #459 (ADR 0097) una feature es un tramo del indicio sobre el eje de su
vía (o, sin eje, el indicio entero) con `indicio`, `ids_anteriores` y `tramo` (lista cerrada por
`estado`); la colección lleva `formato` y el `.procedencia.json` el bloque `tramos` (sin ids).
Ninguna imagen se aloja en el sitio: son enlaces al WMS. Sin
simplificación (las zonas son trozos de trazados ya publicados). Todo o nada, y nunca
borra lo publicado. Un fichero por encima del umbral de peso no se escribe (ADR 0057 §8).
Última barrera: si algún texto del fichero, su `.procedencia.json`, el índice o su
procedencia casa con la forma de una referencia catastral o de un localizador de parcela,
o lleva una palabra vetada, no se escribe nada; antes, cada tabla pasa
`check_published_convergence`, cada bloque de imágenes `check_indicio_images` y la lista
cerrada de sus claves, y cada estado jurídico `check_published_legal_status`. Tampoco se
escribe nada si el texto lleva un id interno de tramo (`ti-…`, ADR 0091) o si `tramo` o el
bloque `tramos` se salen de su lista cerrada.

Cita del callejero oficial (#625, ADR 0117): una feature con coincidencia lleva al final de
`convergencia.filas` la fila informativa fija (`street_citation_row`), que pasa
`check_published_street_citation`; el `.procedencia.json` lleva siempre que se calculó el bloque
`callejero` (método, umbrales, procedencia de la capa, marca de los textos y recuentos, sin
nombres ni ids) y, si alguna feature lleva la cita, la colección añade su atribución y su fuente.
La búsqueda de palabras vetadas en el fichero de la capa quita antes el literal aprobado exacto
(`without_approved_street_citation`, solo con la marca vigente); el `.procedencia.json` y el
índice se comprueban enteros.

Contexto de planeamiento (#403, ADR 0124): una feature que cruza parcelación catalogada lleva
`planeamiento` (lista cerrada `PLANNING_FEATURE_KEYS`, sin geometría, id ni texto oficial de la
zona); el `.procedencia.json` lleva siempre que se calculó el bloque `planeamiento` (lista
cerrada `PLANNING_SIDECAR_KEYS`) y, con algún bloque, la colección añade la atribución de la
capa (`PLANNING_LICENSE`).

Retirada de trozos (#416, ADR 0128): el `.procedencia.json` lleva siempre que se calculó el
bloque `retirada` (lista cerrada `WITHDRAWAL_SIDECAR_KEYS`: política, umbrales con su nota,
métodos de las señales, procedencia de la capa de planeamiento con su sha256, origen, licencia y
fechas de las construcciones sin URLs de teselas, y recuentos; sin ids ni geometría). Si se
retiran todos los indicios del municipio se publica una colección vacía con su
`.procedencia.json`, que sustituye a la anterior; una colección vacía no tiene entrada en el
índice (no tiene extensión).

Retirada por revisión (#871, ADR 0153): un tramo con rechazo vigente no se escribe. Los
agregados de la colección y de la procedencia (`procedencia`, `atribucion`, `fuentes`,
`imagenes_comparacion`) cuentan también los retirados (`withdrawn_by_review`), sin nada por
tramo: describen la tubería antes de la revisión y no cambian con una decisión. La única huella
pública es `revision_indicios.recuento.retirados_por_revision`.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from parcel_intel.adapters.published_indicios.reader import parse_published_indicio_document
from parcel_intel.adapters.published_layers.comparison import (
    IMAGE_KEYS,
    OMISSION_KEYS,
    OPTIONAL_IMAGE_KEYS,
    WINDOW_KEYS,
    check_recorrido_feature,
    check_recorrido_table,
    image_sources,
    recorrido_document,
    recorrido_published_images,
    recorrido_sidecar,
    recorrido_table_document,
    server_of,
    window_document,
)
from parcel_intel.adapters.published_layers.convergence import (
    convergence_document,
    convergence_sidecar,
    street_citation_row,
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
    SIDECAR_KEYS,
    check_legal_status_sidecar_block,
    legal_status_document,
    legal_status_sidecar,
)
from parcel_intel.adapters.published_layers.projection import DECIMALS, SOURCE_CRS, TARGET_CRS
from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain import indicio_union_texts as union_texts
from parcel_intel.domain.field_check import MONTH_RE
from parcel_intel.domain.field_check_texts import (
    field_check_mark_text,
    field_check_texts_approved,
)
from parcel_intel.domain.indicio_images import (
    INDICIO_IMAGE_SLOTS,
    IndicioImages,
    IndicioImagesNotes,
    check_indicio_images,
)
from parcel_intel.domain.indicio_informative_texts import (
    INFORMATIVE_CARD_TEXTS,
    indicio_informative_texts_approved,
)
from parcel_intel.domain.indicio_package import TRAMO_ID_RE, PublishedIndicioFile
from parcel_intel.domain.indicio_planning_context import (
    PLANNING_CONTEXT_MIN_M_VALIDATED,
    PlanningContextNotes,
    PublishedPlanningContext,
)
from parcel_intel.domain.indicio_public_marks import IndicioReviewNotes
from parcel_intel.domain.indicio_public_review_texts import (
    INDICIO_IMAGES_WARNING_REVIEWED,
    REVIEWED_MARK_TEXT,
    indicio_public_review_texts_approved,
)
from parcel_intel.domain.indicio_stretches import (
    STRETCH_ID_RE,
    STRETCH_METHOD,
    stretch_thresholds,
)
from parcel_intel.domain.indicio_union_types import (
    REST_METHOD,
    REST_PROPERTY,
    UNION_METHOD,
    UNION_NEAR_METHOD,
    UNION_SIDECAR_METHOD_V2,
    UNION_SIDECAR_METHOD_V3,
    PublishedUnion,
    UnionNotes,
    UnionOrigin,
)
from parcel_intel.domain.piece_withdrawal import (
    SIGNAL_METHODS,
    WITHDRAWAL_METHOD,
    WITHDRAWAL_POLICY,
    WITHDRAWAL_THRESHOLDS_NOTE,
    WithdrawalNotes,
    infrastructure_rule,
    road_crossing_rule,
    withdrawal_thresholds,
)
from parcel_intel.domain.planning_polygon import PLANNING_LICENSE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import WARNING, PublicSource, TextValidation, banned_words_in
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
from parcel_intel.domain.published_stretches import (
    AXIS_SOURCE_TEXT,
    ID_RULE_TEXT,
    PUBLIC_STRETCH_ID_METHOD,
    PUBLISHED_FORMAT,
    PublishedNoStretch,
    PublishedStretch,
    StretchNotes,
)
from parcel_intel.domain.street_directory import STREET_DIRECTORY_ATTRIBUTION
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_NOTICE,
    STREET_CITATION_THRESHOLDS_VALIDATED,
    StreetCitationNotes,
    StreetCitationNotPublishableError,
    check_published_street_citation,
    without_approved_street_citation,
)
from parcel_intel.domain.strip_axis import AXIS_METHOD
from parcel_intel.domain.withdrawn_context import (
    WITHDRAWN_CONTEXT_FORMAT,
    WITHDRAWN_CONTEXT_KEYS,
    WITHDRAWN_CONTEXT_MOTIVES,
    WITHDRAWN_CONTEXT_ROUTE_KEYS,
    WITHDRAWN_CONTEXT_TEXT_KEYS,
    PublishedWithdrawnContext,
    WithdrawnContextNotes,
)
from parcel_intel.ports.errors import PublishedIndicioFileError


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
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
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


STRETCH_KEYS_WITH_AXIS = (
    "estado",
    "via",
    "km_inicio",
    "km_fin",
    "longitud_m",
    "muy_corto",
    "rotulo",
    "aviso",
)
STRETCH_AXIS_BLOCK_KEY = "eje"
"""Bloque `tramo.eje`, solo en los tramos de un eje secundario (ADR 0160 §6, #905)."""
STRETCH_AXIS_KEYS = ("n", "tipo", "sale_de", "km_empalme_m")
STRETCH_KEYS_WITHOUT_AXIS = ("estado", "via", "motivo", "detalle")
SECONDARY_STRETCHES_SIDECAR_KEY = "tramos_ejes_secundarios"
"""Solo en el bloque `tramos` de un municipio con algún tramo de eje secundario."""
STRETCHES_SIDECAR_KEYS = (
    "formato",
    "metodo",
    "metodo_eje",
    "id_publico",
    "regla_ids_anteriores",
    "umbrales",
    "fuente_eje",
    "indicios_con_tramos",
    "indicios_sin_tramos",
    "fuera_del_municipio",
    "sin_tramos_significativos",
    "tramos",
    "muy_cortos",
    "ids_anteriores",
)
"""Listas cerradas de `tramo` (por `estado`) y del bloque `tramos` (ADR 0097 §2 y §10)."""
THRESHOLDS_NOTE = "valores iniciales no validados"


def stretch_document(placement: PublishedStretch | PublishedNoStretch) -> dict[str, object]:
    """Bloque `tramo` de una feature: km en kilómetros con 3 decimales."""
    if isinstance(placement, PublishedStretch):
        document: dict[str, object] = {
            "estado": "con_eje",
            "via": placement.route_id,
            "km_inicio": round(placement.km_start_m / 1000, 3),
            "km_fin": round(placement.km_end_m / 1000, 3),
            "longitud_m": placement.length_m,
            "muy_corto": placement.too_short,
            "rotulo": placement.label,
            "aviso": placement.warning,
        }
        if placement.axis is not None:  # solo en un eje secundario: el principal no cambia
            document[STRETCH_AXIS_BLOCK_KEY] = {
                "n": placement.axis.number,
                "tipo": placement.axis.kind,
                "sale_de": placement.axis.parent,
                "km_empalme_m": placement.axis.junction_km_m,
            }
        return document
    return {
        "estado": "sin_eje",
        "via": placement.route_id,
        "motivo": placement.reason,
        "detalle": placement.detail,
    }


def _check_stretch_document(document: dict[str, object]) -> None:
    """Última barrera de `tramo`: lista cerrada por `estado`. `ValueError` con motivo fijo."""
    keys = {"con_eje": STRETCH_KEYS_WITH_AXIS, "sin_eje": STRETCH_KEYS_WITHOUT_AXIS}.get(
        str(document.get("estado"))
    )
    if keys is None:
        raise ValueError(_INVALID_KEYS)
    found = set(document)
    axis = document.get(STRETCH_AXIS_BLOCK_KEY)
    if document.get("estado") == "con_eje" and axis is not None:
        if not isinstance(axis, dict) or set(axis) != set(STRETCH_AXIS_KEYS):
            raise ValueError(_INVALID_KEYS)
        found.discard(STRETCH_AXIS_BLOCK_KEY)
    if found != set(keys):
        raise ValueError(_INVALID_KEYS)


def stretches_sidecar(notes: StretchNotes) -> dict[str, object]:
    """Bloque `tramos` del `.procedencia.json`: métodos, regla y recuentos; ningún id."""
    document: dict[str, object] = {
        "formato": PUBLISHED_FORMAT,
        "metodo": STRETCH_METHOD,
        "metodo_eje": AXIS_METHOD,
        "id_publico": PUBLIC_STRETCH_ID_METHOD,
        "regla_ids_anteriores": ID_RULE_TEXT,
        "umbrales": {**stretch_thresholds(), "nota": THRESHOLDS_NOTE},
        "fuente_eje": AXIS_SOURCE_TEXT,
        "indicios_con_tramos": notes.indicios_with_stretches,
        "indicios_sin_tramos": dict(notes.indicios_without_stretches),
        "fuera_del_municipio": notes.outside_municipality,
        "sin_tramos_significativos": notes.not_significant,
        "tramos": notes.stretches,
        "muy_cortos": notes.too_short,
        "ids_anteriores": notes.previous_ids,
    }
    if notes.secondary_stretches:  # solo si los hay: sin ejes secundarios, la salida de siempre
        document[SECONDARY_STRETCHES_SIDECAR_KEY] = notes.secondary_stretches
    return document


def check_no_internal_stretch_ids(label: str, text: str) -> None:
    """Última barrera (#459): ningún id interno de tramo (`ti-…`, ADR 0091) sale publicado."""
    if STRETCH_ID_RE.search(text) is not None:
        raise PublishedLayerError(
            f"{label}: contiene un id interno de tramo de indicio; no se publica nada"
        )


STREET_SIDECAR_KEYS = ("metodo", "umbrales", "fuente", "aviso", "textos", "recuento")
"""Lista cerrada del bloque `callejero` del `.procedencia.json` (#625, CA10)."""


def street_citation_sidecar(notes: StreetCitationNotes) -> dict[str, object]:
    """Bloque `callejero`: sin nombres de vial, cdvial ni ids."""
    provenance = notes.provenance
    return {
        "metodo": notes.method,
        "umbrales": {
            "distancia_m": notes.thresholds.distance_m,
            "fraccion_minima": notes.thresholds.min_fraction,
            "longitud_minima_m": notes.thresholds.min_length_m,
            "validados": STREET_CITATION_THRESHOLDS_VALIDATED,
        },
        "fuente": {
            "origen": provenance.source,
            "url": provenance.url,
            "fecha_descarga": provenance.retrieved_at.isoformat(),
            "licencia": provenance.license,
            "atribucion": STREET_DIRECTORY_ATTRIBUTION,
            "sha256": notes.source_sha256,
            "fecha_dato": notes.data_date,
        },
        "aviso": STREET_CITATION_NOTICE,
        "textos": {
            "validado_por_fundador": notes.validation.validated_by_founder.isoformat(),
            "url": notes.validation.validation_url,
            "huella": notes.validation.text_hash,
        },
        "recuento": {
            "tramos_con_cita": notes.with_citation,
            "tramos_sin_cita": notes.without_citation,
        },
    }


PLANNING_FEATURE_KEYS = (
    "categoria",
    "metros_dentro",
    "texto",
    "instrumentos",
    "fecha_consulta",
)
"""Lista cerrada del bloque `planeamiento` de cada feature (#403, CA1)."""
PLANNING_SIDECAR_KEYS = (
    "metodo",
    "estado",
    "umbral_m",
    "umbral_validado",
    "textos",
    "fuente",
    "recuento",
)
"""Lista cerrada del bloque `planeamiento` del `.procedencia.json` (#403, CA5)."""


def planning_context_document(context: PublishedPlanningContext) -> dict[str, object]:
    """Bloque `planeamiento` de una feature, campo a campo."""
    return {
        "categoria": context.category,
        "metros_dentro": context.metres_inside,
        "texto": context.text,
        "instrumentos": [
            {
                "instrumento": item.instrument,
                "fecha_instrumento": item.instrument_date.isoformat(),
            }
            for item in context.instruments
        ],
        "fecha_consulta": context.consulted_on.isoformat(),
    }


def planning_sidecar(notes: PlanningContextNotes) -> dict[str, object]:
    """Bloque `planeamiento` del `.procedencia.json`: sin ids ni geometría."""
    provenance = notes.layer_provenance
    validation = notes.validation
    return {
        "metodo": notes.method,
        "estado": notes.status,
        "umbral_m": notes.min_metres,
        "umbral_validado": PLANNING_CONTEXT_MIN_M_VALIDATED,
        "textos": (
            {
                "validado_por_fundador": validation.validated_by_founder.isoformat(),
                "url": validation.validation_url,
                "huella": validation.text_hash,
            }
            if validation is not None
            else None
        ),
        "fuente": (
            {
                "origen": provenance.source,
                "url": provenance.url,
                "fecha_descarga": provenance.retrieved_at.isoformat(),
                "licencia": provenance.license,
                "redistribucion": provenance.redistribution.value,
                "atribucion": PLANNING_LICENSE,
            }
            if provenance is not None
            else None
        ),
        "recuento": {
            "tramos_con_linea": notes.with_block,
            "por_debajo_del_umbral": notes.below_threshold,
            "sin_via_pecuaria": notes.without_livestock_trail,
        },
    }


REVIEW_SIDECAR_KEYS = ("metodo", "criterio", "textos", "recuento")
REVIEW_COUNT_KEYS = ("revisados", "retirados_por_revision", "sin_marca", "comprobados_en_campo")
REVIEW_METHOD = "marca_revision_indicio@2"
REVIEW_CRITERION = (
    "Doble revisión del ADR 0068 sobre la huella huella_indicio@1 del tramo; solo cuentan las "
    "decisiones vigentes; un tramo con un rechazo vigente no se publica."
)
"""Listas cerradas de los bloques `revision` y `campo` de cada feature y del bloque
`revision_indicios` del `.procedencia.json` (#735, ADR 0129; `@2` desde el ADR 0153, #871)."""


def review_sidecar(notes: IndicioReviewNotes) -> dict[str, object]:
    """Bloque `revision_indicios` del `.procedencia.json`: sin ids, alias ni fechas de decisión."""
    validation = notes.validation
    return {
        "metodo": REVIEW_METHOD,
        "criterio": REVIEW_CRITERION,
        "textos": (
            {
                "validado_por_fundador": validation.validated_by_founder.isoformat(),
                "url": validation.validation_url,
                "huella": validation.text_hash,
            }
            if validation is not None
            else None
        ),
        "recuento": {
            "revisados": notes.reviewed,
            "retirados_por_revision": notes.withdrawn,
            "sin_marca": notes.unmarked,
            "comprobados_en_campo": notes.field_marks,
        },
    }


INFORMATIVE_SIDECAR_KEYS = ("metodo", "textos", "recuento")
INFORMATIVE_TEXT_KEYS = ("validado_por_fundador", "url", "huella")
INFORMATIVE_METHOD = "capa_informativa_indicio@1"
"""Lista cerrada del bloque `indicios_informativos` del `.procedencia.json` (#825, ADR 0145):
método, marca de los textos y recuento de tramos informativos; sin ids."""


def informative_sidecar(notes: IndicioReviewNotes) -> dict[str, object]:
    """Bloque `indicios_informativos`; solo se llama con `notes.informative > 0`."""
    validation = notes.informative_validation
    if validation is None:
        raise ValueError("informative_sidecar: tramos informativos sin la marca de los textos")
    return {
        "metodo": INFORMATIVE_METHOD,
        "textos": {
            "validado_por_fundador": validation.validated_by_founder.isoformat(),
            "url": validation.validation_url,
            "huella": validation.text_hash,
        },
        "recuento": notes.informative,
    }


WITHDRAWAL_SIDECAR_KEYS = (
    "metodo",
    "politica",
    "umbrales",
    "infraestructura",
    "red_ign",
    "metodos_senales",
    "capa_planeamiento",
    "construcciones",
    "recuento",
)
"""Lista cerrada del bloque `retirada` del `.procedencia.json` (#416, CA6)."""
WITHDRAWAL_COUNT_KEYS = (
    "indicios_retirados",
    "indicios_recortados",
    "tramos_recortados",
    "tramos_retirados",
    "residuos_retirados",
    "partes_no_significativas",
    "trozos_por_motivo",
    "metros_por_motivo",
    "trozos_sin_datos",
    "cruces_infraestructura",
    "metros_infraestructura",
    "cruces_infraestructura_sin_proyeccion",
    "cruces_red_ign",
    "metros_red_ign",
    "cruces_red_ign_parciales",
    "cruces_red_ign_sin_km",
)


def withdrawal_sidecar(notes: WithdrawalNotes) -> dict[str, object]:
    """Bloque `retirada` del `.procedencia.json`: sin ids, sin geometría y sin URLs de
    teselas de Catastro (solo origen, licencia y fechas de las construcciones)."""
    sources = notes.sources
    layer = sources.planning_provenance
    road = sources.road_provenance
    retrieved = sources.built_zone_retrieved
    return {
        "metodo": WITHDRAWAL_METHOD,
        "politica": WITHDRAWAL_POLICY,
        "umbrales": {**withdrawal_thresholds(), "nota": WITHDRAWAL_THRESHOLDS_NOTE},
        "infraestructura": infrastructure_rule(),  # #706: sin la nota interna
        "red_ign": {  # #844, ADR 0150: regla, umbrales y fuente; sin ids ni geometría
            **road_crossing_rule(),
            "fuente": (
                {
                    "origen": road.source,
                    "url": road.url,
                    "fecha_descarga": road.retrieved_at.isoformat(),
                    "licencia": road.license,
                    "atribucion": sources.road_attribution,
                    "sha256": sources.road_sha256,
                }
                if road is not None
                else None
            ),
        },
        "metodos_senales": {
            **SIGNAL_METHODS,
            "zona_edificada": sources.built_zone_method,
            "planeamiento": sources.planning_method,
        },
        "capa_planeamiento": (
            {
                "origen": layer.source,
                "url": layer.url,
                "fecha_descarga": layer.retrieved_at.isoformat(),
                "licencia": layer.license,
                "sha256": sources.planning_sha256,
            }
            if layer is not None
            else None
        ),
        "construcciones": {
            "fuentes": [
                {"origen": origin, "licencia": license or None}
                for origin, license in sources.built_zone_sources
            ],
            "fecha_descarga_min": retrieved[0].isoformat() if retrieved is not None else None,
            "fecha_descarga_max": retrieved[1].isoformat() if retrieved is not None else None,
        },
        "recuento": {
            "indicios_retirados": notes.indicios_withdrawn,
            "indicios_recortados": notes.indicios_cut,
            "tramos_recortados": notes.stretches_cut,
            "tramos_retirados": notes.stretches_withdrawn,
            "residuos_retirados": notes.slivers_withdrawn,
            "partes_no_significativas": notes.parts_insignificant,
            "trozos_por_motivo": dict(notes.pieces_by_reason),
            "metros_por_motivo": dict(notes.metres_by_reason),
            "trozos_sin_datos": dict(notes.pieces_missing),
            "cruces_infraestructura": notes.infrastructure_crossings,
            "metros_infraestructura": notes.infrastructure_metres,
            "cruces_infraestructura_sin_proyeccion": notes.infrastructure_unmapped,
            "cruces_red_ign": notes.road_crossings,
            "metros_red_ign": notes.road_metres,
            "cruces_red_ign_parciales": notes.road_partial,
            "cruces_red_ign_sin_km": notes.road_unmapped,
        },
    }


WITHDRAWN_CONTEXT_SIDECAR_KEYS = ("formato", "textos", "vias")
"""Lista cerrada del bloque `contexto_retirado` del `.procedencia.json` (#730)."""


def withdrawn_context_document(context: PublishedWithdrawnContext) -> dict[str, object]:
    """Miembro `contexto_retirado` de la colección: sin km, metros, recuentos ni ids (#730)."""
    return {
        "formato": WITHDRAWN_CONTEXT_FORMAT,
        "encabezado": context.header,
        "vias": [
            {
                "via": route.route,
                "textos": [{"motivo": t.motive, "texto": t.text} for t in route.texts],
            }
            for route in context.routes
        ],
    }


def check_withdrawn_context_document(document: dict[str, object]) -> None:
    """Lista cerrada de claves del miembro y de cada vía, antes de serializar."""
    if tuple(document) != WITHDRAWN_CONTEXT_KEYS:
        raise ValueError(_INVALID_KEYS)
    routes = document["vias"]
    if not isinstance(routes, list):
        raise ValueError(_INVALID_KEYS)
    for route in routes:
        if not isinstance(route, dict) or tuple(route) != WITHDRAWN_CONTEXT_ROUTE_KEYS:
            raise ValueError(_INVALID_KEYS)
        texts = route["textos"]
        if not isinstance(texts, list) or not texts:
            raise ValueError(_INVALID_KEYS)
        last = -1
        for item in texts:
            if not isinstance(item, dict) or tuple(item) != WITHDRAWN_CONTEXT_TEXT_KEYS:
                raise ValueError(_INVALID_KEYS)
            motive, text = item["motivo"], item["texto"]
            if motive not in WITHDRAWN_CONTEXT_MOTIVES or not isinstance(text, str) or not text:
                raise ValueError(_INVALID_KEYS)
            position = WITHDRAWN_CONTEXT_MOTIVES.index(motive)
            if position <= last:
                raise ValueError(_INVALID_KEYS)
            last = position


def withdrawn_context_sidecar(notes: WithdrawnContextNotes) -> dict[str, object]:
    """Bloque `contexto_retirado` del `.procedencia.json`: sin ids de vía."""
    validation = notes.validation
    return {
        "formato": WITHDRAWN_CONTEXT_FORMAT,
        "textos": (
            {
                "validado_por_fundador": validation.validated_by_founder.isoformat(),
                "url": validation.validation_url,
                "huella": validation.text_hash,
            }
            if validation is not None
            else None
        ),
        "vias": notes.routes,
    }


UNION_KEYS = ("metodo", "fuentes", "origenes")
UNION_ORIGIN_KEYS = ("tramo", "indicio", "huella_sha256")
UNION_SIDECAR_KEYS = ("metodo", "regla", "textos", "recuento")
UNION_COUNT_KEYS = ("tramos_unidos", "tramos_absorbidos", "pares_no_unidos")
UNION_COUNT_KEYS_V2 = (
    "tramos_unidos",
    "tramos_unidos_casi_iguales",
    "tramos_absorbidos",
    "pares_no_unidos",
    "pares_casi_iguales_no_unidos",
)
UNION_COUNT_KEYS_V3 = (*UNION_COUNT_KEYS_V2, "restos_publicados", "restos_no_publicados")
UNION_FEATURE_METHODS = (UNION_METHOD, UNION_NEAR_METHOD)
UNION_SIDECAR_COUNT_KEYS = {
    UNION_METHOD: UNION_COUNT_KEYS,
    UNION_SIDECAR_METHOD_V2: UNION_COUNT_KEYS_V2,
    UNION_SIDECAR_METHOD_V3: UNION_COUNT_KEYS_V3,
}
REST_KEYS = ("metodo", "origen")
"""Listas cerradas del bloque `union` de cada feature unida y del bloque
`union_fuentes_contraste` del `.procedencia.json` (#759, ADR 0133), por versión: @2 si en el
municipio hubo candidatos casi iguales (#804, ADR 0140)."""


def union_document(union: PublishedUnion) -> dict[str, object]:
    """Bloque `union` de una feature unida: método, contrapartes y orígenes con su huella."""
    return {
        "metodo": UNION_NEAR_METHOD if union.near else UNION_METHOD,
        "fuentes": list(union.sources),
        "origenes": [
            {"tramo": o.tramo_id, "indicio": o.indicio_id, "huella_sha256": o.fingerprint}
            for o in union.origins
        ],
    }


def rest_document(origin: UnionOrigin) -> dict[str, object]:
    """Bloque `resto_union` de un resto de unión (#930, ADR 0163 §4): el origen absorbido del
    que sale, con su huella de origen (todo ya público en `union.origenes`)."""
    return {
        "metodo": REST_METHOD,
        "origen": {
            "tramo": origin.tramo_id,
            "indicio": origin.indicio_id,
            "huella_sha256": origin.fingerprint,
        },
    }


def union_sidecar(notes: UnionNotes) -> dict[str, object]:
    """Bloque `union_fuentes_contraste` del `.procedencia.json`: regla, marca y recuentos, sin
    ids. Sin candidatos casi iguales, el de #759 byte a byte; con ellos, @2 (#804, ADR 0140)."""
    validation = union_texts.UNION_TEXT_VALIDATION if union_texts.union_texts_approved() else None
    near = notes.near_candidates
    if notes.rests_counted:  # alguna unión casi igual: @3 con los restos (#930, ADR 0163 §7)
        return {
            "metodo": UNION_SIDECAR_METHOD_V3,
            "regla": union_texts.UNION_RULE_TEXT_V3,
            "textos": _union_validation(validation),
            "recuento": {
                "tramos_unidos": notes.merged,
                "tramos_unidos_casi_iguales": notes.merged_near,
                "tramos_absorbidos": notes.absorbed,
                "pares_no_unidos": notes.not_merged,
                "pares_casi_iguales_no_unidos": notes.near_not_merged,
                "restos_publicados": notes.rests_published,
                "restos_no_publicados": notes.rests_not_published,
            },
        }
    count: dict[str, int] = (
        {
            "tramos_unidos": notes.merged,
            "tramos_unidos_casi_iguales": notes.merged_near,
            "tramos_absorbidos": notes.absorbed,
            "pares_no_unidos": notes.not_merged,
            "pares_casi_iguales_no_unidos": notes.near_not_merged,
        }
        if near
        else {
            "tramos_unidos": notes.merged,
            "tramos_absorbidos": notes.absorbed,
            "pares_no_unidos": notes.not_merged,
        }
    )
    return {
        "metodo": UNION_SIDECAR_METHOD_V2 if near else UNION_METHOD,
        "regla": union_texts.UNION_RULE_TEXT_V2 if near else union_texts.UNION_RULE_TEXT,
        "textos": _union_validation(validation),
        "recuento": count,
    }


def _union_validation(validation: TextValidation | None) -> dict[str, str] | None:
    if validation is None:
        return None
    return {
        "validado_por_fundador": validation.validated_by_founder.isoformat(),
        "url": validation.validation_url,
        "huella": validation.text_hash,
    }


def _all_items(publication: DiscrepancyLayerPublication) -> tuple[PublishedDiscrepancy, ...]:
    """Las publicadas y las retiradas por revisión (#871): de aquí salen los agregados, que no
    cambian con una decisión (ADR 0153 §3)."""
    return publication.content.items + publication.withdrawn_by_review


def _has_planning(publication: DiscrepancyLayerPublication) -> bool:
    return any(item.planning_context is not None for item in _all_items(publication))


def _cites_street(publication: DiscrepancyLayerPublication) -> bool:
    return any(item.street_citation is not None for item in _all_items(publication))


def _feature(item: PublishedDiscrepancy) -> dict[str, object]:
    card = item.card
    convergence = convergence_document(item.convergence)
    if item.street_citation is not None:  # fila informativa, al final (#625)
        rows = convergence["filas"]
        assert isinstance(rows, list)
        rows.append(street_citation_row(item.street_citation))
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
        "convergencia": convergence,
        "imagenes_comparacion": indicio_images_document(item.images),
        **({"recorrido": recorrido_document(item.recorrido)} if item.recorrido is not None else {}),
        "indicio": item.indicio_id,
        "ids_anteriores": list(item.previous_ids),
        "tramo": stretch_document(item.placement),
    }
    if item.legal_status:  # solo si el indicio toca vías pecuarias (#399)
        properties["estado_juridico"] = legal_status_document(item.legal_status)
    if item.planning_context is not None:  # solo si cruza parcelación catalogada (#403)
        properties["planeamiento"] = planning_context_document(item.planning_context)
    if item.review_mark is not None:  # solo con revisión vigente (#735)
        properties["revision"] = {
            "estado": item.review_mark.estado,
            "texto": item.review_mark.texto,
        }
    if item.field_mark is not None:  # solo con comprobación de campo vigente (#735)
        properties["campo"] = {
            "valor": item.field_mark.valor,
            "mes": item.field_mark.mes,
            "texto": item.field_mark.texto,
        }
    if item.informative_mark is not None:  # solo «revisado» con calificativo informativo (#825)
        properties["informativo"] = {"textos": list(item.informative_mark.textos)}
    if item.union is not None:  # solo en una feature unida por fuente de contraste (#759)
        properties["union"] = union_document(item.union)
    if item.rest_of is not None:  # solo en un resto de unión casi igual (#930, ADR 0163)
        properties[REST_PROPERTY] = rest_document(item.rest_of)
    return {
        "type": "Feature",
        "id": item.public_id,
        "geometry": shape_to_geojson(item.zone, f"indicio {item.public_id!r}"),
        "properties": properties,
    }


def _sources(publication: DiscrepancyLayerPublication) -> list[PublicSource]:
    return [source for item in _all_items(publication) for source in item.card.sources]


def _published_images(publication: DiscrepancyLayerPublication) -> list[PublishedImage]:
    return [image for item in _all_items(publication) for image in item.images.images()]


def _recorrido_images(publication: DiscrepancyLayerPublication) -> list[PublishedImage]:
    notes = publication.recorrido_notes
    if notes is None:
        return []
    return [
        image
        for item in publication.content.items
        if item.recorrido is not None
        for image in recorrido_published_images(item.recorrido, notes)
    ]


def layer_provenance(publication: DiscrepancyLayerPublication, repository_url: str) -> Provenance:
    """Procedencia de la capa publicada: Parcel Intel, CC BY 4.0 (ADR 0035 §2), con la
    fecha de descarga más reciente de la evidencia citada y de las imágenes publicadas."""
    sources = _sources(publication)
    if not sources and not (publication.withdrawal_notes and not _all_items(publication)):
        raise PublishedLayerError(
            f"{DISCREPANCY_LAYER_ID}/{publication.municipality_code}: indicios sin evidencia"
        )
    dates = [source.retrieved_at for source in sources]
    if not _all_items(publication) and publication.withdrawal_notes is not None:
        # Colección vacía (#416, CA3): la fecha de las señales que retiraron todo.
        withdrawal = publication.withdrawal_notes.sources
        if withdrawal.built_zone_retrieved is not None:
            dates.append(withdrawal.built_zone_retrieved[1])
        if withdrawal.planning_provenance is not None:
            dates.append(withdrawal.planning_provenance.retrieved_at)
        if not dates:
            raise PublishedLayerError(
                f"{DISCREPANCY_LAYER_ID}/{publication.municipality_code}: colección vacía sin "
                "fecha de las señales de retirada"
            )
    dates += [image.retrieved_at for image in _published_images(publication)]
    dates += [image.retrieved_at for image in _recorrido_images(publication)]
    notes = publication.street_citation_notes
    if notes is not None and _cites_street(publication):
        dates.append(notes.provenance.retrieved_at)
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
    if publication.convergence_notes is not None:
        for _, attributions, _ in publication.convergence_notes.sources:
            found.update(attributions)
    found |= {image.attribution for image in _published_images(publication)}
    found |= {image.attribution for image in _recorrido_images(publication)}
    if _cites_street(publication):
        found.add(STREET_DIRECTORY_ATTRIBUTION)
    if _has_planning(publication):
        found.add(PLANNING_LICENSE)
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
    properties: dict[str, object] = {
        "capa": DISCREPANCY_LAYER_ID,
        "municipio": publication.municipality_code,
        "nombre_municipio": publication.municipality_name,
        "criterio": _criterion_label(publication.criterion_id),
        "aviso": WARNING,
        "formato": PUBLISHED_FORMAT,
        "comparacion": _comparison_notes(publication.images_notes),
    }
    if publication.recorrido_notes is not None:  # tabla de vuelos del recorrido (#880)
        properties["recorrido"] = recorrido_table_document(publication.recorrido_notes)
    if publication.withdrawn_context is not None:  # #730: solo con la marca del fundador
        properties["contexto_retirado"] = withdrawn_context_document(publication.withdrawn_context)
    properties["atribucion"] = _attributions(publication)
    properties["procedencia"] = provenance_document(provenance)
    return {
        "type": "FeatureCollection",
        "properties": properties,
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
        + image_sources(_published_images(publication) + _recorrido_images(publication))
        + _street_sources(publication),
        "imagenes_comparacion": _images_sidecar(publication),
        "tramos": stretches_sidecar(publication.stretch_notes),
        "transformacion": {
            "crs_origen": SOURCE_CRS,
            "crs_destino": TARGET_CRS,
            "decimales": DECIMALS,
            "simplificacion": None,
        },
    }
    if publication.recorrido_notes is not None:  # serie completa de vuelos (#880, ADR 0155 §5)
        document["recorrido"] = recorrido_sidecar(publication.recorrido_notes)
    if publication.convergence_notes is not None:  # None solo en la colección vacía (#416)
        document["convergencia"] = convergence_sidecar(publication.convergence_notes)
    if publication.legal_status_notes is not None:  # solo si algún indicio lo lleva (#399)
        block = legal_status_sidecar(publication.legal_status_notes)
        try:  # lista blanca del bloque y de cada disposición, de boletín o de inventario (#618)
            check_legal_status_sidecar_block(block, frozenset(SIDECAR_KEYS))
        except ValueError as error:
            raise PublishedLayerError(
                f"{DISCREPANCY_LAYER_ID}/{publication.municipality_code}: estado jurídico: {error}"
            ) from error
        document["estado_juridico"] = block
    if publication.street_citation_notes is not None:  # siempre que se calculó (#625)
        document["callejero"] = street_citation_sidecar(publication.street_citation_notes)
    if publication.planning_notes is not None:  # siempre que se calculó (#403)
        document["planeamiento"] = planning_sidecar(publication.planning_notes)
    if publication.withdrawal_notes is not None:  # siempre que se calculó (#416)
        document["retirada"] = withdrawal_sidecar(publication.withdrawal_notes)
    if publication.review_notes is not None:  # solo con revisiones o comprobaciones (#735)
        document["revision_indicios"] = review_sidecar(publication.review_notes)
        if publication.review_notes.informative > 0:  # solo con tramos informativos (#825)
            document["indicios_informativos"] = informative_sidecar(publication.review_notes)
    if publication.withdrawn_context_notes is not None:  # con trozos retirados en vías (#730)
        document["contexto_retirado"] = withdrawn_context_sidecar(
            publication.withdrawn_context_notes
        )
    if publication.union_notes is not None:  # solo con grupos de unión (#759, CA8)
        document["union_fuentes_contraste"] = union_sidecar(publication.union_notes)
    return document


def _street_sources(publication: DiscrepancyLayerPublication) -> list[dict[str, object]]:
    notes = publication.street_citation_notes
    if notes is None or not _cites_street(publication):
        return []
    provenance = notes.provenance
    return [
        {
            "origen": provenance.source,
            "url": provenance.url,
            "fecha_descarga": provenance.retrieved_at.isoformat(),
            "licencia": provenance.license,
            "atribucion": STREET_DIRECTORY_ATTRIBUTION,
        }
    ]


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
    entry: IndexEntry | None  # None: colección vacía, sin entrada en el índice (#416)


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

    def render(self, publication: DiscrepancyLayerPublication) -> PublishedIndicioFile:
        """La colección que `publish` escribiría, leída como la lee `PublishedIndicioSource`
        (#735, ADR 0129). No escribe nada."""
        text = self.layer_text(publication)
        try:
            return parse_published_indicio_document(json.loads(text), publication.municipality_code)
        except PublishedIndicioFileError as error:
            raise PublishedLayerError(
                f"{DISCREPANCY_LAYER_ID}/{publication.municipality_code}: {error}"
            ) from error

    def layer_text(self, publication: DiscrepancyLayerPublication) -> str:
        """El texto de `discrepancias/<ine>.geojson` tal como lo escribiría `publish` (#870)."""
        return self._serialize(publication).text

    def publish(
        self, publications: Sequence[DiscrepancyLayerPublication]
    ) -> tuple[PublishedFile, ...]:
        if not publications:
            return ()
        serialized = [self._serialize(publication) for publication in publications]
        # Una colección vacía también sustituye la entrada anterior del índice (#416).
        new_keys: set[tuple[str, str]] = {
            (item.file.layer_id, item.file.municipality_code) for item in serialized
        }
        entries = [item.entry for item in serialized if item.entry is not None]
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

    @staticmethod
    def _check_marks(label: str, item: PublishedDiscrepancy) -> None:
        """Última barrera de las marcas de revisión y de campo (#735): lista cerrada de claves,
        textos constantes, marca de los textos vigente y aviso de imágenes coherente."""
        mark = item.review_mark
        reviewed_warning = item.images.warning == INDICIO_IMAGES_WARNING_REVIEWED
        if (mark is not None) != reviewed_warning:
            raise PublishedLayerError(
                f"{label}: revisión de indicios: aviso de imágenes incoherente"
            )
        if mark is not None:
            if mark.estado != "revisado" or mark.texto != REVIEWED_MARK_TEXT:
                raise PublishedLayerError(f"{label}: revisión de indicios: {_INVALID_KEYS}")
            if not indicio_public_review_texts_approved():
                raise PublishedLayerError(f"{label}: revisión de indicios: textos sin aprobar")
        informative = item.informative_mark
        if informative is not None:
            allowed = tuple(INFORMATIVE_CARD_TEXTS.values())
            if (
                mark is None
                or mark.estado != "revisado"
                or not set(informative.textos) <= set(allowed)
                or list(informative.textos) != sorted(informative.textos, key=allowed.index)
            ):
                raise PublishedLayerError(f"{label}: indicios informativos: {_INVALID_KEYS}")
            if not indicio_informative_texts_approved():
                raise PublishedLayerError(f"{label}: indicios informativos: textos sin aprobar")
        field = item.field_mark
        if field is not None:
            if (
                field.valor != "comprobado_en_campo"
                or MONTH_RE.fullmatch(field.mes) is None
                or field.texto != field_check_mark_text(field.mes)
            ):
                raise PublishedLayerError(f"{label}: comprobación de campo: {_INVALID_KEYS}")
            if not field_check_texts_approved():
                raise PublishedLayerError(f"{label}: comprobación de campo: textos sin aprobar")

    @staticmethod
    def _check_recorrido(
        label: str, publication: DiscrepancyLayerPublication, document: dict[str, object]
    ) -> None:
        """Última barrera del bloque `recorrido` (ADR 0155 §7), sobre lo que se va a escribir:
        la tabla de la colección y, por feature, sus ventanas alineadas con las de
        `imagenes_comparacion` (0 o 1)."""
        notes = publication.recorrido_notes
        if notes is None:
            return
        properties = cast(dict[str, object], document["properties"])
        table = cast(dict[str, object], properties["recorrido"])
        try:
            check_recorrido_table(table, notes)
            flights = cast(list[dict[str, object]], table["vuelos"])
            features = cast(list[dict[str, object]], document["features"])
            for item, feature in zip(publication.content.items, features, strict=True):
                feature_properties = cast(dict[str, object], feature["properties"])
                if item.recorrido is None:
                    raise PublishedLayerError("recorrido: falta en un tramo; no se publica nada")
                images_block = cast(dict[str, object], feature_properties["imagenes_comparacion"])
                check_recorrido_feature(
                    feature_properties.get("recorrido", []),
                    item.recorrido,
                    notes,
                    flights,
                    cast(list[dict[str, object]], images_block["ventanas"]),
                )
        except PublishedLayerError as error:
            raise PublishedLayerError(f"{label}: {error}") from error

    @staticmethod
    def _check_union(label: str, item: PublishedDiscrepancy) -> None:
        """Última barrera del bloque `union` (#759): lista cerrada, orígenes con forma de id y de
        huella, el primero es la propia feature y, en un `AUSENTE_EN_FUENTE`, la marca vigente."""
        union = item.union
        if union is None:
            return
        block = union_document(union)
        origins = block["origenes"]
        assert isinstance(origins, list)
        ids = [o.tramo_id for o in union.origins]
        if (
            tuple(block) != UNION_KEYS
            or block["metodo"] not in UNION_FEATURE_METHODS
            or len(union.origins) < 2
            or len(union.sources) != len(union.origins)
            or len(set(ids)) != len(ids)
            or union.origins[0].tramo_id != item.public_id
            or union.origins[0].indicio_id != item.indicio_id
            or any(tuple(o) != UNION_ORIGIN_KEYS for o in origins)
            or any(
                TRAMO_ID_RE.fullmatch(o.tramo_id) is None
                or TRAMO_ID_RE.fullmatch(o.indicio_id) is None
                or _SHA256_RE.fullmatch(o.fingerprint) is None
                for o in union.origins
            )
        ):
            raise PublishedLayerError(f"{label}: unión por fuente de contraste: {_INVALID_KEYS}")
        if item.card.kind == "AUSENTE_EN_FUENTE" and not union_texts.union_texts_approved():
            raise PublishedLayerError(f"{label}: unión por fuente de contraste: textos sin aprobar")

    @staticmethod
    def _check_rest(label: str, item: PublishedDiscrepancy) -> None:
        """Última barrera del bloque `resto_union` (#930): lista cerrada, origen con forma de id
        y de huella, distinto de la propia feature, y nunca con `union` a la vez."""
        origin = item.rest_of
        if origin is None:
            return
        block = rest_document(origin)
        inner = block["origen"]
        assert isinstance(inner, dict)
        if (
            item.union is not None
            or tuple(block) != REST_KEYS
            or tuple(inner) != UNION_ORIGIN_KEYS
            or origin.tramo_id == item.public_id
            or origin.indicio_id != item.indicio_id
            or TRAMO_ID_RE.fullmatch(origin.tramo_id) is None
            or TRAMO_ID_RE.fullmatch(origin.indicio_id) is None
            or _SHA256_RE.fullmatch(origin.fingerprint) is None
        ):
            raise PublishedLayerError(f"{label}: resto de unión: {_INVALID_KEYS}")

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
            try:
                _check_stretch_document(stretch_document(item.placement))
            except ValueError as error:
                raise PublishedLayerError(f"{label}: tramos de indicio: {error}") from error
            if item.street_citation is not None:
                try:
                    check_published_street_citation(item.street_citation)
                except StreetCitationNotPublishableError as error:
                    raise PublishedLayerError(
                        f"{label}: callejero oficial: {error.reason}"
                    ) from error
            if item.planning_context is not None:
                notes = publication.planning_notes
                if notes is None or notes.validation is None or notes.status != "disponible":
                    raise PublishedLayerError(
                        f"{label}: planeamiento: bloque sin la marca de los textos"
                    )
                block = planning_context_document(item.planning_context)
                if tuple(block) != PLANNING_FEATURE_KEYS:
                    raise PublishedLayerError(f"{label}: planeamiento: {_INVALID_KEYS}")
            self._check_marks(label, item)
            self._check_union(label, item)
            self._check_rest(label, item)
            for status in item.legal_status:
                try:
                    check_published_legal_status(status)
                except LegalStatusNotPublishableError as error:
                    raise PublishedLayerError(
                        f"{label}: estado jurídico: {error.reason}"
                    ) from error
        if publication.withdrawn_context is not None:
            try:
                check_withdrawn_context_document(
                    withdrawn_context_document(publication.withdrawn_context)
                )
            except ValueError as error:
                raise PublishedLayerError(f"{label}: contexto retirado: {error}") from error
            context_notes = publication.withdrawn_context_notes
            if context_notes is None or context_notes.validation is None:
                raise PublishedLayerError(
                    f"{label}: contexto retirado: bloque sin la marca de los textos"
                )
        provenance = layer_provenance(publication, self._repository_url)
        document = layer_document(publication, provenance)
        self._check_recorrido(label, publication, document)
        text = dump_compact(document)
        sidecar_doc = sidecar_document(publication, provenance)
        stretches_block = sidecar_doc["tramos"]
        if not isinstance(stretches_block, dict) or set(stretches_block) - {
            SECONDARY_STRETCHES_SIDECAR_KEY
        } != set(STRETCHES_SIDECAR_KEYS):
            raise PublishedLayerError(f"{label}: tramos de indicio: {_INVALID_KEYS}")
        street_block = sidecar_doc.get("callejero")
        if street_block is not None and (
            not isinstance(street_block, dict) or set(street_block) != set(STREET_SIDECAR_KEYS)
        ):
            raise PublishedLayerError(f"{label}: callejero oficial: {_INVALID_KEYS}")
        planning_block = sidecar_doc.get("planeamiento")
        if planning_block is not None and (
            not isinstance(planning_block, dict)
            or set(planning_block) != set(PLANNING_SIDECAR_KEYS)
        ):
            raise PublishedLayerError(f"{label}: planeamiento: {_INVALID_KEYS}")
        review_block = sidecar_doc.get("revision_indicios")
        if review_block is not None and (
            not isinstance(review_block, dict)
            or tuple(review_block) != REVIEW_SIDECAR_KEYS
            or not isinstance(review_block["recuento"], dict)
            or tuple(review_block["recuento"]) != REVIEW_COUNT_KEYS
        ):
            raise PublishedLayerError(f"{label}: revisión de indicios: {_INVALID_KEYS}")
        informative_block = sidecar_doc.get("indicios_informativos")
        informative_features = sum(
            1 for feature in publication.content.items if feature.informative_mark is not None
        )
        if (informative_block is None) != (informative_features == 0) or (
            informative_block is not None
            and (
                not isinstance(informative_block, dict)
                or tuple(informative_block) != INFORMATIVE_SIDECAR_KEYS
                or informative_block["metodo"] != INFORMATIVE_METHOD
                or not isinstance(informative_block["textos"], dict)
                or tuple(informative_block["textos"]) != INFORMATIVE_TEXT_KEYS
                or informative_block["recuento"] != informative_features
            )
        ):
            raise PublishedLayerError(f"{label}: indicios informativos: {_INVALID_KEYS}")
        withdrawal_block = sidecar_doc.get("retirada")
        if withdrawal_block is not None and (
            not isinstance(withdrawal_block, dict)
            or tuple(withdrawal_block) != WITHDRAWAL_SIDECAR_KEYS
            or not isinstance(withdrawal_block["recuento"], dict)
            or tuple(withdrawal_block["recuento"]) != WITHDRAWAL_COUNT_KEYS
        ):
            raise PublishedLayerError(f"{label}: retirada de trozos: {_INVALID_KEYS}")
        union_block = sidecar_doc.get("union_fuentes_contraste")
        if union_block is not None and (
            not isinstance(union_block, dict)
            or tuple(union_block) != UNION_SIDECAR_KEYS
            or not isinstance(union_block["recuento"], dict)
            or tuple(union_block["recuento"])
            != UNION_SIDECAR_COUNT_KEYS.get(str(union_block["metodo"]))
        ):
            raise PublishedLayerError(f"{label}: unión por fuente de contraste: {_INVALID_KEYS}")
        context_block = sidecar_doc.get("contexto_retirado")
        if context_block is not None and (
            not isinstance(context_block, dict)
            or tuple(context_block) != WITHDRAWN_CONTEXT_SIDECAR_KEYS
        ):
            raise PublishedLayerError(f"{label}: contexto retirado: {_INVALID_KEYS}")
        sidecar = dump_provenance(sidecar_doc)
        withdrawn = publication.withdrawn_by_review
        if withdrawn and (
            publication.review_notes is None or publication.review_notes.withdrawn != len(withdrawn)
        ):  # #871, ADR 0153: el número publicado cuadra con lo retirado
            raise PublishedLayerError(f"{label}: revisión de indicios: retirada incoherente")
        # Única excepción a las palabras vetadas: el literal aprobado de la cita (#625), que solo
        # va en el fichero de la capa; el .procedencia.json se mira entero.
        for name, content, swept in (
            (label, text, without_approved_street_citation(text)),
            (label + PROVENANCE_SUFFIX, sidecar, sidecar),
        ):
            check_no_parcel_identifiers(name, content)
            check_no_banned_words(name, swept)
            check_no_internal_stretch_ids(name, content)
        size = len(text.encode("utf-8"))
        if size > self._threshold:
            raise PublishedLayerError(
                f"{label}: pesa {size} bytes, por encima del umbral de {self._threshold}; "
                "no se publica nada"
            )
        entry: IndexEntry | None = None
        if publication.content.items:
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
