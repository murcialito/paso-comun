"""Señales estructuradas de un tramo para el minado de reglas candidatas — historia #1048, ADR de
#1041 (catálogo `senales_revision@1`).

Cada señal es una propiedad cerrada de un tramo publicado, con una lista cerrada de valores. Un
valor fuera de la lista sale `otro`. **Solo se leen** las claves que el catálogo nombra: nunca
`texto`, `etiqueta`, `aviso*`, `descripcion_criterio`, `evidencia`, `rotulo`, URL ni nada de las
revisiones (ni `review_note`). Los calificativos no son señal: solo existen en las aprobaciones
y serían el propio veredicto (ADR de #1041 §2.4).

Las listas salen de los `Literal` del dominio, no se copian a mano: un test falla si uno crece
y el catálogo no. Solo stdlib.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, get_args

from parcel_intel.domain.convergence import ConvergenceValue
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.indicio_package import ReviewableIndicio
from parcel_intel.domain.indicio_planning_context import PLANNING_CONTEXT_CATEGORY
from parcel_intel.domain.indicio_union_types import REST_PROPERTY
from parcel_intel.domain.legal_status import TRAIL_LEGAL_STATES
from parcel_intel.domain.public_card import ConfidenceLevel
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_SOURCE_KEY,
    STREET_CITATION_VALUE,
)
from parcel_intel.domain.trail import SourceKind

SIGNALS_VERSION: Final = "senales_revision@1"
OTHER: Final = "otro"
NO_DATA: Final = "sin_dato"
NO_DATA_PLURAL: Final = "sin_datos"
ABSENT: Final = "ausente"
UNUSABLE_VALUES: Final[frozenset[str]] = frozenset({OTHER, NO_DATA, NO_DATA_PLURAL})
"""Valores que no describen nada que una regla pueda usar: nunca forman una condición."""

LENGTH_CUTS_M: Final[tuple[float, ...]] = (50.0, 150.0, 500.0)
"""Cortes de la señal `longitud`, en m, intervalos `[a, b)`. Valor inicial a revisar con el
fundador (ADR de #1041)."""
_LENGTH_VALUES: Final = ("menos_50", "50_150", "150_500", "500_o_mas", NO_DATA)

CONVERGENCE_SOURCES: Final[tuple[str, ...]] = (*get_args(SourceKind), STREET_CITATION_SOURCE_KEY)
"""Fuentes con una señal `conv_<fuente>`: las de trazado y el callejero oficial."""
CONVERGENCE_VALUES: Final[tuple[str, ...]] = (
    *get_args(ConvergenceValue),
    STREET_CITATION_VALUE,
    ABSENT,
)
_ORTHOPHOTO_PREFIX: Final = "ortofoto"
_IMAGE_VALUE: Final = "imagen_disponible"

_SOURCE_LABELS: Final[Mapping[str, str]] = {
    "via_pecuaria_oficial": "vía pecuaria oficial",
    "catastro_vt": "Catastro (VT)",
    "ign_red_transporte": "red de transporte del IGN",
    "planimetria_historica": "planimetría histórica",
    "mtn50_historico": "MTN50 histórico",
    "minuta_mtn50_historica": "minuta del MTN50",
    "plano_real_sitio_historico": "plano del Real Sitio",
    "topografia_grabada_historica": "topografía grabada",
    STREET_CITATION_SOURCE_KEY: "callejero oficial",
}

_VALUE_LABELS: Final[Mapping[str, str]] = {
    "menos_50": "menos de 50 m",
    "50_150": "de 50 a 150 m",
    "150_500": "de 150 a 500 m",
    "500_o_mas": "500 m o más",
    "si": "sí",
    "no": "no",
    "ausente_en_fuente": "ausente en una fuente",
    NO_DATA: "sin dato",
    NO_DATA_PLURAL: "sin datos",
}


@dataclass(frozen=True)
class SignalSpec:
    """Una señal: su nombre, su lista cerrada de valores y los textos fijos del informe."""

    name: str
    values: tuple[str, ...]
    label: str
    value_labels: tuple[tuple[str, str], ...] = ()

    def label_of(self, value: str) -> str:
        """Etiqueta fija de un valor (nunca texto leído de un tramo)."""
        for known, text in self.value_labels:
            if known == value:
                return text
        return _VALUE_LABELS.get(value, value.replace("_", " "))

    def usable_values(self) -> tuple[str, ...]:
        return tuple(v for v in self.values if v not in UNUSABLE_VALUES)


def _convergence_specs() -> tuple[SignalSpec, ...]:
    return tuple(
        SignalSpec(
            f"conv_{source}",
            CONVERGENCE_VALUES,
            f"convergencia: {_SOURCE_LABELS[source]}",
        )
        for source in CONVERGENCE_SOURCES
    )


SIGNAL_CATALOGUE: Final[tuple[SignalSpec, ...]] = (
    SignalSpec("confianza", get_args(ConfidenceLevel), "confianza"),
    SignalSpec("tipo", tuple(k.lower() for k in get_args(DiscrepancyKind)), "tipo de indicio"),
    SignalSpec("longitud", _LENGTH_VALUES, "longitud del tramo"),
    SignalSpec("muy_corto", ("si", "no", NO_DATA), "tramo muy corto"),
    SignalSpec("estado_tramo", ("con_eje", "sin_eje"), "estado del tramo"),
    SignalSpec("eje", ("principal", "secundario", NO_DATA), "eje del tramo"),
    SignalSpec("unida", ("si", "no"), "tramo unido por fuente de contraste"),
    SignalSpec("resto_union", ("si", "no"), "resto de una unión"),
    SignalSpec("estado_juridico", (*TRAIL_LEGAL_STATES, "ninguno", "varios"), "estado jurídico"),
    SignalSpec("planeamiento", (PLANNING_CONTEXT_CATEGORY, "ninguno"), "planeamiento"),
    *_convergence_specs(),
    SignalSpec("imagenes", ("disponible", "no"), "imágenes de comparación"),
)
"""Catálogo `senales_revision@1`, en orden fijo (el orden de las condiciones y de los empates)."""

SIGNAL_NAMES: Final[tuple[str, ...]] = tuple(spec.name for spec in SIGNAL_CATALOGUE)
_SPECS: Final[Mapping[str, SignalSpec]] = {spec.name: spec for spec in SIGNAL_CATALOGUE}

UNUSED_SIGNALS: Final[tuple[tuple[str, str], ...]] = (
    ("ndvi_sentinel2", "interruptor_apagado"),
    ("zona_edificada", "unidad_trozo"),
    ("planeamiento_por_trozo", "unidad_trozo"),
    ("callejero_por_trozo", "unidad_trozo"),
    ("barreras_osm", "solo_candidatos"),
    ("cruce_cauce", "pendiente"),
    ("cruce_infraestructura", "pendiente"),
)
"""Señales que no entran en el minado y su motivo cerrado (ADR de #1041 §2.5). Las dos últimas
las trae la historia #1049 y salen de esta lista cuando entren."""


def signal_spec(name: str) -> SignalSpec:
    return _SPECS[name]


def describe_condition(condition: tuple[tuple[str, str], ...]) -> str:
    """Descripción de una condición con las etiquetas fijas del catálogo."""
    return " y ".join(
        f"{signal_spec(name).label}: {signal_spec(name).label_of(value)}"
        for name, value in condition
    )


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _length(properties: Mapping[str, object]) -> str:
    raw = _mapping(properties.get("tramo")).get("longitud_m")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return NO_DATA
    for index, cut in enumerate(LENGTH_CUTS_M):
        if raw < cut:
            return _LENGTH_VALUES[index]
    return _LENGTH_VALUES[len(LENGTH_CUTS_M)]


def _legal(item: ReviewableIndicio) -> str:
    states = {str(entry.get("estado")) for entry in item.legal_status or ()}
    if not states:
        return "ninguno"
    if len(states) > 1:
        return "varios"
    return next(iter(states))


def _convergence(properties: Mapping[str, object]) -> tuple[dict[str, str], bool]:
    """Valor por fuente (la primera fila de cada una) y si alguna fila de ortofoto trae imagen.
    Solo se leen `fuente` y `valor`."""
    rows = _mapping(properties.get("convergencia")).get("filas")
    values: dict[str, str] = {}
    images = False
    for raw in rows if isinstance(rows, list) else ():
        row = _mapping(raw)
        source, value = row.get("fuente"), row.get("valor")
        if not isinstance(source, str) or not isinstance(value, str):
            continue
        if source.startswith(_ORTHOPHOTO_PREFIX):
            images = images or value == _IMAGE_VALUE
        else:
            values.setdefault(source, value)
    return values, images


def _in_list(spec: SignalSpec, value: str) -> str:
    return value if value in spec.values else OTHER


def feature_signals(item: ReviewableIndicio) -> Mapping[str, str]:
    """Las señales de un tramo, una por cada entrada de `SIGNAL_CATALOGUE` y en su orden."""
    properties = item.feature.properties
    stretch = item.stretch
    rest = properties.get(REST_PROPERTY) is not None
    raw_planning = _mapping(properties.get("planeamiento")).get("categoria")
    short = stretch.get("muy_corto")
    state = stretch.get("estado")
    if state == "con_eje":
        axis = "secundario" if "eje_n" in stretch else "principal"
    else:
        axis = NO_DATA
    convergence, images = _convergence(properties)
    raw: dict[str, str] = {
        "confianza": item.confidence,
        "tipo": item.kind.lower(),
        "longitud": _length(properties),
        "muy_corto": NO_DATA if not isinstance(short, bool) else ("si" if short else "no"),
        "estado_tramo": state if isinstance(state, str) else OTHER,
        "eje": axis,
        "unida": "si" if len(item.origins) > 1 and not rest else "no",
        "resto_union": "si" if rest else "no",
        "estado_juridico": _legal(item),
        "planeamiento": raw_planning if isinstance(raw_planning, str) else "ninguno",
        "imagenes": "disponible" if images else "no",
    }
    for source in CONVERGENCE_SOURCES:
        raw[f"conv_{source}"] = convergence.get(source, ABSENT)
    return {name: _in_list(_SPECS[name], raw[name]) for name in SIGNAL_NAMES}
