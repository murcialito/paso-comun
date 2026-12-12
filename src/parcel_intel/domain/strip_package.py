"""Paquete de evidencia por indicio de franja para el backoffice (historia #771, ADR A de #769).

El elemento revisable es (municipio, señal, pieza), con `franja_id = "<señal>/<pieza>"` y la
huella `strip_fingerprint` de #534. A diferencia de los paquetes de indicios (ADR 0107), se leen
**ficheros internos** (señales de Catastro y capa de vías pecuarias), nunca lo publicado.

- `strip_queue` decide qué entra en la cola: señal con la puerta de licencia abierta, resultado
  `indicio`, confianza `alta` o `media` y estado no resuelto (`proposed`, `stale`, `en_disputa`).
  Orden: confianza (alta antes), fracción afectada de mayor a menor y `franja_id`.
- La **fracción afectada** es `1 - fracción` en estrechamiento (su fracción es lo cubierto por
  parcela de camino) y la fracción tal cual en el resto.
- `build_strip_package` y `build_strip_index` componen las entidades (geometría en EPSG:25830;
  la reproyección la hace el sink). `strip_package_problems` es la última barrera sobre el
  documento ya serializado: lista blanca de claves y tipos y, en toda cadena, formas de
  referencia catastral, localizador de parcela, DNI/NIE/NIF, `@` y términos de titularidad.
  Sus mensajes nombran la ruta de claves, nunca el valor. Solo stdlib.

Trozos retirados (#783, ADR 0138): el mismo directorio e índice llevan también
`paquete_trozo_retirado@1` (`retirado/<pieza>/<k>.json`), con su propia lista blanca; las
entradas del índice de esos paquetes llevan `origen: "retirado"` y `motivo`. Sin trozos, los
bytes del índice y de los paquetes de franja son los de antes de #783.
"""

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from parcel_intel.domain.evidence_package import TAX_ID_RE
from parcel_intel.domain.geometry import TrailShape
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.package_marker import marker_problems
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_strip import format_percentage
from parcel_intel.domain.review_imagery import REVIEW_IMAGERY_KEY, REVIEW_IMAGERY_METHOD
from parcel_intel.domain.review_resolution import EffectiveStatus
from parcel_intel.domain.strip_parcel_sources import Confidence, StripSignalName
from parcel_intel.domain.strip_review import PIECE_ID_RE, StripIndicio, StripReviewState
from parcel_intel.domain.strip_signals import STRIP_SIGNALS, StripSignalSpec

STRIP_PACKAGE_SCHEMA: Final = "paquete_franja@1"
STRIP_INDEX_SCHEMA: Final = "indice_paquetes_franjas@1"
STRIP_INDEX_FILE_NAME: Final = "indice.json"
WITHDRAWN_STRIP_PACKAGE_SCHEMA: Final = "paquete_trozo_retirado@1"
WITHDRAWN_STRIP_PREFIX: Final = "retirado"
STRIP_PACKAGE_MAX_BYTES: Final = 2_000_000
STRIP_QUEUE_CONFIDENCES: Final[tuple[Confidence, ...]] = ("alta", "media")
COMPLEMENT_FRACTION_SIGNALS: Final = frozenset({"estrechamiento_via_pecuaria"})
"""Señales cuya fracción mide lo cubierto por parcela de camino: lo afectado es `1 - f`."""

FRACTION_DECIMALS: Final = 3
CONFIDENCE_WORDS: Final[Mapping[Confidence, str]] = {
    "alta": "Confianza alta",
    "media": "Confianza media",
    "baja": "Confianza baja",
}
_QUEUE_STATUSES: Final[frozenset[EffectiveStatus]] = frozenset({"proposed", "stale", "en_disputa"})
_CONFIDENCE_ORDER: Final = {band: position for position, band in enumerate(STRIP_QUEUE_CONFIDENCES)}
_MUNICIPALITY_RE: Final = re.compile(r"^[0-9]{5}$")
_VERSION_SUFFIX_RE: Final = re.compile(r"(?<=[a-z_])@[0-9]+\b")
"""Sufijo de versión de un esquema o método (`paquete_franja@1`): el único `@` que se admite."""
_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")


def queue_signals(
    specs: Mapping[StripSignalName, StripSignalSpec] = STRIP_SIGNALS,
) -> tuple[StripSignalName, ...]:
    """Señales con la puerta de licencia abierta, ordenadas por nombre."""
    return tuple(sorted(name for name, spec in specs.items() if spec.gate_open))


