"""Documento `cruces_backoffice@2`: los cruces con infraestructura de un municipio para la ficha
del backoffice (historia #746, ADR 0131 §2).

Convierte el fichero interno `cruces_infraestructura@2` (#745) en `cruces.json`, que va junto al
índice de los paquetes de indicios. Solo ids públicos (ADR 0044), km y metros enteros
(`floor(x + 0,5)`) y el punto en EPSG:4326. La barrera `indicio_crossings_problems` es de lista
blanca y sus mensajes llevan la ruta de la clave, nunca el valor. Solo stdlib.
"""

import math
import re
from collections.abc import Mapping, Sequence
from typing import Final

from parcel_intel.domain.indicio_package import (
    TRAMO_ID_RE,
    PublishedIndicioFile,
    ReviewableIndicio,
    _text_problems,
)
from parcel_intel.domain.infrastructure_crossing import StoredInfrastructureCrossings
from parcel_intel.domain.piece_withdrawal import INFRASTRUCTURE_MIN_RUN_M, ROAD_ISLAND_MIN_RUN_M
from parcel_intel.domain.planning_stretch import INFRASTRUCTURE_DETAIL_CLASSES
from parcel_intel.domain.published_stretches import metres

INDICIO_CROSSINGS_SCHEMA: Final = "cruces_backoffice@2"
"""`@2` (#852, ADR 0150 §5): cada cruce lleva su `origen` y la regla, `umbral_red_ign_m`. Un
documento `@1` no vale."""
CROSSING_ORIGINS: Final = ("planeamiento", "red_ign")
INDICIO_CROSSINGS_FILE_NAME: Final = "cruces.json"
INDICIO_CROSSINGS_MAX_BYTES: Final = 2_000_000

LON_RANGE: Final = (-10.0, 5.0)
LAT_RANGE: Final = (35.0, 44.5)
"""Caja de la península (valor inicial a revisar con el fundador, ADR 0131)."""

_KEY_RE: Final = re.compile(r"[a-z_]{1,30}")
_DOCUMENT_KEYS: Final = ("esquema", "municipio", "nombre_municipio", "regla", "cruces")
_RULE_KEYS: Final = ("metodo", "umbral_m", "umbral_red_ign_m", "clases_planeamiento")
_CROSSING_KEYS: Final = ("indicio", "origen", "via", "km", "metros", "punto", "tramos")


def _km_pair(start: float, end: float) -> list[int]:
    """El par de km en metros enteros. Un cruce de menos de un metro que al redondear quedaría
    con inicio igual a fin se ensancha al metro que lo contiene (`floor`, `floor + 1`), para
    que el par siga siendo un intervalo válido; el resto se redondea como siempre."""
    first, last = metres(start), metres(end)
    if last > first:
        return [first, last]
    low = math.floor(start)
    return [low, max(low + 1, math.ceil(end))]


