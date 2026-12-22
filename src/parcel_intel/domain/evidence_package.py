"""Paquete de evidencia por candidato para el backoffice de revisión (historia #393, ADR 0080,
que desarrolla el §10 del ADR 0078).

Un paquete reúne, para un candidato a corte, lo que ya calculan otras historias: el tramo, sus
condiciones y señales, su huella (`candidate_fingerprint`, ADR 0047), las discrepancias base, las
capas propias recortadas a una ventana, los enlaces a los WMS oficiales, la medición, la tabla de
convergencia, la prioridad de red, el intervalo de desaparición y las conexiones. Este módulo
**compone**: no lee ficheros ni calcula geometría con librerías. Todo en EPSG:25830; EPSG:4326 solo
lo conoce el adapter que serializa.

Es un **indicio a verificar**, no un dictamen. Nunca lleva quién posee las fincas, referencias
catastrales, la geometría de una parcela, `trail_id`, `record_id`, nodos de la red ni nada de
las revisiones (revisión ciega, CA7). `package_document_problems` es la última barrera sobre el
documento ya serializado: lista blanca de claves y tipos y, en todas las cadenas, formas de
referencia, localizador de parcela, DNI/NIE/NIF y palabras vetadas. Sus mensajes nombran la
ruta y el motivo, nunca el valor.

Solo stdlib.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.candidate_review import (
    candidate_fingerprint,
    is_candidate_id,
    is_sha256,
)
from parcel_intel.domain.cut_candidate import CutCandidate, CutCondition, SignalTarget
from parcel_intel.domain.disappearance import (
    DisappearanceResult,
    Inconclusive,
    NoChange,
    NotObserved,
    PublishedDisappearance,
)
from parcel_intel.domain.discrepancy import DiscrepancyKind, Measurement
from parcel_intel.domain.discrepancy_criterion import (
    METRIC_SRID,
    SOURCE_LABEL,
    CriterionRef,
    SourceKind,
)
from parcel_intel.domain.dossier_inventory import InventoryConnection
from parcel_intel.domain.geometry import BBox, Geometry, MultiLineGeometry, TrailShape, shape_bbox
from parcel_intel.domain.legal_width import AssociationOutcome
from parcel_intel.domain.network_priority import (
    AppliedWeight,
    NetworkOutcome,
    NetworkPriority,
    describe_priority,
    review_queue_key,
)
from parcel_intel.domain.package_marker import marker_problems
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_candidate_card import CATASTRO_PROVENANCE_PREFIX
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_candidate import MeasurementSummary
from parcel_intel.domain.published_comparison import PublishedComparison
from parcel_intel.domain.published_convergence import PublishedConvergence
from parcel_intel.domain.review_note_proposal import (
    NOTE_PROPOSAL_KEY,
    NoteProposal,
    ProposalSignal,
    propose_notes,
)
from parcel_intel.domain.strip_parcel_sources import (
    Coincidence,
    SourceReading,
    TramoStripSources,
)
from parcel_intel.domain.trail import TrailRole

EVIDENCE_PACKAGE_SCHEMA: Final = "paquete@2"
EVIDENCE_INDEX_SCHEMA: Final = "indice_paquetes@1"

# --- Valores iniciales a revisar con el fundador (ADR 0080, lección de 0010) ------------
SURROUNDINGS_M: Final = 200.0
"""⚑ Ventana = bbox del tramo ± 200 m (capas recortadas y WMS de Catastro)."""
PACKAGE_MAX_BYTES: Final = 2_000_000
"""⚑ Tope por paquete serializado; por encima falla el municipio."""
CATASTRO_WMS_DATES: Final[tuple[date, ...]] = (
    date(2002, 1, 1),
    date(2005, 1, 1),
    date(2010, 1, 1),
    date(2015, 1, 1),
    date(2020, 1, 1),
)
"""⚑ Fechas del parcelario de Catastro además del actual (`TIME`, REGISTRY.md #236)."""
CATASTRO_WMS_LONG_SIDE_PX: Final = 1200
"""⚑ Lado largo de la imagen del GetMap de Catastro (tamaño máximo no verificado, CA15)."""

CATASTRO_WMS_URL: Final = "https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx"

PACKAGE_NOTICE: Final = (
    "Indicio a verificar, no es un dictamen. Uso interno del backoffice de revisión: no se publica."
)
CATASTRO_CITATION: Final = "Dirección General del Catastro, {fecha}"
CATASTRO_WMS_CITATION: Final = "Dirección General del Catastro, consulta en el servicio oficial"
CATASTRO_NOTICE: Final = (
    "Dato derivado de la Dirección General del Catastro. No es cartografía ni información "
    "catastral, no es fehaciente y puede haber cambiado desde la consulta."
)
INDEX_ORDER_TEXT: Final = (
    "prioridad de red desc, confianza desc, candidate_id asc; sin prioridad al final"
)

# Motivos fijos de «sin datos»: ningún mensaje ajeno ni valor leído.
NO_DISCREPANCY_REPORT: Final = "sin informe interno de discrepancias; ejecuta discrepancias"
DISCREPANCIES_DO_NOT_MATCH: Final = (
    "el informe de discrepancias no contiene los registros base del candidato; regenera "
    "candidatos-corte"
)
ZONE_OMITTED: Final = "zona omitida: deriva de la geometría de una parcela de Catastro"
NO_LAYER: Final = "sin capa {fuente}; regenera las capas derivadas"
NO_LEGAL_WIDTH_ORDER: Final = "sin orden de clasificación localizada"
NO_LEGAL_WIDTH_LAYER: Final = (
    "sin la capa de vías pecuarias en la caché; ejecuta vias-pecuarias-municipios"
)
NO_MEASUREMENT: Final = "informe de medición no disponible: {detalle}"
MEASUREMENT_NOT_USABLE: Final = "informe de medición no utilizable: {motivo}"
ROAD_PARCEL_HISTORY: Final = (
    "la descarga actual de Catastro solo trae parcelas vigentes; no hay capa de parcelas de "
    "camino dadas de baja"
)
RENOVATION_SHEETS_PENDING: Final = "el contraste con las hojas de renovación llega con #306"
NO_OBSERVATIONS: Final = "sin observaciones por vuelo"
NO_PUBLISHED_LAYERS: Final = "ninguna capa publicada (vias_pecuarias, camino_actual)"
NO_LIVESTOCK_PIECES: Final = "el tramo no toca ninguna pieza de vía pecuaria"

# Textos fijos internos del bloque `parcelas_franja` (historia #468, enmienda del ADR 0080):
# no se publican, así que no llevan validación del fundador.
STRIP_PARCELS_PACKAGE_TITLE: Final = (
    "Qué fuentes muestran parcelas dentro de la franja (uso interno)"
)
STRIP_PARCELS_PACKAGE_NOTICE: Final = (
    "Medida sobre la pieza entera de la vía pecuaria en el municipio, no solo sobre el tramo. "
    "Umbrales iniciales no validados. SIGPAC es de uso interno y no se publica. Indicio a "
    "verificar, no es un dictamen."
)

DISAPPEARANCE_NO_DATA: Final[Mapping[str, str]] = {
    "sin_cambio": "sin cambio en la serie observada",
    "no_visible_en_toda_la_serie": "el trazado no se ve en ningún vuelo observado",
    "una_sola_observacion": "no concluyente: una sola observación",
    "sin_observaciones_concluyentes": "no concluyente: ninguna observación concluyente",
    "ano_sin_observar": "no concluyente: hay vuelos sin observar entre los extremos",
    "reaparece": "no concluyente: el trazado reaparece en un vuelo posterior",
    "periodos_solapados": "no concluyente: los periodos de los extremos se solapan",
}
"""Mapa cerrado de los resultados sin intervalo de #252 a su frase (sin valores leídos)."""

TAX_ID_RE: Final = re.compile(
    r"\b[0-9]{8}[A-Z]\b|\b[XYZ][0-9]{7}[A-Z]\b|\b[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J]\b"
)
"""Forma de un DNI, NIE o NIF. Última barrera de `package_document_problems`."""

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


class InvalidEvidencePackageError(ValueError):
    """Un paquete o su índice no cumple sus invariantes. El mensaje nunca lleva valores."""


# --- Entidades ------------------------------------------------------------------------


@dataclass(frozen=True)
class NoData:
    """Bloque «sin datos» con su motivo fijo: una fuente ausente nunca se rellena (CA4)."""

    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise InvalidEvidencePackageError("un bloque sin datos necesita su motivo")


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def is_catastro_provenance(provenance: Provenance) -> bool:
    return provenance.source.startswith(CATASTRO_PROVENANCE_PREFIX)


@dataclass(frozen=True)
class PackageProvenance:
    provenance: Provenance
    citation: str | None  # CATASTRO_CITATION si la procedencia es de Catastro; si no, None

    def __post_init__(self) -> None:
        expected = (
            CATASTRO_CITATION.format(fecha=_format_date(self.provenance.retrieved_at))
            if is_catastro_provenance(self.provenance)
            else None
        )
        if self.citation != expected:
            raise InvalidEvidencePackageError("la cita de Catastro no casa con la procedencia")


def package_provenance(provenance: Provenance) -> PackageProvenance:
    """La procedencia con la cita «Dirección General del Catastro, dd/mm/aaaa» si es de
    Catastro (CA3)."""
    citation = (
        CATASTRO_CITATION.format(fecha=_format_date(provenance.retrieved_at))
        if is_catastro_provenance(provenance)
        else None
    )
    return PackageProvenance(provenance, citation)


@dataclass(frozen=True)
class PackageSignal:
    identifier: str
    version: int
    target: SignalTarget
    support_fraction: float
    no_data_fraction: float
    provenance: tuple[PackageProvenance, ...]


@dataclass(frozen=True)
class PackageDiscrepancy:
    kind: DiscrepancyKind
    description: str  # describe(discrepancy)
    confidence: float
    evidence: tuple[Measurement, ...]
    counterpart_label: str  # SOURCE_LABEL[...]
    counterpart_date: date | None
    zone: TrailShape | None  # None si el sujeto no es redistribuible
    zone_omitted: str | None  # ZONE_OMITTED exactamente cuando zone is None

    def __post_init__(self) -> None:
        if (self.zone is None) != (self.zone_omitted == ZONE_OMITTED):
            raise InvalidEvidencePackageError("zona y zona omitida no casan")
        if self.zone is None and self.zone_omitted is None:
            raise InvalidEvidencePackageError("una zona omitida lleva su motivo")
        if self.zone is not None and self.zone.srid != METRIC_SRID:
            raise InvalidEvidencePackageError("la zona debe estar en EPSG:25830")


@dataclass(frozen=True)
class PackageLegalWidth:
    outcome: AssociationOutcome  # casada | ambigua | sin_casar
    text: str | None  # describe_legal_width(...) si casada
    reason: str | None  # el REASON_* de #283 si sin_casar

    def __post_init__(self) -> None:
        if (self.outcome == "casada") != (self.text is not None):
            raise InvalidEvidencePackageError("solo una anchura casada lleva texto")
        if (self.outcome == "sin_casar") != (self.reason is not None):
            raise InvalidEvidencePackageError("solo una anchura sin casar lleva motivo")


@dataclass(frozen=True)
class PackageLayerElement:
    role: TrailRole
    name: str | None
    trail_type: str | None
    shape: TrailShape  # ya recortada a la ventana, nunca vacía
    legal_width: PackageLegalWidth | NoData | None  # solo vías pecuarias; None en el resto

    def __post_init__(self) -> None:
        parts = self.shape.rings if isinstance(self.shape, Geometry) else self.shape.lines
        if not any(parts):
            raise InvalidEvidencePackageError("un elemento de capa no puede estar vacío")
        if self.shape.srid != METRIC_SRID:
            raise InvalidEvidencePackageError("un elemento de capa debe estar en EPSG:25830")


PackageLayerKey = Literal["vias_pecuarias", "camino_actual", "camino_asfaltado"]
PACKAGE_LAYER_KEYS: Final[tuple[PackageLayerKey, ...]] = (
    "vias_pecuarias",
    "camino_actual",
    "camino_asfaltado",
)
PACKAGE_LAYER_SOURCE: Final[Mapping[PackageLayerKey, SourceKind]] = {
    "vias_pecuarias": "via_pecuaria_oficial",
    "camino_actual": "ign_red_transporte",
    "camino_asfaltado": "ign_red_transporte",
}


@dataclass(frozen=True)
class PackageLayer:
    source: SourceKind  # via_pecuaria_oficial | ign_red_transporte
    paved: bool  # True solo para camino_asfaltado (ADR 0050)
    elements: tuple[PackageLayerElement, ...]  # puede ser () (nada en la ventana)
    provenance: PackageProvenance

    def __post_init__(self) -> None:
        if self.source not in ("via_pecuaria_oficial", "ign_red_transporte"):
            raise InvalidEvidencePackageError("una capa del paquete nunca es de Catastro")
        if self.paved and self.source != "ign_red_transporte":
            raise InvalidEvidencePackageError("solo la red del IGN tiene capa asfaltada")
        for element in self.elements:
            if (element.legal_width is not None) != (self.source == "via_pecuaria_oficial"):
                raise InvalidEvidencePackageError("solo una vía pecuaria lleva anchura legal")


@dataclass(frozen=True)
class CatastroWmsLink:
    on_date: date | None  # None = parcelario actual (sin TIME)
    url: str


@dataclass(frozen=True)
class PackagePriority:
    outcome: NetworkOutcome
    score: int
    weights: tuple[AppliedWeight, ...]
    description: str  # describe_priority(priority)


@dataclass(frozen=True)
class PackageStripPiece:
    """Una pieza `via` de la vía pecuaria del tramo: nombre y `CD_VP` de la IDEM (públicos),
    nunca el id de pieza. La lectura de cada fuente va sin geometría ni identificadores."""

    name: str
    trail_code: str
    coincidence: Coincidence
    catastro: SourceReading
    sigpac: SourceReading

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.trail_code.strip():
            raise InvalidEvidencePackageError("una pieza de la franja lleva nombre y código")


@dataclass(frozen=True)
class PackageStripParcels:
    """Bloque `parcelas_franja` (INTERNO): qué piezas del tramo tienen indicio de parcela en la
    franja según Catastro y según SIGPAC, y si coinciden. Sin sumar confianzas."""

    title: str
    convergent: bool
    pieces: tuple[PackageStripPiece, ...]
    method: str
    catastro_method: str | None
    sigpac_method: str | None
    catastro_provenance: tuple[PackageProvenance, ...]
    sigpac_provenance: tuple[PackageProvenance, ...]
    notice: str

    def __post_init__(self) -> None:
        if not self.pieces:
            raise InvalidEvidencePackageError("el bloque de parcelas en la franja lleva piezas")
        if self.convergent != any(p.coincidence == "convergente" for p in self.pieces):
            raise InvalidEvidencePackageError("la coincidencia del tramo no casa con sus piezas")


def package_strip_parcels(tramo: TramoStripSources) -> PackageStripParcels:
    """Bloque del paquete desde la lectura por tramo de #467, sin ids de pieza."""
    return PackageStripParcels(
        title=STRIP_PARCELS_PACKAGE_TITLE,
        convergent=tramo.convergent,
        pieces=tuple(
            PackageStripPiece(p.name, p.trail_code, p.coincidence, p.catastro, p.sigpac)
            for p in tramo.pieces
        ),
        method=tramo.method,
        catastro_method=tramo.catastro_method,
        sigpac_method=tramo.sigpac_method,
        catastro_provenance=tuple(package_provenance(p) for p in tramo.catastro_provenance),
        sigpac_provenance=tuple(package_provenance(p) for p in tramo.sigpac_provenance),
        notice=STRIP_PARCELS_PACKAGE_NOTICE,
    )


@dataclass(frozen=True)
class EvidencePackage:
    candidate_id: str
    municipality_code: str
    candidate_sha256: str
    method: CriterionRef
    stretch: MultiLineGeometry
    subject_label: str
    subject_date: date | None
    subject_provenance: PackageProvenance
    conditions: tuple[CutCondition, ...]
    confidence: float
    evidence: tuple[Measurement, ...]
    signals: tuple[PackageSignal, ...]
    discrepancies: tuple[PackageDiscrepancy, ...] | NoData
    layers: Mapping[PackageLayerKey, PackageLayer | NoData]  # las tres claves, siempre
    catastro_wms: tuple[CatastroWmsLink, ...]  # actual + CATASTRO_WMS_DATES
    road_parcel_history: NoData  # ROAD_PARCEL_HISTORY
    images: PublishedComparison | NoData
    measurement: MeasurementSummary | NoData
    convergence: PublishedConvergence | NoData
    strip_parcels: PackageStripParcels | NoData
    priority: PackagePriority | NoData
    disappearance: PublishedDisappearance | NoData
    connections: tuple[InventoryConnection, ...] | NoData
    renovation_sheets: NoData  # RENOVATION_SHEETS_PENDING
    # Texto de nota propuesto (#840, ADR 0158): fuera de la huella del candidato; `None` en los
    # paquetes construidos a mano (tests) y en los antiguos.
    note_proposal: NoteProposal | None = None

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidEvidencePackageError("candidate_id debe ser 16 hexadecimales")
        if not is_sha256(self.candidate_sha256):
            raise InvalidEvidencePackageError("candidate_sha256 debe ser 64 hexadecimales")
        if not _MUNICIPALITY_RE.fullmatch(self.municipality_code):
            raise InvalidEvidencePackageError("el código de municipio no cumple ^[0-9]{5}$")
        if self.stretch.srid != METRIC_SRID:
            raise InvalidEvidencePackageError("el tramo debe estar en EPSG:25830")
        if tuple(self.layers) != PACKAGE_LAYER_KEYS:
            raise InvalidEvidencePackageError("el paquete lleva exactamente las tres capas")
        for key, layer in self.layers.items():
            if isinstance(layer, PackageLayer):
                if layer.source != PACKAGE_LAYER_SOURCE[key]:
                    raise InvalidEvidencePackageError("capa con una fuente que no es la suya")
                if layer.paved != (key == "camino_asfaltado"):
                    raise InvalidEvidencePackageError("capa asfaltada fuera de su clave")
        if [link.on_date for link in self.catastro_wms] != [None, *CATASTRO_WMS_DATES]:
            raise InvalidEvidencePackageError("enlaces de Catastro incompletos o fuera de orden")


@dataclass(frozen=True)
class EvidenceIndexEntry:
    candidate_id: str
    candidate_sha256: str
    score: int | None
    no_priority_reason: str | None  # exactamente uno de los dos
    confidence: float
    length_m: float
    conditions: tuple[CutCondition, ...]

    def __post_init__(self) -> None:
        if (self.score is None) == (self.no_priority_reason is None):
            raise InvalidEvidencePackageError(
                "una entrada del índice lleva puntuación o motivo, no los dos"
            )

    def queue_key(self) -> tuple[int, int, float, str]:
        return review_queue_key(self.score, self.confidence, self.candidate_id)


@dataclass(frozen=True)
class MunicipalEvidencePackages:
    municipality_code: str
    method: CriterionRef
    packages: tuple[EvidencePackage, ...]  # por candidate_id
    index: tuple[EvidenceIndexEntry, ...]  # en orden de cola (review_queue_key)

    def __post_init__(self) -> None:
        ids = [p.candidate_id for p in self.packages]
        if ids != sorted(set(ids)):
            raise InvalidEvidencePackageError("paquetes fuera de orden o repetidos")
        for package in self.packages:
            if package.municipality_code != self.municipality_code:
                raise InvalidEvidencePackageError("un paquete es de otro municipio")
            if package.method != self.method:
                raise InvalidEvidencePackageError("un paquete es de otro método")
        prints = {p.candidate_id: p.candidate_sha256 for p in self.packages}
        if {e.candidate_id: e.candidate_sha256 for e in self.index} != prints or len(
            self.index
        ) != len(self.packages):
            raise InvalidEvidencePackageError("el índice no casa con los paquetes")
        keys = [entry.queue_key() for entry in self.index]
        if keys != sorted(keys):
            raise InvalidEvidencePackageError("el índice no está en orden de cola")


# --- Funciones puras ----------------------------------------------------------------------


def package_window(stretch: MultiLineGeometry) -> BBox:
    """bbox del tramo ± `SURROUNDINGS_M`: la usan el recorte de capas y el WMS de Catastro."""
    minx, miny, maxx, maxy = shape_bbox(stretch)
    return (
        minx - SURROUNDINGS_M,
        miny - SURROUNDINGS_M,
        maxx + SURROUNDINGS_M,
        maxy + SURROUNDINGS_M,
    )


def window_geometry(window: BBox) -> Geometry:
    """El rectángulo de la ventana como superficie (para los ports de recorte)."""
    minx, miny, maxx, maxy = window
    ring = ((minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy), (minx, miny))
    return Geometry(rings=(ring,), srid=METRIC_SRID)


def _catastro_url(bbox: tuple[int, int, int, int], width: int, height: int) -> str:
    minx, miny, maxx, maxy = bbox
    return (
        f"{CATASTRO_WMS_URL}?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=PARCELA&STYLES="
        f"&SRS=EPSG:{METRIC_SRID}&BBOX={minx},{miny},{maxx},{maxy}&WIDTH={width}"
        f"&HEIGHT={height}&FORMAT=image/png&TRANSPARENT=TRUE"
    )


def catastro_wms_links(stretch: MultiLineGeometry) -> tuple[CatastroWmsLink, ...]:
    """Enlaces al GetMap del WMS de Catastro sobre la ventana: el actual y uno por fecha de
    `CATASTRO_WMS_DATES` (`TIME=AAAA-MM-DD`). Solo la ventana, en metros enteros (mínimos
    hacia abajo, máximos hacia arriba): ninguna referencia, polígono ni parcela."""
    minx, miny, maxx, maxy = package_window(stretch)
    bbox = (math.floor(minx), math.floor(miny), math.ceil(maxx), math.ceil(maxy))
    width_m = bbox[2] - bbox[0]
    height_m = bbox[3] - bbox[1]
    long_side = CATASTRO_WMS_LONG_SIDE_PX
    if width_m >= height_m:
        width = long_side
        height = max(1, math.floor(long_side * height_m / width_m + 0.5))
    else:
        height = long_side
        width = max(1, math.floor(long_side * width_m / height_m + 0.5))
    url = _catastro_url(bbox, width, height)
    return (CatastroWmsLink(None, url),) + tuple(
        CatastroWmsLink(day, f"{url}&TIME={day.isoformat()}") for day in CATASTRO_WMS_DATES
    )


def disappearance_no_data(result: DisappearanceResult) -> NoData:
    """El motivo de un resultado sin intervalo, de un mapa cerrado."""
    if isinstance(result, NotObserved):
        return NoData(NO_OBSERVATIONS)
    if isinstance(result, NoChange):
        return NoData(DISAPPEARANCE_NO_DATA[result.kind])
    if isinstance(result, Inconclusive):
        return NoData(DISAPPEARANCE_NO_DATA[result.reason])
    raise InvalidEvidencePackageError("un intervalo no es un resultado sin datos")


def package_priority(priority: NetworkPriority) -> PackagePriority | NoData:
    """La prioridad calculada sin nodos ni trazados, o `NoData` con su motivo."""
    if priority.status != "calculada" or priority.score is None or priority.outcome is None:
        return NoData(priority.reason or "prioridad sin datos")
    return PackagePriority(
        outcome=priority.outcome,
        score=priority.score,
        weights=priority.weights,
        description=describe_priority(priority),
    )


def build_evidence_package(
    candidate: CutCandidate,
    *,
    discrepancies: tuple[PackageDiscrepancy, ...] | NoData,
    layers: Mapping[PackageLayerKey, PackageLayer | NoData],
    images: PublishedComparison | NoData,
    measurement: MeasurementSummary | NoData,
    convergence: PublishedConvergence | NoData,
    strip_parcels: PackageStripParcels | NoData,
    priority: NetworkPriority | NoData,
    disappearance: PublishedDisappearance | NoData,
    connections: tuple[InventoryConnection, ...] | NoData,
) -> EvidencePackage:
    """Compone el paquete de un candidato con cada bloque ya resuelto. Sin E/S."""
    if isinstance(priority, NetworkPriority) and (
        priority.candidate_id != candidate.candidate_id
        or priority.municipality_code != candidate.municipality_code
    ):
        raise InvalidEvidencePackageError("la prioridad es de otro candidato")
    source = candidate.subject.source
    paved = layers["camino_asfaltado"]
    note_proposal = propose_notes(
        stretch=candidate.stretch,
        length_m=_stretch_length_m(candidate.evidence, candidate.stretch),
        conditions=candidate.conditions,
        signals=tuple(
            ProposalSignal(s.signal.identifier, s.signal.condition, s.support_fraction)
            for s in candidate.signals
        ),
        paved=None if isinstance(paved, NoData) else tuple(e.shape for e in paved.elements),
        road_connection=(
            None
            if isinstance(connections, NoData)
            else any(c.kind == "red_ign" for c in connections)
        ),
    )
    return EvidencePackage(
        candidate_id=candidate.candidate_id,
        municipality_code=candidate.municipality_code,
        candidate_sha256=candidate_fingerprint(candidate),
        method=candidate.method,
        stretch=candidate.stretch,
        subject_label=SOURCE_LABEL[source.kind],
        subject_date=source.data_date,
        subject_provenance=package_provenance(source.provenance),
        conditions=candidate.conditions,
        confidence=candidate.confidence,
        evidence=candidate.evidence,
        signals=tuple(
            PackageSignal(
                identifier=s.signal.identifier,
                version=s.signal.version,
                target=s.signal.condition,
                support_fraction=s.support_fraction,
                no_data_fraction=s.no_data_fraction,
                provenance=tuple(package_provenance(p) for p in s.provenance),
            )
            for s in candidate.signals
        ),
        discrepancies=discrepancies,
        layers={key: layers[key] for key in PACKAGE_LAYER_KEYS},
        catastro_wms=catastro_wms_links(candidate.stretch),
        road_parcel_history=NoData(ROAD_PARCEL_HISTORY),
        images=images,
        measurement=measurement,
        convergence=convergence,
        strip_parcels=strip_parcels,
        priority=package_priority(priority) if isinstance(priority, NetworkPriority) else priority,
        disappearance=disappearance,
        connections=connections,
        renovation_sheets=NoData(RENOVATION_SHEETS_PENDING),
        note_proposal=note_proposal,
    )


def _stretch_length_m(evidence: tuple[Measurement, ...], stretch: MultiLineGeometry) -> float:
    for measurement in evidence:
        if measurement.name == "longitud_tramo_m":
            return measurement.value
    total = 0.0
    for line in stretch.lines:
        for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False):
            total += math.hypot(x2 - x1, y2 - y1)
    return round(total, 3)


