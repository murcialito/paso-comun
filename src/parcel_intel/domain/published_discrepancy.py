"""Indicios de discrepancia publicables de un municipio (historias #94 y #316, ADR 0044 y
0057).

Parte del informe **publicable** de #32 (ya redactado, ADR 0030 §4) y deja, por
indicio, solo la zona del lado A, la ficha pública de #16 (`build_card`) y su tabla de
convergencia de fuentes (#316). No añade ni redacta ningún texto.

Reglas (ADR 0044 §4, con la corrección del ADR 0041):
- la zona sale del trazado A, así que la fuente A debe ser redistribuible; si
  no lo es (Catastro), la zona va redactada y el indicio se omite y se cuenta;
- la contraparte puede ser una fuente redistribuible o Catastro: un «no aparece
  en Catastro» es información derivada que no reproduce el dato original
  (ADR 0041 §1) y se publica con la atribución de `SOURCE_POLICY`;
- ningún identificador de trazado, referencia catastral, medida ni confianza
  numérica sale de aquí: solo `public_id`, la zona, la ficha y la tabla.

La tabla se calcula con el informe **interno** (el publicable no tiene las zonas de
Catastro), casado con el publicable registro a registro (`check_internal_report`). Qué
se publica y con qué `public_id` sale de un único recorrido (`_publishable_records`,
ADR 0057 §1). Ningún motivo de error lleva un `record_id`.

El dominio no conoce EPSG:4326: la zona sigue en EPSG:25830.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.convergence import (
    ConvergenceStretch,
    ConvergenceTable,
    stretch_from_discrepancy,
)
from parcel_intel.domain.discrepancy import Discrepancy, DiscrepancyKind
from parcel_intel.domain.discrepancy_detection import indicio_public_base_id
from parcel_intel.domain.discrepancy_policy import (
    PUBLISHABLE_COUNTERPART_SOURCES as PUBLISHABLE_COUNTERPART_SOURCES,
)
from parcel_intel.domain.discrepancy_policy import REDISTRIBUTABLE_SOURCES
from parcel_intel.domain.discrepancy_policy import (
    is_publishable_indicio as is_publishable_indicio,
)
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, MunicipalDiscrepancyReport
from parcel_intel.domain.field_check_texts import PublicFieldMark
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, TrailShape
from parcel_intel.domain.indicio_images import IndicioImages, IndicioImagesNotes
from parcel_intel.domain.indicio_planning_context import (
    PlanningContextNotes,
    PublishedPlanningContext,
)
from parcel_intel.domain.indicio_public_marks import (
    IndicioPublicMarking,
    IndicioReviewNotes,
    PublicInformativeMark,
    PublicReviewMark,
)
from parcel_intel.domain.indicio_public_review_texts import INDICIO_IMAGES_WARNING_REVIEWED
from parcel_intel.domain.indicio_stretches import (
    IndicioStretches,
    SecondaryAxisRef,
    stretches_unpublished,
)
from parcel_intel.domain.indicio_union_types import PublishedUnion, UnionNotes, UnionOrigin
from parcel_intel.domain.parcel_identifiers import (
    CADASTRAL_REFERENCE_RE as CADASTRAL_REFERENCE_RE,
)
from parcel_intel.domain.parcel_identifiers import PARCEL_LOCATOR_RE as PARCEL_LOCATOR_RE
from parcel_intel.domain.piece_withdrawal import (
    IndicioWithdrawal,
    RemainingStretch,
    WithdrawalNotes,
    indicio_kept,
    remaining_shape,
    remaining_stretches,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import PublicCard, build_card
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_convergence import (
    ConvergenceNotes,
    PublishedConvergence,
    convergence_notes,
    publish_convergence,
)
from parcel_intel.domain.published_layers import PublishedFile
from parcel_intel.domain.published_legal_status import (
    LegalStatusNotes,
    PublishedLegalStatus,
    legal_status_notes,
)
from parcel_intel.domain.published_series import PublishedRecorrido, RecorridoNotes
from parcel_intel.domain.published_stretches import (
    SECONDARY_TEXTS_NOT_APPROVED,
    STRETCH_TEXTS_NOT_APPROVED,
    PublishedNoStretch,
    PublishedStretch,
    StretchNotes,
    StretchNotPublishableError,
    metres,
    public_stretch_id,
    publish_stretch,
    secondary_texts_approved,
    stretch_texts_approved,
)
from parcel_intel.domain.street_directory_citation import (
    PublishedStreetCitation,
    StreetCitationMatch,
    StreetCitationNotes,
    StreetRoadLayerSnapshot,
    publish_street_citation,
    street_citation_notes,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.domain.withdrawn_context import (
    PublishedWithdrawnContext,
    WithdrawnContextNotes,
    withdrawn_context,
    withdrawn_context_notes,
)

DISCREPANCY_LAYER_ID: Final = "discrepancias"
DISCREPANCY_LAYER_SOURCE = "Parcel Intel, indicios de discrepancia entre trazados"
DISCREPANCY_LAYER_LICENSE = "CC BY 4.0"  # ADR 0035 §2: datos derivados publicados

# Motivos fijos de #316 (ADR 0057): ninguno lleva un `record_id`.
INTERNAL_MISSING = "sin informe interno; ejecuta discrepancias"
INTERNAL_REDACTED = "el informe interno está redactado; usa data/derived/discrepancias/interno"
INTERNAL_MISMATCH = (
    "el informe interno no corresponde al publicable; vuelve a ejecutar discrepancias"
)
NO_CONVERGENCE_TABLE = "sin tabla de convergencia"
NO_INDICIO_IMAGES = "sin imágenes de comparación"
# Motivos fijos de #459 (ADR 0097), tras «tramos de indicio: »; ninguno lleva un id.
NO_INDICIO_STRETCHES = "indicio sin tramos en el fichero; vuelve a ejecutar tramos-indicio"
DUPLICATE_FEATURE_ID = "id de tramo repetido en el fichero"
FEATURE_ID_IN_PREVIOUS = "un id de tramo está en los ids anteriores de otro"
# Motivo fijo de #542 (ADR 0102 §6): sin ids.
PREDECESSOR_SHARED = "un id anterior está en los ids anteriores de dos indicios distintos"


class NotPublishableReportError(ValueError):
    """La entrada no es publicable (variante interna, registro sin redactar, sin
    nombre de municipio...). `reason` va en castellano para la CLI."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"{municipality_code}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


