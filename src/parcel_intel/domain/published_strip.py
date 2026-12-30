"""Indicios de franja aprobados, listos para publicar: capa `franjas` — historia #538 (ADR
0104; aplica los ADR 0041, 0044, 0048, 0071, 0083 y 0090).

Una feature por **pieza** de vía pecuaria del municipio con al menos una señal publicable
`aprobada` y vigente (#534). La geometría es la de la pieza (la misma que publica
`vias_pecuarias`), porque las señales miden la pieza entera: la ficha lo avisa. Por señal
salen la confianza en palabras, la evidencia como porcentaje de la franja, la cita y la
atribución de su fuente y la modalidad de revisión. Nada de recintos ni de parcelas
(geometría, número, usos o referencias), ni anchuras en metros, ni datos de personas.

El id público sale solo de datos públicos (`franja_publica@1|<ine>|<pieza>`). Los textos
salen de constantes aprobadas (`published_strip_texts`) y cada entidad los revalida. Con la
puerta de SIGPAC cerrada, nada de lo que se escribe nombra esa fuente. Solo stdlib; los
motivos de error son fijos y no repiten valores.
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import get_args

from parcel_intel.domain.geometry import Geometry, TrailShape
from parcel_intel.domain.livestock_trail_route import route_id
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import (
    CATASTRO_ATTRIBUTION,
    HIGH_CONFIDENCE_MIN,
    MEDIUM_CONFIDENCE_MIN,
    WARNING,
    banned_words_in,
)
from parcel_intel.domain.published_candidate import REVIEW_MODE_TEXTS
from parcel_intel.domain.published_strip_texts import (
    BELOW_ONE_PERCENT,
    PERCENT_TEMPLATE,
    SIGPAC_ATTRIBUTION,
    SIGPAC_EVIDENCE_TEMPLATE,
    STRIP_INDICIO_TEXT_VALIDATION,
    STRIP_LABEL,
    STRIP_MEASURE_WARNING,
    STRIP_TEXT,
    WIDTH_EVIDENCE_TEMPLATE,
    compute_strip_indicio_text_hash,
    strip_indicio_text_fingerprint,
    strip_indicio_texts_approved,
)
from parcel_intel.domain.review_resolution import ReviewMode
from parcel_intel.domain.strip_occupation import (
    HIGH_CONFIDENCE_FRACTION,
    MEDIUM_CONFIDENCE_FRACTION,
    MIN_PIECE_AREA_M2,
    OCCUPATION_THRESHOLD,
)
from parcel_intel.domain.strip_parcel_sources import (
    PUBLIC_CATASTRO_CITATION,
    Confidence,
    PublicStripParcelSection,
    StripSectionNotPublishableError,
    StripSignalName,
    public_strip_parcel_section_for_piece,
)
from parcel_intel.domain.strip_review import ReviewedStripIndicio
from parcel_intel.domain.strip_signals import STRIP_SIGNALS, StripSignalSpec
from parcel_intel.domain.strip_withdrawal_cut import StripCutNotes
from parcel_intel.domain.trail import Trail
from parcel_intel.domain.width_signal import (
    MAX_CONFIDENCE,
    MIN_OFFICIAL_WIDTH_M,
    MIN_PIECE_LENGTH_M,
    NARROWING_RATIO_THRESHOLD,
)

__all__ = [
    "BELOW_ONE_PERCENT",
    "SIGPAC_ATTRIBUTION",
    "SIGPAC_EVIDENCE_TEMPLATE",
    "STRIP_INDICIO_TEXT_VALIDATION",
    "STRIP_LABEL",
    "STRIP_MEASURE_WARNING",
    "STRIP_TEXT",
    "WIDTH_EVIDENCE_TEMPLATE",
    "compute_strip_indicio_text_hash",
    "strip_indicio_text_fingerprint",
    "strip_indicio_texts_approved",
]

STRIP_LAYER_ID = "franjas"
STRIP_FORMAT = "franjas@1"
STRIP_METHOD = "publicacion_franja@1"
STRIP_PUBLIC_ID_SEED = "franja_publica@1"
STRIP_LAYER_SOURCE = "Paso Común, tramos de franja revisados por una persona"
STRIP_LAYER_LICENSE = "CC BY 4.0"

INTERNAL_SOURCE_WORDS = ("sigpac", "fega", "recinto")
"""Lo que no puede aparecer en nada de lo escrito mientras la puerta de SIGPAC esté cerrada."""

_CONFIDENCES = get_args(Confidence)
_CITATION_RE = re.compile(r"Dirección General del Catastro, [0-9]{2}/[0-9]{2}/[0-9]{4}")
_PERCENT_RE = r"(menos del 1 %|[1-9][0-9]? %|100 %)"

STRIP_THRESHOLDS: Mapping[StripSignalName, tuple[tuple[str, float], ...]] = {
    "estrechamiento_via_pecuaria": (
        ("razon_indicio", NARROWING_RATIO_THRESHOLD),
        ("anchura_oficial_minima_m", MIN_OFFICIAL_WIDTH_M),
        ("longitud_minima_m", MIN_PIECE_LENGTH_M),
        ("confianza_maxima", MAX_CONFIDENCE),
        ("banda_media_desde", MEDIUM_CONFIDENCE_MIN),
        ("banda_alta_desde", HIGH_CONFIDENCE_MIN),
    ),
    "ocupacion_franja_sigpac": (
        ("indicio", OCCUPATION_THRESHOLD),
        ("confianza_media", MEDIUM_CONFIDENCE_FRACTION),
        ("confianza_alta", HIGH_CONFIDENCE_FRACTION),
        ("area_minima_m2", MIN_PIECE_AREA_M2),
    ),
}
"""Umbrales de cada señal tal como los usa su detector: valores iniciales NO validados."""


class StripPublicationError(ValueError):
    """Un indicio de franja no se puede publicar. El motivo es fijo y no repite valores."""


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def sigpac_gate_open() -> bool:
    return STRIP_SIGNALS["ocupacion_franja_sigpac"].gate_open


def text_problem(text: str, *, internal_sources_closed: bool) -> str | None:
    """Motivo fijo si `text` no se puede publicar; `None` si vale."""
    folded = _fold(text)
    if banned_words_in(text) or any(_fold(term) in folded for term in OWNERSHIP_TERMS):
        return "texto con una palabra vetada"
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        return "texto con algo con forma de referencia o localizador de parcela"
    if internal_sources_closed and any(word in folded for word in INTERNAL_SOURCE_WORDS):
        return "texto que nombra una fuente que no se publica"
    return None


def _check_text(where: str, *texts: str | None) -> None:
    joined = " ".join(text for text in texts if text is not None)
    problem = text_problem(joined, internal_sources_closed=not sigpac_gate_open())
    if problem is not None:
        raise StripPublicationError(f"{where}: {problem}")


def strip_public_id(municipality_code: str, piece_id: str) -> str:
    """16 hexadecimales del sha256 de `franja_publica@1|<ine>|<pieza>`: solo datos públicos."""
    seed = f"{STRIP_PUBLIC_ID_SEED}|{municipality_code}|{piece_id}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def format_percentage(fraction: float) -> str:
    """`fraction × 100` redondeado half-up a entero con « %»; «menos del 1 %» si sale 0."""
    if not 0.0 <= fraction <= 1.0:
        raise StripPublicationError("fracción fuera de [0, 1]")
    value = (Decimal(str(fraction)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if value == 0:
        return BELOW_ONE_PERCENT
    return PERCENT_TEMPLATE.format(n=int(value))


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def catastro_citation(provenance: Sequence[Provenance]) -> str:
    """«Dirección General del Catastro, dd/mm/aaaa» con la fecha de descarga más antigua."""
    if not provenance:
        raise StripPublicationError("indicio de Catastro sin procedencia de Catastro")
    oldest = min(p.retrieved_at for p in provenance)
    return PUBLIC_CATASTRO_CITATION.format(fecha=_format_date(oldest))


def _evidence_re(template: str) -> re.Pattern[str]:
    if "{porcentaje}" not in template:
        return re.compile(re.escape(template))  # texto fijo, sin porcentaje (#446)
    before, after = template.split("{porcentaje}")
    return re.compile(re.escape(before) + _PERCENT_RE + re.escape(after))


@dataclass(frozen=True)
class PublishedStripSignal:
    """Lo que se publica de una señal aprobada sobre una pieza."""

    signal: StripSignalName
    confidence: Confidence
    evidence: str
    citation: str | None  # Catastro: «Dirección General del Catastro, dd/mm/aaaa»
    attribution: str
    review_mode: ReviewMode

    def __post_init__(self) -> None:
        spec = STRIP_SIGNALS.get(self.signal)
        if spec is None or not spec.publishable or spec.evidence_template is None:
            raise StripPublicationError("señal sin puerta de publicación abierta")
        if self.confidence not in _CONFIDENCES:
            raise StripPublicationError("confianza fuera de las tres bandas")
        if not _evidence_re(spec.evidence_template).fullmatch(self.evidence):
            raise StripPublicationError("evidencia que no es el texto aprobado")
        if spec.citation == "catastro":
            if self.citation is None or not _CITATION_RE.fullmatch(self.citation):
                raise StripPublicationError(
                    "cita sin la forma «Dirección General del Catastro, dd/mm/aaaa»"
                )
            if self.attribution != CATASTRO_ATTRIBUTION:
                raise StripPublicationError("atribución que no es la de Catastro")
        else:
            if self.citation is not None or self.attribution != SIGPAC_ATTRIBUTION:
                raise StripPublicationError("cita o atribución que no son las aprobadas")
        if self.review_mode not in REVIEW_MODE_TEXTS:
            raise StripPublicationError("modalidad de revisión no válida")
        _check_text("señal", self.evidence, self.citation, self.attribution)


@dataclass(frozen=True)
class PublishedStripCard:
    """Ficha común de toda feature de la capa."""

    label: str = STRIP_LABEL
    text: str = STRIP_TEXT
    warning: str = WARNING
    measure_warning: str = STRIP_MEASURE_WARNING

    def __post_init__(self) -> None:
        if (self.label, self.text, self.warning, self.measure_warning) != (
            STRIP_LABEL,
            STRIP_TEXT,
            WARNING,
            STRIP_MEASURE_WARNING,
        ):
            raise StripPublicationError("ficha con un texto que no es el aprobado")
        _check_text("ficha", self.label, self.text, self.warning, self.measure_warning)


@dataclass(frozen=True)
class PublishedStrip:
    """Una pieza con al menos una señal aprobada y vigente."""

    municipality_code: str
    piece_id: str  # id de la pieza en la capa de vías pecuarias (no se publica como id)
    via: str  # `vp-<CD_VP>` con «,» → «-»
    name: str
    trail_type: str
    card: PublishedStripCard
    signals: tuple[PublishedStripSignal, ...]  # >= 1, por señal, sin repetir
    geometry: TrailShape  # la pieza, EPSG:25830
    parcel_section: PublicStripParcelSection | None = None  # #446: solo con parcela_en_franja

    def __post_init__(self) -> None:
        names = [signal.signal for signal in self.signals]
        if not names or names != sorted(set(names)):
            raise StripPublicationError("señales vacías, repetidas o desordenadas")
        if (self.parcel_section is not None) != ("parcela_en_franja" in names):
            raise StripPublicationError(
                "sección de parcelas en la franja solo con parcela_en_franja aprobada"
            )
        if not isinstance(self.geometry, Geometry) or not any(self.geometry.rings):
            raise StripPublicationError("la pieza no es una superficie con geometría")
        if not self.via.startswith("vp-"):
            raise StripPublicationError("vía sin la forma vp-<CD_VP>")
        _check_text("pieza", self.name, self.trail_type, self.via)

    @property
    def public_id(self) -> str:
        return strip_public_id(self.municipality_code, self.piece_id)


@dataclass(frozen=True)
class StripSignalNotes:
    """Procedencia de una señal publicada: método, umbrales y fuentes de su fichero."""

    signal: StripSignalName
    method: str
    thresholds: tuple[tuple[str, float], ...]
    provenance: tuple[Provenance, ...]  # Catastro: de uso interno (se cita, no se reproduce)


@dataclass(frozen=True)
class StripLayerPublication:
    municipality_code: str
    municipality_name: str
    items: tuple[PublishedStrip, ...]  # >= 1, por pieza
    geometry_provenance: Provenance  # la de la capa de vías pecuarias (IDEM), publicable
    signal_notes: tuple[StripSignalNotes, ...]  # una por señal publicada, por nombre
    method: str = STRIP_METHOD
    cut_notes: StripCutNotes | None = None  # #772: recuentos del recorte; None sin recorte

    def __post_init__(self) -> None:
        if not self.items:
            raise StripPublicationError("capa sin indicios aprobados")
        ids = [item.piece_id for item in self.items]
        if ids != sorted(set(ids)):
            raise StripPublicationError("piezas repetidas o desordenadas")
        if any(item.municipality_code != self.municipality_code for item in self.items):
            raise StripPublicationError("pieza de otro municipio")
        if self.geometry_provenance.redistribution is not Redistribution.PUBLIC:
            raise StripPublicationError("la geometría de las piezas no es publicable")
        used = sorted({s.signal for item in self.items for s in item.signals})
        if [note.signal for note in self.signal_notes] != used:
            raise StripPublicationError("procedencia de señales que no casa con las publicadas")
        _check_text("municipio", self.municipality_name)

    def review_counts(self) -> dict[str, int]:
        modes = [s.review_mode for item in self.items for s in item.signals]
        return {
            "revision_simple": modes.count("simple"),
            "doble_revision": modes.count("doble"),
            "revision_desempate": modes.count("desempate"),
        }


def _published_signal(
    item: ReviewedStripIndicio, spec: StripSignalSpec, provenance: Sequence[Provenance]
) -> PublishedStripSignal:
    if item.mode is None or spec.evidence_template is None:
        raise StripPublicationError(f"{item.indicio.key}: aprobado sin modalidad o sin texto")
    if "{porcentaje}" in spec.evidence_template:
        evidence = spec.evidence_template.format(
            porcentaje=format_percentage(item.indicio.fraction)
        )
    else:
        evidence = spec.evidence_template
    if spec.citation == "catastro":
        citation: str | None = catastro_citation(provenance)
        attribution = CATASTRO_ATTRIBUTION
    else:
        citation, attribution = None, SIGPAC_ATTRIBUTION
    return PublishedStripSignal(
        signal=item.indicio.signal,
        confidence=item.indicio.confidence,
        evidence=evidence,
        citation=citation,
        attribution=attribution,
        review_mode=item.mode,
    )


def build_strip_layer(
    municipality_code: str,
    municipality_name: str,
    approved: Sequence[ReviewedStripIndicio],
    trails: Mapping[str, Trail],
    geometry_provenance: Provenance,
    signal_provenance: Mapping[StripSignalName, tuple[Provenance, ...]],
    specs: Mapping[StripSignalName, StripSignalSpec] = STRIP_SIGNALS,
    geometries: Mapping[str, Geometry | None] | None = None,
    cut_notes: StripCutNotes | None = None,
) -> StripLayerPublication | None:
    """Capa del municipio con los indicios `approved` (todos `approved` y de una señal
    publicable); `None` si no hay ninguno. La geometría y el nombre salen de la pieza de la
    capa de vías pecuarias (`trails`, por id de pieza).

    `geometries` (#772, ADR 0136): la geometría ya recortada de cada pieza por id de pieza;
    `None` como valor, o sea sin resto, salta la pieza, y una pieza que no está en el mapa sale
    entera. Si no queda ninguna pieza, devuelve `None`."""
    if not approved:
        return None
    by_piece: dict[str, list[PublishedStripSignal]] = {}
    for item in approved:
        spec = specs[item.indicio.signal]
        if item.status != "approved" or not spec.publishable:
            raise StripPublicationError(f"{item.indicio.key}: no es un indicio publicable")
        provenance = signal_provenance.get(spec.signal, ())
        by_piece.setdefault(item.indicio.piece_id, []).append(
            _published_signal(item, spec, provenance)
        )
    items: list[PublishedStrip] = []
    for piece_id in sorted(by_piece):
        trail = trails.get(piece_id)
        indicio = next(i.indicio for i in approved if i.indicio.piece_id == piece_id)
        if trail is None:
            raise StripPublicationError("pieza aprobada que no está en la capa de vías pecuarias")
        shape = trail.geometry
        if geometries is not None and piece_id in geometries:
            cut = geometries[piece_id]
            if cut is None:
                continue
            shape = cut
        section: PublicStripParcelSection | None = None
        if any(s.signal == "parcela_en_franja" for s in by_piece[piece_id]):
            try:
                section = public_strip_parcel_section_for_piece(
                    signal_provenance.get("parcela_en_franja", ())
                )
            except StripSectionNotPublishableError as error:
                raise StripPublicationError(f"sección de parcelas: {error.reason}") from error
        items.append(
            PublishedStrip(
                municipality_code=municipality_code,
                piece_id=piece_id,
                via=route_id(indicio.trail_code),
                name=indicio.name,
                trail_type=indicio.trail_type,
                card=PublishedStripCard(),
                signals=tuple(sorted(by_piece[piece_id], key=lambda s: s.signal)),
                geometry=shape,
                parcel_section=section,
            )
        )
    if not items:
        return None
    used = sorted({s.signal for item in items for s in item.signals})
    notes = tuple(
        StripSignalNotes(
            signal=signal,
            method=specs[signal].method,
            thresholds=STRIP_THRESHOLDS.get(signal, ()),
            provenance=signal_provenance.get(signal, ()),
        )
        for signal in used
    )
    return StripLayerPublication(
        municipality_code=municipality_code,
        municipality_name=municipality_name,
        items=tuple(items),
        geometry_provenance=geometry_provenance,
        signal_notes=notes,
        cut_notes=cut_notes,
    )