def _length_m(package: EvidencePackage) -> float:
    return _stretch_length_m(package.evidence, package.stretch)


def build_evidence_index(
    packages: Sequence[EvidencePackage],
    priorities: Mapping[str, NetworkPriority | NoData],
) -> tuple[EvidenceIndexEntry, ...]:
    """Una entrada por paquete, en el orden de la cola (`review_queue_key`, #215)."""
    entries: list[EvidenceIndexEntry] = []
    for package in packages:
        priority = priorities[package.candidate_id]
        if isinstance(priority, NetworkPriority) and priority.status == "calculada":
            score: int | None = priority.score
            reason: str | None = None
        elif isinstance(priority, NetworkPriority):
            score, reason = None, priority.reason or "prioridad sin datos"
        else:
            score, reason = None, priority.reason
        entries.append(
            EvidenceIndexEntry(
                candidate_id=package.candidate_id,
                candidate_sha256=package.candidate_sha256,
                score=score,
                no_priority_reason=reason,
                confidence=package.confidence,
                length_m=_length_m(package),
                conditions=package.conditions,
            )
        )
    return tuple(sorted(entries, key=lambda e: e.queue_key()))


# --- Última barrera: lista blanca del documento serializado -------------------------------


@dataclass(frozen=True)
class _Leaf:
    kinds: frozenset[str]  # "str", "num", "int", "bool", "null"