@dataclass(frozen=True)
class PublishedDiscrepancy:
    """Una feature del fichero publicado: un tramo de un indicio con eje o, sin eje, el
    indicio entero (#459, ADR 0097)."""

    public_id: str  # id de la feature: el de tramo o, sin eje, el del indicio
    indicio_id: str  # id público del indicio (ADR 0044 §3)
    # (indicio_id[, predecesor]) en cada tramo; sin eje, (predecesor,) o () (ADR 0102 §6).
    previous_ids: tuple[str, ...]
    placement: PublishedStretch | PublishedNoStretch
    zone: TrailShape  # EPSG:25830: la línea del tramo o, sin eje, la zona del lado A
    card: PublicCard  # build_card(discrepancy) tal cual, la del indicio
    provenance: Provenance  # la del trazado A, de donde salen la zona y el eje (HasProvenance)
    convergence: PublishedConvergence  # tabla de #240 del indicio, sin id, municipio ni umbral
    images: IndicioImages  # una ventana «antes y ahora» por tramo (#456, #459)
    # Estado jurídico de las vías pecuarias que toca el indicio (#399); vacío si ninguna.
    legal_status: tuple[PublishedLegalStatus, ...] = ()
    # Cita «consta en el callejero oficial» de esta feature (#625); None sin coincidencia.
    street_citation: PublishedStreetCitation | None = None
    # Contexto de planeamiento de esta feature (#403); None si no cruza parcelación catalogada.
    planning_context: PublishedPlanningContext | None = None
    # Marca de revisión humana de esta feature (#735, ADR 0129); None sin revisión vigente.
    review_mark: PublicReviewMark | None = None
    # Marca de comprobación de campo de esta feature (#735, ADR 0129); None sin ella.
    field_mark: PublicFieldMark | None = None
    # Clave `informativo` (#825, ADR 0145): textos aprobados de la capa informativa; None si no.
    informative_mark: PublicInformativeMark | None = None
    # Fuente de contraste del indicio (#759, ADR 0133); no se serializa: la usa la unión.
    counterpart_kind: SourceKind | None = None
    # Bloque `union` de una feature unida por fuente de contraste (#759, ADR 0133); None si no.
    union: PublishedUnion | None = None
    # Serie completa de vuelos de la ventana de `images` (0 o 1 ventana; #880, ADR 0155 §3).
    recorrido: PublishedRecorrido | None = None
    # Bloque `resto_union` de un resto de unión casi igual (#930, ADR 0163): el origen absorbido
    # del que sale, con su huella de origen; None si no lo es.
    rest_of: UnionOrigin | None = None


@dataclass(frozen=True)
class OmittedByLicense:
    subject: int  # lado A no redistribuible (zona redactada), CA4
    counterpart: int  # contraparte fuera de PUBLISHABLE_COUNTERPART_SOURCES

    @property
    def total(self) -> int:
        return self.subject + self.counterpart


