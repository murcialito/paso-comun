"""Mapa de traslados de una tanda en revisión `traslados_tanda@1` — historia #1043, hija A de
#1037 (ADR 0175 sobre el ADR 0148).

Un criterio nuevo (`discrepancia_trazados@5`) cambia id y huella de los indicios de una tanda en
`revision`, cuyas decisiones solo están en R2. Este módulo calcula, **sin las decisiones**, qué
tramo nuevo corresponde a cada tramo desplegado y deja el resultado en un documento sin personas,
decisiones ni texto libre que viaja junto a los paquetes del municipio.

- `package_transfer_elements`: los dos lados se leen de **paquetes** (`paquete_indicio@1` más
  `indice_paquetes_indicios@1`), no de revisables; da los mismos `TransferElement` que
  `indicio_element` sobre el revisable del que salieron (ADR 0160 §7 incluido).
- `tanda_transfer_document`: el documento, con orden determinista.
- `tanda_transfer_problems` y `tanda_transfer_index_problems`: la barrera (lista blanca exacta);
  los mensajes son `traslados_tanda.json: <ruta>: <problema>` y nunca repiten un valor.

Solo stdlib y `domain`.
"""

import json
import re
from collections.abc import Collection, Mapping, Sequence
from typing import Final

from parcel_intel.domain.review_transfer import (
    NO_TRANSFER_REASONS,
    TRAMO_ID_RE,
    TRANSFER_METHOD,
    TRANSFER_MIN_OVERLAP,
    NoTransfer,
    ReviewTransfer,
    TransferElement,
    is_sha256,
)
from parcel_intel.domain.strip_axis import axis_key

TANDA_TRANSFER_SCHEMA: Final = "traslados_tanda@1"
TANDA_TRANSFER_FILE_NAME: Final = "traslados_tanda.json"
TANDA_TRANSFER_MAX_BYTES: Final = 2_000_000
TANDA_TRANSFER_MAX_CHAIN: Final = 8
"""Orígenes por par: tantas regeneraciones encadenadas (#1046). El Worker repite el valor
(`MAX_CADENA_TANDA`) y un test los compara."""
TANDA_TRANSFER_MAX_ITEMS: Final = 20_000
"""Tope de pares y de `sin_traslado`: muy por encima de un municipio real, muy por debajo del
tope de bytes."""
TANDA_NO_TRANSFER_REASONS: Final[tuple[str, ...]] = tuple(
    reason for reason in NO_TRANSFER_REASONS if reason != "no_vigente"
)
"""`no_vigente` necesita las decisiones, que aquí no se leen."""

NO_INDEX: Final = "los paquetes de un lado no tienen un índice legible"
BAD_PACKAGES: Final = "los paquetes de un lado no cumplen el formato esperado"

_DOCUMENT_KEYS: Final = (
    "esquema",
    "metodo",
    "municipio",
    "tanda",
    "criterio_origen",
    "criterio_destino",
    "umbral",
    "pares",
    "sin_traslado",
)
_PAIR_KEYS: Final = ("destino", "origenes", "solape")
_REF_KEYS: Final = ("tramo_id", "tramo_sha256")
_NO_TRANSFER_KEYS: Final = ("tramo_id", "motivo")
_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")
_BATCH_RE: Final = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_CRITERION_RE: Final = re.compile(r"[A-Za-z0-9_.@ +-]{1,120}")
_FILE: Final = TANDA_TRANSFER_FILE_NAME


class InvalidTandaTransferError(ValueError):
    """Los paquetes de un lado no sirven para calcular el traslado. Mensaje fijo, sin
    valores."""


# --- Elementos a partir de paquetes ----------------------------------------------------------


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _mapping(value: object) -> Mapping[str, object] | None:
    return value if isinstance(value, Mapping) else None


def _package_extras(
    entry: Mapping[str, object], documents: Mapping[str, Mapping[str, object] | None]
) -> tuple[Mapping[str, object], tuple[str, ...]]:
    """El bloque `tramo` del paquete del tramo y sus `ids_anteriores`."""
    name = entry.get("fichero")
    document = documents.get(name) if isinstance(name, str) else None
    properties = _mapping(document.get("propiedades")) if document is not None else None
    if properties is None:
        raise InvalidTandaTransferError(BAD_PACKAGES)
    block = _mapping(properties.get("tramo")) or {}
    raw = properties.get("ids_anteriores")
    previous = tuple(v for v in raw if isinstance(v, str)) if isinstance(raw, list) else ()
    return block, previous


