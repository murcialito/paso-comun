"""Documento `grupos_tramos_backoffice@1`: los pares de tramos contenidos de un municipio para la
cola del backoffice (historia #1024, hija A de #1018, ADR 0170).

Convierte la evaluación `tramo_contenido@1` en `grupos.json`, que va junto a `indice.json` de los
paquetes de indicios. Solo ids públicos de tramo, fracción con 2 decimales y metros enteros
(`floor(x + 0,5)`); sin geometría, sin ids `ti-…`, sin datos de parcela y sin fecha (para que la
huella del despliegue no cambie cada día). Las barreras son de lista blanca y espejan a
`validarGrupos` del Worker; sus mensajes llevan la ruta de la clave, nunca el valor. Solo stdlib.
"""

import math
import re
from collections.abc import Mapping, Sequence
from typing import Final

from parcel_intel.domain.indicio_containment import (
    CONTAINMENT_METHOD,
    CONTAINMENT_MIN_FRACTION,
    CONTAINMENT_MIN_RATIO,
    CONTAINMENT_MIN_SHORT_M,
    CONTAINMENT_TOLERANCE_M,
    ContainmentAssessment,
)
from parcel_intel.domain.indicio_package import TRAMO_ID_RE, ReviewableIndicio
from parcel_intel.domain.published_stretches import metres

INDICIO_GROUPS_FILE_NAME: Final = "grupos.json"
INDICIO_GROUPS_SCHEMA: Final = "grupos_tramos_backoffice@1"
INDICIO_GROUPS_MAX_BYTES: Final = 200_000

_DOCUMENT_KEYS: Final = (
    "esquema",
    "municipio",
    "metodo",
    "umbrales",
    "tramos_ambiguos",
    "grupos",
)
_THRESHOLD_KEYS: Final = (
    "fraccion_minima",
    "tolerancia_m",
    "longitud_minima_m",
    "proporcion_minima",
)
_GROUP_KEYS: Final = ("largo", "corto", "fraccion", "longitud_largo_m", "longitud_corto_m")
_KEY_RE: Final = re.compile(r"[a-z_]{1,30}")


def _number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def _thresholds() -> dict[str, int | float]:
    return {
        "fraccion_minima": _number(CONTAINMENT_MIN_FRACTION),
        "tolerancia_m": _number(CONTAINMENT_TOLERANCE_M),
        "longitud_minima_m": _number(CONTAINMENT_MIN_SHORT_M),
        "proporcion_minima": _number(CONTAINMENT_MIN_RATIO),
    }


def build_indicio_groups(
    assessment: ContainmentAssessment, items: Sequence[ReviewableIndicio]
) -> dict[str, object] | None:
    """El documento, o `None` si no hay pares. Los grupos van en el orden de `items` (el del
    índice) del largo; un tramo del par que no está en `items` es un error de programación."""
    if not assessment.pairs:
        return None
    order = {item.tramo_id: position for position, item in enumerate(items)}
    if any(p.long_id not in order or p.short_id not in order for p in assessment.pairs):
        raise ValueError("un tramo del grupo no está en el índice")
    pairs = sorted(assessment.pairs, key=lambda p: (order[p.long_id], order[p.short_id]))
    return {
        "esquema": INDICIO_GROUPS_SCHEMA,
        "municipio": assessment.municipality_code,
        "metodo": CONTAINMENT_METHOD,
        "umbrales": _thresholds(),
        "tramos_ambiguos": assessment.ambiguous,
        "grupos": [
            {
                "largo": p.long_id,
                "corto": p.short_id,
                "fraccion": min(1.0, max(0.0, round(p.fraction, 2))),
                "longitud_largo_m": metres(p.long_m),
                "longitud_corto_m": metres(p.short_m),
            }
            for p in pairs
        ],
    }


# --- Barrera --------------------------------------------------------------------------------


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _shown(key: str) -> str:
    """La clave en un mensaje solo si tiene forma de nombre de campo: nunca un valor colado."""
    return key if _KEY_RE.fullmatch(key) else "(clave no válida)"


def _object(value: object, keys: Sequence[str], path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path or 'documento'}: debe ser un objeto"]
    prefix = f"{path}." if path else ""
    found = [
        f"{prefix}{_shown(key)}: clave fuera de la lista blanca"
        for key in sorted(set(map(str, value)) - set(keys))
    ]
    found += [f"{prefix}{key}: falta" for key in keys if key not in value]
    return found


