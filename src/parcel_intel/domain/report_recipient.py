"""Competencia por fuente del trazado y destinatarios de los informes (historia #568, ADR 0105).

Un informe se presenta por (destinatario, municipio). A quién va un tramo no sale de un
juicio sobre el caso ni de un valor por defecto: sale solo de las fuentes de su trazado,
con una tabla cerrada fuente → área de competencia (`SOURCE_COMPETENCE`) y una prioridad
cerrada entre áreas (`COMPETENCE_PRIORITY`). El destinatario de cada (área, municipio) se
busca en un catálogo curado (`RecipientCatalog`, leído de `curated/informes/` por un
adapter); cero o varios candidatos fallan con motivo, nunca se elige uno.

Ningún texto de un destinatario lleva correo, teléfono, forma de referencia catastral,
localizador de parcela ni término de titularidad: los mensajes de error nombran el campo,
nunca el valor. Solo stdlib y `domain`; puro y determinista.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal, get_args

from parcel_intel.domain.dossier_checks import PHONE_RE
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.trail import SourceKind

CompetenceArea = Literal[
    "vias_pecuarias",  # Ley 3/1995 y Ley 8/1998 de la Comunidad de Madrid
    "dominio_publico_hidraulico",  # modelado, sin uso hasta que haya tramos de esa fuente
    "montes_utilidad_publica",  # modelado, sin uso hasta que haya tramos de esa fuente
    "caminos_municipales",  # ayuntamiento
]
COMPETENCE_AREAS: tuple[CompetenceArea, ...] = get_args(CompetenceArea)

COMPETENCE_PRIORITY: tuple[CompetenceArea, ...] = (
    "vias_pecuarias",
    "dominio_publico_hidraulico",
    "montes_utilidad_publica",
    "caminos_municipales",
)
"""Prioridad cerrada: los regímenes demaniales especiales, de competencia supramunicipal,
van antes que el general municipal. Índice menor = gana."""

SOURCE_COMPETENCE: Mapping[SourceKind, CompetenceArea | None] = MappingProxyType(
    {
        "via_pecuaria_oficial": "vias_pecuarias",
        "catastro_vt": "caminos_municipales",
        "planimetria_historica": "caminos_municipales",
        "mtn50_historico": "caminos_municipales",
        "minuta_mtn50_historica": "caminos_municipales",
        # ADR 0110 (enmienda del ADR 0105): caminos históricos como el resto de lo histórico.
        "plano_real_sitio_historico": "caminos_municipales",
        "topografia_grabada_historica": "caminos_municipales",
        "ign_red_transporte": None,  # describe el estado actual; no decide competencia
    }
)
"""Tabla cerrada fuente → área. `None` = la fuente se conoce pero no decide. Una fuente
ausente de la tabla falla con `fuente_sin_competencia_definida`, nunca por defecto.
Añadir una fuente exige editar esta tabla y enmendar el ADR 0105."""

COPY_TO_MUNICIPALITY: Mapping[CompetenceArea, bool] = MappingProxyType(
    {
        "vias_pecuarias": True,
        "dominio_publico_hidraulico": True,
        "montes_utilidad_publica": True,
        "caminos_municipales": False,
    }
)
"""Si el ayuntamiento del tramo va en copia informativa (ADR 0105 §5)."""

RecipientKind = Literal["ayuntamiento", "entidad"]
RECIPIENT_KINDS: tuple[RecipientKind, ...] = get_args(RecipientKind)

CompetenceFailure = Literal[
    "fuente_sin_competencia_definida",
    "sin_fuente_con_competencia",
    "sin_destinatario",
    "destinatario_ambiguo",
    "copia_no_es_ayuntamiento",
]
COMPETENCE_FAILURES: tuple[CompetenceFailure, ...] = get_args(CompetenceFailure)

MUNICIPALITY_PREFIX = "Ayuntamiento de "
_RECIPIENT_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_RECIPIENT_ID_MAX = 64
_INE_RE = re.compile(r"^\d{5}$")


class InvalidRecipientError(ValueError):
    """Un destinatario o el catálogo no cumplen el modelo. El mensaje nombra el campo y el
    motivo, nunca el valor rechazado."""


class CompetenceResolutionError(ValueError):
    """No se puede resolver la competencia o el destinatario de un tramo. `reason` es un
    valor cerrado; el mensaje solo lleva valores del modelo (área, fuente, código INE)."""

    def __init__(self, reason: CompetenceFailure, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason: CompetenceFailure = reason
        self.detail = detail


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


_FOLDED_OWNERSHIP_TERMS = tuple(_fold(term) for term in OWNERSHIP_TERMS)


def text_problem(text: str) -> str | None:
    """Motivo por el que un texto de un destinatario no vale, o `None`. Sin el valor."""
    if not text.strip():
        return "está vacío"
    if text != text.strip():
        return "tiene espacios al principio o al final"
    if "@" in text:
        return "contiene un correo o una arroba"
    if PHONE_RE.search(text):
        return "contiene un teléfono"
    if CADASTRAL_REFERENCE_RE.search(text):
        return "contiene una forma de referencia catastral"
    if PARCEL_LOCATOR_RE.search(text):
        return "contiene un localizador de parcela"
    folded = _fold(text)
    if any(term in folded for term in _FOLDED_OWNERSHIP_TERMS):
        return "contiene un término de titularidad"
    return None


def _check_text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise InvalidRecipientError(f"{field}: debe ser texto")
    problem = text_problem(value)
    if problem is not None:
        raise InvalidRecipientError(f"{field}: {problem}")
    return value


def is_municipality_code(value: object) -> bool:
    return isinstance(value, str) and _INE_RE.fullmatch(value) is not None


@dataclass(frozen=True)
class RecipientProvenance:
    """Dónde se verificó el órgano destinatario."""

    url: str  # https://, página institucional
    consulted_on: date
    licence: str  # literal de la página, no vacío

    def __post_init__(self) -> None:
        _check_text(self.url, "procedencia.url")
        if not self.url.startswith("https://") or len(self.url) <= len("https://"):
            raise InvalidRecipientError("procedencia.url: debe empezar por https://")
        if any(ch.isspace() for ch in self.url):
            raise InvalidRecipientError("procedencia.url: no puede tener espacios")
        if not isinstance(self.consulted_on, date):
            raise InvalidRecipientError("procedencia.consultado: debe ser una fecha")
        _check_text(self.licence, "procedencia.licencia")


@dataclass(frozen=True)
class Recipient:
    """Un destinatario de informes: un ayuntamiento o una entidad con sus competencias."""

    recipient_id: str
    kind: RecipientKind
    name: str
    unit: str | None
    parent_body: str | None
    competences: tuple[CompetenceArea, ...]
    municipalities: tuple[str, ...]
    provenance: RecipientProvenance

    def __post_init__(self) -> None:
        if (
            not isinstance(self.recipient_id, str)
            or len(self.recipient_id) > _RECIPIENT_ID_MAX
            or _RECIPIENT_ID_RE.fullmatch(self.recipient_id) is None
        ):
            raise InvalidRecipientError(
                f"id: no cumple ^[a-z0-9]+(-[a-z0-9]+)*$ (máximo {_RECIPIENT_ID_MAX} caracteres)"
            )
        if self.kind not in RECIPIENT_KINDS:
            raise InvalidRecipientError(f"tipo: valor no reconocido ({', '.join(RECIPIENT_KINDS)})")
        _check_text(self.name, "nombre")
        if self.unit is not None:
            _check_text(self.unit, "unidad")
        if self.parent_body is not None:
            _check_text(self.parent_body, "organo")
        self._check_competences()
        self._check_municipalities()
        if not isinstance(self.provenance, RecipientProvenance):
            raise InvalidRecipientError("procedencia: debe ser una procedencia")
        if self.kind == "ayuntamiento":
            self._check_municipality_recipient()

    def _check_competences(self) -> None:
        if not isinstance(self.competences, tuple) or not self.competences:
            raise InvalidRecipientError("competencias: debe ser una lista no vacía")
        for area in self.competences:
            if area not in COMPETENCE_AREAS:
                raise InvalidRecipientError(
                    f"competencias: valor no reconocido (válidos: {', '.join(COMPETENCE_AREAS)})"
                )
        if len(set(self.competences)) != len(self.competences):
            raise InvalidRecipientError("competencias: hay valores repetidos")
        ordered = tuple(sorted(self.competences, key=COMPETENCE_PRIORITY.index))
        if ordered != self.competences:
            raise InvalidRecipientError(
                "competencias: deben ir en el orden de prioridad "
                f"({', '.join(COMPETENCE_PRIORITY)})"
            )

    def _check_municipalities(self) -> None:
        if not isinstance(self.municipalities, tuple) or not self.municipalities:
            raise InvalidRecipientError("municipios: debe ser una lista no vacía")
        for code in self.municipalities:
            if not is_municipality_code(code):
                raise InvalidRecipientError("municipios: cada código INE tiene 5 dígitos")
        if len(set(self.municipalities)) != len(self.municipalities):
            raise InvalidRecipientError("municipios: hay códigos repetidos")
        if tuple(sorted(self.municipalities)) != self.municipalities:
            raise InvalidRecipientError("municipios: deben ir ordenados")

    def _check_municipality_recipient(self) -> None:
        if self.competences != ("caminos_municipales",):
            raise InvalidRecipientError(
                "competencias: un ayuntamiento solo tiene caminos_municipales"
            )
        if len(self.municipalities) != 1:
            raise InvalidRecipientError("municipios: un ayuntamiento tiene un único municipio")
        if not self.name.startswith(MUNICIPALITY_PREFIX) or self.name == MUNICIPALITY_PREFIX:
            raise InvalidRecipientError(
                f"nombre: un ayuntamiento se llama «{MUNICIPALITY_PREFIX}<municipio>»"
            )
        if self.unit is not None:
            raise InvalidRecipientError("unidad: un ayuntamiento no lleva unidad")
        if self.parent_body is not None:
            raise InvalidRecipientError("organo: un ayuntamiento no lleva órgano")


@dataclass(frozen=True)
class RecipientCatalog:
    """Catálogo de destinatarios, ordenado por `recipient_id` y sin ids repetidos."""

    recipients: tuple[Recipient, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.recipients, tuple):
            raise InvalidRecipientError("destinatarios: debe ser una lista")
        for recipient in self.recipients:
            if not isinstance(recipient, Recipient):
                raise InvalidRecipientError("destinatarios: cada elemento es un destinatario")
        ids = [recipient.recipient_id for recipient in self.recipients]
        if len(set(ids)) != len(ids):
            raise InvalidRecipientError("id: repetido")
        ordered = tuple(sorted(self.recipients, key=lambda recipient: recipient.recipient_id))
        object.__setattr__(self, "recipients", ordered)

    def candidates_for(self, area: CompetenceArea, municipality_code: str) -> tuple[Recipient, ...]:
        """Los destinatarios con `area` cuyo ámbito incluye el municipio, por id."""
        return tuple(
            recipient
            for recipient in self.recipients
            if area in recipient.competences and municipality_code in recipient.municipalities
        )


@dataclass(frozen=True)
class Competence:
    """Área competente de un tramo y la fuente que la decidió."""

    area: CompetenceArea
    deciding_source: SourceKind
    considered_sources: tuple[SourceKind, ...]  # únicas, sorted()


def resolve_competence(
    subject_source: SourceKind,
    corroborating_sources: Iterable[SourceKind] = (),
    table: Mapping[SourceKind, CompetenceArea | None] = SOURCE_COMPETENCE,
) -> Competence:
    """Área competente de un tramo a partir de las fuentes de su trazado.

    `subject_source` es la fuente del registro base del candidato; `corroborating_sources`,
    las de trazado que «aparecen» en su tabla de convergencia (las construye #570). Une
    las dos (sin repetir, `sorted()`), falla si alguna no está en `table`, descarta las que
    no deciden (`None`), falla si no queda ninguna y elige el área de menor índice en
    `COMPETENCE_PRIORITY`; la fuente decisiva es la menor de las que dan esa área. El
    resultado no depende del orden ni de las repeticiones."""
    considered = tuple(sorted({subject_source, *corroborating_sources}))
    for source in considered:
        if source not in table:
            raise CompetenceResolutionError(
                "fuente_sin_competencia_definida",
                f"la fuente {source} no tiene competencia definida en la tabla",
            )
    deciding = [(source, table[source]) for source in considered]
    with_area = [(source, area) for source, area in deciding if area is not None]
    if not with_area:
        raise CompetenceResolutionError(
            "sin_fuente_con_competencia",
            f"ninguna de las fuentes ({', '.join(considered)}) decide la competencia",
        )
    area = min((area for _, area in with_area), key=COMPETENCE_PRIORITY.index)
    deciding_source = min(source for source, source_area in with_area if source_area == area)
    return Competence(area=area, deciding_source=deciding_source, considered_sources=considered)


@dataclass(frozen=True)
class RecipientAssignment:
    """Destinatario principal y copias informativas de un tramo."""

    municipality_code: str
    competence: Competence
    principal: Recipient
    informative_copies: tuple[Recipient, ...]  # () o (ayuntamiento,)


def _single(catalog: RecipientCatalog, area: CompetenceArea, municipality_code: str) -> Recipient:
    found = catalog.candidates_for(area, municipality_code)
    if not found:
        raise CompetenceResolutionError(
            "sin_destinatario",
            f"ningún destinatario con {area} para el municipio {municipality_code}",
        )
    if len(found) > 1:
        raise CompetenceResolutionError(
            "destinatario_ambiguo",
            f"{len(found)} destinatarios con {area} para el municipio {municipality_code}",
        )
    return found[0]


def assign_recipients(
    competence: Competence, municipality_code: str, catalog: RecipientCatalog
) -> RecipientAssignment:
    """Principal = único destinatario con `competence.area` en el municipio; si el área lleva
    copia (`COPY_TO_MUNICIPALITY`), copia = único `caminos_municipales` del municipio, que
    debe ser un ayuntamiento. Nunca el mismo destinatario como principal y copia."""
    if not is_municipality_code(municipality_code):
        raise InvalidRecipientError("municipio: el código INE tiene 5 dígitos")
    principal = _single(catalog, competence.area, municipality_code)
    copies: tuple[Recipient, ...] = ()
    if COPY_TO_MUNICIPALITY[competence.area]:
        copy = _single(catalog, "caminos_municipales", municipality_code)
        if copy.kind != "ayuntamiento":
            raise CompetenceResolutionError(
                "copia_no_es_ayuntamiento",
                f"el destinatario de caminos_municipales del municipio {municipality_code} "
                "no es un ayuntamiento",
            )
        if copy.recipient_id != principal.recipient_id:
            copies = (copy,)
    return RecipientAssignment(
        municipality_code=municipality_code,
        competence=competence,
        principal=principal,
        informative_copies=copies,
    )
