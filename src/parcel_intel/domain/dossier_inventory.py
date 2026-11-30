"""Ficha de inventario del dossier de un tramo (historia #289, ADR 0070).

Sección opcional del dossier (ADR 0061) con la estructura de la ficha de inventario de
caminos de la guía de Ecologistas en Acción (2016): datos básicos, descripción del
recorrido, características técnicas, entorno y elementos funcionales, y fotografía aérea.
El sistema rellena lo que sabe y marca lo demás como pendiente; nunca deja un campo vacío.
El bloque de la guía sobre cómo llegó el camino a ser público no existe aquí: es una
calificación jurídica y le toca al ayuntamiento (ADR 0070).

El dominio recibe todo calculado salvo lo geométrico simple sobre el trazado en
EPSG:25830 (longitud, inicio y fin). Las conexiones con capas (#292) y la anchura oficial
(#290, ADR 0085) entran ya redactadas. El código de inventario (#288) entra como texto; su formato
y su prefijo los comprueba `Dossier`, que conoce el municipio.

Textos fijos: propuestos por el arquitecto y aprobados por el fundador el 2026-11-29
(`INVENTORY_TEXT_VALIDATION` lleva la URL de su comentario y la huella de
`compute_inventory_text_hash()`; cambiar un texto exige otra aprobación y otra huella).

Importa solo `dossier_validation` (módulo hoja) y módulos que no importan `dossier`: sin
ciclo `dossier` ↔ `dossier_inventory`. Solo stdlib. Los mensajes de error nombran campo y
motivo, nunca el valor rechazado (lección de #168).
"""

