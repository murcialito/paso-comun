"""Intervalo de desaparición de un tramo a verificar — historia #252 (feature #201), ADR 0063.

Una persona mira las imágenes de comparación (#122, ADR 0042) y anota, **vuelo a vuelo**,
si el trazado se ve o no se ve. Este módulo calcula, con esas observaciones, entre qué dos
vuelos dejó de verse: «visible en A, no visible en B». Es evidencia visual, no la fecha de
un cierre.

- La unidad es el vuelo del manifiesto (`FLIGHTS`), no el año: SIGPAC u OLISTAT tienen un
  periodo. El orden y los años salen del `period` del vuelo.
- La **huella** de un vuelo (`series_fingerprint`) cubre las imágenes de todas las ventanas
  donde existe. Si cambia, la observación está caducada; si el candidato o el vuelo ya no
  están en la serie, huérfana (análogo a `candidate_review`, ADR 0047).
- Los mensajes de error nunca repiten el valor rechazado (el fichero es público).

Solo stdlib.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

from parcel_intel.domain.candidate_review import (
    is_candidate_id,
    is_sha256,
    note_problem,
)
from parcel_intel.domain.comparison_image import (
    FLIGHTS,
    ComparisonManifest,
    StretchComparison,
    attribution_for,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.domain.orthophoto import HistoricalVintage
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_comparison import (
    INCOHERENT,
    NOT_IN_MANIFEST,
    TOO_LONG,
    ComparisonNotPublishableError,
    check_comparison_coherent,
)

DISAPPEARANCE_POLICY = CriterionRef("intervalo_desaparicion", 1)
DISAPPEARANCE_TEXT = (
    "En la ortofoto de {A} el trazado se ve; en la de {B} ya no se ve. "
    "Es una observación visual sobre imágenes públicas, no dice cuándo ni por qué cambió."
)  # validado por el fundador en #210; no se cambia sin su visto bueno

ObservationState = Literal["visible", "no_visible", "no_concluyente"]
InconclusiveReason = Literal[
    "una_sola_observacion",
    "sin_observaciones_concluyentes",
    "ano_sin_observar",
    "reaparece",
    "periodos_solapados",
]
ObservationStatus = Literal["vigente", "caducada", "huerfana"]

_PERIOD_RE = re.compile(r"([0-9]{4})(?:-([0-9]{4}))?")


class InvalidYearObservationError(ValueError):
    """Una observación no cumple sus invariantes. El mensaje empieza por el `candidate_id`
    (o «observación» si el id no es válido) y nunca repite el valor rechazado."""


def vintage_label(vintage: HistoricalVintage) -> str:
    """`2009` -> «2009»; `"SIGPAC"` -> «SIGPAC»."""
    return str(vintage)


def vintage_from_label(label: str) -> HistoricalVintage | None:
    """El vuelo de `FLIGHTS` con esa etiqueta, o `None` si no es clave de `FLIGHTS`."""
    for vintage in FLIGHTS:
        if vintage_label(vintage) == label:
            return vintage
    return None


def period_years(period: str) -> tuple[int, int]:
    """`"2009"` -> (2009, 2009); `"1997-2003"` -> (1997, 2003); otra forma: `ValueError`."""
    match = _PERIOD_RE.fullmatch(period)
    if match is None:
        raise ValueError("el periodo debe ser AAAA o AAAA-AAAA")
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) is not None else start
    if end < start:
        raise ValueError("el periodo acaba antes de empezar")
    return start, end


@dataclass(frozen=True)
class YearObservation:
    """Observación de un vuelo de la serie de un candidato, tal como la escribió una persona."""

    candidate_id: str  # ^[0-9a-f]{16}$
    vintage: HistoricalVintage  # clave de FLIGHTS
    state: ObservationState
    reviewed_by: str  # usuario de GitHub
    reviewed_at: datetime  # con zona horaria
    image_sha256: str  # ^[0-9a-f]{64}$: la huella del vuelo (`series_fingerprint`)
    note: str | None = None

    def __post_init__(self) -> None:
        if not is_candidate_id(self.candidate_id):
            raise InvalidYearObservationError("observación: candidate_id no cumple ^[0-9a-f]{16}$")
        if self.vintage not in FLIGHTS:
            self._fail("vuelo desconocido")
        if self.state not in get_args(ObservationState):
            self._fail("estado de observación desconocido")
        if not is_github_user(self.reviewed_by):
            self._fail("necesita reviewed_by (usuario de GitHub)")
        if not isinstance(self.reviewed_at, datetime) or self.reviewed_at.tzinfo is None:
            self._fail("necesita reviewed_at con zona horaria")
        if not is_sha256(self.image_sha256):
            self._fail("imagen_sha256 debe ser 64 hex minúsculas")
        if self.note is not None:
            problem = note_problem(self.note)
            if problem is not None:
                self._fail(problem.replace("review_note", "nota"))

    def _fail(self, reason: str) -> None:
        raise InvalidYearObservationError(f"{self.candidate_id}: {reason}")


@dataclass(frozen=True)
class SeriesImage:
    window_index: int  # 0.. en el orden de `comparison.windows`
    url: str  # la URL canónica de la imagen (`provenance.url`)
    sha256: str


@dataclass(frozen=True)
class SeriesEntry:
    vintage: HistoricalVintage
    slot: str
    period: str
    start_year: int
    end_year: int
    attribution: str  # «Obra derivada de …»
    images: tuple[SeriesImage, ...]  # en orden de ventana; ≥ 1
    fingerprint: str  # `series_fingerprint(vintage, images)`


def series_fingerprint(vintage: HistoricalVintage, images: Sequence[SeriesImage]) -> str:
    """sha256 (64 hex) del JSON compacto de `{"vuelo": etiqueta, "imagenes": [[índice de
    ventana, sha256], …]}` (ADR 0063 §3). No entran la URL, la política ni la fecha de
    descarga: solo lo que se vio."""
    payload = {
        "vuelo": vintage_label(vintage),
        "imagenes": [[image.window_index, image.sha256] for image in images],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SeriesNotAvailableError(ValueError):
    """El tramo no tiene serie: demasiado largo o manifiesto incoherente. `reason` en
    castellano."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def comparison_series(
    stretch: MultiLineGeometry, comparison: StretchComparison
) -> tuple[SeriesEntry, ...]:
    """Vuelos con imagen en alguna ventana, por `(start_year, end_year, etiqueta)`.
    Antes comprueba que el manifiesto corresponde al tramo (la comprobación de #172);
    `tramo_demasiado_largo` o incoherente lanzan `SeriesNotAvailableError`."""
    if comparison.status == "tramo_demasiado_largo":
        raise SeriesNotAvailableError(TOO_LONG)
    try:
        check_comparison_coherent(stretch, comparison)
    except ComparisonNotPublishableError as error:
        raise SeriesNotAvailableError(INCOHERENT) from error
    by_vintage: dict[HistoricalVintage, list[SeriesImage]] = {}
    slots: dict[HistoricalVintage, str] = {}
    for index, window in enumerate(comparison.windows):
        for image in window.images:
            by_vintage.setdefault(image.vintage, []).append(
                SeriesImage(index, image.provenance.url, image.sha256)
            )
            slots.setdefault(image.vintage, image.slot)
    entries = []
    for vintage, images in by_vintage.items():
        period = FLIGHTS[vintage].period
        start, end = period_years(period)
        entries.append(
            SeriesEntry(
                vintage=vintage,
                slot=slots[vintage],
                period=period,
                start_year=start,
                end_year=end,
                attribution=attribution_for(vintage),
                images=tuple(images),
                fingerprint=series_fingerprint(vintage, images),
            )
        )
    entries.sort(key=lambda e: (e.start_year, e.end_year, vintage_label(e.vintage)))
    return tuple(entries)