@dataclass(frozen=True)
class _Obj:
    fields: Mapping[str, "_Schema"]


@dataclass(frozen=True)
class _List:
    item: "_Schema"


@dataclass(frozen=True)
class _Geometry:
    nullable: bool = False


@dataclass(frozen=True)
class _Block:
    """`{"estado": "sin_datos", "motivo": str}` o el objeto con datos."""

    with_data: "_Schema"


_Schema = _Leaf | _Obj | _List | _Geometry | _Block


def _leaf(*kinds: str) -> _Leaf:
    return _Leaf(frozenset(kinds))


_STR = _leaf("str")
_STR_NULL = _leaf("str", "null")
_NUM = _leaf("num", "int")
_INT = _leaf("int")
_INT_NULL = _leaf("int", "null")
_NUM_NULL = _leaf("num", "int", "null")
_BOOL = _leaf("bool")

_PROVENANCE = _Obj(
    {
        "fuente": _STR,
        "url": _STR,
        "fecha_descarga": _STR,
        "licencia": _STR_NULL,
        "redistribucion": _STR,
        "cita": _STR,
        "aviso": _STR,
    }
)
_MEASUREMENT = _Obj({"nombre": _STR, "valor": _NUM, "unidad": _STR})
_IMAGE = _Obj(
    {
        "url": _STR,
        "franja": _STR,
        "periodo": _STR,
        "resolucion_m": _NUM,
        "atribucion": _STR,
        "texto_alternativo": _STR,
        "aviso_fuente": _STR,
    }
)
_WINDOW = _Obj(
    {
        "ancho_px": _INT,
        "alto_px": _INT,
        "trazo_px": _List(_List(_List(_NUM))),
        "imagenes": _List(_IMAGE),
        "omitidas": _List(_Obj({"franja": _STR, "texto": _STR})),
    }
)
_CONVERGENCE_ROW = _Obj(
    {
        "fuente": _STR,
        "rotulo": _STR,
        "tipo_evidencia": _STR,
        "valor": _STR,
        "texto": _STR,
        "anio": _STR_NULL,
        "fecha_consulta": _STR_NULL,
        "enlaces": _List(_STR),
        "atribucion": _List(_STR),
    }
)
_INTERVAL_END = _Obj({"periodo": _STR, "franja": _STR, "atribucion": _STR, "urls": _List(_STR)})
_LEGAL_WIDTH = _Block(
    _Obj({"estado": _STR, "resultado": _STR, "texto": _STR_NULL, "motivo": _STR_NULL})
)
_LAYER_ELEMENT = _Obj(
    {
        "geometria": _Geometry(),
        "papel": _STR,
        "nombre": _STR_NULL,
        "tipo": _STR_NULL,
        "anchura_legal": _LEGAL_WIDTH,
    }
)
_LAYER = _Block(
    _Obj({"estado": _STR, "procedencia": _PROVENANCE, "elementos": _List(_LAYER_ELEMENT)})
)

