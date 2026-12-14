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

Desde #618 (ADR 0113) un acto puede venir del inventario de vías pecuarias de la Comunidad
de Madrid. Sus textos son plantillas aparte (`LEGAL_STATUS_INVENTORY_TEXTS`) con su marca
propia (`LEGAL_STATUS_INVENTORY_TEXT_VALIDATION`, `None` hasta el visto bueno del fundador);
la marca solo se exige cuando hay algo de inventario que publicar. Si una unidad tiene un
acto de boletín del tipo que decide su estado, manda el de boletín con el texto de #399.

Desde #810 (ADR 0141) un acto puede ser un hallazgo revisado del BOCM histórico 1983–2008
(`amojonamiento` o referencia a la orden de clasificación). Su cita es una plantilla aparte
(`LEGAL_STATUS_BOCM_HISTORIC_TEXTS`) con su marca propia
(`LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION`, `None` hasta el visto bueno del fundador); la
marca solo se exige cuando hay algún acto del BOCM histórico que publicar. No cambia el estado:
lo sigue calculando el mecanismo de siempre.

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
    HISTORIC_ACT_KINDS,
    HISTORIC_PDF_DIRECTORY,
    INVENTORY_ACT_KINDS,
    INVENTORY_URL_PREFIX,
    LEGAL_ACT_KINDS,
    MONTH_NAMES,
    REASON_NO_FILE,
    TRAIL_LEGAL_STATES,
    Bulletin,
    DispositionOrigin,
    LegalAct,
    LegalActKind,
    TrailLegalState,
    TrailLegalStatus,
    associate_trail_legal_status,
    format_edition,
    inventory_edition,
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

# --- Textos públicos del inventario (#618, ADR 0113; pendientes del visto bueno) -----------
LEGAL_STATUS_INVENTORY_CLASSIFIED = (
    "Vía clasificada ({fecha}, según el inventario de la Comunidad de Madrid); deslinde no "
    "localizado en las fuentes consultadas"
)
LEGAL_STATUS_INVENTORY_DELIMITED = (
    "Vía deslindada ({fecha}, según el inventario de la Comunidad de Madrid; resolución no "
    "localizada)"
)
LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY = (
    "Vía con deslinde de una parte ({fecha}, según el inventario de la Comunidad de Madrid); "
    "tramo no localizado en las fuentes consultadas"
)
LEGAL_STATUS_INVENTORY_CITATION = (
    "Inventario de vías pecuarias de la Comunidad de Madrid, datos a {edicion}"
)
LEGAL_STATUS_INVENTORY_SOURCE_MENTION = (
    "Comunidad de Madrid, Portal de Transparencia, inventario de vías pecuarias, datos a "
    "{edicion}, extraído el {fecha}"
)
LEGAL_STATUS_INVENTORY_NOTICE = (
    "Dato del inventario de vías pecuarias de la Comunidad de Madrid, de carácter "
    "exclusivamente informativo: no es una disposición oficial ni sustituye a su publicación "
    "en un boletín. La Comunidad de Madrid no patrocina ni apoya este uso."
)
INVENTORY_MARK = "según el inventario de la Comunidad de Madrid"
"""Lo que nombra todo texto de estado de inventario (CA7)."""

LEGAL_STATUS_INVENTORY_TEXTS: dict[str, str] = {
    "LEGAL_STATUS_INVENTORY_CLASSIFIED": LEGAL_STATUS_INVENTORY_CLASSIFIED,
    "LEGAL_STATUS_INVENTORY_DELIMITED": LEGAL_STATUS_INVENTORY_DELIMITED,
    "LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY": LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY,
    "LEGAL_STATUS_INVENTORY_CITATION": LEGAL_STATUS_INVENTORY_CITATION,
    "LEGAL_STATUS_INVENTORY_SOURCE_MENTION": LEGAL_STATUS_INVENTORY_SOURCE_MENTION,
    "LEGAL_STATUS_INVENTORY_NOTICE": LEGAL_STATUS_INVENTORY_NOTICE,
}
"""Las plantillas del inventario, por nombre de constante (ADR 0113 §4)."""

LEGAL_STATUS_INVENTORY_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 6),
    validation_url="https://github.com/murcialito/paso-comun/issues/618#issuecomment-7455100369",
    text_hash="75048782aac6adb2046a0df2996ac1583382b8e863ae51e31b24bc1724bcf2fb",
)
"""Marca de aprobación del fundador de `LEGAL_STATUS_INVENTORY_TEXTS` (visto bueno del
2026-12-06). Sin ella, o con otra huella, no se publica nada de inventario (lección de #569)."""