import hashlib
import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.domain.candidate_evaluation import has_cadastral_reference_shape
from parcel_intel.domain.dossier_validation import (
    MAX_SHORT_TEXT,
    InvalidDossierError,
    check_lines,
    check_text,
    check_tuple,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import TextValidation, banned_words_in

InventoryConnectionKind = Literal["via_pecuaria", "red_ign"]
INVENTORY_CONNECTION_KINDS: tuple[InventoryConnectionKind, ...] = ("via_pecuaria", "red_ign")
MAX_INVENTORY_CONNECTIONS = 12
"""Tope de conexiones de una ficha; #292 agrupa la red del IGN para no pasar de aquí."""

# Rango plausible de EPSG:25830 en la península (no es un límite del CRS: es una guarda
# contra un trazado en grados de EPSG:4326 o en otro CRS). Inclusivo. A revisar.
STRETCH_X_RANGE_M = (-100_000.0, 1_100_000.0)
STRETCH_Y_RANGE_M = (3_900_000.0, 4_900_000.0)

Stretch = tuple[tuple[tuple[float, float], ...], ...]

# --- Textos fijos (propuestos por el arquitecto; aprobados por el fundador, ADR 0070) ----
SECTION_INVENTORY = "Ficha de inventario"
INVENTORY_INTRO = (
    "Campos ordenados según la ficha de inventario de caminos de la guía de Ecologistas en "
    "Acción (2016). Cada campo lleva el dato de las fuentes consultadas o indica que queda "
    "pendiente."
)
BLOCK_BASIC = "Datos básicos"
BLOCK_ROUTE = "Descripción del recorrido"
BLOCK_TECHNICAL = "Características técnicas"
BLOCK_SURROUNDINGS = "Entorno y elementos funcionales"
BLOCK_AERIAL = "Fotografía aérea"
LABEL_INVENTORY_CODE = "Código de inventario"
LABEL_LOCATION = "Localización"
LABEL_DOCUMENTATION = "Documentación"
LABEL_PARTS = "Tramos"
LABEL_SIGNAGE = "Señalización"
LABEL_PASSAGE_LIMITS = "Limitaciones de paso"
LABEL_OBSERVATIONS = "Observaciones"
LABEL_START = "Inicio"
LABEL_END = "Fin"
LABEL_CRS = "Sistema de referencia"
LABEL_PLACES = "Parajes"
LABEL_CONNECTIONS = "Conexiones y coincidencias con las capas consultadas"
LABEL_LENGTH = "Longitud"
LABEL_OFFICIAL_WIDTH = "Anchura oficial"
LABEL_REAL_WIDTH = "Anchura real (máxima y mínima)"
LABEL_SURFACE = "Pavimento"
LABEL_SLOPES = "Pendientes"
LABEL_WORKS = "Obras"
LABEL_PASSABILITY = "Transitabilidad"
LABEL_SURROUNDINGS = "Entorno"
LABEL_FUNCTIONAL = "Elementos funcionales (fuentes, abrevaderos, puentes…)"
NO_DATA_TEXT = "sin dato en las fuentes consultadas"
VISIT_TEXT = "a rellenar tras la visita"
FIELD_CHECK_TEXT = "a rellenar por quien verifique sobre el terreno"
PARTS_ONE_TEXT = "1 parte"
PARTS_TEXT = "{n} partes"
COORDINATES_TEXT = "X: {x} m · Y: {y} m"
CRS_TEXT = "ETRS89 / UTM huso 30N (EPSG:25830)"
LENGTH_TEXT = "{metros} m, medida sobre el trazado del tramo"
AERIAL_TEXT = "Las imágenes del tramo están en la sección «{seccion}» de este documento."

INVENTORY_TEXTS: dict[str, str] = {
    "SECTION_INVENTORY": SECTION_INVENTORY,
    "INVENTORY_INTRO": INVENTORY_INTRO,
    "BLOCK_BASIC": BLOCK_BASIC,
    "BLOCK_ROUTE": BLOCK_ROUTE,
    "BLOCK_TECHNICAL": BLOCK_TECHNICAL,
    "BLOCK_SURROUNDINGS": BLOCK_SURROUNDINGS,
    "BLOCK_AERIAL": BLOCK_AERIAL,
    "LABEL_INVENTORY_CODE": LABEL_INVENTORY_CODE,
    "LABEL_LOCATION": LABEL_LOCATION,
    "LABEL_DOCUMENTATION": LABEL_DOCUMENTATION,
    "LABEL_PARTS": LABEL_PARTS,
    "LABEL_SIGNAGE": LABEL_SIGNAGE,
    "LABEL_PASSAGE_LIMITS": LABEL_PASSAGE_LIMITS,
    "LABEL_OBSERVATIONS": LABEL_OBSERVATIONS,
    "LABEL_START": LABEL_START,
    "LABEL_END": LABEL_END,
    "LABEL_CRS": LABEL_CRS,
    "LABEL_PLACES": LABEL_PLACES,
    "LABEL_CONNECTIONS": LABEL_CONNECTIONS,
    "LABEL_LENGTH": LABEL_LENGTH,
    "LABEL_OFFICIAL_WIDTH": LABEL_OFFICIAL_WIDTH,
    "LABEL_REAL_WIDTH": LABEL_REAL_WIDTH,
    "LABEL_SURFACE": LABEL_SURFACE,
    "LABEL_SLOPES": LABEL_SLOPES,
    "LABEL_WORKS": LABEL_WORKS,
    "LABEL_PASSABILITY": LABEL_PASSABILITY,
    "LABEL_SURROUNDINGS": LABEL_SURROUNDINGS,
    "LABEL_FUNCTIONAL": LABEL_FUNCTIONAL,
    "NO_DATA_TEXT": NO_DATA_TEXT,
    "VISIT_TEXT": VISIT_TEXT,
    "FIELD_CHECK_TEXT": FIELD_CHECK_TEXT,
    "PARTS_ONE_TEXT": PARTS_ONE_TEXT,
    "PARTS_TEXT": PARTS_TEXT,
    "COORDINATES_TEXT": COORDINATES_TEXT,
    "CRS_TEXT": CRS_TEXT,
    "LENGTH_TEXT": LENGTH_TEXT,
    "AERIAL_TEXT": AERIAL_TEXT,
}
"""Todos los textos fijos de la sección, por nombre de constante."""

INVENTORY_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 11, 29),
    validation_url="https://github.com/murcialito/paso-comun/pull/358#issuecomment-7253263676",
    text_hash="43444d1fed23f7c6d2675d463cce022ae70c21be6fcb310ea825732b9ae60c53",
)
"""Marca de aprobación del fundador de los textos de `INVENTORY_TEXTS` (ADR 0070)."""


