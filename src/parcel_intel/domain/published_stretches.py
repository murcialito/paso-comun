"""Tramos publicados de un indicio sobre el eje de su vía (historia #459, ADR 0097).

Un indicio con eje (#458, ADR 0091) se publica como una feature por tramo: km en metros
enteros, rótulo aprobado por el fundador y un id público de tramo que solo usa datos ya
públicos (el id público del indicio, la vía y los km). El id interno `ti-…` de #458 NO se
publica: es un sha256 de una cadena con el `record_id`, invertible por fuerza bruta (ADR 0044
§3). Un indicio sin eje se publica como hasta ahora, con el motivo cerrado de #458.

Módulo hoja (lecciones de #316 y #399): solo importa `indicio_stretches`, `public_card`,
`strip_axis` y `discrepancy`; nunca `published_discrepancy`. Solo stdlib.
"""

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.indicio_stretches import (
    STRETCH_MIN_LENGTH_M,
    IndicioStretch,
    NoAxisReason,
    SecondaryAxisRef,
)
from parcel_intel.domain.public_card import KIND_LABEL, TextValidation
from parcel_intel.domain.strip_axis import AxisDetail, SecondaryAxisKind, axis_key

PUBLIC_STRETCH_ID_METHOD: Final = "tramo_publico@1"
PUBLISHED_FORMAT: Final = "indicios_por_tramo@1"
"""Propiedad `formato` de la colección publicada."""

STRETCH_LABEL_TEMPLATE: Final = "km {inicio}–{fin} · {tipo} · {municipio}"
STRETCH_KM_WARNING: Final = (
    "Los km se miden sobre un eje calculado a partir de la vía pecuaria completa de la "
    "cartografía de la Comunidad de Madrid (IDEM), desde su extremo oeste. Son orientativos: "
    "no son un deslinde ni corresponden a hitos sobre el terreno."
)
STRETCH_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "STRETCH_KM_WARNING": STRETCH_KM_WARNING,
        "STRETCH_LABEL_TEMPLATE": STRETCH_LABEL_TEMPLATE,
    }
)
"""Textos aprobados por el fundador, por nombre de constante. Huella propia."""

STRETCH_TEXT_VALIDATION: Final = TextValidation(
    validated_by_founder=date(2026, 12, 1),
    validation_url="https://github.com/murcialito/paso-comun/issues/459#issuecomment-7325074415",
    text_hash="c58d3529583b817c356e3437733346ee984ff16e531ae0b9400980c328542518",
)
"""Marca de aprobación del fundador de `STRETCH_TEXTS` (fecha, URL de su comentario y huella
de `compute_stretch_text_hash()`). Si no coincide, no se publica ningún tramo (CA12)."""

STRETCH_TEXTS_NOT_APPROVED: Final = "el rótulo de los tramos no tiene el visto bueno del fundador"

SECONDARY_STRETCH_LABEL_TEMPLATES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "ramal": "ramal {n} · km {inicio}–{fin} · {tipo} · {municipio}",
        "parte": "parte {n} · km {inicio}–{fin} · {tipo} · {municipio}",
    }
)
"""Rótulo de un tramo de eje secundario, por tipo de eje (ADR 0160 §6, #905)."""
SECONDARY_STRETCH_KM_WARNING: Final = (
    "Los km se miden sobre un eje calculado a partir de la vía pecuaria completa de la "
    "cartografía de la Comunidad de Madrid (IDEM). En un ramal, desde el punto en que sale del "
    "eje del que nace; en una parte separada del resto de la vía, desde su extremo oeste. Son "
    "orientativos: no son un deslinde ni corresponden a hitos sobre el terreno."
)
SECONDARY_RIBBON_BRANCH_TEMPLATE: Final = "Ramal {n} · sale del km {km}"
SECONDARY_RIBBON_PART_TEMPLATE: Final = "Parte {n} · separada del resto de la vía"
"""Rótulos de la cinta del modo Ruta (los usa la #906; aprobados junto con los demás)."""
SECONDARY_STRETCH_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "SECONDARY_LABEL_BRANCH": SECONDARY_STRETCH_LABEL_TEMPLATES["ramal"],
        "SECONDARY_LABEL_PART": SECONDARY_STRETCH_LABEL_TEMPLATES["parte"],
        "SECONDARY_RIBBON_BRANCH": SECONDARY_RIBBON_BRANCH_TEMPLATE,
        "SECONDARY_RIBBON_PART": SECONDARY_RIBBON_PART_TEMPLATE,
        "SECONDARY_STRETCH_KM_WARNING": SECONDARY_STRETCH_KM_WARNING,
    }
)
"""Textos de los ejes secundarios aprobados por el fundador, por nombre de constante."""

