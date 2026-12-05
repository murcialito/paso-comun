"""Estado jurídico publicable de las vías pecuarias de un indicio — historia #399, ADR 0088.

Lleva a la ficha publicada el estado jurídico curado de #390 (ADR 0082) como anotación: no
cambia la confianza ni la tabla de convergencia.

- Unidad publicada: (vía, estado). La vía es el nombre de la IDEM sin el sufijo de tramo.
  Dos tramos de una vía con el mismo estado dan un elemento; con estados distintos, dos.
- Cada pieza se asocia con el dato curado del municipio de su tramo (`CD_MUNI`, ADR 0082
  §5), reutilizando el paso por tramo de `associate_trail_legal_status`. Fuera del ámbito,
  `sin_datos`. Un anejo no aporta elemento.
- Textos públicos cerrados, aprobados por el fundador el 2026-11-29
  (https://github.com/murcialito/paso-comun/issues/366#issuecomment-7262055187) y el
  2026-11-30 (`LEGAL_STATUS_TEXT_VALIDATION`). Cambiar uno cambia la huella y hace fallar
  un test: exige un visto bueno nuevo. Los textos internos de #390 siguen solo en su
  CLI.
- Solo datos de cita de cada disposición (tipo, fecha, cita y URL canónica); nunca
  `tramo_descrito` ni el texto del documento. «No localizado» describe lo buscado en las
  fuentes consultadas.

Solo stdlib. Ningún motivo de error repite un valor del fichero curado ni un id de trazado.
"""

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.legal_status import (
    BOCM_IDENTIFIER_RE,
    LEGAL_ACT_KINDS,
    REASON_NO_FILE,
    TRAIL_LEGAL_STATES,
    Bulletin,
    LegalAct,
    LegalActKind,
    TrailLegalState,
    TrailLegalStatus,
    associate_trail_legal_status,
)
from parcel_intel.domain.legal_width import (
    BOE_IDENTIFIER_RE,
    REASON_NO_MATCH,
    normalize_trail_name,
    split_idem_section,
)
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE, livestock_trail_role
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.public_dates import public_day

# --- Textos públicos (aprobados por el fundador; #366 y #399) ----------------------------
LEGAL_STATUS_DELIMITED = "Vía deslindada ({resoluciones})"
LEGAL_STATUS_PARTIAL_SURVEY = (
    "Vía con deslinde de una parte ({resoluciones}); tramo no localizado en las fuentes consultadas"
)
LEGAL_STATUS_RESOLUTION = "resolución de {fecha}, {cita}"
LEGAL_STATUS_RESOLUTION_SEPARATOR = "; "
LEGAL_STATUS_IN_PROGRESS = "Vía con deslinde en tramitación"
LEGAL_STATUS_CLASSIFIED = "Vía clasificada; deslinde no localizado en las fuentes consultadas"
LEGAL_STATUS_PRECEDENT = "acuerdo municipal de deslindar ({anio}); sin deslinde aprobado localizado"
LEGAL_STATUS_NO_DATA = "Sin datos de estado jurídico"
LEGAL_STATUS_BOPM_CITATION = "BOPM de {fecha}, p. {pagina}"

LEGAL_STATUS_TEXTS: dict[str, str] = {
    "LEGAL_STATUS_DELIMITED": LEGAL_STATUS_DELIMITED,
    "LEGAL_STATUS_PARTIAL_SURVEY": LEGAL_STATUS_PARTIAL_SURVEY,
    "LEGAL_STATUS_RESOLUTION": LEGAL_STATUS_RESOLUTION,
    "LEGAL_STATUS_RESOLUTION_SEPARATOR": LEGAL_STATUS_RESOLUTION_SEPARATOR,
    "LEGAL_STATUS_IN_PROGRESS": LEGAL_STATUS_IN_PROGRESS,
    "LEGAL_STATUS_CLASSIFIED": LEGAL_STATUS_CLASSIFIED,
    "LEGAL_STATUS_PRECEDENT": LEGAL_STATUS_PRECEDENT,
    "LEGAL_STATUS_NO_DATA": LEGAL_STATUS_NO_DATA,
    "LEGAL_STATUS_BOPM_CITATION": LEGAL_STATUS_BOPM_CITATION,
}
"""Todas las plantillas públicas, por nombre de constante."""

