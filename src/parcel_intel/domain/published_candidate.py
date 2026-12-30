"""Tramos a verificar publicables de un municipio (historia #170, ADR 0048).

Parte de los candidatos a corte (#128) reconciliados con su revisión humana (#168) y
deja, de cada candidato **aprobado** y vigente, solo el tramo del trazado A, la ficha
validada de #169 (`build_candidate_card`) y un identificador público propio. Junto a la
capa va el resumen de la medición de #111, ya redactado: cifras enteras y «no
calculable», nunca un decimal que se pueda leer como 0 %.

Nada de aquí sale de parcelas: ni geometría, ni atributos, ni referencias. El
identificador público solo usa datos que ya se publican (método, municipio, fuente y
tramo), así que no se puede invertir hacia nada que no esté en el fichero. El dominio no
conoce EPSG:4326: el tramo sigue en EPSG:25830. Solo stdlib.
"""

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final, Literal, get_args

from parcel_intel.domain.cadastre_codes import verified_municipality_names
from parcel_intel.domain.candidate_review import (
    CandidateReviewState,
    check_candidate_approvals_current,
)
from parcel_intel.domain.comparison_image import ComparisonManifest
from parcel_intel.domain.comparison_series import SeriesManifest
from parcel_intel.domain.convergence import ConvergenceTable
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.disappearance import (
    DisappearanceInterval,
    PublishedDisappearance,
    YearObservation,
    build_published_disappearance,
    check_observations_current,
    reconcile_candidate_observations,
)
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.discrepancy_policy import REDISTRIBUTABLE_SOURCES
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_candidate_card import PublicCandidateCard, build_candidate_card
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_comparison import (
    IMAGE_ALT_TEXT,
    ComparisonNotes,
    ComparisonNotPublishableError,
    PublishedComparison,
    build_published_comparison,
    check_comparison_manifest,
)
from parcel_intel.domain.published_convergence import (
    ConvergenceNotes,
    PublishedConvergence,
    convergence_notes,
    publish_convergence,
)
from parcel_intel.domain.published_series import (
    PublishedRecorrido,
    RecorridoNotes,
    build_recorrido,
    check_series_manifest,
)

CANDIDATE_LAYER_ID: Final = "candidatos"
CANDIDATE_LAYER_SOURCE = "Paso Común, tramos por comprobar revisados por una persona"
CANDIDATE_LAYER_LICENSE = "CC BY 4.0"  # ADR 0035 §2: datos derivados publicados
PUBLIC_ID_DECIMALS = 1  # decímetro

CANDIDATE_PUBLISHABLE_MUNICIPALITIES: Mapping[str, str] = MappingProxyType(
    dict(verified_municipality_names())
)
"""Únicos municipios cuyos candidatos se publican: derivado de `CADASTRE_MUNICIPALITIES`
(`domain/cadastre_codes.py`), solo los `verificado`. El nombre es el del límite del IGN y
debe coincidir con el de las otras capas del índice (`build_index` falla si no). Añadir uno
es pasarlo a `verificado` tras la comprobación local registrada en `REGISTRY.md` (enmienda
del ADR 0048 §7, historia #511)."""

# --- Textos del resumen de la medición (literales del ADR 0048 §3). -----------------
MEASUREMENT_COVERAGE = (
    "Casos de validación señalados: {senalados} de {evaluables} evaluables ({cobertura})."
)
MEASUREMENT_PRECISION = (
    "Tramos que casan con un caso: {aciertos} de {evaluables} evaluables; "
    "precisión como cota inferior: {precision}."
)
MEASUREMENT_SCOPE_ONE = "Solo 1 caso en el ámbito, no es una estadística."
MEASUREMENT_SCOPE = "Solo {casos} casos en el ámbito, no es una estadística."
MEASUREMENT_DATE = "Medición del {fecha} con el conjunto {conjunto} y el método {metodo}."
NOT_COMPUTABLE = "no calculable"
REVIEWED_BY_HAND = (
    "Revisado por una persona: cada tramo publicado lo ha aprobado al menos una persona tras "
    "mirarlo; "
    "la marca de cada tramo dice cuántas."
)