def _group_problems(value: object, path: str) -> list[str]:
    found = _object(value, _GROUP_KEYS, path)
    if not isinstance(value, dict):
        return found
    for key in ("largo", "corto"):
        tramo_id = value.get(key)
        if key in value and not (isinstance(tramo_id, str) and TRAMO_ID_RE.fullmatch(tramo_id)):
            found.append(f"{path}.{key}: debe ser un id público de tramo")
    if "largo" in value and value.get("largo") == value.get("corto"):
        found.append(f"{path}.largo: no puede ser el mismo tramo que corto")
    fraction = value.get("fraccion")
    if "fraccion" in value and not (
        _is_number(fraction)
        and CONTAINMENT_MIN_FRACTION - 0.005 <= fraction <= 1  # type: ignore[operator]
        and abs(fraction * 100 - round(fraction * 100)) < 1e-9  # type: ignore[operator]
    ):
        found.append(f"{path}.fraccion: debe ir de 0,9 a 1 con 2 decimales")
    for key in ("longitud_largo_m", "longitud_corto_m"):
        number = value.get(key)
        if key in value and not (_is_int(number) and number > 0):  # type: ignore[operator]
            found.append(f"{path}.{key}: debe ser un entero positivo")
    return found


def indicio_groups_problems(document: object) -> list[str]:
    """Última barrera de `grupos.json`: lista blanca exacta de claves y tipos en todos los
    niveles, `grupos` no vacío, y ningún tramo en dos grupos. Cada problema lleva la ruta,
    nunca el valor."""
    found = _object(document, _DOCUMENT_KEYS, "")
    if not isinstance(document, dict):
        return found
    if document.get("esquema") != INDICIO_GROUPS_SCHEMA:
        found.append(f"esquema: debe ser {INDICIO_GROUPS_SCHEMA}")
    municipality = document.get("municipio")
    if not (isinstance(municipality, str) and len(municipality) == 5 and municipality.isdigit()):
        found.append("municipio: debe ser un código INE de 5 dígitos")
    if document.get("metodo") != CONTAINMENT_METHOD:
        found.append(f"metodo: debe ser {CONTAINMENT_METHOD}")
    if "umbrales" in document:
        thresholds = document["umbrales"]
        found += _object(thresholds, _THRESHOLD_KEYS, "umbrales")
        if isinstance(thresholds, dict):
            expected = _thresholds()
            for key in _THRESHOLD_KEYS:
                value = thresholds.get(key)
                if key in thresholds and not (_is_number(value) and value == expected[key]):
                    found.append(f"umbrales.{key}: no es el de {CONTAINMENT_METHOD}")
    if "tramos_ambiguos" in document:
        ambiguous = document["tramos_ambiguos"]
        if not (isinstance(ambiguous, int) and not isinstance(ambiguous, bool) and ambiguous >= 0):
            found.append("tramos_ambiguos: debe ser un entero no negativo")
    groups = document.get("grupos")
    if "grupos" in document:
        if not isinstance(groups, list) or not groups:
            found.append("grupos: debe ser una lista no vacía")
        else:
            seen: set[str] = set()
            for position, group in enumerate(groups):
                found += _group_problems(group, f"grupos[{position}]")
                if not isinstance(group, dict):
                    continue
                for key in ("largo", "corto"):
                    tramo_id = group.get(key)
                    if isinstance(tramo_id, str) and TRAMO_ID_RE.fullmatch(tramo_id):
                        if tramo_id in seen:
                            found.append(f"grupos[{position}].{key}: tramo en más de un grupo")
                        seen.add(tramo_id)
    return found


def indicio_groups_index_problems(
    document: Mapping[str, object], index: Mapping[str, object]
) -> list[str]:
    """Casa `grupos.json` con el índice de indicios: mismo `municipio` y todo `largo` y `corto`
    está en el índice. Sin valores."""
    found: list[str] = []
    if document.get("municipio") != index.get("municipio"):
        found.append("grupos.json: municipio: no casa con el del índice")
    listed: set[object] = set()
    entries = index.get("indicios")
    if isinstance(entries, list):
        listed = {entry.get("tramo_id") for entry in entries if isinstance(entry, dict)}
    groups = document.get("grupos")
    if isinstance(groups, list):
        for position, group in enumerate(groups):
            if not isinstance(group, dict):
                continue
            found += [
                f"grupos.json: grupos[{position}].{key}: no está en el índice"
                for key in ("largo", "corto")
                if group.get(key) not in listed
            ]
    return found