LEGAL_STATUS_TEXT_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 11, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/399#issuecomment-7288564258",
    text_hash="37a59147def2d6b7df4aa13f4e44aa148bbb5312201ca59ccf43135218c98977",
)
"""Marca de aprobación del fundador de `LEGAL_STATUS_TEXTS`."""

LEGAL_STATUS_USE_NOTICE = (
    "Solo datos de cita de cada disposición (tipo de acto, fecha, identificador y URL); no "
    "se reproduce su texto. «No localizado» describe lo buscado en las fuentes consultadas, "
    "no afirma una ausencia."
)
"""Aviso de uso del bloque `estado_juridico` del `.procedencia.json`."""

# Motivos fijos (sin valores del fichero curado ni ids de trazado).
REASON_TRAMO_CONFLICT_PUBLIC = (
    "un tramo de la IDEM tiene un número de tramo distinto en el nombre y en el código"
)
REASON_PARTIAL_WITHOUT_RESOLUTION = (
    "estado deslinde_sin_tramo_asignado sin resolución aprobada: no hay texto público "
    "aprobado; pide el texto al fundador"
)
REASON_MISSING_ACTS = "faltan los actos que cita el estado"
REASON_UNKNOWN_TYPE = "un tramo de la IDEM tiene un DS_TIPO desconocido"
REASON_TEXTS_NOT_APPROVED = (
    "la huella de los textos del estado jurídico no es la aprobada; pide el visto bueno al fundador"
)

ROUTE_LEGAL_STATUS_METHOD = "estado_juridico_por_tramo_idem@1"
"""Método del estado jurídico de cada vía de `vias.json` (historia #523, ADR 0103)."""

_ISO_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ISO_MONTH_RE = re.compile(r"[0-9]{4}-[0-9]{2}")
_PUBLIC_DAY = r"[1-9][0-9]?-[0-9]{2}-[0-9]{4}"
_BOPM_CITATION_RE = re.compile(rf"BOPM de {_PUBLIC_DAY}, p\. [1-9][0-9]*")
_PUBLIC_MONTH = r"[0-9]{2}-[0-9]{4}"
_RESOLUTION_RE = re.compile(rf"resolución de ({_PUBLIC_DAY}|{_PUBLIC_MONTH}), ([^;()]+)")
_PRECEDENT_RE = re.compile(
    r"acuerdo municipal de deslindar \(([0-9]{4})\); sin deslinde aprobado localizado"
)
_FIXED_TEXTS: dict[TrailLegalState, str] = {
    "deslinde_en_tramitacion": LEGAL_STATUS_IN_PROGRESS,
    "clasificada_sin_deslinde_localizado": LEGAL_STATUS_CLASSIFIED,
    "sin_datos": LEGAL_STATUS_NO_DATA,
}
_ABSENCE_RE = re.compile(r"\bno\s+exist", re.IGNORECASE)


