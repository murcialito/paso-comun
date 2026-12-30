"""Capa de contexto del Nomenclátor Geográfico Básico (NGBE): fuentes, manantiales, pozos y
puentes cerca de los trazados (historia #631, hija A de #619).

Lógica pura (solo stdlib). La `etiqueta` del NGBE es el nombre completo del lugar y puede
contener el de una persona: vive solo en `NamedPlaceRecord`, en memoria, para clasificar.
Nada de lo que se guarda (`NamedPlacePoint`) ni de lo que sale en un mensaje la lleva.
"""

import hashlib
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final, Literal, get_args

from parcel_intel.domain.geometry import (
    EmptyGeometryError,
    Point,
    TrailShape,
    distance_point_to_shape,
    expand_bbox,
    shape_bbox,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation

NamedPlaceSubtype = Literal["fuente", "manantial", "pozo", "puente"]
DiscardReason = Literal[
    "fuera_del_termino", "clase_no_admitida", "etiqueta_fuera_de_lista", "lejos_de_trazados"
]
DISCARD_REASONS: Final[tuple[DiscardReason, ...]] = get_args(DiscardReason)
"""Los cuatro motivos, en este orden, para el resumen: siempre presentes, también a 0."""

ADMITTED_CLASSES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "5.5": "Hidrónimo puntual",
        "2.2.1": "Construcción/instalación abierta",
    }
)
"""Clases del NGBE admitidas (código → nombre exacto del campo `tipo`)."""

LEADING_TERMS: Final[Mapping[str, Mapping[str, NamedPlaceSubtype]]] = MappingProxyType(
    {
        "5.5": MappingProxyType({"Fuente": "fuente", "Manantial": "manantial", "Pozo": "pozo"}),
        "2.2.1": MappingProxyType(
            {"Puente": "puente", "Pontón": "puente", "Puentecillo": "puente"}
        ),
    }
)
"""Palabra inicial EXACTA de la etiqueta, por clase. Sin normalizar: mayúsculas, tildes,
espacios y plurales distintos caen en `etiqueta_fuera_de_lista`."""

PROXIMITY_THRESHOLD_M: Final = 200.0
"""Distancia máxima, en metros y en EPSG:25830, al borde de una pieza de vías pecuarias o de
camino actual. Valor inicial NO validado (decisión del fundador en #619): ajustable."""

NAMED_PLACE_METHOD: Final = "nomenclator_ngbe_cercania@1"
"""Cambiar la tabla de clases, las palabras o el umbral sube la versión."""
NAMED_PLACE_SRID: Final = 25830

NAMED_PLACE_SOURCE: Final = "ign-ngbe"
NAMED_PLACE_ATTRIBUTION: Final = "Obra derivada de NGBE Continua CC-BY 4.0 ign.es"
NAMED_PLACE_LICENSE: Final = "CC BY 4.0 — «NGBE CC-BY 4.0 ign.es» (REGISTRY.md, historia #586)"
NAMED_PLACE_NOTICE: Final = (
    "topónimos del Nomenclátor Geográfico Básico; no prueban que el lugar exista hoy "
    "ni que sea accesible"
)
NAMED_PLACE_CARD: Final = (
    "Lugares con nombre del Nomenclátor Geográfico Básico del IGN. Es un topónimo: no prueba "
    "que el punto exista hoy ni que se pueda acceder a él. No modifica la confianza de ningún "
    "tramo por comprobar."
)
"""Texto aprobado por el fundador, literal (comentario del 2026-12-05 en #619)."""

NAMED_PLACE_TEXT_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 12, 30),
    validation_url="https://github.com/murcialito/paso-comun/issues/1125#issuecomment-8224352598",
    text_hash="78c588e76c3d61fac120f0c9f644999f00b626034e6fa9c5b60b98b42ad0408f",
)
"""Marca del visto bueno del fundador (historia #632): fecha, URL y sha256 del texto canónico
de `named_place_text_fingerprint`. Cambiar una letra de la ficha exige un visto bueno nuevo."""