def build_indicio_crossings(
    file: PublishedIndicioFile,
    items: Sequence[ReviewableIndicio],
    stored: StoredInfrastructureCrossings,
) -> dict[str, object] | None:
    """El documento, o `None` si no hay cruces. `tramos` son los `tramo_id` publicados del
    indicio, en el orden del fichero publicado (`[]` si se retiró entero). Un indicio absorbido
    por una unión de fuentes de contraste (#759, ADR 0133) sigue visible en el tramo unido: sus
    tramos son los de las features cuyo `union.origenes` lo nombra, y un cruce suyo igual (vía,
    km, metros, punto y tramos) a uno ya listado no se repite."""
    if not stored.crossings:
        return None
    published: dict[str, list[str]] = {}
    for item in items:
        for indicio in (item.indicio, *(origin.indicio_id for origin in item.origins)):
            tramos = published.setdefault(indicio, [])
            if item.tramo_id not in tramos:
                tramos.append(item.tramo_id)
    crossings: list[dict[str, object]] = []
    seen: set[str] = set()
    for crossing in stored.crossings:
        entry: dict[str, object] = {
            "indicio": crossing.indicio_id,
            "origen": crossing.origin,
            "via": crossing.route_id,
            "km": [_km_pair(start, end) for start, end in crossing.km],
            "metros": metres(crossing.length_m),
            "punto": [round(crossing.lonlat[0], 6), round(crossing.lonlat[1], 6)],
            "tramos": list(published.get(crossing.indicio_id, [])),
        }
        if entry["tramos"]:
            key = repr([entry[k] for k in ("origen", "via", "km", "metros", "punto", "tramos")])
            if key in seen:
                continue
            seen.add(key)
        crossings.append(entry)
    return {
        "esquema": INDICIO_CROSSINGS_SCHEMA,
        "municipio": file.municipality_code,
        "nombre_municipio": file.municipality_name,
        "regla": {
            "metodo": stored.withdrawal_method,
            "umbral_m": float(INFRASTRUCTURE_MIN_RUN_M),
            "umbral_red_ign_m": float(ROAD_ISLAND_MIN_RUN_M),
            "clases_planeamiento": list(INFRASTRUCTURE_DETAIL_CLASSES),
        },
        "cruces": crossings,
    }


# --- Barrera --------------------------------------------------------------------------------


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    return isinstance(value, int | float) and math.isfinite(value)


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _shown(key: str) -> str:
    """La clave en un mensaje solo si tiene forma de nombre de campo: nunca un valor colado."""
    return key if _KEY_RE.fullmatch(key) else "(clave no válida)"


def _object(value: object, keys: Sequence[str], path: str) -> list[str]:
    """Problemas de forma de un objeto de claves cerradas (todas obligatorias)."""
    if not isinstance(value, dict):
        return [f"{path or 'documento'}: debe ser un objeto"]
    found = [
        f"{_join(path, _shown(key))}: clave fuera de la lista blanca"
        for key in sorted(set(map(str, value)) - set(keys))
    ]
    found += [f"{_join(path, key)}: falta" for key in keys if key not in value]
    return found


def _string(value: object, path: str) -> list[str]:
    if not isinstance(value, str):
        return [f"{path}: debe ser una cadena"]
    return _text_problems(value, path)


def _km_problems(value: object, path: str) -> list[str]:
    if not isinstance(value, list):
        return [f"{path}: debe ser una lista"]
    found: list[str] = []
    for position, pair in enumerate(value):
        where = f"{path}[{position}]"
        if not (isinstance(pair, list) and len(pair) == 2 and all(_is_int(v) for v in pair)):
            found.append(f"{where}: debe ser un par de enteros")
        elif not 0 <= pair[0] < pair[1]:
            found.append(f"{where}: el inicio debe ser menor que el fin")
    return found


def _point_problems(value: object, path: str) -> list[str]:
    if not (isinstance(value, list) and len(value) == 2 and all(_is_number(v) for v in value)):
        return [f"{path}: debe ser [lon, lat]"]
    lon, lat = value
    if not (LON_RANGE[0] <= lon <= LON_RANGE[1] and LAT_RANGE[0] <= lat <= LAT_RANGE[1]):
        return [f"{path}: fuera de la caja de la península"]
    return []


def _crossing_problems(value: object, path: str) -> list[str]:
    found = _object(value, _CROSSING_KEYS, path)
    if not isinstance(value, dict):
        return found
    where = _join(path, "indicio")
    indicio = value.get("indicio")
    if "indicio" in value:
        if not (isinstance(indicio, str) and TRAMO_ID_RE.fullmatch(indicio)):
            found.append(f"{where}: no tiene la forma de un id de indicio")
    if "origen" in value and value["origen"] not in CROSSING_ORIGINS:
        found.append(_join(path, "origen") + ": origen desconocido")
    if "via" in value and value["via"] is not None:
        found += _string(value["via"], _join(path, "via"))
    if "km" in value:
        found += _km_problems(value["km"], _join(path, "km"))
    if "metros" in value and not (_is_int(value["metros"]) and value["metros"] >= 1):
        found.append(_join(path, "metros") + ": debe ser un entero de 1 o más")
    if "punto" in value:
        found += _point_problems(value["punto"], _join(path, "punto"))
    if "tramos" in value:
        tramos = value["tramos"]
        if not isinstance(tramos, list):
            found.append(_join(path, "tramos") + ": debe ser una lista")
        else:
            found += [
                f"{path}.tramos[{position}]: no tiene la forma de un tramo_id"
                for position, tramo in enumerate(tramos)
                if not (isinstance(tramo, str) and TRAMO_ID_RE.fullmatch(tramo))
            ]
    return found