def package_transfer_elements(
    index: Mapping[str, object],
    documents: Mapping[str, Mapping[str, object] | None],
) -> tuple[TransferElement, ...]:
    """Un `TransferElement` por entrada del índice, en su orden: id, indicio, tipo y huella del
    índice; estado, km y longitud del índice; vía con `axis_key(via, tramo.eje.n)` (solo en un
    tramo con eje) e `ids_anteriores` del paquete. Da lo mismo que `indicio_element` sobre el
    revisable del que salieron los paquetes. `InvalidTandaTransferError` (mensaje fijo) si falta
    algo."""
    entries = index.get("indicios")
    if not isinstance(entries, list):
        raise InvalidTandaTransferError(BAD_PACKAGES)
    elements: list[TransferElement] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise InvalidTandaTransferError(BAD_PACKAGES)
        tramo_id, indicio = entry.get("tramo_id"), entry.get("indicio")
        kind, fingerprint = entry.get("tipo"), entry.get("tramo_sha256")
        if (
            not isinstance(tramo_id, str)
            or not isinstance(indicio, str)
            or not isinstance(kind, str)
            or not is_sha256(fingerprint)
            or not isinstance(fingerprint, str)
        ):
            raise InvalidTandaTransferError(BAD_PACKAGES)
        block, previous_ids = _package_extras(entry, documents)
        route_value = entry.get("via")
        route = route_value if isinstance(route_value, str) else None
        interval: tuple[float, float] | None = None
        length: float | None = None
        if entry.get("estado_tramo") == "con_eje":
            axis = _mapping(block.get("eje"))
            axis_number = _number(axis.get("n")) if axis is not None else None
            if route is not None and axis_number is not None:
                route = axis_key(route, int(axis_number))
            length = _number(entry.get("longitud_m"))
            start, end = _number(entry.get("km_inicio")), _number(entry.get("km_fin"))
            if start is not None and end is not None:
                interval = (min(start, end), max(start, end))
        elements.append(
            TransferElement(
                element_id=tramo_id,
                indicio=indicio,
                previous_ids=previous_ids,
                kind=kind,
                route=route,
                interval_km=interval,
                lines=(),
                fingerprint=fingerprint,
                length_m=length,
            )
        )
    return tuple(elements)


def package_criterion(documents: Mapping[str, Mapping[str, object] | None]) -> str:
    """Criterio de los paquetes (`propiedades.criterio`), unidos con « + » si hay varios."""
    found: set[str] = set()
    for document in documents.values():
        properties = _mapping(document.get("propiedades")) if document is not None else None
        value = properties.get("criterio") if properties is not None else None
        if isinstance(value, str) and value:
            found.add(value)
    return " + ".join(sorted(found)) if found else "sin_criterio"


# --- Documento -------------------------------------------------------------------------------


def tanda_transfer_document(
    code: str,
    batch_id: str,
    origin_criterion: str,
    target_criterion: str,
    transfers: Sequence[ReviewTransfer],
    no_transfers: Sequence[NoTransfer],
    *,
    previous: Mapping[str, object] | None = None,
    unchanged: Collection[str] = (),
) -> dict[str, object]:
    """El documento `traslados_tanda@1`: pares ordenados por `destino.tramo_id`, `sin_traslado`
    por `tramo_id`. Sin personas, decisiones ni texto libre. Con `previous` (mapa anterior ya
    validado) encadena con `compose_tanda_transfers` (#1046)."""
    if previous is not None:
        composed_pairs, composed_unmatched = compose_tanda_transfers(
            previous, transfers, no_transfers, unchanged
        )
        return build_tanda_transfer_document(
            code, batch_id, origin_criterion, target_criterion, composed_pairs, composed_unmatched
        )
    pairs: list[dict[str, object]] = [
        {
            "destino": {"tramo_id": t.target_id, "tramo_sha256": t.target_fingerprint},
            "origenes": [{"tramo_id": t.origin_id, "tramo_sha256": t.origin_fingerprint}],
            "solape": t.overlap,
        }
        for t in sorted(transfers, key=lambda t: t.target_id)
    ]
    unmatched: list[dict[str, object]] = [
        {"tramo_id": n.origin_id, "motivo": n.reason}
        for n in sorted(no_transfers, key=lambda n: n.origin_id)
    ]
    return build_tanda_transfer_document(
        code, batch_id, origin_criterion, target_criterion, pairs, unmatched
    )


