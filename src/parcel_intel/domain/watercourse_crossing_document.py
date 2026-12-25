"""Documento `cruces_cauce_backoffice@1`/`@2`: los tramos con cruce de cauce de un municipio para
la cola del backoffice (historia #1011, hija B de #1006, ADR 0169 §4; `@2` en #1023, ADR 0170).

Convierte la señal `cruce_cauce` en `cauces.json`, que va junto a `indice.json` de los
paquetes de indicios. Un municipio con algún tramo `transversal` escribe `@2` (todos sus cruces,
con `tipo` y `metros_banda`); sin transversales escribe el `@1` de siempre, byte a byte.
Solo ids públicos de tramo, fracción con 2 decimales y metros enteros (`floor(x + 0,5)`); sin
geometría, sin ids de franja y sin la fecha de cálculo (para que la huella del despliegue no
cambie cada día). La barrera `watercourse_crossings_problems` es de lista blanca por esquema y
espeja a `validarCauces` del Worker (#1010, #1022); sus mensajes llevan la ruta de la clave,
nunca el valor. Solo stdlib.
"""

import math
import re
from collections.abc import Mapping, Sequence
from typing import Final

from parcel_intel.domain.indicio_package import TRAMO_ID_RE, ReviewableIndicio, _text_problems
from parcel_intel.domain.published_stretches import metres
from parcel_intel.domain.watercourse_crossing import (
    MIN_INSIDE_FRACTION,
    MIN_INSIDE_M,
    THRESHOLDS_VALIDATED,
    TRANSVERSAL_BAND_M,
    TRANSVERSAL_MIN_BAND_FRACTION,
    TRANSVERSAL_MIN_LENGTH_M,
    WATERCOURSE_CROSSING_METHOD,
    WATERCOURSE_CROSSING_METHOD_V1,
    WatercourseCrossingAssessment,
)

WATERCOURSE_CROSSINGS_FILE_NAME: Final = "cauces.json"
WATERCOURSE_CROSSINGS_SCHEMA: Final = "cruces_cauce_backoffice@1"
WATERCOURSE_CROSSINGS_SCHEMA_V2: Final = "cruces_cauce_backoffice@2"
_METHOD_BY_SCHEMA: Final = {
    WATERCOURSE_CROSSINGS_SCHEMA: WATERCOURSE_CROSSING_METHOD_V1,
    WATERCOURSE_CROSSINGS_SCHEMA_V2: WATERCOURSE_CROSSING_METHOD,
}
CROSSING_KINDS: Final = ("a_lo_largo", "transversal")
WATERCOURSE_CROSSINGS_MAX_BYTES: Final = 200_000
WATERCOURSE_NAME_MAX: Final = 120

_DOCUMENT_KEYS: Final = ("esquema", "municipio", "metodo", "umbrales", "capa", "tramos")
_THRESHOLD_KEYS: Final = {
    WATERCOURSE_CROSSINGS_SCHEMA: ("fraccion_minima", "metros_minimos", "validados"),
    WATERCOURSE_CROSSINGS_SCHEMA_V2: (
        "fraccion_minima",
        "metros_minimos",
        "banda_m",
        "fraccion_banda_minima",
        "longitud_minima_m",
        "validados",
    ),
}
_LAYER_KEYS: Final = ("sha256", "fecha_descarga")
_STRETCH_KEYS: Final = {
    WATERCOURSE_CROSSINGS_SCHEMA: ("tramo_id", "fraccion", "metros_dentro", "longitud_m", "cauce"),
    WATERCOURSE_CROSSINGS_SCHEMA_V2: (
        "tramo_id",
        "tipo",
        "fraccion",
        "metros_dentro",
        "metros_banda",
        "longitud_m",
        "cauce",
    ),
}
_SHA256_RE: Final = re.compile(r"[0-9a-f]{64}")
_DATE_RE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_KEY_RE: Final = re.compile(r"[a-z_]{1,30}")


def _number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def _safe_name(name: str | None) -> str | None:
    """El nombre del cauce, o `None` si no cabe en el documento o la barrera de texto de los
    paquetes de indicios lo rechazaría (el documento nunca debe tirar el empaquetado)."""
    if name is None or not name.strip() or len(name) > WATERCOURSE_NAME_MAX:
        return None
    return None if _text_problems(name, "cauce") else name