PACKAGE_KEYS: Final[_Schema] = _Obj(
    {
        "esquema": _STR,
        "aviso": _STR,
        "municipio": _STR,
        "candidate_id": _STR,
        "candidate_sha256": _STR,
        "metodo": _STR,
        "tramo": _Obj(
            {
                "geometria": _Geometry(),
                "fuente": _STR,
                "fecha_dato": _STR_NULL,
                "procedencia": _PROVENANCE,
            }
        ),
        "condiciones": _List(_STR),
        "confianza": _NUM,
        "evidencia": _List(_MEASUREMENT),
        "senales": _List(
            _Obj(
                {
                    "senal": _STR,
                    "version": _INT,
                    "apoya": _STR,
                    "fraccion_apoyo": _NUM,
                    "fraccion_sin_dato": _NUM,
                    "procedencia": _List(_PROVENANCE),
                }
            )
        ),
        "discrepancias": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "registros": _List(
                        _Obj(
                            {
                                "tipo": _STR,
                                "descripcion": _STR,
                                "confianza": _NUM,
                                "evidencia": _List(_MEASUREMENT),
                                "contraparte": _Obj({"fuente": _STR, "fecha_dato": _STR_NULL}),
                                "zona": _Geometry(nullable=True),
                                "zona_omitida": _STR_NULL,
                            }
                        )
                    ),
                }
            )
        ),
        "capas": _Obj({key: _LAYER for key in PACKAGE_LAYER_KEYS}),
        "parcelas_camino": _Obj(
            {
                "wms": _List(_Obj({"fecha": _STR_NULL, "url": _STR})),
                "cita": _STR,
                "aviso": _STR,
                "historia": _Block(_Obj({"estado": _STR})),
            }
        ),
        "imagenes": _Block(_Obj({"estado": _STR, "ventanas": _List(_WINDOW)})),
        "medicion": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "fecha": _STR,
                    "conjunto": _STR,
                    "metodo": _STR,
                    "casos_en_ambito": _INT,
                    "casos_evaluables": _INT,
                    "casos_senalados": _INT,
                    "candidatos_evaluables": _INT,
                    "candidatos_que_casan": _INT,
                    "cobertura": _STR,
                    "precision_cota_inferior": _STR,
                    "texto": _List(_STR),
                }
            )
        ),
        "convergencia": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "titulo": _STR,
                    "filas": _List(_CONVERGENCE_ROW),
                    "imagenes": _STR_NULL,
                    "aviso": _STR,
                    "metodo": _STR,
                    "criterio": _STR,
                }
            )
        ),
        "parcelas_franja": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "titulo": _STR,
                    "coincidencia": _STR,
                    "piezas": _List(
                        _Obj(
                            {
                                "via": _STR,
                                "codigo_via": _STR,
                                "coincidencia": _STR,
                                "catastro": _Obj(
                                    {
                                        "valor": _STR,
                                        "confianza": _STR_NULL,
                                        "fraccion_nucleo": _NUM_NULL,
                                        "motivo": _STR_NULL,
                                    }
                                ),
                                "sigpac": _Obj(
                                    {
                                        "valor": _STR,
                                        "confianza": _STR_NULL,
                                        "fraccion_agricola": _NUM_NULL,
                                        "motivo": _STR_NULL,
                                    }
                                ),
                            }
                        )
                    ),
                    "metodo": _STR,
                    "metodo_catastro": _STR_NULL,
                    "metodo_sigpac": _STR_NULL,
                    "procedencia_catastro": _List(_PROVENANCE),
                    "procedencia_sigpac": _List(_PROVENANCE),
                    "aviso": _STR,
                }
            )
        ),
        "prioridad": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "resultado": _STR,
                    "puntuacion": _INT,
                    "pesos": _List(_Obj({"clave": _STR, "peso": _INT, "veces": _INT})),
                    "descripcion": _STR,
                }
            )
        ),
        "desaparicion": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "politica": _STR,
                    "desde_ano": _INT,
                    "hasta_ano": _INT,
                    "texto": _STR,
                    "visible": _INTERVAL_END,
                    "no_visible": _INTERVAL_END,
                }
            )
        ),
        "conexiones": _Block(
            _Obj(
                {
                    "estado": _STR,
                    "elementos": _List(_Obj({"tipo": _STR, "descripcion": _STR})),
                }
            )
        ),
        "hojas_renovacion": _Block(_Obj({"estado": _STR})),
        # #840, ADR 0158: opcional; fuera de la huella del candidato.
        NOTE_PROPOSAL_KEY: _Obj(
            {"metodo": _STR, "aprobado": _STR, "rechazado": _STR, "dudoso": _STR}
        ),
    }
)
"""Árbol de lista blanca de `paquete@2`. `historia` y `hojas_renovacion` solo admiten
«sin datos» en esta versión (su objeto con datos no tiene más clave que `estado`).
`nota_propuesta` es opcional (paquetes antiguos sin ella siguen valiendo, ADR 0158)."""