WITHDRAWN_STRIP_SIGNALS: Final[frozenset[StripSignalName]] = frozenset(
    name for name in queue_signals() if name != "ocupacion_franja_sigpac"
)
"""Señales que califican un trozo retirado (ADR 0138 §3): las de la cola sin SIGPAC, que no
cuenta en ninguna (decisión del fundador, 2026-12-12). Explícito por si SIGPAC abre la puerta."""

STRIP_ID_RE: Final = re.compile("^(" + "|".join(queue_signals()) + ")/" + PIECE_ID_RE.pattern + "$")
"""`<señal con puerta abierta>/<pieza>`. El Worker guarda una copia de la lista de señales."""


WITHDRAWN_STRIP_ID_RE: Final = re.compile(
    "^" + WITHDRAWN_STRIP_PREFIX + "/" + PIECE_ID_RE.pattern + "/[1-9][0-9]{0,3}$"
)
"""`retirado/<pieza>/<k>`, con `k` el ordinal del trozo entre los de la pieza (1…9999)."""

STRIP_ITEM_ID_RE: Final = re.compile(
    "^(?:" + STRIP_ID_RE.pattern[1:-1] + "|" + WITHDRAWN_STRIP_ID_RE.pattern[1:-1] + ")$"
)
"""Un id de franja o de trozo retirado: la barrera del índice y los consumidores de ids."""


def strip_id(indicio: StripIndicio) -> str:
    return indicio.key


def affected_fraction(indicio: StripIndicio) -> float:
    """Fracción afectada de la franja, a 3 decimales (la que se ordena y se muestra)."""
    value = (
        1.0 - indicio.fraction
        if indicio.signal in COMPLEMENT_FRACTION_SIGNALS
        else indicio.fraction
    )
    return round(value, FRACTION_DECIMALS) + 0.0


@dataclass(frozen=True)
class QueuedStrip:
    indicio: StripIndicio
    fingerprint: str  # strip_fingerprint
    status: EffectiveStatus  # proposed | stale | en_disputa (nunca approved/rejected)


def strip_queue(
    state: StripReviewState, specs: Mapping[StripSignalName, StripSignalSpec] = STRIP_SIGNALS
) -> tuple[QueuedStrip, ...]:
    """Los indicios pendientes de revisar, en el orden de la cola."""
    queued = [
        QueuedStrip(item.indicio, item.fingerprint, item.status)
        for item in state.indicios
        if specs[item.indicio.signal].gate_open
        and item.indicio.confidence in STRIP_QUEUE_CONFIDENCES
        and item.status in _QUEUE_STATUSES
    ]
    return tuple(
        sorted(
            queued,
            key=lambda q: (
                _CONFIDENCE_ORDER[q.indicio.confidence],
                -affected_fraction(q.indicio),
                strip_id(q.indicio),
            ),
        )
    )


def strip_evidence(indicio: StripIndicio, specs: Mapping[StripSignalName, StripSignalSpec]) -> str:
    """El texto aprobado de #538 de la señal, con su porcentaje si lo lleva."""
    template = specs[indicio.signal].evidence_template
    if template is None:
        raise ValueError("la señal no tiene texto de evidencia aprobado")
    if "{porcentaje}" in template:
        return template.format(porcentaje=format_percentage(indicio.fraction))
    return template


@dataclass(frozen=True)
class StripPackage:
    """Un paquete: lo que ve la revisora de un indicio. Geometría en EPSG:25830."""

    municipality_code: str
    franja_id: str
    signal: StripSignalName
    piece_id: str
    name: str
    trail_type: str
    method: str
    status: EffectiveStatus
    confidence: Confidence
    fraction: float
    affected_fraction: float
    evidence: str
    fingerprint: str
    geometry: TrailShape
    signal_provenance: tuple[Provenance, ...]
    layer_provenance: Provenance


@dataclass(frozen=True)
class StripIndexEntry:
    franja_id: str
    signal: StripSignalName
    piece_id: str
    name: str
    confidence: Confidence
    affected_fraction: float
    fingerprint: str
    origin: Literal["franja", "retirado"] = "franja"
    reason_text: str | None = None  # solo con origin == "retirado"

    @property
    def file_name(self) -> str:
        return f"{self.franja_id}.json"


@dataclass(frozen=True)
class StripIndex:
    municipality_code: str
    entries: tuple[StripIndexEntry, ...]


