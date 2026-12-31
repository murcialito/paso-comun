"""Eje aproximado publicado de cada vía pecuaria (historia #1148, ADR 0184).

Del `StripAxis` de una vía (`eje_franja_voronoi@2`, ADR 0091 y 0160) sale lo que se publica en
`site/datos/ejes.json`: cada línea (principal, ramales y partes separadas) simplificada a
`PUBLISHED_AXIS_SIMPLIFY_M` con el mismo Douglas-Peucker del eje, el km de cada vértice
conservado medido sobre el eje SIN simplificar a esa tolerancia (así el último km es la
longitud y el km interpolado casa con el de los tramos) y los huecos de encadenado como
intervalos de km. La longitud y la numeración son las del eje, sin recalcular.

Puro y determinista: solo stdlib y `domain`. Sin red, sin LLM.
"""

import hashlib
import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.domain.geometry import Line
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.strip_axis import (
    AxisFailure,
    SecondaryAxisSummary,
    StripAxis,
    simplify_indices,
)

PUBLISHED_AXIS_METHOD = "eje_publicado@1"
PUBLISHED_AXIS_FORMAT = "ejes@1"

# --- Umbral de publicación: valor inicial, revisable (ADR 0184) -----------------------------
PUBLISHED_AXIS_SIMPLIFY_M = 5.0
"""Tolerancia de Douglas-Peucker de la línea publicada (EPSG:25830)."""
PUBLISHED_AXIS_KM_DECIMALS = 1

PUBLISHED_AXIS_NOTICE = (
    "Eje aproximado calculado por Paso Común a partir de la cartografía informativa de vías "
    "pecuarias de la Comunidad de Madrid (CC BY 4.0). No es un deslinde ni el trazado legal, y "
    "no hay hitos de kilómetro sobre el terreno. El km 0 está en el extremo oeste del elemento "
    "cartográfico, que no tiene por qué ser donde empieza el camino. Los huecos son tramos sin "
    "franja en la cartografía."
)
"""Aviso del eje publicado (CA4 de #1148), en el fichero y en su procedencia."""

PUBLISHED_AXIS_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 31),
    validation_url="https://github.com/murcialito/paso-comun/issues/1148#issuecomment-8254465659",
    text_hash="c479dcddafe224a77f675e7e95124ce2cdb6f9fdca924f9e35244191de44eef8",
)
"""Marca del aviso (`PUBLISHED_AXIS_NOTICE` tal cual)."""

PublishedAxisKind = Literal["principal", "ramal", "parte"]
NoPublishedAxisReason = Literal[
    "anejo", "tipo_desconocido", "bucle", "sin_geometria", "esqueleto_no_disponible"
]
NO_PUBLISHED_AXIS_REASONS: tuple[NoPublishedAxisReason, ...] = (
    "anejo",
    "tipo_desconocido",
    "bucle",
    "sin_geometria",
    "esqueleto_no_disponible",
)


class PublishedAxisError(ValueError):
    """El eje no se puede publicar (texto sin marca o distinto del aprobado)."""


class RouteAxisMismatchError(ValueError):
    """El fichero interno de `tramos-indicio` de `municipality_code` da para alguna vía otra
    longitud u otros ejes secundarios que el cálculo de la publicación (CA2 de #1148)."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(municipality_code)
        self.municipality_code = municipality_code


@dataclass(frozen=True)
class PublishedAxisLine:
    number: int  # 0 = principal
    kind: PublishedAxisKind
    parent: int | None  # solo ramal
    junction_km_m: float | None  # solo ramal, 0,01 m (el de SecondaryAxis)
    length_m: float  # el de StripAxis/SecondaryAxis, sin recalcular
    points: Line  # EPSG:25830, subsucesión de los vértices del eje
    km_m: tuple[float, ...]  # km de cada punto, misma longitud que points
    gaps_km_m: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class PublishedRouteAxis:
    route_id: str
    lines: tuple[PublishedAxisLine, ...]  # principal primero, luego por número


@dataclass(frozen=True)
class RecordedAxes:
    """Lo que dice de sus vías el fichero interno de `tramos-indicio` de un municipio:
    longitud del eje principal (`None` sin eje) y ejes secundarios, a 0,01 m."""

    municipality_code: str
    lengths: tuple[tuple[str, float | None], ...]
    secondary: tuple[tuple[str, tuple[SecondaryAxisSummary, ...]], ...]


def published_axis_text_hash() -> str:
    return hashlib.sha256(PUBLISHED_AXIS_NOTICE.encode("utf-8")).hexdigest()


def check_published_axis_texts(
    validation: TextValidation | None = PUBLISHED_AXIS_TEXT_VALIDATION,
) -> TextValidation:
    """La marca del aviso, o `PublishedAxisError` si no la hay o su huella no casa."""
    if validation is None:
        raise PublishedAxisError("aviso del eje sin marca de validación")
    if validation.text_hash != published_axis_text_hash():
        raise PublishedAxisError("aviso del eje distinto del aprobado: pide un visto bueno nuevo")
    return validation


def _km(value: float) -> float:
    return round(value, PUBLISHED_AXIS_KM_DECIMALS) + 0.0


def _line(
    number: int,
    kind: PublishedAxisKind,
    parent: int | None,
    junction_km_m: float | None,
    line: Line,
    length_m: float,
    gaps: tuple[tuple[float, float], ...],
) -> PublishedAxisLine:
    kept = simplify_indices(line, PUBLISHED_AXIS_SIMPLIFY_M)
    cumulative = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        cumulative.append(cumulative[-1] + math.dist(a, b))
    return PublishedAxisLine(
        number=number,
        kind=kind,
        parent=parent,
        junction_km_m=junction_km_m,
        length_m=length_m,
        points=tuple(line[i] for i in kept),
        km_m=tuple(_km(cumulative[i]) for i in kept),
        gaps_km_m=tuple((_km(a), _km(b)) for a, b in gaps),
    )


def published_axis(axis: StripAxis) -> PublishedRouteAxis:
    """Lo publicable del eje de una vía (ADR 0184 §4)."""
    lines = [_line(0, "principal", None, None, axis.line, axis.length_m, axis.gap_intervals_m)]
    lines.extend(
        _line(
            s.number,
            s.kind,
            s.parent,
            s.junction_km_m,
            s.line,
            s.length_m,
            s.gap_intervals_m,
        )
        for s in axis.secondary
    )
    return PublishedRouteAxis(axis.route_id, tuple(lines))


def no_axis_reason(failure: AxisFailure) -> NoPublishedAxisReason:
    """Motivo publicado de una vía sin eje. `ramificado` y `partes_no_encadenables` ya no se
    producen desde `@2` (ADR 0160 §2): no se publica un motivo muerto."""
    detail = failure.detail
    if detail == "bucle" or detail == "sin_geometria" or detail == "esqueleto_no_disponible":
        return detail
    raise ValueError(f"motivo de eje no publicable: {detail}")


def secondary_summaries(axis: StripAxis) -> tuple[SecondaryAxisSummary, ...]:
    return tuple(
        SecondaryAxisSummary(s.number, s.kind, s.parent, s.junction_km_m, s.length_m)
        for s in axis.secondary
    )