@dataclass(frozen=True)
class DiscrepancyLayerPublication:
    municipality_code: str
    municipality_name: str
    criterion_id: str  # "discrepancia_trazados@2"
    content: PublishableLayer[PublishedDiscrepancy]  # pasa la puerta de ADR 0028
    # Bloque `convergencia` del .procedencia.json; None solo si se retiraron todos (#416, CA3).
    convergence_notes: ConvergenceNotes | None
    # Bloque `imagenes_comparacion` del .procedencia.json y `comparacion` de la colección (#456).
    images_notes: IndicioImagesNotes
    stretch_notes: StretchNotes  # bloque `tramos` del .procedencia.json (#459)
    # Bloque `estado_juridico` del .procedencia.json (#399); None si ningún indicio lo lleva.
    legal_status_notes: LegalStatusNotes | None = None
    # Bloque `callejero` del .procedencia.json (#625); presente siempre que se calculó.
    street_citation_notes: StreetCitationNotes | None = None
    # Bloque `planeamiento` del .procedencia.json (#403); presente siempre que se calculó.
    planning_notes: PlanningContextNotes | None = None
    # Bloque `retirada` del .procedencia.json (#416); presente siempre que se calculó.
    withdrawal_notes: WithdrawalNotes | None = None
    # Bloque `revision_indicios` del .procedencia.json (#735); None sin revisiones ni campo.
    review_notes: IndicioReviewNotes | None = None
    # Miembro `contexto_retirado` de la colección (#730); None sin trozos retirados en vías o
    # sin la marca del fundador. Sus notas (`contexto_retirado` del `.procedencia.json`) salen
    # con trozos retirados en vías, lleve o no la marca.
    withdrawn_context: PublishedWithdrawnContext | None = None
    withdrawn_context_notes: WithdrawnContextNotes | None = None
    # Bloque `union_fuentes_contraste` del .procedencia.json (#759); None si no hubo grupos.
    union_notes: UnionNotes | None = None
    # Tramos con rechazo vigente (#871, ADR 0153): fuera de `content.items`, sin marcar y en el
    # orden de la colección. No se publican; solo cuentan en los agregados de la procedencia,
    # que describen la tubería antes de la revisión.
    withdrawn_by_review: tuple[PublishedDiscrepancy, ...] = ()
    # Tabla de vuelos del recorrido (#880, ADR 0155); None solo sin recorrido en ningún indicio.
    recorrido_notes: RecorridoNotes | None = None

    def __post_init__(self) -> None:
        """O todas las features llevan recorrido y hay notas, o ninguna (ADR 0155 §1); con la
        ventana de `images` (0 o 1), ni una más."""
        for item in self.content.items:
            if (item.recorrido is None) != (self.recorrido_notes is None):
                raise ValueError("el recorrido y su tabla de vuelos van juntos o no van")
            if item.recorrido is not None and len(item.recorrido.windows) != (
                0 if item.images.window is None else 1
            ):
                raise ValueError("el recorrido debe tener la ventana de las imágenes, o ninguna")


@dataclass(frozen=True)
class DiscrepancyLayerBuild:
    publication: DiscrepancyLayerPublication | None  # None si no queda ningún indicio
    omitted: OmittedByLicense


@dataclass(frozen=True)
class DiscrepancyPublicationFailure:
    municipality_code: str
    reason: str


@dataclass(frozen=True)
class DiscrepancyPublicationResult:
    published: tuple[PublishedFile, ...]
    empty: tuple[str, ...]  # municipios sin indicios publicables
    omitted: tuple[tuple[str, OmittedByLicense], ...]  # por municipio, también los vacíos
    failures: tuple[DiscrepancyPublicationFailure, ...]  # si hay alguno, `published` es ()
    # Tipo de cada indicio publicado, por municipio y en orden (para el resumen de la CLI).
    kinds: tuple[tuple[str, tuple[DiscrepancyKind, ...]], ...] = ()
    # Por municipio publicado: (features con imágenes, sin imágenes).
    image_counts: tuple[tuple[str, int, int], ...] = ()
    # Por municipio publicado: (indicios con tramos, tramos, muy cortos, sin eje por motivo,
    # indicios fuera del municipio, #793; indicios sin tramos significativos, #843).
    stretch_counts: tuple[
        tuple[str, int, int, int, tuple[tuple[str, int], ...], int, int], ...
    ] = ()
    # Por municipio publicado: (features con la cita del callejero, sin cita) (#625).
    street_citation_counts: tuple[tuple[str, int, int], ...] = ()
    # Por municipio publicado: notas del contexto de planeamiento (#403).
    planning_counts: tuple[tuple[str, PlanningContextNotes], ...] = ()
    # Por municipio publicado: notas de la retirada de trozos (#416).
    withdrawal_counts: tuple[tuple[str, WithdrawalNotes], ...] = ()
    # Por municipio publicado: notas de la revisión y del campo (#735), si las hay.
    review_counts: tuple[tuple[str, IndicioReviewNotes], ...] = ()
    # Por municipio publicado con trozos retirados en vías: notas del contexto retirado (#730).
    withdrawn_context_counts: tuple[tuple[str, WithdrawnContextNotes], ...] = ()
    # Por municipio con fichero interno de cruces (#745): (cruces aplicados, sin proyección).
    crossing_counts: tuple[tuple[str, int, int], ...] = ()
    # Texto fijo si la publicación se escribió y el fichero interno de cruces no (#745, CA8).
    crossings_failure: str | None = None
    # Por municipio con fichero interno de trozos retirados (#772): trozos con motivo de #416.
    withdrawn_piece_counts: tuple[tuple[str, int], ...] = ()
    # Texto fijo si la publicación se escribió y el fichero de trozos retirados no (#772, CA1).
    withdrawn_pieces_failure: str | None = None
    # Por municipio con grupos de unión por fuente de contraste: sus recuentos (#759).
    union_counts: tuple[tuple[str, UnionNotes], ...] = ()
    # Aviso fijo si los textos de la unión no tienen la marca y había algo que unir (#759, CA10).
    union_warning: str | None = None
    # Texto fijo si la publicación se escribió y la colección revisable interna no (#870, CA2).
    revisables_failure: str | None = None


def public_indicio_id(discrepancy: Discrepancy) -> str:
    """Identificador público de un indicio (sin sufijo de colisión)."""
    return indicio_public_base_id(discrepancy)


def _has_parts(shape: TrailShape) -> bool:
    parts = shape.rings if isinstance(shape, Geometry) else shape.lines
    return any(parts)