def build_strip_package(
    item: QueuedStrip,
    evidence: str,
    signal_provenance: Sequence[Provenance],
    layer_provenance: Provenance,
) -> StripPackage:
    indicio = item.indicio
    return StripPackage(
        municipality_code=indicio.municipality_code,
        franja_id=strip_id(indicio),
        signal=indicio.signal,
        piece_id=indicio.piece_id,
        name=indicio.name,
        trail_type=indicio.trail_type,
        method=indicio.method,
        status=item.status,
        confidence=indicio.confidence,
        fraction=round(indicio.fraction, FRACTION_DECIMALS) + 0.0,
        affected_fraction=affected_fraction(indicio),
        evidence=evidence,
        fingerprint=item.fingerprint,
        geometry=indicio.geometry,
        signal_provenance=tuple(signal_provenance),
        layer_provenance=layer_provenance,
    )


@dataclass(frozen=True)
class WithdrawnStripSignal:
    """Una señal de franja que califica un trozo retirado (ADR 0138 §3)."""

    signal: StripSignalName
    method: str
    confidence: Confidence
    fraction: float
    affected_fraction: float
    evidence: str
    provenance: tuple[Provenance, ...]


@dataclass(frozen=True)
class WithdrawnStripPackage:
    """Un paquete de trozo retirado por #416: lo que ve la revisora (ADR 0138 §5). La pieza y
    el trozo van en EPSG:25830; la reproyección la hace el sink."""

    municipality_code: str
    franja_id: str  # retirado/<pieza>/<k>
    piece_id: str
    ordinal: int
    name: str
    trail_type: str
    reason: str  # WithdrawalReason
    reason_text: str
    length_m: float
    km: tuple[tuple[float, float], ...]
    signals: tuple[WithdrawnStripSignal, ...]  # al menos una, la primera es la que ordena
    status: EffectiveStatus
    fingerprint: str
    piece_geometry: TrailShape
    line: tuple[tuple[float, float], ...]
    layer_provenance: Provenance
    withdrawal_method: str
    withdrawal_fingerprint: str  # huella_publicacion del fichero de trozos

    @property
    def confidence(self) -> Confidence:
        return self.signals[0].confidence

    @property
    def affected_fraction(self) -> float:
        return self.signals[0].affected_fraction


def queue_order_key(package: StripPackage | WithdrawnStripPackage) -> tuple[int, float, str]:
    """Orden de la cola común: confianza (alta antes), fracción afectada de mayor a menor (la
    de la primera señal en un trozo) y `franja_id`."""
    return (_CONFIDENCE_ORDER[package.confidence], -package.affected_fraction, package.franja_id)


def build_strip_index(
    municipality_code: str, items: Sequence[StripPackage | WithdrawnStripPackage]
) -> StripIndex:
    """El índice, en el orden recibido (el de la cola)."""
    entries: list[StripIndexEntry] = []
    for p in items:
        if isinstance(p, WithdrawnStripPackage):
            entries.append(
                StripIndexEntry(
                    p.franja_id,
                    p.signals[0].signal,
                    p.piece_id,
                    p.name,
                    p.confidence,
                    p.affected_fraction,
                    p.fingerprint,
                    origin="retirado",
                    reason_text=p.reason_text,
                )
            )
        else:
            entries.append(
                StripIndexEntry(
                    p.franja_id,
                    p.signal,
                    p.piece_id,
                    p.name,
                    p.confidence,
                    p.affected_fraction,
                    p.fingerprint,
                )
            )
    return StripIndex(municipality_code, tuple(entries))


# --- Última barrera: lista blanca del documento serializado --------------------------------
# Un `dict` es un objeto de claves cerradas (todas opcionales), `[x]` una lista de x y una
# cadena un tipo hoja.