# Modalidad de revisión de cada tramo publicado (historia #244, ADR 0048 y 0068): conjunto
# cerrado y texto fijo, sin nombres ni fechas (aprobado por el fundador el 2026-11-29).
PublishedReviewMode = Literal["simple", "doble", "desempate"]
REVIEW_MODE_TEXTS: Mapping[str, str] = MappingProxyType(
    {
        "simple": "Revisión simple: aprobado por una persona.",
        "doble": "Doble revisión: aprobado por dos personas de forma independiente.",
        "desempate": "Revisión con desempate: dos revisoras discreparon y una tercera decidió.",
    }
)

LOWER_BOUND = "inferior"


@dataclass(frozen=True)
class MeasurementReport:
    """Lo que se lee del informe de `medir-candidatos` (#111), sin interpretar."""

    label: str | None  # "etiqueta"
    frozen: bool  # "congelado"
    run_date: date  # "fecha"
    candidate_methods: tuple[str, ...]  # "metodo_candidatos", p. ej. ("candidato_corte@1",)
    total_cases: int  # "casos_total"
    out_of_scope_cases: int  # "no_evaluables.por_motivo.fuera_del_ambito" (0 si falta)
    evaluable_cases: int  # "cobertura.casos_evaluables"
    flagged_cases: int  # "cobertura.casos_senalados"
    coverage: float | None  # "cobertura.valor"
    evaluable_candidates: int  # "precision.candidatos_evaluables"
    hit_candidates: int  # "precision.candidatos_acertados"
    precision: float | None  # "precision.valor"
    precision_bound: str  # "precision.cota"


@dataclass(frozen=True)
class MeasurementSummary:
    """El resumen ya redactado: lo que sale al fichero."""

    run_date: date
    validation_label: str
    method: str  # "candidato_corte v1", como la ficha
    cases_in_scope: int  # total_cases - out_of_scope_cases
    evaluable_cases: int
    flagged_cases: int
    evaluable_candidates: int
    hit_candidates: int
    coverage_text: str  # "50 %" o "no calculable"
    precision_text: str
    texts: tuple[str, ...]  # COVERAGE, PRECISION, SCOPE, DATE, en ese orden