def inventory_text_fingerprint() -> str:
    """Texto canónico de los textos fijos: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{INVENTORY_TEXTS[key]}" for key in sorted(INVENTORY_TEXTS))


def compute_inventory_text_hash() -> str:
    return hashlib.sha256(inventory_text_fingerprint().encode("utf-8")).hexdigest()


# --- Entidades ----------------------------------------------------------------
def _check_free_text(value: str, field: str) -> None:
    """Sin forma de referencia catastral ni localizador de parcela (no cita el texto)."""
    if (
        CADASTRAL_REFERENCE_RE.search(value)
        or PARCEL_LOCATOR_RE.search(value)
        or has_cadastral_reference_shape(value)
    ):
        raise InvalidDossierError(field, "tiene la forma de una referencia catastral")


@dataclass(frozen=True)
class InventoryConnection:
    """Conexión o coincidencia con una capa ya redactada por #292; se muestra tal cual."""

    kind: InventoryConnectionKind
    description: str

    def __post_init__(self) -> None:
        if self.kind not in INVENTORY_CONNECTION_KINDS:
            raise InvalidDossierError("inventario: conexión: tipo", "no es un tipo admitido")
        check_text(self.description, "inventario: conexión", max_length=MAX_SHORT_TEXT)
        _check_free_text(self.description, "inventario: conexión")
        if banned_words_in(self.description):
            raise InvalidDossierError("inventario: conexión", "con palabras vetadas")


InventoryWidthSource = Literal["orden", "ley"]
INVENTORY_WIDTH_SOURCES: tuple[InventoryWidthSource, ...] = ("orden", "ley")
MAX_INVENTORY_WIDTH_VALUES = 6
"""Tope de anchuras de una vía; más hace fallar el cálculo, nunca se recorta (#290)."""

_BOE_ID_IN_TEXT_RE = re.compile(r"BOE-A-\d{4}-\d+")
_DOT_DECIMAL_RE = re.compile(r"\d\.\d")
_LONG_DECIMAL_RE = re.compile(r",\d{3}")


def _check_figures(value: str, field: str) -> None:
    """Cifras con coma decimal y sin más de dos decimales (CA10 de #290)."""
    if _DOT_DECIMAL_RE.search(value):
        raise InvalidDossierError(field, "cifra con punto decimal")
    if _LONG_DECIMAL_RE.search(value):
        raise InvalidDossierError(field, "cifra con más de dos decimales")


@dataclass(frozen=True)
class InventoryWidthValue:
    """Una anchura citada con su fuente (historia #290, ADR 0085; sustituye al contrato
    orientativo de ADR 0070 §5).

    - `orden`: `text` es `describe_legal_width` (con «Tramo n de la orden: » delante si la
      orden da anchuras por tramo) y lleva el identificador BOE de la orden; sin `quote`.
    - `ley`: `text` es el texto fijo que dice que es el máximo de la ley para el tipo, no la
      anchura del tramo; `quote` es la línea literal del art. 4 (sin filtro de palabras
      vetadas: es literal), la única que lleva la cifra.

    `attribution` (≥ 1 línea): ficha, PDF y condiciones del BOE, o la cita del catálogo."""

    source: InventoryWidthSource
    text: str
    quote: str | None
    attribution: tuple[str, ...]

    def __post_init__(self) -> None:
        where = "inventario: anchura oficial"
        if self.source not in INVENTORY_WIDTH_SOURCES:
            raise InvalidDossierError(f"{where}: fuente", "no es una fuente admitida")
        check_text(self.text, where)
        _check_free_text(self.text, where)
        if banned_words_in(self.text):
            raise InvalidDossierError(where, "con palabras vetadas")
        _check_figures(self.text, where)
        if self.source == "orden":
            if not _BOE_ID_IN_TEXT_RE.search(self.text):
                raise InvalidDossierError(where, "una anchura de orden sin su identificador BOE")
            if self.quote is not None:
                raise InvalidDossierError(f"{where}: cita", "una anchura de orden no lleva cita")
        else:
            if self.quote is None:
                raise InvalidDossierError(f"{where}: cita", "una anchura de ley exige su cita")
            check_text(self.quote, f"{where}: cita")
            _check_free_text(self.quote, f"{where}: cita")
            _check_figures(self.quote, f"{where}: cita")
        check_tuple(self.attribution, f"{where}: atribución", non_empty=True)
        for k, line in enumerate(self.attribution, start=1):
            line_where = f"{where}: atribución, línea {k}"
            check_text(line, line_where)
            _check_free_text(line, line_where)