# --- Texto público del BOCM histórico (#810, ADR 0141; pendiente del visto bueno) ------------
LEGAL_STATUS_BOCM_HISTORIC_CITATION = (
    "BOCM de {fecha}, p. {pagina}; el boletín solo anuncia el acto, ver el documento original"
)

LEGAL_STATUS_BOCM_HISTORIC_TEXTS: dict[str, str] = {
    "LEGAL_STATUS_BOCM_HISTORIC_CITATION": LEGAL_STATUS_BOCM_HISTORIC_CITATION,
}
"""Las plantillas del BOCM histórico, por nombre de constante."""

LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 14),
    validation_url="https://github.com/murcialito/paso-comun/pull/811",
    text_hash="c9a070b6dc03fe8d6bc0077e67fb63584e886faba7843b6bcf09d932548d3fc0",
)
"""Marca de aprobación del fundador de `LEGAL_STATUS_BOCM_HISTORIC_TEXTS` (visto bueno en la
sesión local del 2026-12-14, PR #811). Sin ella, o con otra huella, no se publica nada del
BOCM histórico (lección de #569)."""

LEGAL_STATUS_BOCM_REFERENCE = (
    "Consta en el BOCM una referencia a una orden de clasificación; la orden no se ha leído"
)
LEGAL_STATUS_BOCM_REFERENCE_TEXTS: dict[str, str] = {
    "LEGAL_STATUS_BOCM_REFERENCE": LEGAL_STATUS_BOCM_REFERENCE,
}
"""Texto del estado `referencia_clasificacion_bocm` (#810, decisión del fundador)."""

LEGAL_STATUS_BOCM_REFERENCE_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 14),
    validation_url="https://github.com/murcialito/paso-comun/pull/811",
    text_hash="a5b3197803925a1017b5718f251c0afa589363087723d73342352877d798612a",
)
"""Marca de aprobación del fundador de `LEGAL_STATUS_BOCM_REFERENCE_TEXTS` (visto bueno en la
sesión local del 2026-12-14, PR #811). Sin ella, o con otra huella, un estado
`referencia_clasificacion_bocm` no se publica."""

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
REASON_ANNULMENT_NOT_PUBLISHABLE = (
    "estado sin_clasificacion_vigente_localizada: no hay texto público aprobado; pide el "
    "texto al fundador"
)
"""Motivo fijo (#794, ADR 0139): el estado de una clasificación anulada por sentencia no se
publica hasta que el fundador apruebe su texto."""
REASON_UNKNOWN_TYPE = "un tramo de la IDEM tiene un DS_TIPO desconocido"
REASON_TEXTS_NOT_APPROVED = (
    "la huella de los textos del estado jurídico no es la aprobada; pide el visto bueno al fundador"
)
REASON_INVENTORY_TEXTS_NOT_APPROVED = (
    "la huella de los textos del estado jurídico del inventario no es la aprobada; pide el "
    "visto bueno al fundador"
)

REASON_BOCM_HISTORIC_TEXTS_NOT_APPROVED = (
    "la huella del texto del BOCM histórico en el estado jurídico no es la aprobada; pide el "
    "visto bueno al fundador"
)

REASON_BOCM_REFERENCE_TEXTS_NOT_APPROVED = (
    "la huella del texto del estado de referencia a una clasificación del BOCM no es la "
    "aprobada; pide el visto bueno al fundador"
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
    "referencia_clasificacion_bocm": LEGAL_STATUS_BOCM_REFERENCE,
    "sin_datos": LEGAL_STATUS_NO_DATA,
}
_ABSENCE_RE = re.compile(r"\bno\s+exist", re.IGNORECASE)
_EDITION = rf"(?:{'|'.join(MONTH_NAMES)}) de [0-9]{{4}}"


def _template_re(template: str, **groups: str) -> re.Pattern[str]:
    """Expresión que casa `template` entera con cada `{campo}` sustituido por su grupo."""
    pattern = re.escape(template)
    for name, group in groups.items():
        pattern = pattern.replace(re.escape("{" + name + "}"), f"({group})")
    return re.compile(pattern)


