"""Informe interno de reglas candidatas (`informe_candidatas_reglas@1`) — historia #1048, ADR de
#1041 §6.

Un documento JSON con **lista blanca** de claves y una **barrera de valores**: ninguna cadena puede
tener la forma de un id de tramo o de indicio (16 hex), de un id `ti-…`, de unas coordenadas, de
una referencia catastral ni de una ruta (`/` o `\\`), y solo las huellas de la procedencia pueden
ser un sha256 (64 hex). Un documento que no pasa no se escribe, con un texto fijo. Sin fecha: la
procedencia temporal la dan las huellas, y dos ejecuciones con la misma entrada dan los mismos
bytes. Solo stdlib.
"""

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.indicio_review import IndicioReviewSet
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.review_signals import SIGNAL_CATALOGUE, SIGNALS_VERSION, UNUSED_SIGNALS
from parcel_intel.domain.rule_mining import (
    ACTIVE_RULES,
    MINING_METHOD,
    ConditionStats,
    MiningThresholds,
    ReviewAccounting,
    RuleEvaluation,
    RuleMiningError,
    StretchRecord,
    TargetResult,
    impact_of,
)

REPORT_FORMAT: Final = "informe_candidatas_reglas@1"
REPORT_NOTICE: Final = (
    "Informe interno. Condiciones candidatas, no activas: ninguna cambia la cola ni lo publicado."
)
REPORT_SOURCES: Final = (
    "revisiones de indicios (curated)",
    "colección revisable de discrepancias",
)
REPORT_LICENCE: Final = (
    "Derivado de las decisiones y capas del proyecto (CC BY 4.0); informe interno, no se publica."
)
CANDIDATE_STATE: Final = "candidata_no_activa"
NEAR_MISS_STATE: Final = "descartada"
BARRIER_FAILED: Final = "el informe no pasa la barrera de ids, coordenadas, referencias y rutas"

_TRAMO_ID = re.compile(r"[0-9a-f]{16}")
_TI_ID = re.compile(r"(?<![a-z0-9])ti-")
_COORDINATES = re.compile(r"-?\d+[.,]\d+\D{1,4}-?\d+[.,]\d+")
_HASH = re.compile(r"[0-9a-f]{64}")
_MUNICIPALITY_KEY = re.compile(r"[0-9]{5}")
_ENTRY_KEY = re.compile(r"[a-z0-9_]{1,32}")


