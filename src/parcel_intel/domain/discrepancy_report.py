"""Informe de discrepancias de un municipio (historia #31, ADR 0030).

Un informe es una lista de **indicios a verificar** con la evidencia de todas
las fuentes implicadas y qué capas faltaban. No tiene ningún campo de
titularidad ni de propietario, y no resuelve ninguna discrepancia en silencio:
cada registro conserva el trazado de cada fuente con su procedencia.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from parcel_intel.domain.discrepancy import Discrepancy, DiscrepancyKind
from parcel_intel.domain.geometry import BBox, TrailShape
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.trail import SourceKind, Trail


class LayerStatus(Enum):
    DISPONIBLE = "disponible"
    AUSENTE = "ausente"


@dataclass(frozen=True)
class TrailLayer:
    """Capa de una fuente en un municipio."""

    source: SourceKind
    municipality_code: str
    provenance: Provenance  # procedencia de la capa (fichero derivado)
    trails: tuple[Trail, ...]
    municipality_name: str | None = None  # `nombre_municipio` del fichero (#84)
    boundary_provenance: Provenance | None = None  # `procedencia_limite` del fichero (#84)


@dataclass(frozen=True)
class LayerSummary:
    source: SourceKind
    status: LayerStatus
    provenance: Provenance | None  # None si AUSENTE
    trail_count: int
    # Trazados no comparables por no tener ningún punto: se cuentan, nunca se
    # descartan en silencio.
    empty_geometry_ids: tuple[str, ...]
    missing_reason: str | None  # solo si AUSENTE
    # Solo `via_pecuaria_oficial` (#792): ids de pieza excluidos como sujeto por astilla del
    # límite (ordenados) y piezas sin anchura del elemento completo.
    sliver_subject_ids: tuple[str, ...] = ()
    without_source_width: int = 0


@dataclass(frozen=True)
class TrailEvidence:
    trail_id: str
    source: SourceKind
    provenance: Provenance
    data_date: date | None  # fecha del dato, no de descarga
    geometry: TrailShape | None  # None solo tras redactar para publicar


@dataclass(frozen=True)
class DiscrepancyRecord:
    record_id: str  # estable: sha256 del contenido (ver `discrepancy_detection`)
    discrepancy: Discrepancy
    trails: tuple[TrailEvidence, ...]  # lado A primero, luego contrapartes por id
    zone_redacted: bool  # True si la zona se omitió por licencia
    # Id público base (ADR 0044 §3) del mismo indicio con el criterio anterior (misma
    # fuente A, trazado A y fuente B), si era publicable y su id no colisionaba
    # (ADR 0102 §5).
    predecessor_public_id: str | None = None
    # Ids públicos base del mismo indicio con los criterios de `ANCESTOR_CRITERIA` (hoy @3, @2 y
    # @1), con las mismas reglas, en orden y sin repetir `predecessor_public_id` (ADR 0126 §5).
    earlier_public_ids: tuple[str, ...] = ()
    # Tramos de la red asfaltada del IGN que cubren parte del sujeto como tercero (historia
    # #845, ADR 0151), en el orden de `discrepancy.cover_trails`; vacío si no hay.
    cover_trails: tuple[TrailEvidence, ...] = ()


@dataclass(frozen=True)
class CriterionChangeRow:
    """Indicios del criterio anterior de un par de fuentes y un tipo, frente al actual."""

    source_a: SourceKind
    source_b: SourceKind
    previous_kind: DiscrepancyKind
    previous_count: int
    unchanged: int  # mismo tipo, zona, contrapartes, confianza y evidencia
    kind_changed: int
    zone_changed: int  # mismo tipo, otra zona
    confidence_changed: int  # mismo tipo y zona, otra confianza
    other_changed: int  # mismo tipo, zona y confianza; otras contrapartes o evidencia
    disappeared: int
    disappeared_m: float  # metros de los anteriores que desaparecen
    lost_m: float  # de los que siguen: metros del anterior − del actual (≥ 0)


@dataclass(frozen=True)
class CriterionAppearedRow:
    """Indicios actuales de un par y un tipo: los que aparecen (sin anterior conservado de la
    misma clave) o los que un camino sin asfaltar recorre por dentro de la franja."""

    source_a: SourceKind
    source_b: SourceKind
    kind: DiscrepancyKind
    count: int
    metres: float


@dataclass(frozen=True)
class ChangedIndicio:
    """Un indicio publicable anterior que desaparece o pierde metros (muestra de CA9 de
    #542). Solo en memoria: nunca se escribe. Sin record_id ni trail_id."""

    previous_public_id: str
    previous_kind: DiscrepancyKind
    current_kind: DiscrepancyKind | None  # None si desaparece
    lost_m: float
    covered_bbox: BBox | None  # EPSG:25830, piezas que pasan a cubiertas


@dataclass(frozen=True)
class CriterionChange:
    """Agregado del criterio anterior frente al actual (ADR 0102 §5), sin ids."""

    previous_criterion: str  # "discrepancia_trazados@2"
    rows: tuple[CriterionChangeRow, ...]  # orden (fuente A, fuente B, tipo)
    appeared: tuple[CriterionAppearedRow, ...]  # sin anterior conservado de la misma clave
    # Indicios actuales que un camino SIN asfaltar recorre por dentro de la franja, con los
    # metros que cubriría: solo se cuentan (decisión del fundador en #542), nunca se tapan.
    unpaved_inside: tuple[CriterionAppearedRow, ...] = ()
    items: tuple[ChangedIndicio, ...] = ()  # solo en memoria (CA9); nunca se escribe
    # Sujetos y metros que la red asfaltada del IGN cubre como tercero (historia #845,
    # ADR 0151), por par y por el tipo que tendrían sin ella; también los que desaparecen.
    road_covered: tuple[CriterionAppearedRow, ...] = ()
    # Ids públicos base anteriores (predecesor y cadena) de esos sujetos, ordenados y sin
    # repetir: los usa `trasladar-revisiones` para el motivo `cubierto_por_red_ign`.
    road_covered_previous_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class MunicipalDiscrepancyReport:
    municipality_code: str
    criterion_id: str  # criterio de #14 con su versión
    layers: tuple[LayerSummary, ...]  # una por fuente, en orden canónico
    records: tuple[DiscrepancyRecord, ...]  # en orden canónico
    redacted: bool  # True = versión publicable
    municipality_name: str | None = None  # el de las capas derivadas (#94); None si no lo traen
    criterion_change: CriterionChange | None = None  # bloque `cambio_criterio` (ADR 0102)