def build_watercourse_crossings(
    assessment: WatercourseCrossingAssessment, items: Sequence[ReviewableIndicio]
) -> dict[str, object] | None:
    """El documento, o `None` si no hay capa o ningún tramo es `cruce_cauce`. Con algún
    `transversal` es `@2` con todos los cruces; si no, el `@1` de siempre (solo `a_lo_largo`). Los
    tramos van en el orden de `items` (el del índice); un tramo de la señal que no está en
    `items` es un error de programación."""
    layer = assessment.layer
    if layer is None:
        return None
    all_crossings = {s.tramo_id: s for s in assessment.stretches if s.status == "cruce_cauce"}
    v2 = any(s.kind == "transversal" for s in all_crossings.values())
    crossing = (
        all_crossings if v2 else {k: s for k, s in all_crossings.items() if s.kind == "a_lo_largo"}
    )
    if not crossing:
        return None
    ordered = [item.tramo_id for item in items if item.tramo_id in crossing]
    if len(ordered) != len(crossing):
        raise ValueError("un tramo de la señal no está en el índice")
    stretches: list[dict[str, object]] = []
    for tramo_id in ordered:
        stretch = crossing[tramo_id]
        length = metres(stretch.length_m)
        inside = min(metres(stretch.inside_m or 0.0), length)
        entry: dict[str, object] = {
            "tramo_id": tramo_id,
            "fraccion": min(1.0, max(0.0, round(stretch.fraction or 0.0, 2))),
            "metros_dentro": inside,
            "longitud_m": length,
            "cauce": _safe_name(stretch.watercourse),
        }
        if v2:
            band = min(max(metres(stretch.band_m or 0.0), inside), length)
            entry = {
                "tramo_id": tramo_id,
                "tipo": stretch.kind,
                "fraccion": entry["fraccion"],
                "metros_dentro": inside,
                "metros_banda": band,
                "longitud_m": length,
                "cauce": entry["cauce"],
            }
        stretches.append(entry)
    thresholds: dict[str, object] = {
        "fraccion_minima": _number(MIN_INSIDE_FRACTION),
        "metros_minimos": _number(MIN_INSIDE_M),
    }
    if v2:
        thresholds["banda_m"] = _number(TRANSVERSAL_BAND_M)
        thresholds["fraccion_banda_minima"] = _number(TRANSVERSAL_MIN_BAND_FRACTION)
        thresholds["longitud_minima_m"] = _number(TRANSVERSAL_MIN_LENGTH_M)
    thresholds["validados"] = THRESHOLDS_VALIDATED
    schema = WATERCOURSE_CROSSINGS_SCHEMA_V2 if v2 else WATERCOURSE_CROSSINGS_SCHEMA
    return {
        "esquema": schema,
        "municipio": assessment.municipality_code,
        "metodo": _METHOD_BY_SCHEMA[schema],
        "umbrales": thresholds,
        "capa": {"sha256": layer.sha256, "fecha_descarga": layer.downloaded_on.isoformat()},
        "tramos": stretches,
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


def _stretch_problems(value: object, path: str, schema: str) -> list[str]:
    found = _object(value, _STRETCH_KEYS[schema], path)
    if not isinstance(value, dict):
        return found
    tramo_id = value.get("tramo_id")
    if "tramo_id" in value and not (isinstance(tramo_id, str) and TRAMO_ID_RE.fullmatch(tramo_id)):
        found.append(f"{path}.tramo_id: debe ser un id público de tramo")
    fraction = value.get("fraccion")
    if "fraccion" in value and not (
        _is_number(fraction)
        and 0 <= fraction <= 1  # type: ignore[operator]
        and abs(fraction * 100 - round(fraction * 100)) < 1e-9  # type: ignore[operator]
    ):
        found.append(f"{path}.fraccion: debe ir de 0 a 1 con 2 decimales")
    for key in ("metros_dentro", "longitud_m"):
        number = value.get(key)
        if key in value and not (_is_int(number) and number >= 0):  # type: ignore[operator]
            found.append(f"{path}.{key}: debe ser un entero no negativo")
    inside, length = value.get("metros_dentro"), value.get("longitud_m")
    if _is_int(inside) and _is_int(length) and inside > length:  # type: ignore[operator]
        found.append(f"{path}.metros_dentro: no puede pasar de longitud_m")
    if schema == WATERCOURSE_CROSSINGS_SCHEMA_V2:
        if "tipo" in value and value["tipo"] not in CROSSING_KINDS:
            found.append(f"{path}.tipo: debe ser a_lo_largo o transversal")
        band = value.get("metros_banda")
        if "metros_banda" in value and not (_is_int(band) and band >= 0):  # type: ignore[operator]
            found.append(f"{path}.metros_banda: debe ser un entero no negativo")
        elif _is_int(band) and _is_int(inside) and _is_int(length):
            if band < inside or band > length:  # type: ignore[operator]
                found.append(f"{path}.metros_banda: debe estar entre metros_dentro y longitud_m")
    if "cauce" in value:
        name = value["cauce"]
        if name is None:
            pass
        elif not isinstance(name, str) or not 1 <= len(name) <= WATERCOURSE_NAME_MAX:
            found.append(f"{path}.cauce: debe ser texto de 1 a {WATERCOURSE_NAME_MAX} o null")
        else:
            found += _text_problems(name, f"{path}.cauce")
    return found


def watercourse_crossings_problems(document: object) -> list[str]:
    """Última barrera de `cauces.json`: lista blanca exacta de claves y tipos en todos los
    niveles, `tramos` no vacío y sin ids repetidos, y la barrera de texto de los paquetes en el
    nombre del cauce. Cada problema lleva la ruta, nunca el valor."""
    found = _object(document, _DOCUMENT_KEYS, "")
    if not isinstance(document, dict):
        return found
    schema = document.get("esquema")
    if not isinstance(schema, str) or schema not in _METHOD_BY_SCHEMA:
        found.append(
            f"esquema: debe ser {WATERCOURSE_CROSSINGS_SCHEMA} o {WATERCOURSE_CROSSINGS_SCHEMA_V2}"
        )
        return found
    municipality = document.get("municipio")
    if not (isinstance(municipality, str) and len(municipality) == 5 and municipality.isdigit()):
        found.append("municipio: debe ser un código INE de 5 dígitos")
    if document.get("metodo") != _METHOD_BY_SCHEMA[schema]:
        found.append("metodo: no casa con el esquema")
    thresholds = document.get("umbrales")
    if "umbrales" in document:
        keys = _THRESHOLD_KEYS[schema]
        found += _object(thresholds, keys, "umbrales")
        if isinstance(thresholds, dict):
            for key in keys[:-1]:
                if key in thresholds and not _is_number(thresholds[key]):
                    found.append(f"umbrales.{key}: debe ser un número")
            if "validados" in thresholds and not isinstance(thresholds["validados"], bool):
                found.append("umbrales.validados: debe ser un booleano")
    layer = document.get("capa")
    if "capa" in document:
        found += _object(layer, _LAYER_KEYS, "capa")
        if isinstance(layer, dict):
            sha = layer.get("sha256")
            if "sha256" in layer and not (isinstance(sha, str) and _SHA256_RE.fullmatch(sha)):
                found.append("capa.sha256: debe ser un sha256 de 64 hex")
            day = layer.get("fecha_descarga")
            if "fecha_descarga" in layer and not (isinstance(day, str) and _DATE_RE.fullmatch(day)):
                found.append("capa.fecha_descarga: debe ser una fecha AAAA-MM-DD")
    stretches = document.get("tramos")
    if "tramos" in document:
        if not isinstance(stretches, list) or not stretches:
            found.append("tramos: debe ser una lista no vacía")
        else:
            seen: set[object] = set()
            for position, stretch in enumerate(stretches):
                found += _stretch_problems(stretch, f"tramos[{position}]", schema)
                tramo_id = stretch.get("tramo_id") if isinstance(stretch, dict) else None
                if isinstance(tramo_id, str):
                    if tramo_id in seen:
                        found.append(f"tramos[{position}].tramo_id: repetido")
                    seen.add(tramo_id)
    return found


def watercourse_crossings_index_problems(
    document: Mapping[str, object], index: Mapping[str, object]
) -> list[str]:
    """Casa `cauces.json` con el índice de indicios: mismo `municipio` y todo `tramos` está en
    el índice. Sin valores."""
    found: list[str] = []
    if document.get("municipio") != index.get("municipio"):
        found.append("cauces.json: municipio: no casa con el del índice")
    listed: set[object] = set()
    entries = index.get("indicios")
    if isinstance(entries, list):
        listed = {entry.get("tramo_id") for entry in entries if isinstance(entry, dict)}
    stretches = document.get("tramos")
    if isinstance(stretches, list):
        found += [
            f"cauces.json: tramos[{position}].tramo_id: no está en el índice"
            for position, stretch in enumerate(stretches)
            if isinstance(stretch, dict) and stretch.get("tramo_id") not in listed
        ]
    return found