SECONDARY_STRETCH_TEXT_VALIDATION: Final = TextValidation(
    validated_by_founder=date(2026, 12, 22),
    validation_url="#902 issuecomment-7949059347",
    text_hash="68a790cbaa9ad65b25c00c7c1adb353b3e9dfc8fedc4d31ba7243c7811018eb0",
)
"""Marca de aprobación del fundador de `SECONDARY_STRETCH_TEXTS` (fecha, referencia al comentario
de #902 y huella de `compute_secondary_text_hash()`). Si no coincide, el municipio con algún
tramo de eje secundario no se publica (ADR 0160 §6, CA9 de #905)."""

SECONDARY_TEXTS_NOT_APPROVED: Final = (
    "el rótulo y el aviso de los tramos de ejes secundarios no tienen el visto bueno del fundador"
)

ID_RULE_TEXT: Final = (
    "ids públicos del tramo por comprobar con ADR 0044 §3 y, si los hay, los del mismo (misma "
    "fuente A, trazado A y fuente B) con los criterios anteriores (ADR 0102, ADR 0126); los "
    "trozos nunca tuvieron id público"
)
"""`regla_ids_anteriores` del `.procedencia.json` (texto técnico, no es ficha)."""
AXIS_SOURCE_TEXT: Final = (
    "Elemento completo de la capa de vías pecuarias de la IDEM (Comunidad de Madrid), el de "
    "las fuentes de la evidencia"
)
"""`fuente_eje` del `.procedencia.json` (texto técnico, no es ficha)."""


class StretchNotPublishableError(ValueError):
    """Los tramos de un municipio no se pueden publicar. `reason` es fijo, sin ids ni textos;
    la aplicación lo antepone con «tramos de indicio: »."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def stretch_text_fingerprint() -> str:
    """Texto canónico de los textos aprobados: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{STRETCH_TEXTS[key]}" for key in sorted(STRETCH_TEXTS))


def compute_stretch_text_hash() -> str:
    return hashlib.sha256(stretch_text_fingerprint().encode("utf-8")).hexdigest()


def stretch_texts_approved() -> bool:
    """La huella de la marca es la de los textos actuales."""
    return STRETCH_TEXT_VALIDATION.text_hash == compute_stretch_text_hash()


def secondary_text_fingerprint() -> str:
    """Texto canónico de los textos de los ejes secundarios: líneas `CLAVE|texto` por clave."""
    return "\n".join(
        f"{key}|{SECONDARY_STRETCH_TEXTS[key]}" for key in sorted(SECONDARY_STRETCH_TEXTS)
    )


def compute_secondary_text_hash() -> str:
    return hashlib.sha256(secondary_text_fingerprint().encode("utf-8")).hexdigest()


def secondary_texts_approved() -> bool:
    """La huella de la marca es la de los textos actuales de los ejes secundarios."""
    return SECONDARY_STRETCH_TEXT_VALIDATION.text_hash == compute_secondary_text_hash()


def metres(km_m: float) -> int:
    """Metros enteros de un km de #458 (en metros, a 0,01): `floor(x + 0,5)`, no `round`."""
    return math.floor(km_m + 0.5)