@dataclass(frozen=True)
class InventoryWidthEntry:
    """Anchura oficial de una vía pecuaria coincidente. `trail_name` `None` → «una vía
    pecuaria»; `trail_type` es el `tipo` común del grupo (`None` si no hay uno solo);
    `note` solo es el texto de varias anchuras de la orden; `values` vacío = «sin dato en
    las fuentes consultadas». Todos los valores son de la misma fuente."""

    trail_name: str | None
    trail_type: str | None
    note: str | None
    values: tuple[InventoryWidthValue, ...]

    def __post_init__(self) -> None:
        where = "inventario: anchura oficial: vía"
        for field, label in (("nombre", self.trail_name), ("tipo", self.trail_type)):
            if label is None:
                continue
            check_text(label, f"{where}: {field}", max_length=MAX_SHORT_TEXT)
            _check_free_text(label, f"{where}: {field}")
            if banned_words_in(label):
                raise InvalidDossierError(f"{where}: {field}", "con palabras vetadas")
        if self.note is not None:
            check_text(self.note, f"{where}: nota")
        check_tuple(self.values, f"{where}: anchuras", non_empty=False)
        if len(self.values) > MAX_INVENTORY_WIDTH_VALUES:
            raise InvalidDossierError(f"{where}: anchuras", f"más de {MAX_INVENTORY_WIDTH_VALUES}")
        for k, value in enumerate(self.values, start=1):
            if not isinstance(value, InventoryWidthValue):
                raise InvalidDossierError(f"{where}: anchura {k}", "no es un InventoryWidthValue")
        if len({value.source for value in self.values}) > 1:
            raise InvalidDossierError(f"{where}: anchuras", "mezcla fuentes")
        if self.note is not None and not self.values:
            raise InvalidDossierError(f"{where}: nota", "sin anchuras")


@dataclass(frozen=True)
class InventoryWidth:
    """Anchura oficial citada de las vías pecuarias coincidentes, una entrada por vía en
    el orden de las conexiones (historia #290, ADR 0085). Al menos una entrada con
    anchura: si ninguna la tiene, `InventorySheet.official_width` es `None`."""

    entries: tuple[InventoryWidthEntry, ...]

    def __post_init__(self) -> None:
        where = "inventario: anchura oficial"
        check_tuple(self.entries, f"{where}: vías", non_empty=True)
        if len(self.entries) > MAX_INVENTORY_CONNECTIONS:
            raise InvalidDossierError(f"{where}: vías", f"más de {MAX_INVENTORY_CONNECTIONS}")
        for k, entry in enumerate(self.entries, start=1):
            if not isinstance(entry, InventoryWidthEntry):
                raise InvalidDossierError(f"{where}: vía {k}", "no es un InventoryWidthEntry")
        if not any(entry.values for entry in self.entries):
            raise InvalidDossierError(f"{where}: vías", "ninguna con anchura")