@dataclass(frozen=True)
class IntervalEnd:
    entry: SeriesEntry
    observation: YearObservation


@dataclass(frozen=True)
class DisappearanceInterval:
    visible: IntervalEnd  # A: último «visible»
    not_visible: IntervalEnd  # B: primer «no visible»
    from_year: int  # A.start_year
    to_year: int  # B.end_year


@dataclass(frozen=True)
class NoChange:
    kind: Literal["sin_cambio", "no_visible_en_toda_la_serie"]


@dataclass(frozen=True)
class Inconclusive:
    reason: InconclusiveReason


@dataclass(frozen=True)
class NotObserved:
    """Sin ninguna observación."""


DisappearanceResult = DisappearanceInterval | NoChange | Inconclusive | NotObserved


def compute_interval(
    series: Sequence[SeriesEntry], observations: Sequence[YearObservation]
) -> DisappearanceResult:
    """Intervalo de desaparición con las observaciones vigentes de un candidato (ADR 0063 §5).

    Precondición: cada vuelo una vez y dentro de la serie; si no, `ValueError`. Reglas en
    orden: sin observaciones; menos de dos concluyentes; todas iguales; un «no visible»
    seguido de un «visible»; un vuelo entre A y B sin observación concluyente; periodos
    de A y B solapados; si no, intervalo `[inicio de A, fin de B]`. `no_concluyente`
    cuenta como sin observar."""
    index = {entry.vintage: position for position, entry in enumerate(series)}
    by_vintage: dict[HistoricalVintage, YearObservation] = {}
    for observation in observations:
        if observation.vintage not in index:
            raise ValueError("una observación es de un vuelo que no está en la serie")
        if observation.vintage in by_vintage:
            raise ValueError("un vuelo observado más de una vez")
        by_vintage[observation.vintage] = observation
    if not observations:
        return NotObserved()
    conclusive = [
        (position, by_vintage[entry.vintage])
        for position, entry in enumerate(series)
        if entry.vintage in by_vintage and by_vintage[entry.vintage].state != "no_concluyente"
    ]
    if not conclusive:
        return Inconclusive("sin_observaciones_concluyentes")
    if len(conclusive) == 1:
        return Inconclusive("una_sola_observacion")
    states = [obs.state for _, obs in conclusive]
    if all(state == "visible" for state in states):
        return NoChange("sin_cambio")
    if all(state == "no_visible" for state in states):
        return NoChange("no_visible_en_toda_la_serie")
    first_hidden = states.index("no_visible")
    if "visible" in states[first_hidden:]:
        return Inconclusive("reaparece")
    last_visible = max(i for i, state in enumerate(states) if state == "visible")
    a_position, a_obs = conclusive[last_visible]
    b_position, b_obs = conclusive[first_hidden]
    if any(
        series[position].vintage not in by_vintage
        or by_vintage[series[position].vintage].state == "no_concluyente"
        for position in range(a_position + 1, b_position)
    ):
        return Inconclusive("ano_sin_observar")
    a, b = series[a_position], series[b_position]
    if b.start_year < a.end_year:
        return Inconclusive("periodos_solapados")
    return DisappearanceInterval(
        visible=IntervalEnd(a, a_obs),
        not_visible=IntervalEnd(b, b_obs),
        from_year=a.start_year,
        to_year=b.end_year,
    )