def _check_publishable_report(report: MunicipalDiscrepancyReport) -> str:
    """Variante publicable y con nombre de municipio (#94); mismos textos de siempre.
    Devuelve el nombre del municipio."""
    code = report.municipality_code
    if not report.redacted:
        raise NotPublishableReportError(code, "no es la variante publicable del informe")
    if not report.municipality_name:
        raise NotPublishableReportError(
            code,
            "el informe no trae el nombre del municipio; regenera las capas derivadas "
            "y `discrepancias`",
        )
    return report.municipality_name


def _publishable_records(
    report: MunicipalDiscrepancyReport,
) -> tuple[tuple[int, DiscrepancyRecord, str], ...]:
    """(índice en `report.records`, registro, `public_id`) de lo que se publica, en orden
    canónico. Es el ÚNICO sitio que decide qué se publica y con qué `public_id` (ADR 0057
    §1). Omite las zonas redactadas y las contrapartes no publicables; lanza
    `NotPublishableReportError` por una fuente A no redistribuible sin redactar o una zona
    vacía. Sufijo de colisión «-2», «-3»..."""
    code = report.municipality_code
    found: list[tuple[int, DiscrepancyRecord, str]] = []
    seen: dict[str, int] = {}
    for index, record in enumerate(report.records):
        discrepancy = record.discrepancy
        if record.zone_redacted:
            continue
        if not is_publishable_indicio(discrepancy):
            if discrepancy.subject.source.kind not in REDISTRIBUTABLE_SOURCES:
                raise NotPublishableReportError(
                    code,
                    f"registro sin redactar con fuente A {discrepancy.subject.source.kind!r}, "
                    "que no es redistribuible",
                )
            continue
        if not _has_parts(discrepancy.zone):
            raise NotPublishableReportError(code, "registro sin redactar con la zona vacía")
        base = indicio_public_base_id(discrepancy)
        seen[base] = seen.get(base, 0) + 1
        public_id = base if seen[base] == 1 else f"{base}-{seen[base]}"
        found.append((index, record, public_id))
    return tuple(found)


def published_indicio_ids(report: MunicipalDiscrepancyReport) -> tuple[tuple[str, str], ...]:
    """(`record_id`, `public_id`) de cada indicio que se publica, en orden canónico.
    Lanza lo mismo que `build_discrepancy_layer` (reglas de #94)."""
    _check_publishable_report(report)
    return tuple(
        (record.record_id, public_id) for _, record, public_id in _publishable_records(report)
    )


def check_internal_report(
    report: MunicipalDiscrepancyReport, internal: MunicipalDiscrepancyReport
) -> None:
    """El informe interno es el que acompaña al publicable `report`. Lanza
    `NotPublishableReportError` con `INTERNAL_REDACTED` si está redactado, o con
    `INTERNAL_MISMATCH` si difiere el municipio, el criterio, la secuencia de `record_id`
    o, en un indicio que se publica, la zona o las fuentes A y B. Igualdad exacta: los dos
    informes salen del mismo escritor. El motivo es fijo, sin ids."""
    code = report.municipality_code
    if internal.redacted:
        raise NotPublishableReportError(code, INTERNAL_REDACTED)
    if (
        internal.municipality_code != report.municipality_code
        or internal.criterion_id != report.criterion_id
        or tuple(r.record_id for r in internal.records)
        != tuple(r.record_id for r in report.records)
    ):
        raise NotPublishableReportError(code, INTERNAL_MISMATCH)
    for index, record, _ in _publishable_records(report):
        twin = internal.records[index]
        public, private = record.discrepancy, twin.discrepancy
        if (
            twin.zone_redacted
            or private.zone != public.zone
            or private.subject.source.kind != public.subject.source.kind
            or private.counterpart_source.kind != public.counterpart_source.kind
        ):
            raise NotPublishableReportError(code, INTERNAL_MISMATCH)


def indicio_stretches(
    report: MunicipalDiscrepancyReport, internal: MunicipalDiscrepancyReport
) -> tuple[ConvergenceStretch, ...]:
    """Tramo de convergencia de cada indicio publicado, desde el registro INTERNO y en el
    orden de `published_indicio_ids`. Precondición: `check_internal_report` ya pasó."""
    return tuple(
        stretch_from_discrepancy(internal.records[index], report.municipality_code)
        for index, _, _ in _publishable_records(report)
    )


LIVESTOCK_TRAIL_SOURCE: SourceKind = "via_pecuaria_oficial"


def indicio_livestock_trail_ids(
    report: MunicipalDiscrepancyReport, internal: MunicipalDiscrepancyReport
) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """(`record_id`, `public_id`, ids de pieza) de cada indicio publicado que toca alguna
    pieza de vías pecuarias (sujeto o contrapartes), en el orden de `published_indicio_ids`,
    desde el registro INTERNO; ids ordenados y sin repetir (#399). Precondición:
    `check_internal_report` ya pasó."""
    found: list[tuple[str, str, tuple[str, ...]]] = []
    for index, record, public_id in _publishable_records(report):
        discrepancy = internal.records[index].discrepancy
        ids: set[str] = set()
        if discrepancy.subject.source.kind == LIVESTOCK_TRAIL_SOURCE:
            ids.add(discrepancy.subject.trail_id)
        if discrepancy.counterpart_source.kind == LIVESTOCK_TRAIL_SOURCE:
            ids.update(trail.trail_id for trail in discrepancy.counterpart_trails)
        if ids:
            found.append((record.record_id, public_id, tuple(sorted(ids))))
    return tuple(found)