INDEX_KEYS: Final[_Schema] = _Obj(
    {
        "esquema": _STR,
        "aviso": _STR,
        "municipio": _STR,
        "metodo": _STR,
        "orden": _STR,
        "candidatos": _List(
            _Obj(
                {
                    "candidate_id": _STR,
                    "candidate_sha256": _STR,
                    "fichero": _STR,
                    "puntuacion": _INT_NULL,
                    "sin_prioridad": _STR_NULL,
                    "confianza": _NUM,
                    "longitud_m": _NUM,
                    "condiciones": _List(_STR),
                    "centro": _List(_NUM),  # #760, ADR 0134 §2: marcador [lon, lat], opcional
                }
            )
        ),
    }
)
"""Árbol de lista blanca de `indice_paquetes@1`."""

_GEOMETRY_TYPES = frozenset({"Point", "LineString", "MultiLineString", "Polygon", "MultiPolygon"})
_ESTADOS = frozenset({"con_datos", "sin_datos"})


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
    if banned_words_in(text):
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


_GEOMETRY_DEPTH = {"Point": 0, "LineString": 1, "MultiLineString": 2, "Polygon": 2}


def _geometry_problems(value: object, path: str, nullable: bool) -> list[str]:
    if value is None:
        return [] if nullable else [f"{path}: falta la geometría"]
    if not isinstance(value, dict):
        return [f"{path}: la geometría debe ser un objeto"]
    extra = sorted(set(value) - {"type", "coordinates"})
    if extra:
        return [f"{path}.{key}: clave fuera de la lista blanca" for key in extra]
    kind = value.get("type")
    if not isinstance(kind, str) or kind not in _GEOMETRY_TYPES:
        return [f"{path}.type: tipo de geometría no admitido"]
    depth = _GEOMETRY_DEPTH.get(kind, 3)
    if not _coordinates_ok(value.get("coordinates"), depth):
        return [f"{path}.coordinates: coordenadas no válidas"]
    return []