def build_tanda_transfer_document(
    code: str,
    batch_id: str,
    origin_criterion: str,
    target_criterion: str,
    pairs: list[dict[str, object]],
    unmatched: list[dict[str, object]],
) -> dict[str, object]:
    return {
        "esquema": TANDA_TRANSFER_SCHEMA,
        "metodo": TRANSFER_METHOD,
        "municipio": code,
        "tanda": batch_id,
        "criterio_origen": origin_criterion,
        "criterio_destino": target_criterion,
        "umbral": TRANSFER_MIN_OVERLAP,
        "pares": pairs,
        "sin_traslado": unmatched,
    }


CHAIN_TOO_LONG: Final = "la cadena de traslados de tanda supera el máximo admitido"


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _refs(value: object) -> list[dict[str, object]]:
    return [dict(r) for r in value if isinstance(r, Mapping)] if isinstance(value, list) else []


def compose_tanda_transfers(
    previous: Mapping[str, object] | None,
    transfers: Sequence[ReviewTransfer],
    no_transfers: Sequence[NoTransfer],
    unchanged: Collection[str],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """`compose_tanda_transfers_counted` sin el recuento de referencias descartadas."""
    pairs, unmatched, _ = compose_tanda_transfers_counted(
        previous, transfers, no_transfers, unchanged
    )
    return pairs, unmatched


def compose_tanda_transfers_counted(
    previous: Mapping[str, object] | None,
    transfers: Sequence[ReviewTransfer],
    no_transfers: Sequence[NoTransfer],
    unchanged: Collection[str],
) -> tuple[list[dict[str, object]], list[dict[str, object]], int]:
    """Encadena el mapa anterior (A -> B, ya validado) con la pasada B -> C: (pares,
    `sin_traslado`, referencias descartadas), ordenados por destino y por id. El tercer valor
    cuenta las referencias de origen de un par descartadas por repetir id con otra huella: su
    aprobación sobre la huella descartada ya no viaja (un rechazo sí).

    - Par B -> C: `origenes` = [B] + los del par anterior cuyo destino era B (del más reciente
      al más antiguo). Un id repetido se queda con su primera aparición.
    - Un tramo sin cambios (id en `unchanged`) que era destino de un par anterior lo conserva.
    - B sin pareja: sus orígenes anteriores pasan a `sin_traslado` con el mismo motivo.
    - Los `sin_traslado` anteriores se conservan, salvo un id que ya sea origen de un par.
    - Más de `TANDA_TRANSFER_MAX_CHAIN` orígenes en un par: `InvalidTandaTransferError`.
    Un id de origen sale una sola vez en todo el resultado."""
    prev_pairs: dict[str, Mapping[str, object]] = {}
    prev_unmatched: list[Mapping[str, object]] = []
    if previous is not None:
        for pair in _list(previous.get("pares")):
            if not isinstance(pair, Mapping):
                continue
            destination = _mapping(pair.get("destino"))
            if destination is not None and isinstance(destination.get("tramo_id"), str):
                prev_pairs[str(destination["tramo_id"])] = pair
        prev_unmatched = [i for i in _list(previous.get("sin_traslado")) if isinstance(i, Mapping)]
    claimed: dict[str, object] = {}
    dropped = 0
    pairs: list[dict[str, object]] = []
    unmatched: list[dict[str, object]] = []

    def claim(refs: list[dict[str, object]]) -> list[dict[str, object]]:
        nonlocal dropped
        kept: list[dict[str, object]] = []
        for ref in refs:
            ref_id = ref.get("tramo_id")
            if not isinstance(ref_id, str):
                continue
            if ref_id not in claimed:
                claimed[ref_id] = ref.get("tramo_sha256")
                kept.append(ref)
            elif ref.get("tramo_sha256") is not None and claimed[ref_id] not in (
                None,
                ref.get("tramo_sha256"),
            ):
                dropped += 1
        return kept

    for destination_id in sorted(i for i in unchanged if i in prev_pairs):
        pair = prev_pairs[destination_id]
        pairs.append({**pair, "origenes": claim(_refs(pair.get("origenes")))})
    for t in sorted(transfers, key=lambda t: t.target_id):
        origins: list[dict[str, object]] = [
            {"tramo_id": t.origin_id, "tramo_sha256": t.origin_fingerprint}
        ]
        origins += _refs(prev_pairs.get(t.origin_id, {}).get("origenes"))
        origins = claim(origins)
        if len(origins) > TANDA_TRANSFER_MAX_CHAIN:
            raise InvalidTandaTransferError(CHAIN_TOO_LONG)
        pairs.append(
            {
                "destino": {"tramo_id": t.target_id, "tramo_sha256": t.target_fingerprint},
                "origenes": origins,
                "solape": t.overlap,
            }
        )
    for n in sorted(no_transfers, key=lambda n: n.origin_id):
        refs: list[dict[str, object]] = [{"tramo_id": n.origin_id}]
        refs += _refs(prev_pairs.get(n.origin_id, {}).get("origenes"))
        for ref in claim(refs):
            unmatched.append({"tramo_id": ref["tramo_id"], "motivo": n.reason})
    for item in prev_unmatched:
        for ref in claim([{"tramo_id": item.get("tramo_id")}]):
            unmatched.append({"tramo_id": ref["tramo_id"], "motivo": item.get("motivo")})
    pairs = [p for p in pairs if p["origenes"]]
    pairs.sort(key=lambda p: str(_mapping(p["destino"]).get("tramo_id")))  # type: ignore[union-attr]
    unmatched.sort(key=lambda u: str(u["tramo_id"]))
    return pairs, unmatched, dropped


def serialized_tanda_transfer(document: Mapping[str, object]) -> str:
    """El texto del fichero: JSON compacto con claves ordenadas y salto de línea final (el
    mismo que `dump_compact` de los ficheros publicados)."""
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


# --- Barrera ---------------------------------------------------------------------------------


def _keys_problems(value: Mapping[str, object], keys: tuple[str, ...], path: str) -> list[str]:
    problems: list[str] = []
    if any(key not in keys for key in value):
        problems.append(f"{_FILE}: {path}: clave no admitida")
    if any(key not in value for key in keys):
        problems.append(f"{_FILE}: {path}: falta una clave obligatoria")
    return problems


def _ref_problems(value: object, path: str) -> list[str]:
    ref = _mapping(value)
    if ref is None:
        return [f"{_FILE}: {path}: debe ser un objeto"]
    problems = _keys_problems(ref, _REF_KEYS, path)
    tramo_id = ref.get("tramo_id")
    if "tramo_id" in ref and not (isinstance(tramo_id, str) and TRAMO_ID_RE.fullmatch(tramo_id)):
        problems.append(f"{_FILE}: {path}.tramo_id: id mal formado")
    if "tramo_sha256" in ref and not is_sha256(ref.get("tramo_sha256")):
        problems.append(f"{_FILE}: {path}.tramo_sha256: huella mal formada")
    return problems


def _overlap_ok(value: object) -> bool:
    number = _number(value)
    return number is not None and 0.0 <= number <= 1.0


def _string_problem(value: object, pattern: re.Pattern[str], path: str, what: str) -> list[str]:
    if isinstance(value, str) and pattern.fullmatch(value):
        return []
    return [f"{_FILE}: {path}: {what} mal formado"]


def _pair_problems(value: object, path: str) -> list[str]:
    pair = _mapping(value)
    if pair is None:
        return [f"{_FILE}: {path}: debe ser un objeto"]
    problems = _keys_problems(pair, _PAIR_KEYS, path)
    if "destino" in pair:
        problems += _ref_problems(pair["destino"], f"{path}.destino")
    if "origenes" in pair:
        origins = pair["origenes"]
        if not isinstance(origins, list) or not origins:
            problems.append(f"{_FILE}: {path}.origenes: debe ser una lista no vacía")
        elif len(origins) > TANDA_TRANSFER_MAX_CHAIN:
            problems.append(f"{_FILE}: {path}.origenes: más orígenes que la cadena máxima")
        else:
            for k, origin in enumerate(origins):
                problems += _ref_problems(origin, f"{path}.origenes[{k}]")
    if "solape" in pair and not _overlap_ok(pair["solape"]):
        problems.append(f"{_FILE}: {path}.solape: debe estar entre 0 y 1")
    return problems


def _no_transfer_problems(value: object, path: str) -> list[str]:
    item = _mapping(value)
    if item is None:
        return [f"{_FILE}: {path}: debe ser un objeto"]
    problems = _keys_problems(item, _NO_TRANSFER_KEYS, path)
    tramo_id = item.get("tramo_id")
    if "tramo_id" in item and not (isinstance(tramo_id, str) and TRAMO_ID_RE.fullmatch(tramo_id)):
        problems.append(f"{_FILE}: {path}.tramo_id: id mal formado")
    if "motivo" in item and item["motivo"] not in TANDA_NO_TRANSFER_REASONS:
        problems.append(f"{_FILE}: {path}.motivo: motivo desconocido o no admitido")
    return problems


def tanda_transfer_problems(document: Mapping[str, object]) -> tuple[str, ...]:
    """Lista blanca exacta, tipos, formatos (id de tramo, sha256), motivos cerrados, topes de
    longitud de listas y de cadena, y tope de bytes. Mensajes
    `traslados_tanda.json: <ruta>: <problema>`, sin valores."""
    problems = _keys_problems(document, _DOCUMENT_KEYS, "documento")
    if document.get("esquema") != TANDA_TRANSFER_SCHEMA:
        problems.append(f"{_FILE}: esquema: esquema distinto del admitido")
    if document.get("metodo") != TRANSFER_METHOD:
        problems.append(f"{_FILE}: metodo: método distinto del admitido")
    problems += _string_problem(document.get("municipio"), _MUNICIPALITY_RE, "municipio", "código")
    problems += _string_problem(document.get("tanda"), _BATCH_RE, "tanda", "id")
    for key in ("criterio_origen", "criterio_destino"):
        problems += _string_problem(document.get(key), _CRITERION_RE, key, "criterio")
    if _number(document.get("umbral")) is None or not _overlap_ok(document.get("umbral")):
        problems.append(f"{_FILE}: umbral: debe estar entre 0 y 1")
    for key, check in (("pares", _pair_problems), ("sin_traslado", _no_transfer_problems)):
        items = document.get(key)
        if not isinstance(items, list):
            problems.append(f"{_FILE}: {key}: debe ser una lista")
        elif len(items) > TANDA_TRANSFER_MAX_ITEMS:
            problems.append(f"{_FILE}: {key}: demasiados elementos")
        else:
            for position, item in enumerate(items):
                problems += check(item, f"{key}[{position}]")
    if not problems:
        size = len(serialized_tanda_transfer(document).encode("utf-8"))
        if size > TANDA_TRANSFER_MAX_BYTES:
            problems.append(
                f"{_FILE}: documento: pesa más que el tope de {TANDA_TRANSFER_MAX_BYTES}"
            )
    return tuple(problems)


def tanda_transfer_index_problems(
    document: Mapping[str, object], index: Mapping[str, object]
) -> tuple[str, ...]:
    """Coherencia con el índice del mismo directorio. Se supone que `document` ya pasó
    `tanda_transfer_problems`.

    Mismo municipio; cada destino está en el índice con esa huella; destinos únicos; cada id de
    origen aparece una sola vez en todo el documento (pares y `sin_traslado`); un origen solo
    puede estar en el índice si es su propio destino (mismo id, otra huella); ningún par (id,
    huella) de origen coincide con una entrada del índice."""
    problems: list[str] = []
    if document.get("municipio") != index.get("municipio"):
        problems.append(f"{_FILE}: municipio: no casa con el del índice")
    listed = index.get("indicios")
    in_index: dict[str, str] = {}
    if isinstance(listed, list):
        for entry in listed:
            if isinstance(entry, Mapping):
                tramo_id, fingerprint = entry.get("tramo_id"), entry.get("tramo_sha256")
                if isinstance(tramo_id, str) and isinstance(fingerprint, str):
                    in_index[tramo_id] = fingerprint
    pairs = document.get("pares")
    unmatched = document.get("sin_traslado")
    targets: set[str] = set()
    origins: set[str] = set()
    for position, pair in enumerate(pairs if isinstance(pairs, list) else []):
        path = f"pares[{position}]"
        if not isinstance(pair, Mapping):
            continue
        target = _mapping(pair.get("destino")) or {}
        target_id = target.get("tramo_id")
        if isinstance(target_id, str):
            if in_index.get(target_id) != target.get("tramo_sha256"):
                problems.append(f"{_FILE}: {path}.destino: no está en el índice con esa huella")
            if target_id in targets:
                problems.append(f"{_FILE}: {path}.destino: destino repetido")
            targets.add(target_id)
        raw_origins = pair.get("origenes")
        for k, origin in enumerate(raw_origins if isinstance(raw_origins, list) else []):
            ref = _mapping(origin) or {}
            origin_id = ref.get("tramo_id")
            if not isinstance(origin_id, str):
                continue
            where = f"{path}.origenes[{k}]"
            if origin_id in origins:
                problems.append(f"{_FILE}: {where}: origen repetido")
            origins.add(origin_id)
            if origin_id in in_index and origin_id != target_id:
                problems.append(
                    f"{_FILE}: {where}: origen presente en el índice sin ser su destino"
                )
            if in_index.get(origin_id) == ref.get("tramo_sha256"):
                problems.append(f"{_FILE}: {where}: origen con la misma huella que el índice")
    for position, item in enumerate(unmatched if isinstance(unmatched, list) else []):
        origin_id = item.get("tramo_id") if isinstance(item, Mapping) else None
        if isinstance(origin_id, str):
            if origin_id in origins:
                problems.append(f"{_FILE}: sin_traslado[{position}]: origen repetido")
            origins.add(origin_id)
    return tuple(problems)