def reviews_fingerprint(sets: Sequence[IndicioReviewSet]) -> str:
    """sha256 del JSON canónico y ordenado de (tramo, indicio, review, revisora, fecha, huella,
    calificativos) de las revisiones. Sin `review_note`: la nota no entra en ninguna huella."""
    rows = sorted(
        [
            review.tramo_id,
            review.indicio,
            "aprobado" if review.status == "approved" else "rechazado",
            github_user_key(review.reviewed_by),
            review.reviewed_at.isoformat(),
            review.indicio_sha256,
            list(review.qualifiers),
        ]
        for review_set in sets
        for review in review_set.reviews
    )
    text = json.dumps(rows, separators=(",", ":"), ensure_ascii=True, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class EntryReport:
    """Lo que el informe necesita de una entrada: su procedencia, su recuento y sus tramos."""

    name: str
    municipalities: tuple[str, ...]
    publication_fingerprints: Mapping[str, str]
    reviews_fingerprint: str
    accounting: ReviewAccounting
    records: tuple[StretchRecord, ...]


def _ratio(value: Fraction | None) -> float | None:
    return None if value is None else round(value.numerator / value.denominator, 4)


def _candidate(
    item: ConditionStats, target: str, entries: Sequence[EntryReport], with_impact: bool
) -> dict[str, object]:
    document: dict[str, object] = {
        "condicion": [{"senal": name, "valor": value} for name, value in item.condition],
        "descripcion": item.description,
        "cubre_objetivo": item.covers_target,
        "cubre_resto": item.covers_rest,
        "soporte": item.support,
        "precision": _ratio(item.precision),
        "estado": CANDIDATE_STATE if with_impact else NEAR_MISS_STATE,
    }
    if with_impact:
        impacts: dict[str, object] = {}
        for entry in entries:
            impact = impact_of(item.condition, target, entry.records)
            impacts[entry.name] = {
                "cambiarian_de_estado": impact.would_change,
                "rechazos_que_coinciden": impact.matching_rejections,
                "aprobados_que_se_perderian": impact.lost_approvals,
                "pendientes_afectados": impact.pending_affected,
            }
        document["impacto"] = impacts
    return document


def _objective(result: TargetResult, entries: Sequence[EntryReport]) -> dict[str, object]:
    return {
        "objetivo": result.target,
        "casos": result.cases,
        "resto": result.rest,
        "tasa_base": _ratio(result.base_rate),
        "condiciones_evaluadas": result.evaluated,
        "descartes": {
            "soporte": result.discarded_support,
            "precision": result.discarded_precision,
            "redundancia": result.discarded_redundancy,
        },
        "candidatas": [_candidate(c, result.target, entries, True) for c in result.proposed],
        "truncadas": result.truncated,
        "descartadas_cercanas": [
            _candidate(c, result.target, entries, False) for c in result.near_misses
        ],
        "motivo_vacio": result.empty_reason,
    }


def _rule(rule_method: str, evaluations: Sequence[RuleEvaluation]) -> dict[str, object]:
    rule = next(e.rule for e in evaluations if e.rule.method == rule_method)
    return {
        "metodo": rule.method,
        "historia": rule.story,
        "retira": rule.removes,
        "condicion": [{"senal": name, "valor": value} for name, value in rule.condition],
        "resultados": {
            e.entry: {
                "resultado": e.result,
                "motivo": e.reason,
                "cubre_objetivo": e.covers_target,
                "cubre_resto": e.covers_rest,
            }
            for e in evaluations
            if e.rule.method == rule_method
        },
    }


def rule_candidate_report_document(
    entries: Sequence[EntryReport],
    results: Sequence[TargetResult],
    evaluations: Sequence[RuleEvaluation],
    thresholds: MiningThresholds,
) -> dict[str, object]:
    """El informe como documento. Pasa por `validate_report_document` antes de salir."""
    document: dict[str, object] = {
        "formato": REPORT_FORMAT,
        "metodo": MINING_METHOD,
        "aviso": REPORT_NOTICE,
        "procedencia": {
            "fuentes": list(REPORT_SOURCES),
            "entradas": [
                {
                    "nombre": entry.name,
                    "municipios": list(entry.municipalities),
                    "huella_publicacion": dict(entry.publication_fingerprints),
                    "huella_revisiones": entry.reviews_fingerprint,
                }
                for entry in entries
            ],
            "licencia": REPORT_LICENCE,
        },
        "umbrales": {
            "soporte_minimo": thresholds.min_support,
            "precision_minima": _ratio(thresholds.min_precision),
            "maximo": thresholds.maximum,
            "umbral_validado": False,
        },
        "catalogo_senales": {
            "version": SIGNALS_VERSION,
            "senales": [
                {
                    "nombre": spec.name,
                    "descripcion": spec.label,
                    "valores": [
                        {"valor": value, "etiqueta": spec.label_of(value)} for value in spec.values
                    ],
                }
                for spec in SIGNAL_CATALOGUE
            ],
        },
        "senales_no_usadas": [{"senal": name, "motivo": reason} for name, reason in UNUSED_SIGNALS],
        "recuento_decisiones": {
            entry.name: {"leidas": entry.accounting.read, **entry.accounting.classes()}
            for entry in entries
        },
        "objetivos": [_objective(result, entries) for result in results],
        "reglas_activas": [_rule(rule.method, evaluations) for rule in ACTIVE_RULES],
    }
    validate_report_document(document)
    return document


# --- Lista blanca y barrera ---------------------------------------------------------------


@dataclass(frozen=True)
class _Obj:
    keys: Mapping[str, object]
    optional: frozenset[str] = frozenset()  # claves que pueden faltar


@dataclass(frozen=True)
class _Map:
    key: re.Pattern[str]
    value: object


@dataclass(frozen=True)
class _List:
    item: object


class _Text:
    """Cadena que pasa por la barrera."""


class _Hash:
    """Un sha256: la única cadena que puede tener 64 hex (las huellas de la procedencia)."""


class _Int:
    pass


class _Ratio:
    """Número real o null."""


class _Flag:
    pass


_TEXT, _HASH_NODE, _INT, _RATIO, _FLAG = _Text(), _Hash(), _Int(), _Ratio(), _Flag()


@dataclass(frozen=True)
class _Optional:
    node: object


_CONDITION = _List(_Obj({"senal": _TEXT, "valor": _TEXT}))
_CANDIDATE = _Obj(
    {
        "condicion": _CONDITION,
        "descripcion": _TEXT,
        "cubre_objetivo": _INT,
        "cubre_resto": _INT,
        "soporte": _INT,
        "precision": _RATIO,
        "estado": _TEXT,
        "impacto": _Map(
            _ENTRY_KEY,
            _Obj(
                {
                    "cambiarian_de_estado": _INT,
                    "rechazos_que_coinciden": _INT,
                    "aprobados_que_se_perderian": _INT,
                    "pendientes_afectados": _INT,
                }
            ),
        ),
    },
    optional=frozenset({"impacto"}),
)
_SCHEMA = _Obj(
    {
        "formato": _TEXT,
        "metodo": _TEXT,
        "aviso": _TEXT,
        "procedencia": _Obj(
            {
                "fuentes": _List(_TEXT),
                "entradas": _List(
                    _Obj(
                        {
                            "nombre": _TEXT,
                            "municipios": _List(_TEXT),
                            "huella_publicacion": _Map(_MUNICIPALITY_KEY, _HASH_NODE),
                            "huella_revisiones": _HASH_NODE,
                        }
                    )
                ),
                "licencia": _TEXT,
            }
        ),
        "umbrales": _Obj(
            {
                "soporte_minimo": _INT,
                "precision_minima": _RATIO,
                "maximo": _INT,
                "umbral_validado": _FLAG,
            }
        ),
        "catalogo_senales": _Obj(
            {
                "version": _TEXT,
                "senales": _List(
                    _Obj(
                        {
                            "nombre": _TEXT,
                            "descripcion": _TEXT,
                            "valores": _List(_Obj({"valor": _TEXT, "etiqueta": _TEXT})),
                        }
                    )
                ),
            }
        ),
        "senales_no_usadas": _List(_Obj({"senal": _TEXT, "motivo": _TEXT})),
        "recuento_decisiones": _Map(_ENTRY_KEY, _Map(re.compile(r"[a-z_]{1,32}"), _INT)),
        "objetivos": _List(
            _Obj(
                {
                    "objetivo": _TEXT,
                    "casos": _INT,
                    "resto": _INT,
                    "tasa_base": _RATIO,
                    "condiciones_evaluadas": _INT,
                    "descartes": _Obj({"soporte": _INT, "precision": _INT, "redundancia": _INT}),
                    "candidatas": _List(_CANDIDATE),
                    "truncadas": _INT,
                    "descartadas_cercanas": _List(_CANDIDATE),
                    "motivo_vacio": _Optional(_TEXT),
                }
            )
        ),
        "reglas_activas": _List(
            _Obj(
                {
                    "metodo": _TEXT,
                    "historia": _INT,
                    "retira": _FLAG,
                    "condicion": _CONDITION,
                    "resultados": _Map(
                        _ENTRY_KEY,
                        _Obj(
                            {
                                "resultado": _TEXT,
                                "motivo": _Optional(_TEXT),
                                "cubre_objetivo": _Optional(_INT),
                                "cubre_resto": _Optional(_INT),
                            }
                        ),
                    ),
                }
            )
        ),
    }
)


def _fail() -> RuleMiningError:
    return RuleMiningError(BARRIER_FAILED)


def _text_ok(value: str) -> bool:
    return not (
        _TRAMO_ID.search(value)
        or _TI_ID.search(value)
        or _COORDINATES.search(value)
        or CADASTRAL_REFERENCE_RE.search(value.upper())
        or "/" in value
        or "\\" in value
    )


def _check(value: object, node: object) -> None:
    if isinstance(node, _Optional):
        if value is not None:
            _check(value, node.node)
        return
    if isinstance(node, _Text):
        if not isinstance(value, str) or not _text_ok(value):
            raise _fail()
    elif isinstance(node, _Hash):
        if not isinstance(value, str) or _HASH.fullmatch(value) is None:
            raise _fail()
    elif isinstance(node, _Int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise _fail()
    elif isinstance(node, _Ratio):
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise _fail()
    elif isinstance(node, _Flag):
        if not isinstance(value, bool):
            raise _fail()
    elif isinstance(node, _List):
        if not isinstance(value, list):
            raise _fail()
        for item in value:
            _check(item, node.item)
    elif isinstance(node, _Map):
        if not isinstance(value, dict):
            raise _fail()
        for key, item in value.items():
            if not isinstance(key, str) or node.key.fullmatch(key) is None or not _text_ok(key):
                raise _fail()
            _check(item, node.value)
    elif isinstance(node, _Obj):
        if not isinstance(value, dict):
            raise _fail()
        required = set(node.keys) - node.optional
        if not set(value) <= set(node.keys) or not required <= set(value):
            raise _fail()
        for key, item in value.items():
            _check(item, node.keys[key])
    else:  # pragma: no cover - esquema mal escrito
        raise _fail()


def validate_report_document(document: object) -> None:
    """Lista blanca de claves y barrera de valores. `RuleMiningError` con texto fijo."""
    _check(document, _SCHEMA)


def render_report(document: Mapping[str, object]) -> str:
    """JSON ordenado, `ensure_ascii=False`, sangría 2 y salto final: estable byte a byte."""
    validate_report_document(document)
    return json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