class LegalStatusNotPublishableError(ValueError):
    """El estado jurídico de un indicio no se puede publicar. `reason` va en castellano,
    sin valores del fichero curado ni ids de trazado."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def legal_status_text_fingerprint() -> str:
    """Texto canónico de las plantillas: líneas `CLAVE|plantilla` ordenadas por clave."""
    return "\n".join(f"{key}|{LEGAL_STATUS_TEXTS[key]}" for key in sorted(LEGAL_STATUS_TEXTS))


def compute_legal_status_text_hash() -> str:
    return hashlib.sha256(legal_status_text_fingerprint().encode("utf-8")).hexdigest()


def check_published_legal_status_texts() -> None:
    """`LegalStatusNotPublishableError(REASON_TEXTS_NOT_APPROVED)` si la huella de
    `LEGAL_STATUS_TEXTS` no es la de `LEGAL_STATUS_TEXT_VALIDATION` (historia #523)."""
    if compute_legal_status_text_hash() != LEGAL_STATUS_TEXT_VALIDATION.text_hash:
        raise LegalStatusNotPublishableError(REASON_TEXTS_NOT_APPROVED)


# --- Entidades -----------------------------------------------------------------------------
@dataclass(frozen=True)
class LivestockTrailPiece:
    """Una feature de `data/derived/vias_pecuarias/<ine>.geojson` (#36/#83)."""

    piece_id: str  # id de la feature (= trail_id del informe de discrepancias)
    trail_code: str  # codigo_via (CD_VP)
    name: str  # nombre de la IDEM, con sufijo de tramo
    trail_type: str  # tipo (DS_TIPO)
    trail_municipality_code: str  # municipio_tramo (CD_MUNI), 5 dígitos


@dataclass(frozen=True)
class LegalStatusUnit:
    """Una pieza ya asociada: vía (sin sufijo de tramo), estado y actos que la alcanzan."""

    trail_name: str
    state: TrailLegalState
    acts: tuple[LegalAct, ...]


@dataclass(frozen=True)
class PublishedLegalAct:
    """Datos de cita de un acto. `bulletin` y `provenance` solo van al `.procedencia.json`."""

    kind: LegalActKind
    date_text: str  # "2013-03-08", o "1913-02" con precisión de mes
    citation: str
    url: str
    bulletin: Bulletin
    provenance: Provenance


@dataclass(frozen=True)
class PublishedLegalStatus:
    trail_name: str
    state: TrailLegalState
    text: str
    acts: tuple[PublishedLegalAct, ...]


@dataclass(frozen=True)
class LegalStatusNotes:
    """Bloque `estado_juridico` del `.procedencia.json`."""

    validation: TextValidation
    dispositions: tuple[PublishedLegalAct, ...]  # una por disposición citada, ordenadas


# --- Textos --------------------------------------------------------------------------------
def public_act_date(act: LegalAct) -> str:
    """«8-03-2013», o «02-1913» con precisión de mes."""
    if act.date_precision == "mes":
        return f"{act.act_date.month:02d}-{act.act_date.year}"
    return public_day(act.act_date)


def public_citation(act: LegalAct) -> str:
    """BOE y BOCM, el identificador; BOPM, «BOPM de 31-05-1913, p. 3»."""
    if act.bulletin == "BOPM":
        if act.published_on is None or act.page is None:
            raise LegalStatusNotPublishableError("una cita del BOPM sin fecha o sin página")
        return LEGAL_STATUS_BOPM_CITATION.format(
            fecha=public_day(act.published_on), pagina=act.page
        )
    return act.identifier


def _resolutions(acts: Sequence[LegalAct]) -> str:
    if not acts:
        raise LegalStatusNotPublishableError(REASON_MISSING_ACTS)
    return LEGAL_STATUS_RESOLUTION_SEPARATOR.join(
        LEGAL_STATUS_RESOLUTION.format(fecha=public_act_date(a), cita=public_citation(a))
        for a in sorted(acts, key=LegalAct.sort_key)
    )


def public_legal_status_text(state: TrailLegalState, acts: Sequence[LegalAct]) -> str:
    """Texto público aprobado de un estado con los actos que alcanzan la unidad."""
    assigned = [a for a in acts if a.scope.kind != "sin_tramo_asignado"]
    unassigned = [a for a in acts if a.scope.kind == "sin_tramo_asignado"]
    if state == "deslindada":
        approved = [a for a in assigned if a.kind == "deslinde_aprobado"]
        return LEGAL_STATUS_DELIMITED.format(resoluciones=_resolutions(approved))
    if state == "deslinde_sin_tramo_asignado":
        approved = [a for a in unassigned if a.kind == "deslinde_aprobado"]
        if not approved:
            raise LegalStatusNotPublishableError(REASON_PARTIAL_WITHOUT_RESOLUTION)
        return LEGAL_STATUS_PARTIAL_SURVEY.format(resoluciones=_resolutions(approved))
    if state == "antecedente_sin_deslinde_aprobado":
        precedents = [a for a in acts if a.kind == "antecedente_acuerdo_municipal"]
        if not precedents:
            raise LegalStatusNotPublishableError(REASON_MISSING_ACTS)
        latest = max(precedents, key=LegalAct.sort_key)
        return LEGAL_STATUS_PRECEDENT.format(anio=latest.act_date.year)
    if state in _FIXED_TEXTS:
        return _FIXED_TEXTS[state]
    raise LegalStatusNotPublishableError("estado no reconocido")


# --- Asociación ----------------------------------------------------------------------------
def _canonical_type(trail_type: str) -> str:
    """Como `livestock_trail_role`: NFC y sin espacios de borde."""
    return unicodedata.normalize("NFC", trail_type.strip())


def legal_status_unit(
    piece: LivestockTrailPiece,
    statuses: tuple[TrailLegalStatus, ...] | None,
    in_scope: bool,
) -> LegalStatusUnit | None:
    """Unidad de una pieza; None si es un anejo (haya fichero o no).

    `statuses` es el dato curado resuelto del municipio del tramo (None sin fichero);
    `in_scope`, si ese municipio es del ámbito. Sin pareja exacta o sin fichero:
    `sin_datos`. Un conflicto de tramo lanza `LegalStatusNotPublishableError`.

    Un `DS_TIPO` desconocido propaga `UnknownLivestockTrailTypeError` en un tramo del
    ámbito. Fuera del ámbito no hay dato curado posible y la pieza sale `sin_datos`: un tipo
    que la tabla cerrada no recoja no bloquea la publicación (ADR 0088 §3, como #390 sin
    fichero). `Colada-Abrevadero` (28132, en la capa de Chinchón) ya es `via` (#477)."""
    name = split_idem_section(piece.name, piece.trail_code)[0].strip()
    if not in_scope:
        if LIVESTOCK_TRAIL_TYPE_ROLE.get(_canonical_type(piece.trail_type)) == "anejo":
            return None
        return LegalStatusUnit(name, "sin_datos", ())
    if livestock_trail_role(piece.trail_type, piece.trail_code) == "anejo":
        return None
    match = associate_trail_legal_status(piece.trail_code, piece.name, piece.trail_type, statuses)
    if match.outcome == "casada":
        return LegalStatusUnit(name, match.state, match.acts)
    if match.outcome == "sin_casar" and match.reason in (REASON_NO_FILE, REASON_NO_MATCH):
        return LegalStatusUnit(name, "sin_datos", ())
    raise LegalStatusNotPublishableError(REASON_TRAMO_CONFLICT_PUBLIC)


def is_in_scope(piece: LivestockTrailPiece) -> bool:
    return piece.trail_municipality_code in HITO_MUNICIPALITY_CODES


def route_legal_statuses(
    route_id: str,
    trail_code: str,
    name: str,
    trail_type: str,
    trail_municipality_code: str,
    statuses: tuple[TrailLegalStatus, ...] | None,
) -> tuple[PublishedLegalStatus, ...]:
    """Estado jurídico publicable de una vía de `vias.json` (historia #523, ADR 0103):
    siempre exactamente un elemento.

    - `trail_municipality_code` fuera del ámbito, o dentro sin `estado_juridico.json`
      (`statuses` None): `sin_datos`, sin clasificar el tipo (un `DS_TIPO` desconocido no
      falla, como la anchura de ADR 0093 §2 sin orden y la divulgación del tipo de #522).
    - Dentro y con fichero: la unidad de `legal_status_unit`; un anejo sale `sin_datos` con el
      nombre sin sufijo de tramo (la vía está en la ficha y debe decir algo; en los indicios no
      aporta elemento).

    Propaga `UnknownLivestockTrailTypeError` y `LegalStatusNotPublishableError`."""
    trail_name = split_idem_section(name, trail_code)[0].strip()
    if trail_municipality_code not in HITO_MUNICIPALITY_CODES or statuses is None:
        unit: LegalStatusUnit | None = LegalStatusUnit(trail_name, "sin_datos", ())
    else:
        piece = LivestockTrailPiece(
            piece_id=route_id,
            trail_code=trail_code,
            name=name,
            trail_type=trail_type,
            trail_municipality_code=trail_municipality_code,
        )
        unit = legal_status_unit(piece, statuses, in_scope=True)
    if unit is None:
        unit = LegalStatusUnit(trail_name, "sin_datos", ())
    return publish_legal_statuses([unit])


def _published_act(act: LegalAct) -> PublishedLegalAct:
    date_text = (
        f"{act.act_date.year:04d}-{act.act_date.month:02d}"
        if act.date_precision == "mes"
        else act.act_date.isoformat()
    )
    return PublishedLegalAct(
        kind=act.kind,
        date_text=date_text,
        citation=public_citation(act),
        url=act.url,
        bulletin=act.bulletin,
        provenance=act.provenance,
    )


def publish_legal_statuses(units: Sequence[LegalStatusUnit]) -> tuple[PublishedLegalStatus, ...]:
    """Un elemento por (vía, estado), con la unión de los actos sin repetir, en orden
    (nombre normalizado, nombre, orden de `TRAIL_LEGAL_STATES`)."""
    grouped: dict[tuple[str, TrailLegalState], set[LegalAct]] = {}
    for unit in units:
        grouped.setdefault((unit.trail_name, unit.state), set()).update(unit.acts)
    result: list[PublishedLegalStatus] = []
    for (name, state), act_set in sorted(
        grouped.items(),
        key=lambda item: (
            normalize_trail_name(item[0][0]),
            item[0][0],
            TRAIL_LEGAL_STATES.index(item[0][1]),
        ),
    ):
        acts = sorted(act_set, key=lambda a: (a.sort_key(), a.scope.kind, a.scope.sections))
        published: list[PublishedLegalAct] = []
        for act in acts:
            item = _published_act(act)
            if item not in published:
                published.append(item)
        result.append(
            PublishedLegalStatus(
                trail_name=name,
                state=state,
                text=public_legal_status_text(state, acts),
                acts=tuple(published),
            )
        )
    return tuple(result)


def _disposition_key(act: PublishedLegalAct) -> tuple[str, str, str, str, str, str]:
    p = act.provenance
    return (
        act.citation,
        act.url,
        act.bulletin,
        p.source,
        p.retrieved_at.isoformat(),
        str(p.license),
    )


def legal_status_notes(
    items: Sequence[tuple[PublishedLegalStatus, ...]],
) -> LegalStatusNotes | None:
    """Bloque de procedencia de los indicios con estado jurídico; None si no hay ninguno."""
    statuses = [status for group in items for status in group]
    if not statuses:
        return None
    by_key: dict[tuple[str, str, str, str, str, str], PublishedLegalAct] = {}
    for status in statuses:
        for act in status.acts:
            key = _disposition_key(act)
            by_key.setdefault(key, act)
    return LegalStatusNotes(
        validation=LEGAL_STATUS_TEXT_VALIDATION,
        dispositions=tuple(by_key[key] for key in sorted(by_key)),
    )


# --- Última barrera ------------------------------------------------------------------------
def _fail(reason: str) -> None:
    raise LegalStatusNotPublishableError(reason)


def _check_act(act: PublishedLegalAct) -> None:
    if act.kind not in LEGAL_ACT_KINDS:
        _fail("tipo de acto no reconocido")
    if not (_ISO_DAY_RE.fullmatch(act.date_text) or _ISO_MONTH_RE.fullmatch(act.date_text)):
        _fail("fecha de acto sin la forma AAAA-MM-DD ni AAAA-MM")
    if not (
        BOE_IDENTIFIER_RE.fullmatch(act.citation)
        or BOCM_IDENTIFIER_RE.fullmatch(act.citation)
        or _BOPM_CITATION_RE.fullmatch(act.citation)
    ):
        _fail("cita de acto sin la forma de su boletín")
    if not act.url.startswith("https://") or any(c.isspace() for c in act.url):
        _fail("URL de acto que no es https")


def _resolution_texts(acts: Sequence[PublishedLegalAct]) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for act in acts:
        if act.kind != "deslinde_aprobado":
            continue
        parts = act.date_text.split("-")
        if len(parts) == 3:  # AAAA-MM-DD -> «8-03-2013»
            year, month, day = parts
            found.add((f"{int(day)}-{month}-{year}", act.citation))
        elif len(parts) == 2:  # AAAA-MM (precisión de mes) -> «02-1913», como public_act_date
            year, month = parts
            found.add((f"{month}-{year}", act.citation))
        else:
            _fail("fecha de acto sin la forma AAAA-MM-DD ni AAAA-MM")
    return found


def _check_resolutions(text: str, template: str, acts: Sequence[PublishedLegalAct]) -> None:
    head, tail = template.split("{resoluciones}")
    if not (text.startswith(head) and text.endswith(tail)) or len(text) <= len(head + tail):
        _fail("texto que no tiene la forma aprobada de su estado")
    inner = text[len(head) : len(text) - len(tail)]
    allowed = _resolution_texts(acts)
    for part in inner.split(LEGAL_STATUS_RESOLUTION_SEPARATOR):
        match = _RESOLUTION_RE.fullmatch(part)
        if match is None or (match.group(1), match.group(2)) not in allowed:
            _fail("texto con una resolución que no está entre sus actos")


def check_published_legal_status(status: PublishedLegalStatus) -> None:
    """Última barrera antes de escribir (la llama el sink): estado cerrado; texto igual al
    fijo de su estado o con la forma exacta aprobada; ninguna afirmación de ausencia; sin
    palabras vetadas ni términos de la lista `OWNERSHIP_TERMS`, referencias ni localizadores;
    actos con fecha, cita y URL https con su forma."""
    if status.state not in TRAIL_LEGAL_STATES:
        _fail("estado no reconocido")
    if not status.trail_name or status.trail_name != status.trail_name.strip():
        _fail("nombre de vía vacío o con espacios de borde")
    for act in status.acts:
        _check_act(act)
    text = status.text
    if status.state in _FIXED_TEXTS:
        if text != _FIXED_TEXTS[status.state]:
            _fail("texto que no es el aprobado de su estado")
    elif status.state == "deslindada":
        _check_resolutions(text, LEGAL_STATUS_DELIMITED, status.acts)
    elif status.state == "deslinde_sin_tramo_asignado":
        _check_resolutions(text, LEGAL_STATUS_PARTIAL_SURVEY, status.acts)
    else:
        match = _PRECEDENT_RE.fullmatch(text)
        years = {
            act.date_text[:4] for act in status.acts if act.kind == "antecedente_acuerdo_municipal"
        }
        if match is None or match.group(1) not in years:
            _fail("texto que no tiene la forma aprobada de su estado")
    if status.state == "sin_datos" and status.acts:
        _fail("un estado sin datos no lleva actos")
    every = " ".join([status.trail_name, text, *(a.citation for a in status.acts)])
    if _ABSENCE_RE.search(every):
        _fail("texto que afirma una ausencia")
    folded = every.casefold()
    if banned_words_in(every) or any(term in folded for term in OWNERSHIP_TERMS):
        _fail("texto con una palabra vetada")
    if CADASTRAL_REFERENCE_RE.search(every) or PARCEL_LOCATOR_RE.search(every):
        _fail("texto con algo con forma de referencia o localizador de parcela")