def indicio_previous_ids(
    report: MunicipalDiscrepancyReport, entries: Mapping[str, IndicioStretches]
) -> dict[str, tuple[str, ...]]:
    """Por `record_id`, los ids públicos con los que un indicio sale hoy o saldría sin recortes
    (#844, ADR 0150): el suyo, los de los criterios anteriores (como `previous_ids` de
    `_indicio_items`) y el de cada tramo original (sin eje no hay más). Se calculan también para
    los indicios que se retiran enteros. Sin repetidos, en ese orden."""
    found: dict[str, tuple[str, ...]] = {}
    for _, record, public_id in _publishable_records(report):
        chain = (
            *((record.predecessor_public_id,) if record.predecessor_public_id is not None else ()),
            *record.earlier_public_ids,
        )
        ids = [public_id, *(value for value in chain if value != public_id)]
        entry = entries.get(record.record_id)
        if entry is not None and entry.route_id is not None:
            ids.extend(
                public_stretch_id(public_id, entry.route_id, metres(s.km_start), metres(s.km_end))
                for s in entry.stretches
            )
        found[record.record_id] = tuple(dict.fromkeys(ids))
    return found


def _indicio_items(
    name: str,
    record: DiscrepancyRecord,
    public_id: str,
    entry: IndicioStretches,
    withdrawal: IndicioWithdrawal | None,
    images: tuple[IndicioImages, ...],
    card: PublicCard,
    convergence: PublishedConvergence,
    legal_status: tuple[PublishedLegalStatus, ...],
    citations: tuple[PublishedStreetCitation | None, ...] | None,
    planning: tuple[PublishedPlanningContext | None, ...] | None = None,
    recorridos: tuple[PublishedRecorrido, ...] | None = None,
) -> list[PublishedDiscrepancy]:
    """Features de un indicio: una por tramo o, sin eje, una con su zona (ADR 0097 §1).
    Ficha, tabla y estado jurídico son los del indicio, iguales en cada tramo (CA6)."""
    discrepancy = record.discrepancy
    provenance = discrepancy.subject.source.provenance
    counterpart = discrepancy.counterpart_source.kind
    predecessor = record.predecessor_public_id
    # ADR 0097 §5 precisado por el ADR 0102 §6 y el ADR 0126 §5: los ids del mismo indicio con
    # los criterios anteriores (@2 y @1, los de los enlaces ya publicados) también llevan a sus
    # tramos, sin el propio y sin repetidos.
    chain = (*((predecessor,) if predecessor is not None else ()), *record.earlier_public_ids)
    inherited = tuple(dict.fromkeys(value for value in chain if value != public_id))
    if not entry.stretches:
        if len(images) != 1 or entry.no_axis_reason is None:
            raise ValueError("build_discrepancy_layer: imágenes o tramos incoherentes")
        zone = remaining_shape(discrepancy.zone, withdrawal)
        if zone is None:
            raise ValueError("build_discrepancy_layer: indicio sin trozos que publicar")
        if citations is not None and len(citations) != 1:
            raise ValueError("build_discrepancy_layer: citas del callejero incoherentes")
        if planning is not None and len(planning) != 1:
            raise ValueError("build_discrepancy_layer: contexto de planeamiento incoherente")
        if recorridos is not None and len(recorridos) != 1:
            raise ValueError("build_discrepancy_layer: recorridos incoherentes")
        return [
            PublishedDiscrepancy(
                public_id=public_id,
                indicio_id=public_id,
                previous_ids=inherited,
                placement=PublishedNoStretch(
                    entry.route_id, entry.no_axis_reason, entry.no_axis_detail
                ),
                zone=zone,
                card=card,
                provenance=provenance,
                convergence=convergence,
                images=images[0],
                legal_status=legal_status,
                street_citation=citations[0] if citations is not None else None,
                planning_context=planning[0] if planning is not None else None,
                counterpart_kind=counterpart,
                recorrido=recorridos[0] if recorridos is not None else None,
            )
        ]
    remaining: tuple[RemainingStretch, ...] = remaining_stretches(entry, withdrawal)
    if len(images) != len(remaining) or entry.route_id is None:
        raise ValueError("build_discrepancy_layer: imágenes o tramos incoherentes")
    if citations is not None and len(citations) != len(remaining):
        raise ValueError("build_discrepancy_layer: citas del callejero incoherentes")
    if planning is not None and len(planning) != len(remaining):
        raise ValueError("build_discrepancy_layer: contexto de planeamiento incoherente")
    if recorridos is not None and len(recorridos) != len(remaining):
        raise ValueError("build_discrepancy_layer: recorridos incoherentes")
    if not stretch_texts_approved():
        raise StretchNotPublishableError(STRETCH_TEXTS_NOT_APPROVED)
    if any(part.stretch.axis != 0 for part in remaining) and not secondary_texts_approved():
        raise StretchNotPublishableError(SECONDARY_TEXTS_NOT_APPROVED)
    axes = {ref.number: ref for ref in entry.axes}
    items: list[PublishedDiscrepancy] = []
    per_stretch = citations if citations is not None else (None,) * len(remaining)
    per_planning = planning if planning is not None else (None,) * len(remaining)
    per_recorrido = recorridos if recorridos is not None else (None,) * len(remaining)
    for part, stretch_images, citation, context, recorrido in zip(
        remaining, images, per_stretch, per_planning, per_recorrido, strict=True
    ):
        stretch = part.stretch
        ref = _secondary_ref(axes, stretch.axis)
        placement = publish_stretch(stretch, entry.route_id, discrepancy.kind, name, ref)
        feature_id = public_stretch_id(
            public_id, placement.axis_key, placement.km_start_m, placement.km_end_m
        )
        previous = (public_id, *inherited)
        if part.original is not None:
            # ADR 0128 §2: un enlace al tramo original abre sus partes (la primera en el orden).
            original = publish_stretch(part.original, entry.route_id, discrepancy.kind, name, ref)
            original_id = public_stretch_id(
                public_id, original.axis_key, original.km_start_m, original.km_end_m
            )
            if original_id != feature_id and original_id not in previous:
                previous = (*previous, original_id)
        items.append(
            PublishedDiscrepancy(
                public_id=feature_id,
                indicio_id=public_id,
                previous_ids=previous,
                placement=placement,
                zone=MultiLineGeometry((stretch.line,), discrepancy.zone.srid),
                card=card,
                provenance=provenance,
                convergence=convergence,
                images=stretch_images,
                legal_status=legal_status,
                street_citation=citation,
                planning_context=context,
                counterpart_kind=counterpart,
                recorrido=recorrido,
            )
        )
    return items