_BOCM_HISTORIC_CITATION_RE = _template_re(
    LEGAL_STATUS_BOCM_HISTORIC_CITATION, fecha=_PUBLIC_DAY, pagina="[1-9][0-9]*"
)
_INVENTORY_CITATION_RE = _template_re(LEGAL_STATUS_INVENTORY_CITATION, edicion=_EDITION)
_INVENTORY_STATE_RES: dict[TrailLegalState, tuple[re.Pattern[str], LegalActKind]] = {
    "deslindada": (
        _template_re(LEGAL_STATUS_INVENTORY_DELIMITED, fecha=_PUBLIC_DAY),
        "deslinde_aprobado",
    ),
    "deslinde_sin_tramo_asignado": (
        _template_re(LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY, fecha=_PUBLIC_DAY),
        "deslinde_aprobado",
    ),
    "clasificada_sin_deslinde_localizado": (
        _template_re(LEGAL_STATUS_INVENTORY_CLASSIFIED, fecha=_PUBLIC_DAY),
        "clasificacion",
    ),
}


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


def legal_status_inventory_text_fingerprint() -> str:
    """Texto canónico de las plantillas del inventario: líneas `CLAVE|plantilla` ordenadas."""
    return "\n".join(
        f"{key}|{LEGAL_STATUS_INVENTORY_TEXTS[key]}" for key in sorted(LEGAL_STATUS_INVENTORY_TEXTS)
    )


def compute_legal_status_inventory_text_hash() -> str:
    return hashlib.sha256(legal_status_inventory_text_fingerprint().encode("utf-8")).hexdigest()


def check_published_legal_status_inventory_texts() -> TextValidation:
    """La marca de `LEGAL_STATUS_INVENTORY_TEXTS`, o
    `LegalStatusNotPublishableError(REASON_INVENTORY_TEXTS_NOT_APPROVED)` si es `None` o su
    huella no coincide (CA5 de #618)."""
    validation = LEGAL_STATUS_INVENTORY_TEXT_VALIDATION
    if validation is None or compute_legal_status_inventory_text_hash() != validation.text_hash:
        raise LegalStatusNotPublishableError(REASON_INVENTORY_TEXTS_NOT_APPROVED)
    return validation


def legal_status_bocm_historic_text_fingerprint() -> str:
    """Texto canónico de las plantillas del BOCM histórico: líneas `CLAVE|plantilla`."""
    return "\n".join(
        f"{key}|{LEGAL_STATUS_BOCM_HISTORIC_TEXTS[key]}"
        for key in sorted(LEGAL_STATUS_BOCM_HISTORIC_TEXTS)
    )


def compute_legal_status_bocm_historic_text_hash() -> str:
    return hashlib.sha256(legal_status_bocm_historic_text_fingerprint().encode("utf-8")).hexdigest()


def check_published_legal_status_bocm_historic_texts() -> TextValidation:
    """La marca de `LEGAL_STATUS_BOCM_HISTORIC_TEXTS`, o
    `LegalStatusNotPublishableError(REASON_BOCM_HISTORIC_TEXTS_NOT_APPROVED)` si es `None` o su
    huella no coincide (CA4 de #810)."""
    validation = LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION
    if validation is None or compute_legal_status_bocm_historic_text_hash() != validation.text_hash:
        raise LegalStatusNotPublishableError(REASON_BOCM_HISTORIC_TEXTS_NOT_APPROVED)
    return validation


def legal_status_bocm_reference_text_fingerprint() -> str:
    return "\n".join(
        f"{key}|{LEGAL_STATUS_BOCM_REFERENCE_TEXTS[key]}"
        for key in sorted(LEGAL_STATUS_BOCM_REFERENCE_TEXTS)
    )


def compute_legal_status_bocm_reference_text_hash() -> str:
    text = legal_status_bocm_reference_text_fingerprint()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_published_legal_status_bocm_reference_texts() -> TextValidation:
    """La marca del texto del estado de referencia del BOCM, o
    `LegalStatusNotPublishableError(REASON_BOCM_REFERENCE_TEXTS_NOT_APPROVED)`."""
    validation = LEGAL_STATUS_BOCM_REFERENCE_TEXT_VALIDATION
    current = compute_legal_status_bocm_reference_text_hash()
    if validation is None or current != validation.text_hash:
        raise LegalStatusNotPublishableError(REASON_BOCM_REFERENCE_TEXTS_NOT_APPROVED)
    return validation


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
    """Datos de cita de un acto. `bulletin`, `provenance` y `origin` solo van al
    `.procedencia.json`. Un acto de inventario no lleva boletín (ADR 0113)."""

    kind: LegalActKind
    date_text: str  # "2013-03-08", o "1913-02" con precisión de mes
    citation: str
    url: str
    bulletin: Bulletin | None
    provenance: Provenance
    origin: DispositionOrigin = "boletin"
    identifier: str = ""  # el de la disposición; solo para la mención del inventario


