"""Texto de nota propuesto para la ficha de un tramo a verificar (historia #840, ADR 0158).

`propose_notes` calcula, al generar el paquete de evidencia, un texto por decisión (aprobado,
rechazado, dudoso) con **plantillas fijas** y huecos numéricos. Es una función pura: sin LLM, sin
fechas, sin azar y sin ningún texto libre leído (ni nombres de vía ni descripciones), así que el
mismo candidato con la misma evidencia da el mismo texto byte a byte y nunca pasa de 500
caracteres.

El texto es una **ayuda de redacción interna** del backoffice: no decide ni descarta nada, no se
publica y el revisor lo edita antes de confirmar. Usa el vocabulario de indicio a verificar:
nunca afirma un veredicto, ni un cierre o corte como hecho.

No importa `evidence_package` (que lo importa a él): recibe datos ya resueltos. Solo stdlib.
"""

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from parcel_intel.domain.cut_candidate import CONDITION_ORDER, CutCondition, SignalTarget
from parcel_intel.domain.discrepancy_criterion import METRIC_SRID
from parcel_intel.domain.geometry import MultiLineGeometry, TrailShape
from parcel_intel.domain.line_similarity import overlap_fraction
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in

NOTE_PROPOSAL_METHOD: Final = "nota_propuesta@1"
NOTE_PROPOSAL_KEY: Final = "nota_propuesta"
MAX_PROPOSED_NOTE: Final = 500
"""= `MAX_NOTA` del Worker y del front (`decision.js`, `src/decisiones.js`)."""

# --- Valores iniciales a revisar con el fundador (lección de ADR 0010) --------------------
# Cifras de redacción interna: eligen qué frase se propone, no deciden ni descartan nada.
PAVED_TOLERANCE_M: Final = 10.0
"""⚑ Distancia máxima del tramo a una vía asfaltada de la red del IGN (capa `camino_asfaltado`)."""
PAVED_MIN_FRACTION: Final = 0.5
"""⚑ Fracción mínima del tramo a <= `PAVED_TOLERANCE_M` para proponer «Va por carretera»."""
PAVED_STEP_M: Final = 1.0
"""= `candidate_evaluation.SAMPLE_STEP_M` (piezas de 1 m, punto medio, ADR 0038)."""
CROSSING_MAX_M: Final = 60.0
"""⚑ Longitud máxima (inclusive) de un tramo «corto» para «Cruce o glorieta»."""
SHORT_STRETCH_M: Final = 40.0
"""⚑ Por debajo (estricto), «Artefacto de geometría». El mínimo de candidato es 25 m
(`cut_method.MIN_LENGTH_M`)."""

RejectRule = Literal["va_por_carretera", "cruce_o_glorieta", "artefacto_geometria"]
REJECT_RULES: Final[tuple[RejectRule, ...]] = (
    "va_por_carretera",
    "cruce_o_glorieta",
    "artefacto_geometria",
)
"""Reglas del rechazo en orden de prioridad: la primera que aplica fija el texto."""

REJECT_LABELS: Final[Mapping[RejectRule, str]] = {
    "va_por_carretera": "Va por carretera",
    "cruce_o_glorieta": "Cruce o glorieta",
    "artefacto_geometria": "Artefacto de geometría",
}
"""Copia de `TEXTOS_NAVEGACION.motivos_rapidos` (#848) del front; un test las cruza."""

# --- Plantillas fijas ------------------------------------------------------------------------
TEMPLATES: Final[Mapping[str, str]] = {
    "va_por_carretera": (
        "Va por carretera: el {p} % del tramo ({m} m de {L} m) discurre a 10 m o menos de una "
        "vía asfaltada de la red de transporte del IGN."
    ),
    "cruce_o_glorieta": (
        "Cruce o glorieta: tramo corto ({L} m) en contacto con la red de transporte del IGN."
    ),
    "artefacto_geometria": (
        "Artefacto de geometría: tramo de solo {L} m, cerca de la longitud mínima de un "
        "candidato (25 m)."
    ),
    "rechazo_generico": (
        "No se mantiene como indicio a verificar tras revisar la evidencia del paquete "
        "(tramo de {L} m)."
    ),
    "aprobado": "Se mantiene como indicio a verificar (tramo de {L} m): {condiciones}.{senales}",
    "aprobado_senal": " {rotulo}: {p} % del tramo.",
    "aprobado_corroboracion": " Corrobora que el trazado existía: {rotulo}.",
    "dudoso": "Dudoso: la evidencia del paquete no basta para decidir (tramo de {L} m).",
}

