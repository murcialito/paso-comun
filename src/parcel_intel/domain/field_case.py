"""Casos de campo para medir la precisión — historia #547, ADR 0125.

Un **caso de campo** es un elemento revisado a mano (indicio de franja o candidato a corte) con
estado efectivo `approved` o `rejected` (tabla `resolve_reviews`) y al menos una comprobación de
campo vigente `comprobado_en_campo` (ADR 0123). Aprobado = `positivo`; rechazado = `negativo`.
Salen de tramos que señaló el propio sistema: son **circulares** y solo miden la precisión,
nunca la cobertura. No se mezclan con `docs/validacion/casos.json` (congelado).

Un elemento que no es caso se cuenta fuera con **un** motivo cerrado (`ExclusionReason`, en
orden de prioridad); una comprobación caducada o huérfana se descarta y se cuenta aparte
(`DiscardReason`). Al fichero solo van los casos y los recuentos: nunca alias, notas, fotos,
día, `registrado_en`, `registro_id`, referencias catastrales ni polígonos de parcela.

Los mensajes de error empiezan por el id ya validado (o por «caso») y nunca repiten el valor
rechazado. Solo stdlib y `domain`.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, get_args

from parcel_intel.domain import discrepancy_policy, published_candidate
from parcel_intel.domain.candidate_review import CandidateReviewState, is_sha256
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy_criterion import METRIC_SRID
from parcel_intel.domain.field_check import (
    FIELD_COLLECTIONS,
    MONTH_RE,
    CheckedElement,
    FieldCheckState,
    FieldCollection,
    is_field_id,
)
from parcel_intel.domain.geometry import Line, MultiLineGeometry
from parcel_intel.domain.indicio_review import IndicioReviewState
from parcel_intel.domain.review_resolution import EffectiveStatus, ReviewMode

FieldLabel = Literal["positivo", "negativo"]
FieldCaseRole = Literal["revisora", "desempate"]
ExclusionReason = Literal[
    "en_disputa",
    "revision_caducada",
    "pendiente_segunda_revision",
    "sin_revision",
    "sin_geometria_lineal",
    "geometria_no_publicable",
    "no_comprobable",
    "sin_campo",
    "sin_comprobar",
]
"""En este orden = prioridad (CA2 de #547)."""
DiscardReason = Literal["campo_caducado", "campo_huerfano"]

FIELD_LABELS: Final[tuple[str, ...]] = get_args(FieldLabel)
FIELD_CASE_ROLES: Final[tuple[str, ...]] = get_args(FieldCaseRole)
EXCLUSION_REASONS: Final[tuple[ExclusionReason, ...]] = get_args(ExclusionReason)
DISCARD_REASONS: Final[tuple[DiscardReason, ...]] = get_args(DiscardReason)

FIELD_CASES_FORMAT: Final = "casos_campo@1"
FIELD_CASE_USE: Final = "precision"
"""Valor cerrado de la clave `uso` del fichero."""
FIELD_CASE_RESULT: Final = "comprobado_en_campo"
FIELD_CASE_MIN_EVALUABLE: Final = 10
"""Casos (positivos + negativos) por municipio para dar una cifra de precisión (ADR 0125 §9,
decidido por el fundador el 2026-12-08). Lo aplica #548."""
FIELD_CASE_DECIMALS: Final = 1
"""Decímetro, como `PUBLIC_ID_DECIMALS`."""
FIELD_CASE_CIRCULARITY: Final = (
    "Casos de campo: miden la precisión, no la cobertura "
    "(salen de tramos que señaló el propio sistema)."
)
"""Cabecera interna de la salida de `casos-campo`; no se publica."""

_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")
_COLLECTION_ORDER: Final[tuple[FieldCollection, ...]] = ("indicios", "candidatos")


class InvalidFieldCaseError(ValueError):
    """Un caso o un fichero de casos no cumple sus invariantes. El mensaje empieza por el id ya
    validado (o por «caso» / «casos») y nunca repite el valor rechazado."""


def _is_rounded(value: float) -> bool:
    return math.isfinite(value) and round(value, FIELD_CASE_DECIMALS) == value


def geometry_problem(geometry: MultiLineGeometry) -> str | None:
    """Motivo (sin valores) por el que una geometría no vale para un caso, o `None`."""
    if not isinstance(geometry, MultiLineGeometry) or geometry.srid != METRIC_SRID:
        return f"geometría debe ser MultiLineString en EPSG:{METRIC_SRID}"
    if not geometry.lines:
        return "geometría sin líneas"
    for number, line in enumerate(geometry.lines, start=1):
        if len(line) < 2:
            return f"línea {number} con menos de 2 puntos"
        for point in line:
            if len(point) != 2 or not all(
                isinstance(v, float | int) and not isinstance(v, bool) and _is_rounded(float(v))
                for v in point
            ):
                return f"línea {number}: coordenada no finita o con más de 1 decimal"
        if any(a == b for a, b in zip(line, line[1:], strict=False)):
            return f"línea {number}: puntos consecutivos repetidos"
        if line[0] == line[-1]:
            return f"línea {number}: es cerrada; debe ser abierta"
    return None


@dataclass(frozen=True)
class FieldCase:
    """Un caso etiquetado. Solo valores cerrados, la huella y la geometría métrica."""

    collection: FieldCollection
    element_id: str
    geometry: MultiLineGeometry
    label: FieldLabel
    month: str  # `AAAA-MM`: el último de las comprobaciones vigentes `comprobado_en_campo`
    role: FieldCaseRole
    fingerprint: str  # la huella actual del elemento
    result: Literal["comprobado_en_campo"] = "comprobado_en_campo"

    def __post_init__(self) -> None:
        if self.collection not in FIELD_COLLECTIONS:
            raise InvalidFieldCaseError("caso: colección desconocida")
        if not is_field_id(self.collection, self.element_id):
            raise InvalidFieldCaseError("caso: id no cumple el formato de su colección")
        problem = geometry_problem(self.geometry)
        if problem is not None:
            self._fail(problem)
        if self.label not in FIELD_LABELS:
            self._fail("etiqueta desconocida")
        if self.result != FIELD_CASE_RESULT:
            self._fail("resultado debe ser comprobado_en_campo")
        if not isinstance(self.month, str) or MONTH_RE.fullmatch(self.month) is None:
            self._fail("mes debe tener la forma AAAA-MM")
        if self.role not in FIELD_CASE_ROLES:
            self._fail("rol desconocido")
        if not is_sha256(self.fingerprint):
            self._fail("huella_sha256 debe ser 64 hex minúsculas")

    def _fail(self, reason: str) -> None:
        raise InvalidFieldCaseError(f"{self.element_id}: {reason}")

    @property
    def key(self) -> tuple[str, str]:
        return (self.collection, self.element_id)


@dataclass(frozen=True)
class FieldCaseExclusion:
    collection: FieldCollection
    element_id: str
    reason: ExclusionReason


@dataclass(frozen=True)
class DiscardedFieldCheck:
    """Una comprobación que no entra (sin alias: solo colección, id y motivo)."""

    collection: FieldCollection
    element_id: str
    reason: DiscardReason


@dataclass(frozen=True)
class CollectionSummary:
    positives: int
    negatives: int
    excluded: tuple[tuple[ExclusionReason, int], ...]  # todos los motivos, en orden, con 0
    discarded: tuple[tuple[DiscardReason, int], ...]  # los dos, en orden, con 0

    def __post_init__(self) -> None:
        if tuple(reason for reason, _ in self.excluded) != EXCLUSION_REASONS:
            raise InvalidFieldCaseError("casos: resumen sin todos los motivos en orden")
        if tuple(reason for reason, _ in self.discarded) != DISCARD_REASONS:
            raise InvalidFieldCaseError("casos: resumen sin todos los descartes en orden")
        counts = [self.positives, self.negatives]
        counts += [n for _, n in self.excluded] + [n for _, n in self.discarded]
        if any(not isinstance(n, int) or isinstance(n, bool) or n < 0 for n in counts):
            raise InvalidFieldCaseError("casos: recuento del resumen no válido")

    def excluded_count(self, reason: ExclusionReason) -> int:
        return dict(self.excluded)[reason]

    def discarded_count(self, reason: DiscardReason) -> int:
        return dict(self.discarded)[reason]


def _case_order(case: FieldCase) -> tuple[int, str]:
    return (FIELD_COLLECTIONS.index(case.collection), case.element_id)


@dataclass(frozen=True)
class FieldCaseFile:
    """Lo que se persiste en `curated/validacion/campo/<ine>.json`: ni ids excluidos ni alias."""

    municipality_code: str
    cases: tuple[FieldCase, ...]  # indicios y luego candidatos; dentro, por element_id
    summary: tuple[tuple[FieldCollection, CollectionSummary], ...]  # indicios, candidatos

    def __post_init__(self) -> None:
        if not isinstance(self.municipality_code, str) or not _MUNICIPALITY_RE.fullmatch(
            self.municipality_code
        ):
            raise InvalidFieldCaseError("casos: municipio no es un código INE de 5 dígitos")
        keys = [_case_order(case) for case in self.cases]
        if keys != sorted(keys):
            raise InvalidFieldCaseError("casos: no están ordenados por colección e id")
        if len(set(keys)) != len(keys):
            raise InvalidFieldCaseError("casos: (colección, id) repetido")
        if tuple(collection for collection, _ in self.summary) != FIELD_COLLECTIONS:
            raise InvalidFieldCaseError("casos: el resumen debe tener indicios y candidatos")
        for collection, summary in self.summary:
            labels = [c.label for c in self.cases if c.collection == collection]
            if (summary.positives, summary.negatives) != (
                labels.count("positivo"),
                labels.count("negativo"),
            ):
                raise InvalidFieldCaseError(f"casos: el resumen de {collection} no cuadra")

    def collection_summary(self, collection: FieldCollection) -> CollectionSummary:
        return dict(self.summary)[collection]


@dataclass(frozen=True)
class FieldCaseDerivation:
    """Lo que ve la CLI: el fichero y, solo aquí, los ids de los excluidos y los descartes."""

    file: FieldCaseFile
    exclusions: tuple[FieldCaseExclusion, ...]
    discarded: tuple[DiscardedFieldCheck, ...]


def field_case_role(mode: ReviewMode) -> FieldCaseRole:
    """`revisora` si el estado lo fija una revisión simple o doble; `desempate` si lo fija el
    desempate. Nunca el alias."""
    return "desempate" if mode == "desempate" else "revisora"


def last_checked_month(element: CheckedElement) -> str | None:
    """El último mes de las comprobaciones vigentes `comprobado_en_campo` (como
    `public_field_mark`); `None` si no hay ninguna."""
    months = [c.month for c in element.current() if c.result == FIELD_CASE_RESULT]
    return max(months) if months else None


def metric_case_geometry(
    lines: Sequence[Sequence[tuple[float, float]]],
) -> MultiLineGeometry | None:
    """Redondea a `FIELD_CASE_DECIMALS`, quita puntos consecutivos repetidos, abre una línea
    cerrada quitando su último punto y descarta las líneas de menos de 2 puntos. `None` si no
    queda ninguna."""
    kept: list[Line] = []
    for line in lines:
        points: list[tuple[float, float]] = []
        for x, y in line:
            if not (math.isfinite(x) and math.isfinite(y)):
                return None
            point = (round(float(x), FIELD_CASE_DECIMALS), round(float(y), FIELD_CASE_DECIMALS))
            if not points or points[-1] != point:
                points.append(point)
        if len(points) >= 3 and points[0] == points[-1]:
            points.pop()
        if len(points) >= 2:
            kept.append(tuple(points))
    if not kept:
        return None
    return MultiLineGeometry(tuple(kept), METRIC_SRID)


def candidate_geometry_publishable(candidate: CutCandidate) -> bool:
    """El trazado A está en `REDISTRIBUTABLE_SOURCES` y el municipio en
    `CANDIDATE_PUBLISHABLE_MUNICIPALITIES` (ADR 0048 §6 y §7). Lee las constantes en cada
    llamada."""
    return (
        candidate.subject.source.kind in discrepancy_policy.REDISTRIBUTABLE_SOURCES
        and candidate.municipality_code in published_candidate.CANDIDATE_PUBLISHABLE_MUNICIPALITIES
    )


@dataclass(frozen=True)
class _Element:
    collection: FieldCollection
    element_id: str
    fingerprint: str
    status: EffectiveStatus
    decided: bool  # alguna revisión decisiva
    mode: ReviewMode | None
    geometry: MultiLineGeometry | None
    publishable: bool


def _reason(element: _Element, checked: CheckedElement | None) -> ExclusionReason | None:
    """Motivo por el orden de prioridad de CA2, o `None` si es un caso."""
    if element.status == "en_disputa":
        return "en_disputa"
    if element.status == "stale":
        return "revision_caducada"
    if element.status == "proposed":
        return "pendiente_segunda_revision" if element.decided else "sin_revision"
    if element.geometry is None:
        return "sin_geometria_lineal" if element.publishable else "geometria_no_publicable"
    if checked is None or not checked.checks:
        return "sin_comprobar"
    if not checked.current():
        return "sin_campo"
    if last_checked_month(checked) is None:
        return "no_comprobable"
    return None


def _summary(
    collection: FieldCollection,
    cases: Sequence[FieldCase],
    exclusions: Sequence[FieldCaseExclusion],
    discarded: Sequence[DiscardedFieldCheck],
) -> CollectionSummary:
    labels = [c.label for c in cases if c.collection == collection]
    reasons = [e.reason for e in exclusions if e.collection == collection]
    drops = [d.reason for d in discarded if d.collection == collection]
    return CollectionSummary(
        positives=labels.count("positivo"),
        negatives=labels.count("negativo"),
        excluded=tuple((reason, reasons.count(reason)) for reason in EXCLUSION_REASONS),
        discarded=tuple((reason, drops.count(reason)) for reason in DISCARD_REASONS),
    )


def derive_field_cases(
    municipality_code: str,
    indicios: IndicioReviewState,
    indicio_lines: Mapping[str, MultiLineGeometry | None],
    candidates: CandidateReviewState | None,
    field: FieldCheckState,
) -> FieldCaseDerivation:
    """Deriva los casos de un municipio. Pura y determinista. `indicio_lines` da la geometría
    métrica de cada tramo publicado (`None`: solo polígonos); `candidates` es `None` si el
    municipio no tiene fichero de candidatos."""
    codes = [indicios.municipality_code, field.municipality_code]
    if candidates is not None:
        codes.append(candidates.municipality_code)
    if any(code != municipality_code for code in codes):
        raise InvalidFieldCaseError("casos: entrada de otro municipio")

    elements: list[_Element] = []
    for item in indicios.indicios:
        geometry = indicio_lines.get(item.tramo_id)
        elements.append(
            _Element(
                "indicios",
                item.tramo_id,
                item.fingerprint,
                item.status,
                bool(item.used),
                item.mode,
                geometry,
                True,
            )
        )
    for reviewed in candidates.candidates if candidates is not None else ():
        candidate = reviewed.candidate
        publishable = candidate_geometry_publishable(candidate)
        elements.append(
            _Element(
                "candidatos",
                candidate.candidate_id,
                reviewed.fingerprint,
                reviewed.status,
                bool(reviewed.used),
                reviewed.mode,
                metric_case_geometry(candidate.stretch.lines) if publishable else None,
                publishable,
            )
        )

    known = {(e.collection, e.element_id) for e in elements}
    checked_by_key = {(c.collection, c.element_id): c for c in field.elements}
    if any(key not in known for key in checked_by_key):
        raise InvalidFieldCaseError("casos: comprobación de un elemento sin revisión cruzada")

    cases: list[FieldCase] = []
    exclusions: list[FieldCaseExclusion] = []
    for element in elements:
        checked = checked_by_key.get((element.collection, element.element_id))
        if not element.decided and checked is None:
            continue  # ni revisión decisiva ni comprobaciones: no se cuenta
        reason = _reason(element, checked)
        if reason is not None:
            exclusions.append(FieldCaseExclusion(element.collection, element.element_id, reason))
            continue
        assert checked is not None and element.geometry is not None and element.mode is not None
        month = last_checked_month(checked)
        assert month is not None
        cases.append(
            FieldCase(
                collection=element.collection,
                element_id=element.element_id,
                geometry=element.geometry,
                label="positivo" if element.status == "approved" else "negativo",
                month=month,
                role=field_case_role(element.mode),
                fingerprint=element.fingerprint,
            )
        )

    discarded: list[DiscardedFieldCheck] = [
        DiscardedFieldCheck(element.collection, element.element_id, "campo_caducado")
        for element in field.elements
        for _ in element.stale()
    ]
    discarded.extend(
        DiscardedFieldCheck(orphan.check.collection, orphan.check.element_id, "campo_huerfano")
        for orphan in field.orphans
    )
    ordered_cases = tuple(sorted(cases, key=_case_order))
    ordered_exclusions = tuple(
        sorted(
            exclusions,
            key=lambda e: (FIELD_COLLECTIONS.index(e.collection), e.element_id),
        )
    )
    ordered_discarded = tuple(
        sorted(
            discarded,
            key=lambda d: (FIELD_COLLECTIONS.index(d.collection), d.element_id, d.reason),
        )
    )
    summary = tuple(
        (collection, _summary(collection, ordered_cases, ordered_exclusions, ordered_discarded))
        for collection in _COLLECTION_ORDER
    )
    file = FieldCaseFile(municipality_code, ordered_cases, summary)
    return FieldCaseDerivation(file, ordered_exclusions, ordered_discarded)


def stale_field_cases(
    file: FieldCaseFile, current: Mapping[tuple[str, str], str]
) -> tuple[FieldCase, ...]:
    """Los casos `caso_caducado`: su elemento ya no existe o su huella cambió (CA5; lo usa
    #548). `current` es (colección, id) -> huella actual."""
    return tuple(case for case in file.cases if current.get(case.key) != case.fingerprint)