def named_place_text_fingerprint() -> str:
    """Texto canónico de lo que aprobó el fundador."""
    return f"FICHA|{NAMED_PLACE_CARD}"


def compute_named_place_text_hash() -> str:
    return hashlib.sha256(named_place_text_fingerprint().encode("utf-8")).hexdigest()


def named_place_texts_approved(validation: TextValidation | None = None) -> bool:
    """La marca existe y su huella es la de los textos de hoy (sin argumento, la marca
    vigente del módulo, leída en cada llamada)."""
    mark = NAMED_PLACE_TEXT_VALIDATION if validation is None else validation
    return mark.text_hash == compute_named_place_text_hash()


_CLASS_CODE_RE: Final = re.compile(r"\d+(\.\d+)*")
_IDENTIFIER_RE: Final = re.compile(r"\d+")
_INE_RE: Final = re.compile(r"\d{5}")


class NamedPlaceClassError(ValueError):
    """Un registro del NGBE no es clasificable. Los mensajes llevan el id del NGBE y el campo,
    nunca el valor (puede traer el nombre de una persona)."""


@dataclass(frozen=True)
class NamedPlaceRecord:
    """Lo que entrega el port; vive solo en memoria."""

    identifier: str  # id del NGBE, solo dígitos
    class_code: str  # codigo_ngbe
    class_name: str  # tipo
    label: str  # etiqueta: NUNCA se persiste ni se imprime
    source_tag: str  # campo `fuente` (MITMA.IGN.BTN25…)
    record_date: date  # campo `fecha`
    point: Point  # EPSG:25830

    def __repr__(self) -> str:
        return f"NamedPlaceRecord(identifier={self.identifier!r})"


@dataclass(frozen=True)
class NamedPlaceDownload:
    records: tuple[NamedPlaceRecord, ...]
    provenance: Provenance
    number_matched: int | None  # se anota, no se compara (lección de #586)


def leading_term(label: str) -> str:
    """El texto hasta el primer espacio, o la etiqueta entera si no tiene espacios."""
    return label.split(" ", 1)[0]


def classify(
    record: NamedPlaceRecord,
) -> NamedPlaceSubtype | Literal["clase_no_admitida", "etiqueta_fuera_de_lista"]:
    """Subtipo del lugar, o el motivo de descarte. Lanza `NamedPlaceClassError` ante un
    `codigo_ngbe` mal formado, un `tipo` vacío o una pareja código–tipo incoherente."""
    identifier = record.identifier
    if not _CLASS_CODE_RE.fullmatch(record.class_code):
        raise NamedPlaceClassError(f"lugar {identifier}: codigo_ngbe mal formado")
    if not record.class_name.strip():
        raise NamedPlaceClassError(f"lugar {identifier}: tipo vacío")
    admitted_name = ADMITTED_CLASSES.get(record.class_code)
    if admitted_name is not None and record.class_name != admitted_name:
        raise NamedPlaceClassError(f"lugar {identifier}: pareja codigo_ngbe/tipo incoherente")
    if admitted_name is None:
        if record.class_name in ADMITTED_CLASSES.values():
            raise NamedPlaceClassError(f"lugar {identifier}: pareja codigo_ngbe/tipo incoherente")
        return "clase_no_admitida"
    subtype = LEADING_TERMS[record.class_code].get(leading_term(record.label))
    if subtype is None:
        return "etiqueta_fuera_de_lista"
    return subtype