CONDITION_PHRASES: Final[Mapping[CutCondition, str]] = {
    "no_se_distingue": "el camino que registra hoy el IGN no sigue la vía",
    "dentro_de_cierre": "según Catastro, el trozo cae dentro de parcelas que no son camino",
}
"""Copia de `FRASES_CONDICION` de `paquete.js`; un test las cruza."""

SIGNAL_LABELS: Final[Mapping[str, str]] = {
    "parcela_no_camino": "El tramo cruza parcelas de Catastro que no son de camino",
    "limite_poligono_catastral": "Un límite de polígono catastral sigue el tramo",
    "ocupacion_franja_sigpac": "Recintos agrícolas de SIGPAC sobre la franja",
}
"""Copia de `ROTULOS_SENAL` de `config.js`; un test las cruza. Señal sin rótulo: se omite."""


class InvalidNoteProposalError(ValueError):
    """Un texto propuesto no cumple sus invariantes: fallo de plantilla. Sin valores."""


@dataclass(frozen=True)
class ProposalSignal:
    identifier: str
    target: SignalTarget
    support_fraction: float


def _text_problem(text: str) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return "vacío"
    if len(text) > MAX_PROPOSED_NOTE:
        return "pasa de 500 caracteres"
    if CADASTRAL_REFERENCE_RE.search(text) is not None:
        return "tiene la forma de una referencia catastral"
    if PARCEL_LOCATOR_RE.search(text) is not None:
        return "lleva un localizador de parcela"
    if banned_words_in(text):
        return "lleva una palabra vetada"
    return None


@dataclass(frozen=True)
class NoteProposal:
    approved: str
    rejected: str
    doubtful: str
    reject_rule: RejectRule | None  # trazabilidad y tests; no se serializa

    def __post_init__(self) -> None:
        for name, text in (
            ("aprobado", self.approved),
            ("rechazado", self.rejected),
            ("dudoso", self.doubtful),
        ):
            problem = _text_problem(text)
            if problem is not None:
                raise InvalidNoteProposalError(f"nota propuesta {name}: {problem}")
        if self.reject_rule is not None and self.reject_rule not in REJECT_RULES:
            raise InvalidNoteProposalError("nota propuesta: regla de rechazo desconocida")


def _metres(value: float) -> int:
    """Metros enteros con `round` de Python (mitad al par)."""
    return round(value)


def _percent(fraction: float) -> int:
    return round(fraction * 100)


def _paved_lines(paved: tuple[TrailShape, ...]) -> MultiLineGeometry | None:
    lines = tuple(
        line
        for shape in paved
        if isinstance(shape, MultiLineGeometry) and shape.srid == METRIC_SRID
        for line in shape.lines
    )
    return MultiLineGeometry(lines=lines, srid=METRIC_SRID) if lines else None


def paved_fraction(stretch: MultiLineGeometry, paved: tuple[TrailShape, ...]) -> float:
    """Fracción del tramo a <= `PAVED_TOLERANCE_M` de las líneas asfaltadas (EPSG:25830)."""
    lines = _paved_lines(paved)
    if lines is None:
        return 0.0
    return overlap_fraction(stretch, lines, PAVED_TOLERANCE_M, PAVED_STEP_M)