class MeasurementNotUsableError(ValueError):
    """El informe de medición no sirve para publicar. `reason` va en castellano."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _method_label(method: CriterionRef) -> str:
    return f"{method.identifier} v{method.version}"


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def _percent(numerator: int, denominator: int) -> str:
    """«N %» redondeado a entero (mitad hacia arriba) desde los recuentos, o
    «no calculable» si el denominador es 0."""
    if denominator == 0:
        return NOT_COMPUTABLE
    return f"{math.floor(100 * numerator / denominator + 0.5)} %"


def _check_ratio(name: str, value: float | None, numerator: int, denominator: int) -> None:
    if denominator == 0:
        if value is not None:
            raise MeasurementNotUsableError(
                f"el informe de medición da un valor de {name} con 0 evaluables"
            )
        return
    if value is None or value != round(numerator / denominator, 4):
        raise MeasurementNotUsableError(
            f"el informe de medición tiene un valor de {name} que no cuadra con sus recuentos"
        )


def summarize_measurement(report: MeasurementReport, method: CriterionRef) -> MeasurementSummary:
    """Resumen publicable del informe, o `MeasurementNotUsableError` (nunca un resumen a
    medias) si no es de un conjunto congelado, no trae etiqueta, no mide exactamente el
    método de los candidatos o sus cifras no cuadran (ADR 0048 §2)."""
    if not report.frozen:
        raise MeasurementNotUsableError(
            "el informe de medición no es de un conjunto congelado; "
            "vuelve a medir con el conjunto vigente"
        )
    if not report.label:
        raise MeasurementNotUsableError("el informe de medición no trae la etiqueta del conjunto")
    expected = f"{method.identifier}@{method.version}"
    if report.candidate_methods != (expected,):
        measured = ", ".join(report.candidate_methods) or "ningún método"
        raise MeasurementNotUsableError(
            f"el informe mide {measured} y los candidatos son {expected}"
        )
    if report.precision_bound != LOWER_BOUND:
        raise MeasurementNotUsableError("la precisión del informe no es una cota inferior")
    counts = (
        report.total_cases,
        report.out_of_scope_cases,
        report.evaluable_cases,
        report.flagged_cases,
        report.evaluable_candidates,
        report.hit_candidates,
    )
    if any(count < 0 for count in counts):
        raise MeasurementNotUsableError("el informe de medición tiene recuentos negativos")
    if report.flagged_cases > report.evaluable_cases:
        raise MeasurementNotUsableError("el informe señala más casos de los evaluables")
    if report.hit_candidates > report.evaluable_candidates:
        raise MeasurementNotUsableError("el informe da más aciertos que candidatos evaluables")
    if report.out_of_scope_cases > report.total_cases:
        raise MeasurementNotUsableError("el informe da más casos fuera del ámbito que casos")
    _check_ratio("cobertura", report.coverage, report.flagged_cases, report.evaluable_cases)
    _check_ratio("precisión", report.precision, report.hit_candidates, report.evaluable_candidates)

    method_label = _method_label(method)
    cases_in_scope = report.total_cases - report.out_of_scope_cases
    coverage_text = _percent(report.flagged_cases, report.evaluable_cases)
    precision_text = _percent(report.hit_candidates, report.evaluable_candidates)
    scope = (
        MEASUREMENT_SCOPE_ONE
        if cases_in_scope == 1
        else MEASUREMENT_SCOPE.format(casos=cases_in_scope)
    )
    texts = (
        MEASUREMENT_COVERAGE.format(
            senalados=report.flagged_cases,
            evaluables=report.evaluable_cases,
            cobertura=coverage_text,
        ),
        MEASUREMENT_PRECISION.format(
            aciertos=report.hit_candidates,
            evaluables=report.evaluable_candidates,
            precision=precision_text,
        ),
        scope,
        MEASUREMENT_DATE.format(
            fecha=_format_date(report.run_date), conjunto=report.label, metodo=method_label
        ),
    )
    return MeasurementSummary(
        run_date=report.run_date,
        validation_label=report.label,
        method=method_label,
        cases_in_scope=cases_in_scope,
        evaluable_cases=report.evaluable_cases,
        flagged_cases=report.flagged_cases,
        evaluable_candidates=report.evaluable_candidates,
        hit_candidates=report.hit_candidates,
        coverage_text=coverage_text,
        precision_text=precision_text,
        texts=texts,
    )


@dataclass(frozen=True)
class PublishedCandidate:
    public_id: str  # 16 hex, o 16 hex + "-N"
    stretch: MultiLineGeometry  # EPSG:25830, el tramo del trazado A (nunca de parcela)
    card: PublicCandidateCard  # build_candidate_card(candidate) tal cual
    provenance: Provenance  # la del trazado A (cumple HasProvenance para la puerta)
    comparison: PublishedComparison  # imágenes de comparación (#172, ADR 0049)
    convergence: PublishedConvergence  # tabla de convergencia (#315, ADR 0057), sin id interno
    disappearance: PublishedDisappearance | None = None  # intervalo de desaparición (#253)
    review_mode: PublishedReviewMode = "simple"  # modalidad de revisión (#244)
    recorrido: PublishedRecorrido | None = None  # serie completa de vuelos (#879, ADR 0155)

    def __post_init__(self) -> None:
        if self.review_mode not in get_args(PublishedReviewMode):
            raise ValueError("modalidad de revisión no válida")


@dataclass(frozen=True)
class CandidateLayerPublication:
    municipality_code: str
    municipality_name: str
    method: str  # "candidato_corte v1"
    measurement: MeasurementSummary
    content: PublishableLayer[PublishedCandidate]  # name = "candidatos/<ine>"
    comparison_notes: ComparisonNotes  # bloque `comparacion` de la colección (#172)
    convergence_notes: ConvergenceNotes  # bloque `convergencia` del .procedencia.json (#315)
    recorrido_notes: RecorridoNotes | None = None  # tabla de vuelos del recorrido (#879)

    def __post_init__(self) -> None:
        """O todos los tramos llevan recorrido y hay notas, o ninguno (ADR 0155 §1); con
        tantas ventanas como en `comparison`."""
        for item in self.content.items:
            if (item.recorrido is None) != (self.recorrido_notes is None):
                raise ValueError("el recorrido y su tabla de vuelos van juntos o no van")
            if item.recorrido is not None and len(item.recorrido.windows) != len(
                item.comparison.windows
            ):
                raise ValueError("el recorrido debe tener tantas ventanas como las imágenes")


@dataclass(frozen=True)
class CandidateLayerBuild:
    publication: CandidateLayerPublication
    approved: int
    proposed: int  # propuestos sin publicar y sin ninguna revisión decisiva
    rejected: int
    pending_second: int = 0  # con una sola revisión en régimen de doble revisión (#244)
    disputed: int = 0  # en disputa: dos revisoras discrepan y falta el desempate (#244)

    def count_by_mode(self) -> tuple[int, int, int]:
        """Publicados por modalidad: (simple, doble, desempate)."""
        items = self.publication.content.items
        return (
            sum(1 for item in items if item.review_mode == "simple"),
            sum(1 for item in items if item.review_mode == "doble"),
            sum(1 for item in items if item.review_mode == "desempate"),
        )


NO_CONVERGENCE_TABLE = "sin tabla de convergencia"


class CandidateConvergenceMissingError(ValueError):
    """Un aprobado no tiene tabla de convergencia (historia #315). `reason` es un texto fijo
    (el motivo de `BuildConvergenceTablesUseCase`), nunca un mensaje ajeno."""

    def __init__(self, municipality_code: str, candidate_id: str, reason: str) -> None:
        super().__init__(f"{municipality_code}: el candidato {candidate_id}: {reason}")
        self.code = municipality_code
        self.candidate_id = candidate_id
        self.reason = reason


class CandidatesNotPublishableError(ValueError):
    """Los candidatos de un municipio no se pueden publicar. `reason` en castellano."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"{municipality_code}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


def public_candidate_id(candidate: CutCandidate) -> str:
    """Identificador público de un tramo a verificar, sin sufijo de colisión (ADR 0048 §4).

    No usa el `trail_id` (puede ser una referencia de Catastro), ni el `candidate_id`, ni
    la huella, ni la confianza: solo método, municipio, fuente del trazado A y tramo a
    0,1 m en EPSG:25830, que ya se publican."""
    payload = {
        "metodo": [candidate.method.identifier, candidate.method.version],
        "municipio": candidate.municipality_code,
        "fuente": candidate.subject.source.kind,
        "tramo": [
            [
                [round(x, PUBLIC_ID_DECIMALS) + 0.0, round(y, PUBLIC_ID_DECIMALS) + 0.0]
                for x, y in line
            ]
            for line in candidate.stretch.lines
        ],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def public_candidate_ids(approved: Sequence[CutCandidate]) -> dict[str, str]:
    """`candidate_id` → id público (con el sufijo `-N` de colisión) de los aprobados
    vigentes de un municipio, tomados en orden de `candidate_id` (ADR 0048 §4). Lo usan la
    capa publicada y el dossier (#192) para que el id coincida con el del visor."""
    seen: dict[str, int] = {}
    ids: dict[str, str] = {}
    for candidate in approved:
        base = public_candidate_id(candidate)
        seen[base] = seen.get(base, 0) + 1
        ids[candidate.candidate_id] = base if seen[base] == 1 else f"{base}-{seen[base]}"
    return ids


NO_APPROVED_CANDIDATES_REASON = "ningún candidato aprobado"
"""Motivo cuando el municipio no tiene ningún tramo aprobado (señal `no_approved`, #831)."""


def check_approved_publishable(
    state: CandidateReviewState,
    manifest: ComparisonManifest,
    series: SeriesManifest | None = None,
) -> None:
    """Las comprobaciones de #170 y #172 sobre los aprobados, sin la tabla de convergencia:
    revisiones vigentes, manifiesto utilizable, al menos un aprobado y, por aprobado,
    fuente redistribuible, licencia de la ficha e imágenes publicables. Lanza los mismos
    errores que `build_candidate_layer`; el caso de uso la llama antes de leer ninguna
    capa (CA12 de #315). Con `series` (#879, ADR 0155), también el recorrido de cada uno."""
    code = state.municipality_code
    check_candidate_approvals_current(state)
    check_comparison_manifest(manifest, code)
    notes = check_series_manifest(series, code, IMAGE_ALT_TEXT) if series is not None else None
    approved = state.approved()
    if not approved:
        raise CandidatesNotPublishableError(code, NO_APPROVED_CANDIDATES_REASON)
    for candidate in approved:
        _card_and_comparison(code, candidate, manifest)
        if series is not None and notes is not None:
            _recorrido(code, candidate, manifest, series, notes)


def _recorrido(
    code: str,
    candidate: CutCandidate,
    manifest: ComparisonManifest,
    series: SeriesManifest,
    notes: RecorridoNotes,
) -> PublishedRecorrido:
    comparison = manifest.stretch(candidate.candidate_id)
    if comparison is None:  # ya lo ha comprobado `_card_and_comparison`
        raise CandidatesNotPublishableError(code, f"el candidato {candidate.candidate_id}")
    try:
        return build_recorrido(comparison, series.stretch(candidate.candidate_id), notes)
    except ComparisonNotPublishableError as error:
        raise CandidatesNotPublishableError(
            code, f"el candidato {candidate.candidate_id}: {error.reason}"
        ) from error


def _card_and_comparison(
    code: str, candidate: CutCandidate, manifest: ComparisonManifest
) -> tuple[PublicCandidateCard, PublishedComparison]:
    if candidate.subject.source.kind not in REDISTRIBUTABLE_SOURCES:
        raise CandidatesNotPublishableError(
            code,
            f"el candidato {candidate.candidate_id} tiene un trazado de una fuente "
            "no redistribuible",
        )
    card = build_candidate_card(candidate)
    if card.omission_notice is not None:
        raise CandidatesNotPublishableError(
            code,
            f"el candidato {candidate.candidate_id} tiene un trazado sin licencia "
            "declarada; la ficha no puede citar su fuente",
        )
    try:
        comparison = build_published_comparison(
            candidate.stretch, manifest.stretch(candidate.candidate_id)
        )
    except ComparisonNotPublishableError as error:
        raise CandidatesNotPublishableError(
            code, f"el candidato {candidate.candidate_id}: {error.reason}"
        ) from error
    return card, comparison


def build_candidate_layer(
    state: CandidateReviewState,
    measurement: MeasurementSummary,
    municipality_name: str,
    manifest: ComparisonManifest,
    tables: Mapping[str, ConvergenceTable],
    table_failures: Mapping[str, str],
    observations: Sequence[YearObservation] = (),
    series: SeriesManifest | None = None,
) -> CandidateLayerBuild:
    """Capa publicable con los candidatos aprobados vigentes de `state`, en orden de
    `candidate_id`.

    Lanza `StaleCandidateApprovalError` si hay aprobaciones caducadas o revisiones
    huérfanas; `CandidatesNotPublishableError` si no hay ningún aprobado o uno tiene un
    trazado de fuente no redistribuible o sin licencia declarada;
    `MissingCatastroDateError` si la ficha no puede citar a Catastro; y
    `NotRedistributableError` (la puerta de ADR 0028) si la procedencia de un trazado A
    no es `PUBLIC`. Un aprobado no publicable hace fallar el municipio: no se omite.

    Las imágenes salen de `manifest` (#172, ADR 0049): `ComparisonManifestNotUsableError`
    si el manifiesto entero no sirve; `CandidatesNotPublishableError` con el
    `candidate_id` si las de un aprobado faltan o no casan con su tramo.

    La tabla de convergencia (#315, ADR 0057) sale de `tables`, por `candidate_id`, y se
    mira DESPUÉS de lo anterior, así que sus mensajes no cambian. Un aprobado sin tabla
    lanza `CandidateConvergenceMissingError` con el motivo de `table_failures`;
    `ConvergenceNotPublishableError` si una tabla no pasa la barrera.

    Las observaciones por vuelo (#253, ADR 0063) se cruzan tras las comprobaciones de #170
    y #172: `StaleYearObservationError` si alguna, de cualquier candidato del fichero, está
    caducada o huérfana. Un aprobado con intervalo lleva `disappearance`; sin él, `None`.

    Con `series` (el manifiesto v3 de #860; #879, ADR 0155), cada tramo lleva `recorrido` y la
    publicación su tabla de vuelos: `ComparisonManifestNotUsableError` si el v3 entero no
    sirve; `CandidatesNotPublishableError` con el `candidate_id` si el de un aprobado falta o
    no casa con el v2. Sin `series`, ni uno ni otra."""
    code = state.municipality_code
    check_candidate_approvals_current(state)
    notes = check_comparison_manifest(manifest, code)
    recorrido_notes = (
        check_series_manifest(series, code, IMAGE_ALT_TEXT) if series is not None else None
    )
    approved = state.approved()
    if not approved:
        raise CandidatesNotPublishableError(code, NO_APPROVED_CANDIDATES_REASON)
    items: list[PublishedCandidate] = []
    used: list[ConvergenceTable] = []
    public_ids = public_candidate_ids(approved)
    observed = reconcile_candidate_observations(
        code, [c.candidate for c in state.candidates], manifest, observations
    )
    check_observations_current(observed)
    results = {c.candidate_id: c.result for c in observed.candidates}
    modes = {c.candidate.candidate_id: c.mode for c in state.candidates}
    for candidate in approved:
        card, comparison = _card_and_comparison(code, candidate, manifest)
        recorrido = (
            _recorrido(code, candidate, manifest, series, recorrido_notes)
            if series is not None and recorrido_notes is not None
            else None
        )
        mode = modes[candidate.candidate_id]
        if mode is None:
            raise CandidatesNotPublishableError(
                code, f"el candidato {candidate.candidate_id} no tiene modalidad de revisión"
            )
        result = results.get(candidate.candidate_id)
        table = tables.get(candidate.candidate_id)
        if table is None:
            raise CandidateConvergenceMissingError(
                code,
                candidate.candidate_id,
                table_failures.get(candidate.candidate_id, NO_CONVERGENCE_TABLE),
            )
        convergence = publish_convergence(table)
        used.append(table)
        items.append(
            PublishedCandidate(
                public_id=public_ids[candidate.candidate_id],
                stretch=candidate.stretch,
                card=card,
                provenance=candidate.subject.source.provenance,
                comparison=comparison,
                convergence=convergence,
                disappearance=(
                    build_published_disappearance(result)
                    if isinstance(result, DisappearanceInterval)
                    else None
                ),
                review_mode=mode,
                recorrido=recorrido,
            )
        )
    content = PublishableLayer[PublishedCandidate](
        name=f"{CANDIDATE_LAYER_ID}/{code}", items=tuple(items)
    )
    return CandidateLayerBuild(
        publication=CandidateLayerPublication(
            municipality_code=code,
            municipality_name=municipality_name,
            method=measurement.method,
            measurement=measurement,
            content=content,
            comparison_notes=notes,
            convergence_notes=convergence_notes(used),
            recorrido_notes=recorrido_notes,
        ),
        approved=len(items),
        proposed=sum(1 for c in state.candidates if c.status == "proposed" and not c.used),
        rejected=sum(1 for c in state.candidates if c.status == "rejected"),
        pending_second=sum(1 for c in state.candidates if c.status == "proposed" and c.used),
        disputed=sum(1 for c in state.candidates if c.status == "en_disputa"),
    )