@dataclass(frozen=True)
class PublishedLegalStatus:
    trail_name: str
    state: TrailLegalState
    text: str
    acts: tuple[PublishedLegalAct, ...]


@dataclass(frozen=True)
class LegalStatusNotes:
    """Bloque `estado_juridico` del `.procedencia.json`. `inventory_validation`, la marca de
    los textos del inventario, solo si alguna disposición citada es de inventario."""

    validation: TextValidation
    dispositions: tuple[PublishedLegalAct, ...]  # una por disposición citada, ordenadas
    inventory_validation: TextValidation | None = None
    bocm_historic_validation: TextValidation | None = None
    bocm_reference_validation: TextValidation | None = None


# --- Textos --------------------------------------------------------------------------------
def public_act_date(act: LegalAct) -> str:
    """«8-03-2013», o «02-1913» con precisión de mes."""
    if act.date_precision == "mes":
        return f"{act.act_date.month:02d}-{act.act_date.year}"
    return public_day(act.act_date)


def inventory_source_mention(identifier: str, extracted_on: date) -> str:
    """La mención que exige el aviso legal del Portal de Transparencia (fuente, edición y
    fecha de extracción), para el `.procedencia.json`."""
    edition = inventory_edition(identifier)
    if edition is None:
        raise LegalStatusNotPublishableError("una cita de inventario sin edición")
    return LEGAL_STATUS_INVENTORY_SOURCE_MENTION.format(
        edicion=format_edition(*edition), fecha=public_day(extracted_on)
    )


def inventory_citation(identifier: str) -> str:
    """«Inventario de vías pecuarias de la Comunidad de Madrid, datos a mayo de 2026»."""
    edition = inventory_edition(identifier)
    if edition is None:
        raise LegalStatusNotPublishableError("una cita de inventario sin edición")
    return LEGAL_STATUS_INVENTORY_CITATION.format(edicion=format_edition(*edition))


def public_citation(act: LegalAct) -> str:
    """BOE y BOCM, el identificador; BOPM, «BOPM de 31-05-1913, p. 3»; inventario, la cita
    de `LEGAL_STATUS_INVENTORY_CITATION`."""
    if act.origin == "inventario_comunidad":
        return inventory_citation(act.identifier)
    if act.origin == "bocm_historico":
        if act.published_on is None or act.page is None:
            raise LegalStatusNotPublishableError("una cita del BOCM histórico sin fecha o página")
        return LEGAL_STATUS_BOCM_HISTORIC_CITATION.format(
            fecha=public_day(act.published_on), pagina=act.page
        )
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


def _split_origin(acts: Sequence[LegalAct]) -> tuple[list[LegalAct], list[LegalAct]]:
    bulletin = [a for a in acts if a.origin == "boletin"]
    inventory = [a for a in acts if a.origin == "inventario_comunidad"]
    return bulletin, inventory


def _inventory_text(template: str, acts: Sequence[LegalAct]) -> str:
    latest = max(acts, key=LegalAct.sort_key)
    return template.format(fecha=public_day(latest.act_date))


def public_legal_status_text(state: TrailLegalState, acts: Sequence[LegalAct]) -> str:
    """Texto público aprobado de un estado con los actos que alcanzan la unidad.

    Si hay actos de boletín del tipo que decide el estado, manda el texto de #399 con solo
    esos actos; si solo hay de inventario, la plantilla de inventario con la fecha del más
    reciente (ADR 0113 §4)."""
    assigned = [a for a in acts if a.scope.kind != "sin_tramo_asignado"]
    unassigned = [a for a in acts if a.scope.kind == "sin_tramo_asignado"]
    if state == "deslindada":
        bulletin, inventory = _split_origin([a for a in assigned if a.kind == "deslinde_aprobado"])
        if not bulletin and inventory:
            return _inventory_text(LEGAL_STATUS_INVENTORY_DELIMITED, inventory)
        return LEGAL_STATUS_DELIMITED.format(resoluciones=_resolutions(bulletin))
    if state == "deslinde_sin_tramo_asignado":
        bulletin, inventory = _split_origin(
            [a for a in unassigned if a.kind == "deslinde_aprobado"]
        )
        if bulletin:
            return LEGAL_STATUS_PARTIAL_SURVEY.format(resoluciones=_resolutions(bulletin))
        if inventory:
            return _inventory_text(LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY, inventory)
        raise LegalStatusNotPublishableError(REASON_PARTIAL_WITHOUT_RESOLUTION)
    if state == "clasificada_sin_deslinde_localizado":
        bulletin, inventory = _split_origin([a for a in assigned if a.kind == "clasificacion"])
        if not bulletin and inventory:
            return _inventory_text(LEGAL_STATUS_INVENTORY_CLASSIFIED, inventory)
        return LEGAL_STATUS_CLASSIFIED
    if state == "antecedente_sin_deslinde_aprobado":
        precedents = [a for a in acts if a.kind == "antecedente_acuerdo_municipal"]
        if not precedents:
            raise LegalStatusNotPublishableError(REASON_MISSING_ACTS)
        latest = max(precedents, key=LegalAct.sort_key)
        return LEGAL_STATUS_PRECEDENT.format(anio=latest.act_date.year)
    if state == "sin_clasificacion_vigente_localizada":
        raise LegalStatusNotPublishableError(REASON_ANNULMENT_NOT_PUBLISHABLE)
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
        origin=act.origin,
        identifier=act.identifier,
    )