def _rejected(
    stretch: MultiLineGeometry,
    length_m: float,
    paved: tuple[TrailShape, ...] | None,
    road_connection: bool | None,
) -> tuple[str, RejectRule | None]:
    length = _metres(length_m)
    if paved is not None:
        fraction = paved_fraction(stretch, paved)
        if fraction >= PAVED_MIN_FRACTION:
            text = TEMPLATES["va_por_carretera"].format(
                p=_percent(fraction), m=_metres(fraction * length_m), L=length
            )
            return text, "va_por_carretera"
    if road_connection is True and length_m <= CROSSING_MAX_M:
        return TEMPLATES["cruce_o_glorieta"].format(L=length), "cruce_o_glorieta"
    if length_m < SHORT_STRETCH_M:
        return TEMPLATES["artefacto_geometria"].format(L=length), "artefacto_geometria"
    return TEMPLATES["rechazo_generico"].format(L=length), None


def _approved(
    length_m: float, conditions: tuple[CutCondition, ...], signals: tuple[ProposalSignal, ...]
) -> str:
    phrases = "; ".join(CONDITION_PHRASES[c] for c in CONDITION_ORDER if c in conditions)
    parts: list[str] = []
    seen: set[tuple[str, bool]] = set()
    for signal in signals:
        label = SIGNAL_LABELS.get(signal.identifier)
        support = signal.support_fraction
        if label is None or not math.isfinite(support) or support <= 0:
            continue
        corroboration = signal.target not in CONDITION_ORDER
        if (signal.identifier, corroboration) in seen:
            continue
        seen.add((signal.identifier, corroboration))
        if corroboration:
            parts.append(TEMPLATES["aprobado_corroboracion"].format(rotulo=label))
        else:
            parts.append(TEMPLATES["aprobado_senal"].format(rotulo=label, p=_percent(support)))
    return TEMPLATES["aprobado"].format(
        L=_metres(length_m), condiciones=phrases, senales="".join(parts)
    )


def propose_notes(
    *,
    stretch: MultiLineGeometry,
    length_m: float,
    conditions: tuple[CutCondition, ...],
    signals: tuple[ProposalSignal, ...],
    paved: tuple[TrailShape, ...] | None,
    road_connection: bool | None,
) -> NoteProposal:
    """Un texto por decisión. `paved`: elementos de la capa `camino_asfaltado` del paquete
    (`None` = capa sin datos); `road_connection`: hay conexión con la red del IGN (`None` =
    conexiones sin datos). Con `None` en su dato, una regla no aplica."""
    if stretch.srid != METRIC_SRID:
        raise InvalidNoteProposalError("el tramo debe estar en EPSG:25830")
    if not math.isfinite(length_m) or length_m < 0:
        raise InvalidNoteProposalError("la longitud del tramo no es válida")
    rejected, rule = _rejected(stretch, length_m, paved, road_connection)
    return NoteProposal(
        approved=_approved(length_m, conditions, signals),
        rejected=rejected,
        doubtful=TEMPLATES["dudoso"].format(L=_metres(length_m)),
        reject_rule=rule,
    )


def note_proposal_text_fingerprint() -> str:
    """Texto canónico de plantillas, frases y umbrales (como `connection_text_fingerprint`,
    #292): un cambio de redacción o de umbral lo cambia."""
    lines = [f"plantilla.{k}|{TEMPLATES[k]}" for k in sorted(TEMPLATES)]
    lines += [f"condicion.{k}|{CONDITION_PHRASES[k]}" for k in sorted(CONDITION_PHRASES)]
    lines += [f"senal.{k}|{SIGNAL_LABELS[k]}" for k in sorted(SIGNAL_LABELS)]
    lines += [f"regla.{k}|{REJECT_LABELS[k]}" for k in REJECT_RULES]
    lines += [
        f"umbral|{PAVED_TOLERANCE_M}|{PAVED_MIN_FRACTION}|{PAVED_STEP_M}|{CROSSING_MAX_M}|"
        f"{SHORT_STRETCH_M}|{MAX_PROPOSED_NOTE}",
        f"metodo|{NOTE_PROPOSAL_METHOD}",
    ]
    return "\n".join(lines)


def note_proposal_text_hash() -> str:
    return hashlib.sha256(note_proposal_text_fingerprint().encode("utf-8")).hexdigest()