def _secondary_ref(axes: Mapping[int, SecondaryAxisRef], number: int) -> SecondaryAxisRef | None:
    """Datos del eje secundario `number` (None en el principal). `ValueError` si el tramo va
    sobre un eje del que el fichero de tramos no trae datos."""
    if number == 0:
        return None
    ref = axes.get(number)
    if ref is None:
        raise ValueError("build_discrepancy_layer: tramo sobre un eje secundario sin datos")
    return ref


def stretch_key(item: PublishedDiscrepancy) -> tuple[str, int, int, int, str]:
    """Orden de los tramos publicados: (vía, eje, km inicio, km fin, id) (ADR 0160 §4)."""
    placement = item.placement
    if not isinstance(placement, PublishedStretch):  # pragma: no cover - invariante
        raise TypeError("solo se ordenan tramos con eje")
    return (
        placement.route_id,
        0 if placement.axis is None else placement.axis.number,
        placement.km_start_m,
        placement.km_end_m,
        item.public_id,
    )


def check_feature_ids(items: Sequence[PublishedDiscrepancy]) -> None:
    """Ids de feature únicos, ninguno en los `previous_ids` de otra (ADR 0097 §5) y ningún id
    anterior en los `previous_ids` de dos indicios distintos (ADR 0102 §6)."""
    ids = [item.public_id for item in items]
    if len(set(ids)) != len(ids):
        raise StretchNotPublishableError(DUPLICATE_FEATURE_ID)
    present = set(ids)
    for item in items:
        if any(prev in present and prev != item.public_id for prev in item.previous_ids):
            raise StretchNotPublishableError(FEATURE_ID_IN_PREVIOUS)
    owner: dict[str, str] = {}
    for item in items:
        for prev in item.previous_ids:
            if owner.setdefault(prev, item.indicio_id) != item.indicio_id:
                raise StretchNotPublishableError(PREDECESSOR_SHARED)


def stretch_notes(
    items: Sequence[PublishedDiscrepancy],
    outside_municipality: int = 0,
    not_significant: int = 0,
) -> StretchNotes:
    """Recuentos del bloque `tramos` del `.procedencia.json` (sin ids)."""
    placements = [item.placement for item in items]
    stretches = [p for p in placements if isinstance(p, PublishedStretch)]
    without = Counter(p.reason for p in placements if isinstance(p, PublishedNoStretch))
    return StretchNotes(
        indicios_with_stretches=len(
            {item.indicio_id for item in items if isinstance(item.placement, PublishedStretch)}
        ),
        indicios_without_stretches=tuple(sorted(without.items())),
        stretches=len(stretches),
        too_short=sum(1 for s in stretches if s.too_short),
        secondary_stretches=sum(1 for s in stretches if s.axis is not None),
        previous_ids=len({prev for item in items for prev in item.previous_ids}),
        outside_municipality=outside_municipality,
        not_significant=not_significant,
    )