def _problems(value: object, schema: _Schema, path: str) -> list[str]:
    if isinstance(schema, _Leaf):
        kind = _kind(value)
        if kind == "int" and "num" in schema.kinds:
            kind = "num"
        if kind not in schema.kinds:
            return [f"{path}: tipo no admitido"]
        return _text_problems(value, path) if isinstance(value, str) else []
    if isinstance(schema, _Geometry):
        return _geometry_problems(value, path, schema.nullable)
    if isinstance(schema, _List):
        if not isinstance(value, list):
            return [f"{path}: debe ser una lista"]
        found: list[str] = []
        for position, item in enumerate(value):
            found += _problems(item, schema.item, f"{path}[{position}]")
        return found
    if isinstance(schema, _Block):
        if not isinstance(value, dict):
            return [f"{path}: debe ser un objeto"]
        estado = value.get("estado")
        if estado not in _ESTADOS:
            return [f"{path}.estado: debe ser con_datos o sin_datos"]
        if estado == "sin_datos":
            extra = sorted(set(value) - {"estado", "motivo"})
            found = [f"{path}.{key}: clave fuera de la lista blanca" for key in extra]
            motivo = value.get("motivo")
            if not isinstance(motivo, str) or not motivo.strip():
                return [*found, f"{path}.motivo: un bloque sin datos necesita su motivo"]
            return found + _text_problems(motivo, f"{path}.motivo")
        return _problems(value, schema.with_data, path)
    if not isinstance(value, dict):
        return [f"{path}: debe ser un objeto"]
    found = []
    for key in sorted(value, key=str):
        where = f"{path}.{key}" if path else str(key)
        if not isinstance(key, str) or key not in schema.fields:
            found.append(f"{where}: clave fuera de la lista blanca")
            continue
        found += _problems(value[key], schema.fields[key], where)
    return found