_LEAVES: Final[Mapping[str, frozenset[str]]] = {
    "s": frozenset({"str"}),
    "sn": frozenset({"str", "null"}),
    "n": frozenset({"num", "int"}),
    "b": frozenset({"bool"}),
    "geom": frozenset(),
}
_PROVENANCE: Final = {
    "fuente": "s",
    "url": "s",
    "fecha_descarga": "s",
    "licencia": "sn",
    "redistribucion": "s",
}
_WINDOW: Final = {
    "ancho_px": "n",
    "alto_px": "n",
    "trazo_px": [[["n"]]],
    "imagenes": [
        {
            "url": "s",
            "franja": "s",
            "periodo": "s",
            "resolucion_m": "n",
            "atribucion": "s",
            "texto_alternativo": "s",
            "aviso_fuente": "s",
        }
    ],
    "omitidas": [{"franja": "s", "texto": "s"}],
}
STRIP_PACKAGE_KEYS: Final = {
    "esquema": "s",
    "municipio": "s",
    "franja_id": "s",
    "senal": "s",
    "pieza": "s",
    "nombre": "s",
    "tipo": "s",
    "metodo": "s",
    "estado_revision": "s",
    "confianza": "s",
    "confianza_texto": "s",
    "fraccion": "n",
    "fraccion_afectada": "n",
    "evidencia": "s",
    "franja_sha256": "s",
    "procedencia": {"senal": [_PROVENANCE], "capa": _PROVENANCE},
    "geometria": "geom",
    REVIEW_IMAGERY_KEY: {"metodo": "s", "recortado": "b", "ventanas": [_WINDOW]},
}
"""Árbol de lista blanca de `paquete_franja@1`."""

WITHDRAWN_STRIP_PACKAGE_KEYS: Final = {
    "esquema": "s",
    "municipio": "s",
    "franja_id": "s",
    "pieza": "s",
    "trozo": "n",
    "nombre": "s",
    "tipo": "s",
    "motivo": "s",
    "motivo_texto": "s",
    "longitud_m": "n",
    "km": [["n"]],
    "senales": [
        {
            "senal": "s",
            "metodo": "s",
            "confianza": "s",
            "confianza_texto": "s",
            "fraccion": "n",
            "fraccion_afectada": "n",
            "evidencia": "s",
        }
    ],
    "estado_revision": "s",
    "franja_sha256": "s",
    "procedencia": {
        "senal": [_PROVENANCE],
        "capa": _PROVENANCE,
        "retirada": {"metodo": "s", "huella_publicacion": "s"},
    },
    "geometria": "geom",
    "geometria_trozo": "geom",
    REVIEW_IMAGERY_KEY: {"metodo": "s", "recortado": "b", "ventanas": [_WINDOW]},
}
"""Árbol de lista blanca de `paquete_trozo_retirado@1` (ADR 0138 §5). Ni `record_id`, ni ids
`ti-`, ni anchuras en metros: lo que no está aquí no sale."""

STRIP_INDEX_KEYS: Final = {
    "esquema": "s",
    "municipio": "s",
    "franjas": [
        {
            "franja_id": "s",
            "senal": "s",
            "pieza": "s",
            "nombre": "s",
            "confianza": "s",
            "fraccion_afectada": "n",
            "franja_sha256": "s",
            "fichero": "s",
            "centro": ["n"],
            "origen": "s",
            "motivo": "s",
        }
    ],
}
"""Árbol de lista blanca de `indice_paquetes_franjas@1`."""