@dataclass(frozen=True)
class CheckedObservation:
    observation: YearObservation
    status: ObservationStatus
    current_fingerprint: str | None  # None si huérfana


@dataclass(frozen=True)
class CandidateSeries:
    candidate_id: str
    series: tuple[SeriesEntry, ...] | None  # None: sin entrada en el manifiesto o sin serie
    unavailable_reason: str | None
    observations: tuple[CheckedObservation, ...]  # en orden de la serie y luego de vuelo
    result: DisappearanceResult  # con las vigentes; NotObserved si no hay serie


@dataclass(frozen=True)
class MunicipalObservationState:
    municipality_code: str
    candidates: tuple[CandidateSeries, ...]  # por candidate_id, todos los del fichero
    orphans: tuple[YearObservation, ...]  # de un candidato que no está en el fichero

    def stale(self) -> tuple[tuple[str, str], ...]:
        """(candidate_id, etiqueta del vuelo) de las observaciones caducadas."""
        return tuple(
            (c.candidate_id, vintage_label(o.observation.vintage))
            for c in self.candidates
            for o in c.observations
            if o.status == "caducada"
        )

    def orphan_keys(self) -> tuple[tuple[str, str], ...]:
        """(candidate_id, etiqueta) de las huérfanas, incluidas las de un vuelo que ya no
        está en la serie de su candidato."""
        inside = tuple(
            (c.candidate_id, vintage_label(o.observation.vintage))
            for c in self.candidates
            for o in c.observations
            if o.status == "huerfana"
        )
        outside = tuple(sorted((o.candidate_id, vintage_label(o.vintage)) for o in self.orphans))
        return inside + outside

    def is_current(self) -> bool:
        """Sin observaciones caducadas ni huérfanas."""
        return not self.stale() and not self.orphan_keys()


class StaleYearObservationError(Exception):
    """Hay observaciones caducadas (cambió la huella) o huérfanas (el candidato o el vuelo
    ya no existen). Los pares son (candidate_id, etiqueta del vuelo)."""

    def __init__(
        self,
        stale: Sequence[tuple[str, str]],
        orphans: Sequence[tuple[str, str]],
    ) -> None:
        super().__init__(
            "Observaciones por vuelo no vigentes; caducadas: "
            + (", ".join(f"{c} {v}" for c, v in stale) or "ninguna")
            + "; huérfanas: "
            + (", ".join(f"{c} {v}" for c, v in orphans) or "ninguna")
        )
        self.stale = tuple(stale)
        self.orphans = tuple(orphans)


def _series_for(
    stretch: MultiLineGeometry, comparison: StretchComparison | None
) -> tuple[tuple[SeriesEntry, ...] | None, str | None]:
    if comparison is None:
        return None, NOT_IN_MANIFEST
    try:
        return comparison_series(stretch, comparison), None
    except SeriesNotAvailableError as error:
        return None, error.reason


def reconcile_observations(
    report: MunicipalCutCandidateReport,
    manifest: ComparisonManifest,
    observations: Sequence[YearObservation],
) -> MunicipalObservationState:
    """Cruza los candidatos, la serie de cada uno y sus observaciones. Un par
    (`candidate_id`, vuelo) repetido lanza `InvalidYearObservationError`."""
    return reconcile_candidate_observations(
        report.municipality_code, report.candidates, manifest, observations
    )


