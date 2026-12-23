"""Documento del informe por destinatario: textos fijos con marca y entidad (historia #571,
ADR 0162).

El informe de un (destinatario, municipio) es una vista sobre el dossier (ADR 0061): carta
aprobada (#569), índice y resumen (#570) y una sección por tramo que reutiliza las secciones
del dossier. La serie de imágenes de cada tramo no va en el cuerpo: va en su anexo, que es el
dossier completo del tramo (`ReportAnnex`, decisión P1 del fundador del 2026-12-22).

Los textos fijos del informe (`REPORT_TEXTS`: títulos, rótulos y etiquetas de los valores
cerrados) llevan una marca de validación con huella (`REPORT_TEXT_VALIDATION`, como la carta;
decisión P2). Mientras no exista, ningún comando produce un informe. La comprobación de campo
aún no se conecta con `curated/campo/` (decisión P3): su etiqueta dice «no consta», nunca
«sin comprobar».

Lenguaje de indicio; nada de titularidad, ids de trazado ni notas de revisión. Solo stdlib y
`domain`; puro y determinista, sin reloj.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.convergence import LAYER_ROW_LABEL
from parcel_intel.domain.dossier import DOSSIER_MAX_BYTES, Dossier
from parcel_intel.domain.municipal_report import HISTORIC_SOURCES, Report
from parcel_intel.domain.public_candidate_card import PublicCandidateCard
from parcel_intel.domain.public_card import WARNING, TextValidation
from parcel_intel.domain.published_legal_status import (
    LEGAL_STATUS_BOCM_REFERENCE,
    LEGAL_STATUS_CLASSIFIED,
    LEGAL_STATUS_IN_PROGRESS,
    LEGAL_STATUS_NO_DATA,
)
from parcel_intel.domain.report_letter import ReportLetter
from parcel_intel.domain.report_recipient import text_problem

# --- Textos fijos (BORRADOR del agente; pendiente del visto bueno del fundador) ------------
REPORT_TEXTS: dict[str, str] = {
    # Títulos y rótulos del cuerpo.
    "TITLE": "Informe de tramos a verificar",
    "LABEL_RECIPIENT": "Destinatario",
    "LABEL_MUNICIPALITY": "Municipio",
    "SECTION_LETTER": "Carta de presentación",
    "SECTION_INDEX": "Índice",
    "INDEX_COL_NUMBER": "Tramo",
    "INDEX_COL_PUBLIC_ID": "Identificador público",
    "INDEX_COL_TYPE": "Tipo de indicio",
    "SECTION_SUMMARY": "Resumen",
    "SUMMARY_STRETCHES": "Tramos",
    "SUMMARY_BY_TYPE": "Por tipo de indicio",
    "SUMMARY_BY_LEGAL_STATE": "Por estado jurídico de la vía pecuaria",
    "SUMMARY_WITH_HISTORIC_MAP": "Aparecen en algún mapa antiguo",
    "SUMMARY_FIELD_CHECK": "Comprobación sobre el terreno",
    "SUMMARY_FIELD_CHECKED": "{n} de {total} tramos comprobados",
    "SUMMARY_WITHOUT_PRIORITY": "Sin orden de revisión calculado",
    "STRETCH_HEADING": "Tramo {n} de {total}",
    "STRETCH_CATASTRO_NOTE": "Nota sobre el dato de Catastro",
    "SECTION_STRETCH_EVIDENCE": "Evidencia del tramo",
    "LABEL_COMPETENCE": "Área competente",
    "LABEL_LEGAL_STATE": "Estado jurídico de la vía pecuaria",
    "LABEL_HISTORIC_MAPS": "Mapas antiguos",
    "HISTORIC_MAPS_NONE": "Sin mapas antiguos consultados para este tramo",
    "HISTORIC_MAP_LINE": "{fuente}: {valor}",
    "HISTORIC_MAP_LINE_YEARS": "{fuente}: {valor} ({anios})",
    "LABEL_REVIEW_ORDER": "Orden de revisión",
    "REVIEW_ORDER_SCORE": "Puntuación de prioridad de red: {n}",
    "REVIEW_ORDER_NONE": "Sin prioridad de red calculada: {motivo}",
    "LABEL_FIELD_CHECK": "Comprobación sobre el terreno",
    "LABEL_ANNEX": "Anexo",
    "ANNEX_LINE": "Anexo {n}: {fichero}",
    "ANNEX_NOTE": (
        "La serie de imágenes del tramo va en su anexo, que es el dossier completo del tramo. "
        "El anexo se cita por el nombre de su fichero."
    ),
    "INVENTORY_AERIAL_IN_ANNEX": (
        "Las imágenes del tramo están en su anexo, en la sección «Serie de imágenes»."
    ),
    "INVENTORY_NO_IMAGES": "El anexo de este tramo no incluye serie de imágenes.",
    "SECTION_PROVENANCE": "Procedencia",
    # Índice de un destinatario.
    "INDEX_TITLE": "Índice de informes para {destinatario}",
    "INDEX_SECTION": "Informes de este destinatario",
    "INDEX_COL_CODE": "Código INE",
    "INDEX_COL_NAME": "Municipio",
    "INDEX_COL_STRETCHES": "Tramos",
    "INDEX_COL_FILE": "Fichero",
    "COUNT_ONE": "1 tramo",
    "COUNT_MANY": "{n} tramos",
    # Área competente (`CompetenceArea`).
    "AREA_vias_pecuarias": "Vías pecuarias",
    "AREA_dominio_publico_hidraulico": "Dominio público hidráulico",
    "AREA_montes_utilidad_publica": "Montes de utilidad pública",
    "AREA_caminos_municipales": "Caminos municipales",
    # Tipo de indicio (`CutCondition`).
    "CONDITION_no_se_distingue": "El trazado no se distingue en la red de caminos actual",
    "CONDITION_dentro_de_cierre": ("Según Catastro, el trazado cae en parcelas que no son camino"),
    # Estado jurídico (`TrailLegalState`); los de plantilla fija se importan (#399, #810).
    "LEGAL_deslindada": "Vía con deslinde aprobado localizado",
    "LEGAL_deslinde_sin_tramo_asignado": "Deslinde localizado sin tramo asignado",
    "LEGAL_deslinde_en_tramitacion": LEGAL_STATUS_IN_PROGRESS,
    "LEGAL_clasificada_sin_deslinde_localizado": LEGAL_STATUS_CLASSIFIED,
    "LEGAL_sin_clasificacion_vigente_localizada": (
        "Sin clasificación vigente localizada en las fuentes consultadas"
    ),
    "LEGAL_antecedente_sin_deslinde_aprobado": (
        "Acuerdo municipal de deslindar; sin deslinde aprobado localizado"
    ),
    "LEGAL_referencia_clasificacion_bocm": LEGAL_STATUS_BOCM_REFERENCE,
    "LEGAL_sin_datos": LEGAL_STATUS_NO_DATA,
    # Mapas antiguos (`HISTORIC_VALUES`) y sus fuentes (rótulos de la tabla de convergencia).
    "HISTORIC_aparece": "aparece",
    "HISTORIC_no_aparece": "no aparece",
    "HISTORIC_sin_cobertura": "sin cobertura",
    **{f"SOURCE_{source}": LAYER_ROW_LABEL[source] for source in HISTORIC_SOURCES},
    # Comprobación de campo (`FieldCheck`). Sin conectar con `curated/campo/` (P3).
    "FIELD_comprobado": "Comprobado sobre el terreno",
    "FIELD_sin_comprobar": "No consta en este informe",
}
"""Todos los textos fijos del informe, por clave. Entran en la huella de validación."""

REPORT_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 23),
    validation_url="#571 issuecomment-7984307777",
    text_hash="25f710739f492ab6cdac06d32e6e302335e267c587704a697b506d88edfad558",
)
"""Marca de aprobación del fundador (fecha, URL de su comentario y huella de
`compute_report_text_hash()`). Aprobada el 2026-12-23 (#571);
con `None` no se produce ningún informe."""

REPORT_MAX_BYTES = DOSSIER_MAX_BYTES
"""Tope de cada HTML (cuerpo, anexo e índice), inclusivo, como el dossier (ADR 0061 §5)."""

ANNEX_FILE_RE = re.compile(r"[0-9]{5}-anexos/[0-9]{2}-[0-9a-f]{16}\.html")
MAX_ANNEXES = 99
RECIPIENT_ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
"""Forma de un `recipient_id` (ADR 0105), con fullmatch y hasta 64 caracteres."""


def is_recipient_id(value: object) -> bool:
    return (
        isinstance(value, str) and len(value) <= 64 and RECIPIENT_ID_RE.fullmatch(value) is not None
    )


class InvalidReportDocumentError(ValueError):
    """El documento no cumple el modelo. El mensaje nombra el campo y el motivo, nunca el
    valor: «informe: <campo>: <motivo>»."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"informe: {field}: {reason}")
        self.field = field
        self.reason = reason


class ReportTextsNotApprovedError(ValueError):
    """La carta o los textos del informe no tienen una marca vigente del fundador (CA4)."""


def report_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{REPORT_TEXTS[key]}" for key in sorted(REPORT_TEXTS))


def compute_report_text_hash() -> str:
    return hashlib.sha256(report_text_fingerprint().encode("utf-8")).hexdigest()


def report_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos actuales."""
    mark = REPORT_TEXT_VALIDATION if validation is None else validation
    return mark is not None and mark.text_hash == compute_report_text_hash()


def report_text(key: str, **values: object) -> str:
    """Un texto de `REPORT_TEXTS` con sus huecos rellenos."""
    template = REPORT_TEXTS[key]
    return template.format(**values) if values else template


def stretch_count_text(n: int) -> str:
    return report_text("COUNT_ONE") if n == 1 else report_text("COUNT_MANY", n=n)


def annex_file_name(municipality_code: str, number: int, candidate_id: str) -> str:
    """`<ine>-anexos/NN-<candidate_id>.html`, con NN de dos dígitos."""
    return f"{municipality_code}-anexos/{number:02d}-{candidate_id}.html"


def catastro_addendum(card: PublicCandidateCard) -> str | None:
    """Lo que va detrás de `WARNING` en el aviso de la ficha (el añadido de Catastro), para
    pintarlo en su tramo (CA9); `None` si el aviso es solo `WARNING`. Otro aviso falla."""
    if card.warning == WARNING:
        return None
    prefix = f"{WARNING} "
    if card.warning.startswith(prefix) and card.warning[len(prefix) :].strip():
        return card.warning[len(prefix) :]
    raise InvalidReportDocumentError("ficha", "el aviso no es el general con su añadido")


@dataclass(frozen=True)
class ReportAnnex:
    """Anexo de un tramo: su dossier completo, ya comprobado."""

    number: int  # 1..n, el orden de `report.stretches`
    candidate_id: str
    file_name: str  # "<ine>-anexos/NN-<candidate_id>.html"
    html: str


@dataclass(frozen=True)
class ReportDocument:
    """Lo que se pinta de un informe: el `Report` de #570, su carta aprobada y el dossier de
    cada tramo (alineado con `report.stretches`); los anexos, uno por tramo."""

    report: Report
    letter: ReportLetter
    municipality_name: str
    generated_on: date
    dossiers: tuple[Dossier, ...]
    annexes: tuple[ReportAnnex, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.letter, ReportLetter) or self.letter.draft:
            raise InvalidReportDocumentError("carta", "un borrador no entra en un informe")
        if type(self.generated_on) is not date:
            raise InvalidReportDocumentError("fecha", "no es una fecha (date)")
        problem = text_problem(self.municipality_name)
        if problem is not None:
            raise InvalidReportDocumentError("municipio", problem)
        stretches = self.report.stretches
        if len(stretches) > MAX_ANNEXES:
            raise InvalidReportDocumentError("tramos", f"máximo {MAX_ANNEXES} por informe")
        if len(self.dossiers) != len(stretches) or len(self.annexes) != len(stretches):
            raise InvalidReportDocumentError("tramos", "dossiers y anexos no casan con el informe")
        for n, (stretch, dossier, annex) in enumerate(
            zip(stretches, self.dossiers, self.annexes, strict=True), start=1
        ):
            self._check_stretch(n, stretch.candidate_id, dossier, annex)

    def _check_stretch(
        self, n: int, candidate_id: str, dossier: Dossier, annex: ReportAnnex
    ) -> None:
        if not isinstance(dossier, Dossier) or not isinstance(dossier.card, PublicCandidateCard):
            raise InvalidReportDocumentError("tramos", "el dossier no es de un tramo a verificar")
        if dossier.identification.municipality_code != self.report.municipality_code:
            raise InvalidReportDocumentError("tramos", "un dossier es de otro municipio")
        if dossier.generated_on != self.generated_on:
            raise InvalidReportDocumentError("tramos", "un dossier tiene otra fecha")
        catastro_addendum(dossier.card)  # falla si el aviso no es el general (+ Catastro)
        if not isinstance(annex, ReportAnnex) or annex.number != n:
            raise InvalidReportDocumentError("anexos", "fuera del orden de los tramos")
        if annex.candidate_id != candidate_id:
            raise InvalidReportDocumentError("anexos", "un anexo no es de su tramo")
        expected = annex_file_name(self.report.municipality_code, n, candidate_id)
        if annex.file_name != expected or not ANNEX_FILE_RE.fullmatch(annex.file_name):
            raise InvalidReportDocumentError("anexos", "nombre de fichero no válido")
        if not annex.html:
            raise InvalidReportDocumentError("anexos", "un anexo está vacío")


__all__ = [
    "REPORT_MAX_BYTES",
    "REPORT_TEXTS",
    "REPORT_TEXT_VALIDATION",
    "InvalidReportDocumentError",
    "ReportAnnex",
    "ReportDocument",
    "ReportTextsNotApprovedError",
    "annex_file_name",
    "catastro_addendum",
    "is_recipient_id",
    "compute_report_text_hash",
    "report_text",
    "report_text_fingerprint",
    "report_texts_approved",
    "stretch_count_text",
]