def publish_legal_statuses(units: Sequence[LegalStatusUnit]) -> tuple[PublishedLegalStatus, ...]:
    """Un elemento por (vía, estado), con la unión de los actos sin repetir, en orden
    (nombre normalizado, nombre, orden de `TRAIL_LEGAL_STATES`).

    Si algún acto es de inventario, exige antes de redactar nada la marca de los textos del
    inventario (`check_published_legal_status_inventory_texts`, CA5 de #618); sin actos de
    inventario no la mira (CA11)."""
    if any(act.origin == "inventario_comunidad" for unit in units for act in unit.acts):
        check_published_legal_status_inventory_texts()
    if any(act.origin == "bocm_historico" for unit in units for act in unit.acts):
        check_published_legal_status_bocm_historic_texts()
    if any(unit.state == "referencia_clasificacion_bocm" for unit in units):
        check_published_legal_status_bocm_reference_texts()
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


def _disposition_key(act: PublishedLegalAct) -> tuple[str, str, str, str, str, str, str]:
    p = act.provenance
    return (
        act.citation,
        act.url,
        act.bulletin or "",
        p.source,
        p.retrieved_at.isoformat(),
        str(p.license),
        act.origin,
    )


def legal_status_notes(
    items: Sequence[tuple[PublishedLegalStatus, ...]],
) -> LegalStatusNotes | None:
    """Bloque de procedencia de los indicios con estado jurídico; None si no hay ninguno."""
    statuses = [status for group in items for status in group]
    if not statuses:
        return None
    by_key: dict[tuple[str, str, str, str, str, str, str], PublishedLegalAct] = {}
    for status in statuses:
        for act in status.acts:
            key = _disposition_key(act)
            by_key.setdefault(key, act)
    dispositions = tuple(by_key[key] for key in sorted(by_key))
    inventory = any(d.origin == "inventario_comunidad" for d in dispositions)
    historic = any(d.origin == "bocm_historico" for d in dispositions)
    return LegalStatusNotes(
        validation=LEGAL_STATUS_TEXT_VALIDATION,
        dispositions=dispositions,
        inventory_validation=check_published_legal_status_inventory_texts() if inventory else None,
        bocm_historic_validation=(
            check_published_legal_status_bocm_historic_texts() if historic else None
        ),
        bocm_reference_validation=(
            check_published_legal_status_bocm_reference_texts()
            if any(status.state == "referencia_clasificacion_bocm" for status in statuses)
            else None
        ),
    )


# --- Última barrera ------------------------------------------------------------------------
def _fail(reason: str) -> None:
    raise LegalStatusNotPublishableError(reason)