def build_discrepancy_layer(
    report: MunicipalDiscrepancyReport,
    tables: Mapping[str, ConvergenceTable],
    legal_statuses: Mapping[str, tuple[PublishedLegalStatus, ...]] = MappingProxyType({}),
    *,
    images: Mapping[str, tuple[IndicioImages, ...]] = MappingProxyType({}),
    images_notes: IndicioImagesNotes | None = None,
    stretches: Mapping[str, IndicioStretches] = MappingProxyType({}),
    street_citations: Mapping[str, tuple[StreetCitationMatch | None, ...]] | None = None,
    street_citation_snapshot: StreetRoadLayerSnapshot | None = None,
    planning_contexts: Mapping[str, tuple[PublishedPlanningContext | None, ...]] | None = None,
    planning_notes: PlanningContextNotes | None = None,
    withdrawals: Mapping[str, IndicioWithdrawal] | None = None,
    withdrawal_notes: WithdrawalNotes | None = None,
    recorridos: Mapping[str, tuple[PublishedRecorrido, ...]] | None = None,
    recorrido_notes: RecorridoNotes | None = None,
) -> DiscrepancyLayerBuild:
    """Indicios publicables de `report`, cada uno con su tabla de convergencia (`tables`, por
    `record_id`), sus tramos de #458 (`stretches`, por `record_id`; #459), las imágenes «antes
    y ahora» de cada tramo (`images`, por `record_id`: una por tramo en el orden de
    `stretches[record_id].stretches`, o una sola si el indicio no tiene eje; `images_notes`
    para la capa) y, si toca vías pecuarias, su estado jurídico (`legal_statuses`, por
    `record_id`; un indicio ausente del mapa no lo lleva, #399). Ficha, tabla y estado jurídico
    se calculan una vez por indicio y se copian a cada uno de sus tramos. Con
    `street_citations` (por `record_id`, una coincidencia o None por feature del indicio, en el
    orden de sus tramos; #625) y su `street_citation_snapshot`, cada feature con coincidencia
    lleva la fila informativa de la cita del callejero; sin ellos (None), ninguna. La cita no
    cambia la ficha, la tabla ni el orden. Igual con `planning_contexts` (un bloque o None por
    feature, #403) y sus `planning_notes`: si se da uno, se da el otro. Igual con
    `withdrawals` (por `record_id`, la decisión de cada trozo, #416) y sus
    `withdrawal_notes`: un indicio sin trozos que queden no sale (después de asignar los
    `public_id`, así que los sufijos de los demás no cambian), uno recortado sale con lo que
    queda (`remaining_stretches`, `remaining_shape`) y, si no queda ninguno en el municipio,
    la publicación sale con cero features (CA3); las tablas, imágenes, citas y bloques de
    planeamiento de los indicios que quedan corresponden a lo publicado.

    Orden: primero los tramos por (vía, km inicio, km fin, id); después los indicios sin eje
    en el orden canónico (ADR 0097 §6).

    Lanza `NotPublishableReportError` si el informe no es la variante publicable, si le falta
    el nombre del municipio, si un registro no redactado tiene una fuente A no redistribuible
    o una zona vacía, o si a un indicio le falta su tabla o sus imágenes;
    `StretchNotPublishableError` si le faltan sus tramos, los textos de los tramos no tienen el
    visto bueno o los ids de feature se repiten. Un trazado A cuya procedencia no sea `PUBLIC`
    hace fallar la puerta `PublishableLayer` (`NotRedistributableError`). Sin indicios no mira
    `tables`, `images`, `images_notes` ni `stretches`; con indicios y `images_notes` None es un
    error de programación (`ValueError`).

    Con `recorridos` (por `record_id`, uno por feature en el orden de `images`; #880, ADR 0155)
    y sus `recorrido_notes`, cada feature lleva su recorrido y la capa su tabla de vuelos; sin
    ellos, ninguna.
    """
    name = _check_publishable_report(report)
    code = report.municipality_code
    selected = _publishable_records(report)
    omitted_subject = sum(1 for record in report.records if record.zone_redacted)
    omitted = OmittedByLicense(
        subject=omitted_subject,
        counterpart=len(report.records) - omitted_subject - len(selected),
    )
    if not selected:
        return DiscrepancyLayerBuild(publication=None, omitted=omitted)
    if images_notes is None:
        raise ValueError("build_discrepancy_layer: faltan las notas de las imágenes")
    with_axis: list[PublishedDiscrepancy] = []
    without_axis: list[PublishedDiscrepancy] = []
    used: list[ConvergenceTable] = []
    statuses: list[tuple[PublishedLegalStatus, ...]] = []
    outside = 0
    not_significant = 0
    if (street_citations is None) != (street_citation_snapshot is None):
        raise ValueError("build_discrepancy_layer: citas del callejero sin su capa o al revés")
    if (planning_contexts is None) != (planning_notes is None):
        raise ValueError("build_discrepancy_layer: planeamiento sin sus notas o al revés")
    if (withdrawals is None) != (withdrawal_notes is None):
        raise ValueError("build_discrepancy_layer: retirada sin sus notas o al revés")
    if (recorridos is None) != (recorrido_notes is None):
        raise ValueError("build_discrepancy_layer: recorrido sin su tabla de vuelos o al revés")
    citation_row: PublishedStreetCitation | None = None
    if street_citations is not None and street_citation_snapshot is not None:
        if any(match is not None for found in street_citations.values() for match in found):
            citation_row = publish_street_citation(street_citation_snapshot)
    for _, record, public_id in selected:
        withdrawal = withdrawals.get(record.record_id) if withdrawals is not None else None
        entry = stretches.get(record.record_id)
        if entry is not None and stretches_unpublished(entry):
            # Todos sus tramos caen fuera del municipio (#793) o miden menos del mínimo (#843):
            # no se publica; cada causa con su recuento.
            if entry.no_axis_reason == "sin_tramos_en_municipio":
                outside += 1
            else:
                not_significant += 1
            continue
        if withdrawal is not None and withdrawal.affects_publication:
            if entry is None:
                raise StretchNotPublishableError(NO_INDICIO_STRETCHES)
            if not indicio_kept(entry, withdrawal):
                continue  # retirado entero (CA3): ni tabla, ni imágenes, ni feature
        table = tables.get(record.record_id)
        if table is None:
            raise NotPublishableReportError(code, f"indicio {public_id}: {NO_CONVERGENCE_TABLE}")
        indicio_images = images.get(record.record_id)
        if indicio_images is None:
            raise NotPublishableReportError(code, f"indicio {public_id}: {NO_INDICIO_IMAGES}")
        if entry is None:
            raise StretchNotPublishableError(NO_INDICIO_STRETCHES)
        used.append(table)
        legal_status = legal_statuses.get(record.record_id, ())
        statuses.append(legal_status)
        citations: tuple[PublishedStreetCitation | None, ...] | None = None
        if street_citations is not None:
            matches = street_citations.get(record.record_id)
            if matches is None:
                raise ValueError("build_discrepancy_layer: indicio sin su cita del callejero")
            citations = tuple(citation_row if m is not None else None for m in matches)
        planning: tuple[PublishedPlanningContext | None, ...] | None = None
        if planning_contexts is not None:
            planning = planning_contexts.get(record.record_id)
            if planning is None:
                raise ValueError("build_discrepancy_layer: indicio sin su contexto de planeamiento")
        indicio_recorridos: tuple[PublishedRecorrido, ...] | None = None
        if recorridos is not None:
            indicio_recorridos = recorridos.get(record.record_id)
            if indicio_recorridos is None:
                raise ValueError("build_discrepancy_layer: indicio sin su recorrido")
        found = _indicio_items(
            name,
            record,
            public_id,
            entry,
            withdrawal,
            indicio_images,
            build_card(record.discrepancy),
            publish_convergence(table),
            legal_status,
            citations,
            planning,
            indicio_recorridos,
        )
        (with_axis if entry.stretches else without_axis).extend(found)
    items = sorted(with_axis, key=stretch_key) + without_axis
    check_feature_ids(items)
    citation_notes: StreetCitationNotes | None = None
    if street_citation_snapshot is not None:
        cited = sum(1 for item in items if item.street_citation is not None)
        citation_notes = street_citation_notes(street_citation_snapshot, cited, len(items) - cited)
    content = PublishableLayer[PublishedDiscrepancy](
        name=f"{DISCREPANCY_LAYER_ID}/{code}", items=tuple(items)
    )
    return DiscrepancyLayerBuild(
        publication=DiscrepancyLayerPublication(
            municipality_code=code,
            municipality_name=name,
            criterion_id=report.criterion_id,
            content=content,
            convergence_notes=convergence_notes(used) if used else None,
            images_notes=images_notes,
            recorrido_notes=recorrido_notes,
            stretch_notes=stretch_notes(items, outside, not_significant),
            legal_status_notes=legal_status_notes(statuses),
            street_citation_notes=citation_notes,
            planning_notes=planning_notes,
            withdrawal_notes=withdrawal_notes,
            withdrawn_context=(
                withdrawn_context(withdrawal_notes.by_route, withdrawal_notes.infrastructure_routes)
                if withdrawal_notes
                else None
            ),
            withdrawn_context_notes=(
                withdrawn_context_notes(
                    withdrawal_notes.by_route, withdrawal_notes.infrastructure_routes
                )
                if withdrawal_notes
                else None
            ),
        ),
        omitted=omitted,
    )