def package_document_problems(
    document: Mapping[str, object], kind: Literal["paquete", "indice"]
) -> tuple[str, ...]:
    """Problemas del documento ya serializado (dict de JSON) frente a la lista blanca de
    `paquete@2` o `indice_paquetes@1`, y en todas sus cadenas: forma de referencia catastral,
    localizador de parcela, DNI/NIE/NIF y palabras vetadas. Cada problema es
    `"<ruta.de.claves>: <motivo>"`, sin repetir nunca el valor. Vacío = el documento vale."""
    schema = PACKAGE_KEYS if kind == "paquete" else INDEX_KEYS
    expected = EVIDENCE_PACKAGE_SCHEMA if kind == "paquete" else EVIDENCE_INDEX_SCHEMA
    found = _problems(dict(document), schema, "")
    if document.get("esquema") != expected:
        found.append("esquema: no es el esquema esperado")
    entries = document.get("candidatos") if kind == "indice" else None
    if isinstance(entries, list):
        for position, entry in enumerate(entries):
            if isinstance(entry, dict) and "centro" in entry:
                found += marker_problems(entry["centro"], f"candidatos[{position}].centro")
    return tuple(found)


DEPLOYMENT_MAX_FILE_BYTES: Final = 25 * 1024 * 1024
"""Tope de un fichero de activos de Workers Free (25 MiB; ADR 0078, historia #436)."""

