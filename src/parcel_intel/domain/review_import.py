"""Lo común de importar decisiones del backoffice a `curated/` — historia #566, ADR de #513 §9.

Extraído de `backoffice_export.py` (#418) sin cambiar sus mensajes: la coherencia de la
`modalidad` de las decisiones de un elemento (candidato o tramo de indicio) con la tabla de
resolución, y la fusión por instante de lo importado con lo que ya hay en un fichero de
revisora. Los dos flujos lo envuelven con su propio error y su propio texto de elemento.

Los mensajes empiezan por la etiqueta del elemento (un id ya validado) y nunca repiten un valor
del fichero. Solo stdlib.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.review_resolution import REVIEW_TIEBREAKERS

ImportOutcome = Literal["nueva", "actualizada", "sin_cambios", "conservada"]

StalePolicy = Literal["fallar", "informar"]
"""Qué hacer con una decisión de huella caducada o de elemento ausente (historia #709): `fallar`
tumba el municipio (como siempre); `informar` la salta y la lista."""


@dataclass(frozen=True)
class StaleSplit[K]:
    """Claves de una exportación según su huella: vigentes, caducadas y ausentes. `stale` y
    `missing` van ordenadas y sin repetidos."""

    current: tuple[K, ...]
    stale: tuple[K, ...]
    missing: tuple[K, ...]


def split_by_fingerprint[K: (str, tuple[str, str])](
    keys_and_shas: Sequence[tuple[K, str]], fingerprints: Mapping[K, str]
) -> StaleSplit[K]:
    """Reparte las claves exportadas (con la huella que traen) contra las huellas actuales."""
    current: list[K] = []
    stale: set[K] = set()
    missing: set[K] = set()
    for key, sha in keys_and_shas:
        if key not in fingerprints:
            missing.add(key)
        elif fingerprints[key] != sha:
            stale.add(key)
        else:
            current.append(key)
    return StaleSplit(tuple(current), tuple(sorted(stale)), tuple(sorted(missing)))


class InvalidReviewImportError(ValueError):
    """Las decisiones de un elemento o su fusión no cumplen sus invariantes (sin valores)."""


class ExportedReviewDecision(Protocol):
    """Lo que `check_export_mode` necesita de una decisión exportada."""

    @property
    def decision(self) -> str: ...

    @property
    def reviewer(self) -> str: ...

    @property
    def decided_at(self) -> datetime: ...

    @property
    def mode(self) -> str: ...


def is_utc_second(value: object) -> bool:
    return (
        isinstance(value, datetime) and value.utcoffset() == timedelta(0) and value.microsecond == 0
    )


def is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _decision_order(decision: ExportedReviewDecision) -> tuple[datetime, str]:
    return (decision.decided_at, github_user_key(decision.reviewer))


@dataclass(frozen=True)
class CarriedReviewView:
    """Vista mínima de una copia trasladada de `curated/` (ADR 0148, #944): lo que
    `check_export_mode` necesita, con la `modalidad` del grupo exportado al que completa."""

    decision: str
    reviewer: str
    decided_at: datetime
    mode: str


_MODE_SIZE = {"simple": 1, "doble": 2, "desempate": 3}


def _one_mode(label: str, group: Sequence[ExportedReviewDecision], noun: str) -> str:
    modes = {d.mode for d in group}
    if len(modes) != 1:
        raise InvalidReviewImportError(
            f"{label}: las decisiones del {noun} tienen modalidades distintas"
        )
    (mode,) = modes
    return mode


def check_export_group(
    label: str,
    group: Sequence[ExportedReviewDecision],
    regime: str,
    noun: str = "candidato",
) -> None:
    """Comprobación del fichero por sí solo (#944): una sola modalidad y un grupo no mayor que el
    de su modalidad. Si el grupo está completo, la tabla entera; si es menor, la completa el caso
    de uso con las copias de `curated/` (`check_export_mode` con `carried`)."""
    mode = _one_mode(label, group, noun)
    if len(group) >= _MODE_SIZE.get(mode, 3):
        check_export_mode(label, group, regime, noun)


def check_export_mode(
    label: str,
    group: Sequence[ExportedReviewDecision],
    regime: str,
    noun: str = "candidato",
    carried: Sequence[ExportedReviewDecision] = (),
) -> None:
    """Coherencia de `modalidad` con las decisiones de su elemento (la tabla de `reconcile`).
    `label` es el id del elemento, ya validado; `noun` lo nombra en el mensaje de modalidades.
    `carried` son las copias vigentes que `curated/` traslada al elemento: la tabla se aplica a
    la unión y, por persona, gana la del grupo (#944)."""
    mode = _one_mode(label, group, noun)
    by_person = {github_user_key(d.reviewer): d for d in carried}
    by_person.update({github_user_key(d.reviewer): d for d in group})
    ordered = sorted(by_person.values(), key=_decision_order)
    if mode == "simple":
        if len(ordered) != 1:
            raise InvalidReviewImportError(f"{label}: simple con más de una decisión")
        if regime != "transicion":
            raise InvalidReviewImportError(f"{label}: simple con régimen doble")
    elif mode == "doble":
        if len(ordered) != 2:
            raise InvalidReviewImportError(f"{label}: doble sin exactamente dos decisiones")
        if ordered[0].decision != ordered[1].decision:
            raise InvalidReviewImportError(f"{label}: doble con decisiones distintas")
    else:
        if len(ordered) != 3:
            raise InvalidReviewImportError(f"{label}: desempate sin exactamente tres decisiones")
        first, second, third = ordered
        if first.decision == second.decision:
            raise InvalidReviewImportError(f"{label}: desempate sin disputa previa")
        if github_user_key(third.reviewer) not in REVIEW_TIEBREAKERS:
            raise InvalidReviewImportError(
                f"{label}: desempate de alguien fuera de la lista de desempate"
            )
        if not third.decided_at > second.decided_at:
            raise InvalidReviewImportError(
                f"{label}: el desempate debe ser posterior a las dos en disputa"
            )


def merge_by_instant[T](
    existing: Sequence[T],
    imported: Sequence[T],
    *,
    key: Callable[[T], str],
    instant: Callable[[T], datetime],
    same: Callable[[T, T], bool],
) -> tuple[tuple[T, ...], tuple[tuple[str, ImportOutcome], ...]]:
    """Fusiona lo importado con lo existente de una revisora (CA6 de #418, CA4 de #566): sin
    entrada → `nueva`; igual → `sin_cambios`; distinta y anterior → `actualizada`; distinta y
    posterior → `conservada`; distinta con el mismo instante → `InvalidReviewImportError`.
    Devuelve las entradas resultantes por clave y los resultados por clave. Las entradas de
    otras claves pasan tal cual."""
    by_key = {key(r): r for r in existing}
    outcomes: list[tuple[str, ImportOutcome]] = []
    for review in sorted(imported, key=key):
        name = key(review)
        current = by_key.get(name)
        if current is None:
            by_key[name] = review
            outcomes.append((name, "nueva"))
            continue
        if same(current, review):
            outcomes.append((name, "sin_cambios"))
            continue
        if instant(current) < instant(review):
            by_key[name] = review
            outcomes.append((name, "actualizada"))
        elif instant(current) > instant(review):
            outcomes.append((name, "conservada"))
        else:
            raise InvalidReviewImportError(
                f"{name}: entrada de revisiones/ distinta con el mismo instante que la exportada"
            )
    return tuple(by_key[k] for k in sorted(by_key)), tuple(outcomes)