def reconcile_candidate_observations(
    municipality_code: str,
    all_candidates: Sequence[CutCandidate],
    manifest: ComparisonManifest,
    observations: Sequence[YearObservation],
) -> MunicipalObservationState:
    """Lo mismo que `reconcile_observations`, desde los candidatos del fichero."""
    seen: set[tuple[str, HistoricalVintage]] = set()
    by_candidate: dict[str, list[YearObservation]] = {}
    for observation in observations:
        key = (observation.candidate_id, observation.vintage)
        if key in seen:
            raise InvalidYearObservationError(
                f"{observation.candidate_id}: vuelo repetido en las observaciones"
            )
        seen.add(key)
        by_candidate.setdefault(observation.candidate_id, []).append(observation)
    candidates: list[CandidateSeries] = []
    for candidate in sorted(all_candidates, key=lambda c: c.candidate_id):
        candidate_id = candidate.candidate_id
        series, reason = _series_for(candidate.stretch, manifest.stretch(candidate_id))
        own = by_candidate.get(candidate_id, [])
        fingerprints = {e.vintage: e.fingerprint for e in series or ()}
        order = {e.vintage: position for position, e in enumerate(series or ())}
        checked: list[CheckedObservation] = []
        for observation in sorted(
            own, key=lambda o: (order.get(o.vintage, len(order)), vintage_label(o.vintage))
        ):
            current = fingerprints.get(observation.vintage)
            if current is None:
                checked.append(CheckedObservation(observation, "huerfana", None))
            elif current != observation.image_sha256:
                checked.append(CheckedObservation(observation, "caducada", current))
            else:
                checked.append(CheckedObservation(observation, "vigente", current))
        valid = [c.observation for c in checked if c.status == "vigente"]
        result: DisappearanceResult = (
            compute_interval(series, valid) if series is not None else NotObserved()
        )
        candidates.append(CandidateSeries(candidate_id, series, reason, tuple(checked), result))
    present = {c.candidate_id for c in all_candidates}
    orphans = tuple(
        sorted(
            (o for o in observations if o.candidate_id not in present),
            key=lambda o: (o.candidate_id, vintage_label(o.vintage)),
        )
    )
    return MunicipalObservationState(municipality_code, tuple(candidates), orphans)


def check_observations_current(state: MunicipalObservationState) -> None:
    """Lanza `StaleYearObservationError` si hay caducadas o huérfanas (lo usa #253)."""
    if not state.is_current():
        raise StaleYearObservationError(state.stale(), state.orphan_keys())


@dataclass(frozen=True)
class PublishedIntervalEnd:
    """Un extremo del intervalo tal como sale al fichero: sin usuario, nota ni huella."""

    period: str
    slot: str
    attribution: str  # «Obra derivada de …»
    urls: tuple[str, ...]  # las de las imágenes de ese vuelo, en orden de ventana


@dataclass(frozen=True)
class PublishedDisappearance:
    """Bloque `desaparicion` de la ficha (historia #253, ADR 0063 §5)."""

    policy: str  # «intervalo_desaparicion v1»
    from_year: int
    to_year: int
    text: str  # `DISAPPEARANCE_TEXT` con solo los dos periodos
    visible: PublishedIntervalEnd
    not_visible: PublishedIntervalEnd


def _published_end(end: IntervalEnd) -> PublishedIntervalEnd:
    entry = end.entry
    return PublishedIntervalEnd(
        period=entry.period,
        slot=entry.slot,
        attribution=entry.attribution,
        urls=tuple(image.url for image in sorted(entry.images, key=lambda i: i.window_index)),
    )


def build_published_disappearance(interval: DisappearanceInterval) -> PublishedDisappearance:
    """El bloque publicable de un intervalo. El texto es la plantilla validada con solo los
    dos periodos; si casa con una palabra vetada, una referencia catastral o un localizador
    de parcela, lanza `ValueError`. La nota y el `reviewed_by` nunca llegan aquí."""
    visible = _published_end(interval.visible)
    not_visible = _published_end(interval.not_visible)
    text = DISAPPEARANCE_TEXT.format(A=visible.period, B=not_visible.period)
    if (
        banned_words_in(text)
        or CADASTRAL_REFERENCE_RE.search(text) is not None
        or PARCEL_LOCATOR_RE.search(text) is not None
    ):
        raise ValueError("el texto del intervalo de desaparición no es publicable")
    return PublishedDisappearance(
        policy=f"{DISAPPEARANCE_POLICY.identifier} v{DISAPPEARANCE_POLICY.version}",
        from_year=interval.from_year,
        to_year=interval.to_year,
        text=text,
        visible=visible,
        not_visible=not_visible,
    )