def _rule_problems(value: object, path: str) -> list[str]:
    found = _object(value, _RULE_KEYS, path)
    if not isinstance(value, dict):
        return found
    if "metodo" in value:
        found += _string(value["metodo"], _join(path, "metodo"))
    if "umbral_m" in value and not _is_number(value["umbral_m"]):
        found.append(_join(path, "umbral_m") + ": debe ser un número")
    if "umbral_red_ign_m" in value and not _is_number(value["umbral_red_ign_m"]):
        found.append(_join(path, "umbral_red_ign_m") + ": debe ser un número")
    if "clases_planeamiento" in value:
        classes = value["clases_planeamiento"]
        if not isinstance(classes, list):
            found.append(_join(path, "clases_planeamiento") + ": debe ser una lista")
        else:
            for position, item in enumerate(classes):
                found += _string(item, f"{_join(path, 'clases_planeamiento')}[{position}]")
    return found


def indicio_crossings_problems(document: object) -> list[str]:
    """Última barrera de `cruces.json`: lista blanca de claves y tipos en todos los niveles; en
    toda cadena, la barrera de texto de los paquetes de indicios (referencia catastral,
    localizador, DNI/NIE/NIF, `ti-…`, palabras vetadas). Cada problema lleva la ruta, nunca el
    valor."""
    path = ""
    found = _object(document, _DOCUMENT_KEYS, path)
    if not isinstance(document, dict):
        return found
    if document.get("esquema") != INDICIO_CROSSINGS_SCHEMA:
        found.append(_join(path, "esquema") + ": debe ser " + INDICIO_CROSSINGS_SCHEMA)
    municipality = document.get("municipio")
    if not (isinstance(municipality, str) and len(municipality) == 5 and municipality.isdigit()):
        found.append(_join(path, "municipio") + ": debe ser un código INE de 5 dígitos")
    if "nombre_municipio" in document:
        found += _string(document["nombre_municipio"], _join(path, "nombre_municipio"))
    if "regla" in document:
        found += _rule_problems(document["regla"], _join(path, "regla"))
    crossings = document.get("cruces")
    if "cruces" in document:
        if not isinstance(crossings, list):
            found.append(_join(path, "cruces") + ": debe ser una lista")
        else:
            for position, crossing in enumerate(crossings):
                found += _crossing_problems(crossing, f"cruces[{position}]")
    return found


def crossings_index_problems(
    document: Mapping[str, object], index: Mapping[str, object]
) -> list[str]:
    """Casa `cruces.json` con el índice de indicios: mismo `municipio` y todo `tramos` está en el
    índice. Sin valores."""
    found: list[str] = []
    if document.get("municipio") != index.get("municipio"):
        found.append("cruces.json: municipio: no casa con el del índice")
    listed: set[object] = set()
    entries = index.get("indicios")
    if isinstance(entries, list):
        listed = {entry.get("tramo_id") for entry in entries if isinstance(entry, dict)}
    crossings = document.get("cruces")
    if isinstance(crossings, list):
        for position, crossing in enumerate(crossings):
            tramos = crossing.get("tramos") if isinstance(crossing, dict) else None
            if not isinstance(tramos, list):
                continue
            found += [
                f"cruces.json: cruces[{position}].tramos[{place}]: no está en el índice"
                for place, tramo in enumerate(tramos)
                if tramo not in listed
            ]
    return found