def _check_act(act: PublishedLegalAct) -> None:
    if act.kind not in LEGAL_ACT_KINDS:
        _fail("tipo de acto no reconocido")
    if not (_ISO_DAY_RE.fullmatch(act.date_text) or _ISO_MONTH_RE.fullmatch(act.date_text)):
        _fail("fecha de acto sin la forma AAAA-MM-DD ni AAAA-MM")
    if act.origin == "inventario_comunidad":
        if act.bulletin is not None:
            _fail("un acto de inventario no lleva boletín")
        if act.kind not in INVENTORY_ACT_KINDS:
            _fail("un acto de inventario de un tipo que el inventario no recoge")
        if not _ISO_DAY_RE.fullmatch(act.date_text):
            _fail("un acto de inventario sin fecha de día")
        if not _INVENTORY_CITATION_RE.fullmatch(act.citation):
            _fail("cita de un acto de inventario sin la forma aprobada")
        if not act.url.startswith(INVENTORY_URL_PREFIX) or any(c.isspace() for c in act.url):
            _fail("URL de un acto de inventario que no es la de la hoja")
        return
    if act.origin == "bocm_historico":
        if act.bulletin != "BOCM":
            _fail("un acto del BOCM histórico lleva boletín BOCM")
        if act.kind not in HISTORIC_ACT_KINDS:
            _fail("un acto del BOCM histórico de un tipo que no admite")
        if not _ISO_DAY_RE.fullmatch(act.date_text):
            _fail("un acto del BOCM histórico sin fecha de día")
        if not _BOCM_HISTORIC_CITATION_RE.fullmatch(act.citation):
            _fail("cita de un acto del BOCM histórico sin la forma aprobada")
        if (
            not act.url.startswith(HISTORIC_PDF_DIRECTORY)
            or not act.url.lower().endswith(".pdf")
            or any(c.isspace() for c in act.url)
        ):
            _fail("URL de un acto del BOCM histórico que no es un PDF del BOCM")
        return
    if act.origin != "boletin" or act.bulletin is None:
        _fail("acto de origen no reconocido o sin boletín")
    if not (
        BOE_IDENTIFIER_RE.fullmatch(act.citation)
        or BOCM_IDENTIFIER_RE.fullmatch(act.citation)
        or _BOPM_CITATION_RE.fullmatch(act.citation)
    ):
        _fail("cita de acto sin la forma de su boletín")
    if not act.url.startswith("https://") or any(c.isspace() for c in act.url):
        _fail("URL de acto que no es https")
    if act.url.startswith(INVENTORY_URL_PREFIX):
        _fail("un acto de boletín con la URL de la hoja del inventario")


def _resolution_texts(acts: Sequence[PublishedLegalAct]) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for act in acts:
        # Solo las resoluciones de boletín: un texto de #399 nunca cita un acto de inventario.
        if act.kind != "deslinde_aprobado" or act.origin != "boletin":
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


def _public_iso_day(date_text: str) -> str:
    """«2013-03-08» → «8-03-2013», como `public_day`; otra forma da una cadena vacía."""
    parts = date_text.split("-")
    if len(parts) != 3:
        return ""
    year, month, day = parts
    return f"{int(day)}-{month}-{year}"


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
    inventory = _INVENTORY_STATE_RES.get(status.state)
    if INVENTORY_MARK in text:
        # Texto de inventario (ADR 0113): su forma exacta y su fecha, la de un acto de
        # inventario del mismo tipo del elemento.
        if inventory is None:
            _fail("texto que no tiene la forma aprobada de su estado")
        else:
            pattern, kind = inventory
            match = pattern.fullmatch(text)
            dates = {
                _public_iso_day(act.date_text)
                for act in status.acts
                if act.kind == kind and act.origin == "inventario_comunidad"
            }
            if match is None or match.group(1) not in dates:
                _fail("texto de inventario sin un acto de inventario de su fecha")
    elif status.state == "clasificada_sin_deslinde_localizado":
        if text != LEGAL_STATUS_CLASSIFIED:
            _fail("texto que no es el aprobado de su estado")
        if not any(a.kind == "clasificacion" and a.origin == "boletin" for a in status.acts):
            _fail("texto de una clasificación de boletín sin acto de boletín")
    elif status.state in _FIXED_TEXTS:
        if text != _FIXED_TEXTS[status.state]:
            _fail("texto que no es el aprobado de su estado")
        if status.state == "referencia_clasificacion_bocm" and not any(
            a.kind == "referencia_clasificacion" and a.origin == "bocm_historico"
            for a in status.acts
        ):
            _fail("texto de una referencia del BOCM sin acto de referencia del BOCM")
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
    if status.state == "sin_datos" and any(a.origin != "bocm_historico" for a in status.acts):
        _fail("un estado sin datos no lleva actos")
    every = " ".join([status.trail_name, text, *(a.citation for a in status.acts)])
    if _ABSENCE_RE.search(every):
        _fail("texto que afirma una ausencia")
    folded = every.casefold()
    if banned_words_in(every) or any(term in folded for term in OWNERSHIP_TERMS):
        _fail("texto con una palabra vetada")
    if CADASTRAL_REFERENCE_RE.search(every) or PARCEL_LOCATOR_RE.search(every):
        _fail("texto con algo con forma de referencia o localizador de parcela")