def public_stretch_id(indicio_public_id: str, axis_key: str, km_start_m: int, km_end_m: int) -> str:
    """16 hex del sha256 de `tramo_publico@1|<id público del indicio>|<axis_key>|<ini>|<fin>`,
    con `axis_key` = `vp-…` en el eje principal (los ids de siempre) y `vp-…~n` en un eje
    secundario (ADR 0160 §4). Solo datos ya públicos (ADR 0044 §3): nunca el `record_id` ni
    el id `ti-…`."""
    key = f"{PUBLIC_STRETCH_ID_METHOD}|{indicio_public_id}|{axis_key}|{km_start_m}|{km_end_m}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _km(value_m: int, decimals: int) -> str:
    """Km con coma decimal, redondeo half-up sobre metros enteros (sin float)."""
    step = 10 ** (3 - decimals)
    units = (value_m + step // 2) // step
    scale = 10**decimals
    return f"{units // scale},{units % scale:0{decimals}d}"


def km_text(start_m: int, end_m: int) -> tuple[str, str]:
    """Km de inicio y fin con 1 decimal; si los dos textos coinciden, 2; si siguen
    coincidiendo, 3."""
    for decimals in (1, 2):
        start, end = _km(start_m, decimals), _km(end_m, decimals)
        if start != end:
            return start, end
    return _km(start_m, 3), _km(end_m, 3)


def stretch_label(start_m: int, end_m: int, kind: DiscrepancyKind, municipality_name: str) -> str:
    """`STRETCH_LABEL_TEMPLATE` con `km_text`, `KIND_LABEL[kind]` tal cual (texto aprobado de
    #16) y el nombre del municipio del informe."""
    start, end = km_text(start_m, end_m)
    return STRETCH_LABEL_TEMPLATE.format(
        inicio=start, fin=end, tipo=KIND_LABEL[kind], municipio=municipality_name
    )


@dataclass(frozen=True)
class PublishedAxis:
    """Bloque `tramo.eje` de un tramo de eje secundario: metros enteros (ADR 0160 §6)."""

    number: int
    kind: SecondaryAxisKind
    parent: int | None  # None en "parte"
    junction_km_m: int | None  # None en "parte"


@dataclass(frozen=True)
class PublishedStretch:
    """Bloque `tramo` de un tramo con eje."""

    route_id: str  # vp-<CD_VP>
    km_start_m: int
    km_end_m: int
    length_m: int  # km_end_m - km_start_m
    too_short: bool  # el `muy_corto` de #458, tal cual
    label: str
    warning: str  # STRETCH_KM_WARNING o, en un eje secundario, SECONDARY_STRETCH_KM_WARNING
    axis: PublishedAxis | None = None
    """None en el eje principal: su bloque, sus bytes y su huella no cambian."""

    @property
    def axis_key(self) -> str:
        """Clave de eje para el id público y el orden (`vp-…` o `vp-…~n`)."""
        return axis_key(self.route_id, 0 if self.axis is None else self.axis.number)


@dataclass(frozen=True)
class PublishedNoStretch:
    """Bloque `tramo` de un indicio sin eje: se publica como hasta ahora."""

    route_id: str | None
    reason: NoAxisReason
    detail: AxisDetail | None


def secondary_stretch_label(
    axis: SecondaryAxisRef, start_m: int, end_m: int, kind: DiscrepancyKind, municipality_name: str
) -> str:
    """Rótulo de un tramo de eje secundario: la plantilla de su tipo (`ramal` o `parte`)."""
    start, end = km_text(start_m, end_m)
    return SECONDARY_STRETCH_LABEL_TEMPLATES[axis.kind].format(
        n=axis.number, inicio=start, fin=end, tipo=KIND_LABEL[kind], municipio=municipality_name
    )


def publish_stretch(
    stretch: IndicioStretch,
    route_id: str,
    kind: DiscrepancyKind,
    municipality_name: str,
    axis: SecondaryAxisRef | None = None,
) -> PublishedStretch:
    """Bloque `tramo` de un tramo. `axis` es el eje secundario sobre el que va (None en el
    principal, donde nada cambia). Un eje secundario exige que `stretch.axis` sea su número."""
    start, end = metres(stretch.km_start), metres(stretch.km_end)
    if axis is None:
        return PublishedStretch(
            route_id=route_id,
            km_start_m=start,
            km_end_m=end,
            length_m=end - start,
            too_short=stretch.too_short,
            label=stretch_label(start, end, kind, municipality_name),
            warning=STRETCH_KM_WARNING,
        )
    return PublishedStretch(
        route_id=route_id,
        km_start_m=start,
        km_end_m=end,
        length_m=end - start,
        too_short=stretch.too_short,
        label=secondary_stretch_label(axis, start, end, kind, municipality_name),
        warning=SECONDARY_STRETCH_KM_WARNING,
        axis=PublishedAxis(
            number=axis.number,
            kind=axis.kind,
            parent=axis.parent,
            junction_km_m=None if axis.junction_km_m is None else metres(axis.junction_km_m),
        ),
    )


def rest_placement(
    origin: PublishedStretch,
    start_m: int,
    end_m: int,
    kind: DiscrepancyKind,
    municipality_name: str,
) -> PublishedStretch:
    """Bloque `tramo` de un resto de unión (#930, ADR 0163 §2): el del origen absorbido con sus
    km y el rótulo ya aprobado (`STRETCH_LABEL_TEMPLATE` o, en un eje secundario, la plantilla
    de su tipo). Mismo eje, misma vía y mismo aviso de km que el origen."""
    if not start_m < end_m:
        raise ValueError("rest_placement: km de inicio >= km de fin")
    if origin.axis is None:
        label = stretch_label(start_m, end_m, kind, municipality_name)
    else:
        start, end = km_text(start_m, end_m)
        label = SECONDARY_STRETCH_LABEL_TEMPLATES[origin.axis.kind].format(
            n=origin.axis.number,
            inicio=start,
            fin=end,
            tipo=KIND_LABEL[kind],
            municipio=municipality_name,
        )
    length = end_m - start_m
    return replace(
        origin,
        km_start_m=start_m,
        km_end_m=end_m,
        length_m=length,
        too_short=length < STRETCH_MIN_LENGTH_M,
        label=label,
    )


@dataclass(frozen=True)
class StretchNotes:
    """Bloque `tramos` del `.procedencia.json`: métodos, regla y recuentos, sin ids."""

    indicios_with_stretches: int
    indicios_without_stretches: tuple[tuple[str, int], ...]  # por motivo, ordenado
    stretches: int
    too_short: int
    previous_ids: int  # ids anteriores distintos
    outside_municipality: int = 0
    """Indicios que no se publican porque todos sus tramos caen fuera del municipio (#793)."""
    not_significant: int = 0
    """Indicios que no se publican porque todos sus tramos miden menos de
    `STRETCH_DISCARD_BELOW_M` (`sin_tramos_significativos`, #843, ADR 0149)."""
    secondary_stretches: int = 0
    """Tramos publicados sobre ejes secundarios (#905, ADR 0160 §6)."""


__all__ = [
    "AXIS_SOURCE_TEXT",
    "ID_RULE_TEXT",
    "PUBLIC_STRETCH_ID_METHOD",
    "PUBLISHED_FORMAT",
    "SECONDARY_RIBBON_BRANCH_TEMPLATE",
    "SECONDARY_RIBBON_PART_TEMPLATE",
    "SECONDARY_STRETCH_KM_WARNING",
    "SECONDARY_STRETCH_LABEL_TEMPLATES",
    "SECONDARY_STRETCH_TEXTS",
    "SECONDARY_STRETCH_TEXT_VALIDATION",
    "SECONDARY_TEXTS_NOT_APPROVED",
    "STRETCH_KM_WARNING",
    "STRETCH_LABEL_TEMPLATE",
    "STRETCH_TEXTS",
    "STRETCH_TEXTS_NOT_APPROVED",
    "STRETCH_TEXT_VALIDATION",
    "PublishedAxis",
    "PublishedNoStretch",
    "PublishedStretch",
    "StretchNotPublishableError",
    "StretchNotes",
    "compute_secondary_text_hash",
    "compute_stretch_text_hash",
    "km_text",
    "metres",
    "public_stretch_id",
    "publish_stretch",
    "rest_placement",
    "secondary_stretch_label",
    "secondary_text_fingerprint",
    "secondary_texts_approved",
    "stretch_label",
    "stretch_text_fingerprint",
    "stretch_texts_approved",
]