DEPLOYMENT_MAX_FILES: Final = 20_000
"""Tope de ficheros por versión de Workers Free (ADR 0078, historia #436)."""

INDEX_FILE_NAME: Final = "indice.json"


def index_package_problems(
    index: Mapping[str, object], packages: Mapping[str, Mapping[str, object] | None]
) -> tuple[str, ...]:
    """Casa el índice de un municipio con sus paquetes (historia #436, ADR 0078 §6).

    `packages` trae, por nombre de fichero, el documento ya leído de cada fichero del
    directorio salvo `indice.json` (`None` si no era un JSON legible). Comprueba que cada
    `fichero` del índice existe, que no sobra ninguno y que `candidate_id`, `municipio` y
    `candidate_sha256` casan con los del paquete. Cada problema es `"<fichero>: <ruta>:
    <motivo>"`, sin repetir ningún valor. Vacío = casan."""
    problems: list[str] = []
    entries = index.get("candidatos")
    if not isinstance(entries, list):
        return (f"{INDEX_FILE_NAME}: candidatos: debe ser una lista",)
    listed: set[str] = set()
    for position, entry in enumerate(entries):
        where = f"{INDEX_FILE_NAME}: candidatos[{position}]"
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
        if entry.get("candidate_id") != document.get("candidate_id"):
            problems.append(f"{name}: candidate_id: no casa con el del índice")
        if name != f"{entry.get('candidate_id')}.json":
            problems.append(f"{where}.fichero: no corresponde a su candidate_id")
        if index.get("municipio") != document.get("municipio"):
            problems.append(f"{name}: municipio: no casa con el del índice")
        if entry.get("candidate_sha256") != document.get("candidate_sha256"):
            problems.append(f"{name}: candidate_sha256: no casa con el del índice")
    problems += [f"{name}: sobra: no está en el índice" for name in sorted(set(packages) - listed)]
    return tuple(problems)


def deployment_limit_problems(sizes: Mapping[str, int]) -> tuple[str, ...]:
    """Límites de Workers Free sobre `{ruta: bytes}` del directorio de despliegue (CA5)."""
    problems = [
        f"{path}: pesa {size} bytes, por encima de {DEPLOYMENT_MAX_FILE_BYTES}"
        for path, size in sorted(sizes.items())
        if size > DEPLOYMENT_MAX_FILE_BYTES
    ]
    if len(sizes) > DEPLOYMENT_MAX_FILES:
        problems.append(
            f"el despliegue tiene {len(sizes)} ficheros, por encima de {DEPLOYMENT_MAX_FILES}"
        )
    return tuple(problems)