_GEOMETRY_TYPES: Final = frozenset({"LineString", "MultiLineString", "Polygon", "MultiPolygon"})
_GEOMETRY_DEPTH: Final = {"LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}


def _kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "num" if math.isfinite(value) else "no_finito"
    if isinstance(value, str):
        return "str"
    return type(value).__name__


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


_FOLDED_TERMS: Final = tuple(_fold(term) for term in OWNERSHIP_TERMS)


def _text_problems(text: str, path: str) -> list[str]:
    problems: list[str] = []
    if CADASTRAL_REFERENCE_RE.search(text) is not None:
        problems.append(f"{path}: tiene la forma de una referencia catastral")
    if PARCEL_LOCATOR_RE.search(text) is not None:
        problems.append(f"{path}: lleva un localizador de parcela")
    if TAX_ID_RE.search(text) is not None:
        problems.append(f"{path}: tiene la forma de un DNI, NIE o NIF")
    if "@" in _VERSION_SUFFIX_RE.sub("", text):
        problems.append(f"{path}: lleva una arroba")
    folded = _fold(text)
    if any(term in folded for term in _FOLDED_TERMS):
        problems.append(f"{path}: lleva un término de titularidad")
    return problems


def _coordinates_ok(value: object, depth: int) -> bool:
    if depth == 0:
        return (
            isinstance(value, list)
            and len(value) == 2
            and all(_kind(v) in ("num", "int") for v in value)
        )
    return isinstance(value, list) and all(_coordinates_ok(v, depth - 1) for v in value)


def _geometry_problems(value: object, path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path}: la geometría debe ser un objeto"]
    extra = sorted(set(value) - {"type", "coordinates"}, key=str)
    if extra:
        return [f"{path}.{key}: clave fuera de la lista blanca" for key in extra]
    kind = value.get("type")
    if not isinstance(kind, str) or kind not in _GEOMETRY_TYPES:
        return [f"{path}.type: tipo de geometría no admitido"]
    if not _coordinates_ok(value.get("coordinates"), _GEOMETRY_DEPTH[kind]):
        return [f"{path}.coordinates: coordenadas no válidas"]
    return []


def _problems(value: object, schema: object, path: str) -> list[str]:
    if isinstance(schema, str):
        if schema == "geom":
            return _geometry_problems(value, path)
        kind = _kind(value)
        if kind not in _LEAVES[schema]:
            return [f"{path}: tipo no admitido"]
        return _text_problems(value, path) if isinstance(value, str) else []
    if isinstance(schema, list):
        if not isinstance(value, list):
            return [f"{path}: debe ser una lista"]
        found: list[str] = []
        for position, item in enumerate(value):
            found += _problems(item, schema[0], f"{path}[{position}]")
        return found
    assert isinstance(schema, dict)
    if not isinstance(value, dict):
        return [f"{path}: debe ser un objeto"]
    found = []
    for key in sorted(value, key=str):
        where = f"{path}.{key}" if path else str(key)
        if not isinstance(key, str) or key not in schema:
            found.append(f"{where}: clave fuera de la lista blanca")
            continue
        found += _problems(value[key], schema[key], where)
    return found


def _id_problems(value: object, path: str, *, withdrawn: bool = False) -> list[str]:
    pattern = WITHDRAWN_STRIP_ID_RE if withdrawn else STRIP_ID_RE
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        return [f"{path}: no tiene la forma de un id de franja"]
    return []


def _hash_problems(value: object, path: str) -> list[str]:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        return [f"{path}: no es un sha256 de 64 hexadecimales"]
    return []


def _band_problems(value: object, path: str) -> list[str]:
    if value not in STRIP_QUEUE_CONFIDENCES:
        return [f"{path}: la cola solo admite confianza alta o media"]
    return []


def strip_package_problems(document: object, kind: Literal["paquete", "indice"]) -> tuple[str, ...]:
    """Problemas del documento ya serializado (dict de JSON) frente a la lista blanca de
    `paquete_franja@1`, `paquete_trozo_retirado@1` (según su `esquema`) o
    `indice_paquetes_franjas@1` y, en todas sus cadenas, referencia catastral, localizador de
    parcela, DNI/NIE/NIF, `@` y términos de titularidad. Cada problema es
    `"<ruta.de.claves>: <motivo>"`, sin repetir nunca el valor. Vacío = vale."""
    if not isinstance(document, dict):
        return ("(raíz): debe ser un objeto",)
    withdrawn = kind == "paquete" and document.get("esquema") == WITHDRAWN_STRIP_PACKAGE_SCHEMA
    if kind == "indice":
        schema: object = STRIP_INDEX_KEYS
        expected = STRIP_INDEX_SCHEMA
    elif withdrawn:
        schema, expected = WITHDRAWN_STRIP_PACKAGE_KEYS, WITHDRAWN_STRIP_PACKAGE_SCHEMA
    else:
        schema, expected = STRIP_PACKAGE_KEYS, STRIP_PACKAGE_SCHEMA
    found = _problems(document, schema, "")
    if document.get("esquema") != expected:
        found.append("esquema: no es el esquema esperado")
    municipality = document.get("municipio")
    if not isinstance(municipality, str) or _MUNICIPALITY_RE.fullmatch(municipality) is None:
        found.append("municipio: no es un código de municipio de 5 dígitos")
    if kind == "paquete":
        found += _id_problems(document.get("franja_id"), "franja_id", withdrawn=withdrawn)
        found += _hash_problems(document.get("franja_sha256"), "franja_sha256")
        if withdrawn:
            found += _withdrawn_package_problems(document)
        else:
            found += _band_problems(document.get("confianza"), "confianza")
        review = document.get(REVIEW_IMAGERY_KEY)
        if isinstance(review, dict) and review.get("metodo") != REVIEW_IMAGERY_METHOD:
            found.append(f"{REVIEW_IMAGERY_KEY}.metodo: no es el método esperado")
    else:
        entries = document.get("franjas")
        if isinstance(entries, list):
            for position, entry in enumerate(entries):
                if isinstance(entry, dict):
                    where = f"franjas[{position}]"
                    is_withdrawn = entry.get("origen") == "retirado"
                    if ("origen" in entry or "motivo" in entry) and not (
                        is_withdrawn and isinstance(entry.get("motivo"), str)
                    ):
                        found.append(f"{where}.origen: origen y motivo van juntos y son «retirado»")
                    found += _id_problems(
                        entry.get("franja_id"), f"{where}.franja_id", withdrawn=is_withdrawn
                    )
                    found += _hash_problems(entry.get("franja_sha256"), f"{where}.franja_sha256")
                    found += _band_problems(entry.get("confianza"), f"{where}.confianza")
                    if "centro" in entry:
                        found += marker_problems(entry["centro"], f"{where}.centro")
    return tuple(dict.fromkeys(found))


def _withdrawn_package_problems(document: Mapping[str, object]) -> list[str]:
    found: list[str] = []
    piece, ordinal = document.get("pieza"), document.get("trozo")
    if not isinstance(piece, str) or PIECE_ID_RE.fullmatch(piece) is None:
        found.append("pieza: no tiene la forma de un id de pieza")
    if not isinstance(ordinal, int) or isinstance(ordinal, bool) or not 1 <= ordinal <= 9999:
        found.append("trozo: no es un ordinal de 1 a 9999")
    elif document.get("franja_id") != f"{WITHDRAWN_STRIP_PREFIX}/{piece}/{ordinal}":
        found.append("franja_id: no casa con la pieza y el trozo")
    signals = document.get("senales")
    if not isinstance(signals, list) or not signals:
        found.append("senales: debe tener al menos una señal")
    else:
        for position, signal in enumerate(signals):
            if isinstance(signal, dict):
                where = f"senales[{position}]"
                found += _band_problems(signal.get("confianza"), f"{where}.confianza")
                if signal.get("senal") not in WITHDRAWN_STRIP_SIGNALS:
                    found.append(f"{where}.senal: señal que no cuenta para un trozo retirado")
    return found


def index_strip_package_problems(
    index: Mapping[str, object], documents: Mapping[str, Mapping[str, object] | None]
) -> tuple[str, ...]:
    """Casa el índice con sus paquetes. `documents` trae, por nombre de fichero
    (`<señal>/<pieza>.json`), el documento ya leído (`None` si no era un JSON legible), sin
    `indice.json`. Comprueba que cada `fichero` existe, que no sobra ninguno y que `franja_id`,
    `municipio` y `franja_sha256` casan. Problemas sin valores."""
    entries = index.get("franjas")
    if not isinstance(entries, list):
        return (f"{STRIP_INDEX_FILE_NAME}: franjas: debe ser una lista",)
    problems: list[str] = []
    listed: set[str] = set()
    for position, entry in enumerate(entries):
        where = f"{STRIP_INDEX_FILE_NAME}: franjas[{position}]"
        if not isinstance(entry, dict):
            problems.append(f"{where}: debe ser un objeto")
            continue
        name = entry.get("fichero")
        if not isinstance(name, str):
            problems.append(f"{where}.fichero: debe ser una cadena")
            continue
        if name in listed:
            problems.append(f"{where}.fichero: repetido en el índice")
        listed.add(name)
        if name not in documents:
            problems.append(f"{where}.fichero: el fichero no existe")
            continue
        document = documents[name]
        if document is None:
            problems.append(f"{where}.fichero: no es un JSON legible")
            continue
        if name != f"{entry.get('franja_id')}.json":
            problems.append(f"{where}.fichero: no corresponde a su franja_id")
        if entry.get("franja_id") != document.get("franja_id"):
            problems.append(f"{where}.franja_id: no casa con el del paquete")
        if index.get("municipio") != document.get("municipio"):
            problems.append(f"{where}.municipio: no casa con el del paquete")
        if entry.get("franja_sha256") != document.get("franja_sha256"):
            problems.append(f"{where}.franja_sha256: no casa con el del paquete")
        is_withdrawn = document.get("esquema") == WITHDRAWN_STRIP_PACKAGE_SCHEMA
        if (entry.get("origen") == "retirado") != is_withdrawn:
            problems.append(f"{where}.origen: no casa con el esquema del paquete")
    if set(documents) - listed:
        problems.append(f"{STRIP_INDEX_FILE_NAME}: hay paquetes que no están en el índice")
    return tuple(problems)