def with_review_marks(
    publication: DiscrepancyLayerPublication,
    marking: IndicioPublicMarking,
) -> DiscrepancyLayerPublication:
    """Copia con `review_mark`/`field_mark`/`informative_mark` (#825) en las features marcadas,
    el aviso de imágenes de revisado en las que tienen marca de revisión y `review_notes` (#735,
    ADR 0129). Las de `marking.retired` salen de `content.items` y quedan, sin marcar, en
    `withdrawn_by_review` (#871, ADR 0153). No recalcula ninguna nota: se calculan antes. Un
    `tramo_id` de `marking` que no está en la publicación es un error de programación."""
    by_id = {mark.tramo_id: mark for mark in marking.marks}
    retired = set(marking.retired)
    present = {item.public_id for item in publication.content.items}
    if not set(by_id) <= present or not retired <= present or retired & set(by_id):
        raise ValueError("with_review_marks: marca de un tramo que no está publicado")
    items: list[PublishedDiscrepancy] = []
    withdrawn: list[PublishedDiscrepancy] = []
    for item in publication.content.items:
        if item.public_id in retired:
            withdrawn.append(item)
            continue
        mark = by_id.get(item.public_id)
        if mark is None:
            items.append(item)
            continue
        images = item.images
        if mark.review is not None:
            images = replace(images, warning=INDICIO_IMAGES_WARNING_REVIEWED)
        items.append(
            replace(
                item,
                review_mark=mark.review,
                field_mark=mark.field,
                informative_mark=mark.informative,
                images=images,
            )
        )
    content = PublishableLayer[PublishedDiscrepancy](
        name=publication.content.name,
        items=tuple(items),
        layer_provenance=publication.content.layer_provenance,
    )
    return replace(
        publication,
        content=content,
        review_notes=marking.notes,
        withdrawn_by_review=publication.withdrawn_by_review + tuple(withdrawn),
    )