def nearest_trail_distance(
    point: Point, shapes: Sequence[TrailShape], within_m: float | None = None
) -> float | None:
    """Mínima distancia (EPSG:25830) del punto al borde de las formas; 0 = dentro de una franja.
    Ignora las formas sin segmentos. `None` si no hay ninguna medible. Con `within_m`, las
    formas cuya caja ampliada `within_m` no contiene el punto se saltan (no pueden estar a
    menos de esa distancia), lo que no cambia ningún resultado ≤ `within_m`."""
    best: float | None = None
    for shape in shapes:
        if within_m is not None:
            try:
                minx, miny, maxx, maxy = expand_bbox(shape_bbox(shape), within_m)
            except EmptyGeometryError:
                continue
            if not (minx <= point[0] <= maxx and miny <= point[1] <= maxy):
                continue
        try:
            distance = distance_point_to_shape(point, shape)
        except EmptyGeometryError:
            continue
        if best is None or distance < best:
            best = distance
    return best


def is_near_trails(distance: float | None) -> bool:
    return distance is not None and distance <= PROXIMITY_THRESHOLD_M


@dataclass(frozen=True)
class NamedPlacePoint:
    """Lo que se guarda y se publica: sin etiqueta."""

    identifier: str
    subtype: NamedPlaceSubtype
    class_code: str
    source_tag: str
    record_date: date
    point: Point  # EPSG:25830
    distance_m: float  # >= 0, redondeada a 0,1 m

    def __post_init__(self) -> None:
        if not _IDENTIFIER_RE.fullmatch(self.identifier):
            raise ValueError("el id del NGBE debe ser solo dígitos")
        if self.class_code not in LEADING_TERMS or (
            self.subtype not in LEADING_TERMS[self.class_code].values()
        ):
            raise ValueError(f"lugar {self.identifier}: subtipo incoherente con codigo_ngbe")
        if not self.source_tag.strip():
            raise ValueError(f"lugar {self.identifier}: fuente_ngbe vacía")
        if not all(math.isfinite(c) for c in self.point):
            raise ValueError(f"lugar {self.identifier}: coordenada no finita")
        if not (math.isfinite(self.distance_m) and self.distance_m >= 0):
            raise ValueError(f"lugar {self.identifier}: distancia no válida")


@dataclass(frozen=True)
class MunicipalNamedPlaceLayer:
    """Salida del caso de uso: la capa de un municipio."""

    municipality: MunicipalBoundary
    points: tuple[NamedPlacePoint, ...]  # ordenados por (len(id), id)
    returned: int  # devueltas por el servicio, sin duplicados
    number_matched: int | None
    discards: Mapping[DiscardReason, int]  # todas las claves, también a 0
    provenance: Provenance  # la del NGBE
    trail_provenances: tuple[Provenance, Provenance]  # vías pecuarias y camino actual
    method: str = NAMED_PLACE_METHOD
    threshold_m: float = PROXIMITY_THRESHOLD_M

    def __post_init__(self) -> None:
        if set(self.discards) != set(DISCARD_REASONS):
            raise ValueError("los descartes deben llevar los cuatro motivos")


@dataclass(frozen=True)
class DerivedNamedPlaceLayer:
    """Lo que lee `publicar-capas` (hija B, #632) del fichero derivado."""

    municipality_code: str
    municipality_name: str
    provenance: Provenance
    points: tuple[NamedPlacePoint, ...]  # vacía = «sin puntos»
    method: str
    threshold_m: float

    def __post_init__(self) -> None:
        if not _INE_RE.fullmatch(self.municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        if not self.municipality_name.strip():
            raise ValueError("nombre de municipio vacío")
        ids = [p.identifier for p in self.points]
        if len(set(ids)) != len(ids):
            raise ValueError("ids del NGBE repetidos")
        if self.points and not (self.provenance.license or "").strip():
            raise ValueError("la procedencia del NGBE necesita licencia")


@dataclass(frozen=True)
class PublishableNamedPlace:
    """Un punto con la procedencia de su capa, para pasar por la puerta `PublishableLayer`
    (ADR 0028). Sin etiqueta: no la tiene el dominio de lo guardado."""

    point: NamedPlacePoint
    provenance: Provenance

    @property
    def identifier(self) -> str:
        return self.point.identifier