@dataclass(frozen=True)
class InventorySheet:
    """Datos de la ficha de inventario de un tramo a verificar aprobado.

    `stretch_m`: el trazado en EPSG:25830, (X, Y) en metros, partes en orden."""

    stretch_m: Stretch
    inventory_code: str | None = None  # texto del código de #288 (`InventoryCode.code`)
    connections: tuple[InventoryConnection, ...] = ()
    official_width: InventoryWidth | None = None

    def __post_init__(self) -> None:
        check_lines(self.stretch_m, "inventario: trazado")
        for k, part in enumerate(self.stretch_m, start=1):
            for j, (x, y) in enumerate(part, start=1):
                if not (
                    STRETCH_X_RANGE_M[0] <= x <= STRETCH_X_RANGE_M[1]
                    and STRETCH_Y_RANGE_M[0] <= y <= STRETCH_Y_RANGE_M[1]
                ):
                    raise InvalidDossierError(
                        f"inventario: trazado, parte {k}, punto {j}",
                        "fuera del rango de EPSG:25830",
                    )
        if self.inventory_code is not None:
            check_text(self.inventory_code, "inventario: código")
        check_tuple(self.connections, "inventario: conexiones", non_empty=False)
        if len(self.connections) > MAX_INVENTORY_CONNECTIONS:
            raise InvalidDossierError(
                "inventario: conexiones", f"más de {MAX_INVENTORY_CONNECTIONS}"
            )
        for k, connection in enumerate(self.connections, start=1):
            if not isinstance(connection, InventoryConnection):
                raise InvalidDossierError(
                    f"inventario: conexión {k}", "no es un InventoryConnection"
                )
        if self.official_width is not None and not isinstance(self.official_width, InventoryWidth):
            raise InvalidDossierError("inventario: anchura oficial", "no es un InventoryWidth")


# --- Cálculos y formatos ------------------------------------------------------
def stretch_length_m(stretch_m: Stretch) -> float:
    """Suma de las longitudes euclídeas de los segmentos de cada parte (`math.hypot`,
    `math.fsum`). Los huecos entre partes no cuentan."""
    return math.fsum(
        math.hypot(x2 - x1, y2 - y1)
        for part in stretch_m
        for (x1, y1), (x2, y2) in zip(part, part[1:], strict=False)  # lección de 0017
    )


def start_end_points(
    stretch_m: Stretch,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """(primer punto de la primera parte, último punto de la última parte)."""
    return stretch_m[0][0], stretch_m[-1][-1]


def round_half_up(value: float) -> int:
    """Redondeo de la mitad hacia arriba: `math.floor(value + 0.5)`."""
    return math.floor(value + 0.5)


def format_coordinate_m(value: float) -> str:
    """Metros enteros, sin separador de miles (se copian tal cual a un GPS o SIG)."""
    return str(round_half_up(value))


def format_length_m(value: float) -> str:
    """Metros con un decimal, coma decimal y punto de miles («1.713,0»).

    Las décimas son `floor(value * 10 + 0.5)` sobre el `float`, sin `Decimal`. El producto
    `value * 10` se redondea al `float` más cercano, así que los valores escritos con dos
    decimales acabados en 5 suben (12,35 → «12,4»: `12.35 * 10` da exactamente 123,5); un
    valor calculado justo por debajo de la mitad (10,049999…) baja («10,0»)."""
    tenths = math.floor(value * 10 + 0.5)
    whole, decimal = divmod(tenths, 10)
    return f"{whole:,}".replace(",", ".") + f",{decimal}"


def parts_text(stretch_m: Stretch) -> str:
    n = len(stretch_m)
    return PARTS_ONE_TEXT if n == 1 else PARTS_TEXT.format(n=n)


def coordinates_text(point: tuple[float, float]) -> str:
    x, y = point
    return COORDINATES_TEXT.format(x=format_coordinate_m(x), y=format_coordinate_m(y))


def length_text(stretch_m: Stretch) -> str:
    return LENGTH_TEXT.format(metros=format_length_m(stretch_length_m(stretch_m)))
