"""Señal `limite_poligono_catastral` de los candidatos a corte (historia #218, ADR 0062).

Criterio: ¿pasa el eje del trazado a menos del margen del par de fuentes de algún borde
de polígono catastral rústico (`CadastralZoning`, #217)? Es una **corroboración de
existencia** (`existencia_previa`): sugiere que el trazado era una línea reconocida al
delimitar el catastro rústico. No dice nada del cierre, así que nunca crea un candidato;
solo sube la confianza de uno que ya tiene una condición (ADR 0062 §1).

La entrada son segmentos de borde, no `CadastralZone`: la etiqueta del polígono se
descarta antes (en la aplicación) y no llega al dominio de la señal ni al candidato. Sin
titularidad. Función pura, solo stdlib.
"""

from collections.abc import Sequence

from parcel_intel.domain.cut_candidate import SignalReading, SignalRef, SignalVerdict
from parcel_intel.domain.discrepancy import Measurement, TrailSample
from parcel_intel.domain.discrepancy_criterion import DECIMALS
from parcel_intel.domain.geometry import BBox, Geometry, Point, segment_distance, shape_segments
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.spatial_index import GridIndex

ZONING_SIGNAL = SignalRef("limite_poligono_catastral", 1, "existencia_previa")
"""Su peso (`w_s` = 0,3) está en `cut_method.SIGNAL_WEIGHTS`."""

MARGIN_EVIDENCE = "margen_limite_poligono_m"

BoundarySegment = tuple[Point, Point]


def _normalized(segment: BoundarySegment) -> BoundarySegment:
    a, b = segment
    return (a, b) if a <= b else (b, a)


def boundary_segments(geometries: Sequence[Geometry]) -> tuple[BoundarySegment, ...]:
    """Segmentos de borde de **todos** los anillos (>= 2 puntos) de todas las geometrías,
    cerrados por módulo (lección 0001: un polígono multiparte cuenta todos sus anillos).
    Sin duplicados ni segmentos de longitud 0: cada segmento lleva primero su menor
    extremo y la tupla sale ordenada."""
    unique: set[BoundarySegment] = set()
    for geometry in geometries:
        for a, b in shape_segments(geometry):
            if a != b:
                unique.add(_normalized((a, b)))
    return tuple(sorted(unique))


def _segment_bbox(segment: BoundarySegment) -> BBox:
    (x1, y1), (x2, y2) = segment
    return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def index_boundary_segments(
    segments: Sequence[BoundarySegment],
) -> GridIndex[BoundarySegment]:
    """Índice de rejilla de los segmentos de borde, en el orden recibido."""
    return GridIndex.build([(_segment_bbox(segment), segment) for segment in segments])


def zoning_verdict(
    point: Point, nearby: Sequence[BoundarySegment], margin_m: float
) -> SignalVerdict:
    """`apoya` si `point` dista como mucho `margin_m` de algún segmento; si no, `no_apoya`."""
    for a, b in nearby:
        if segment_distance(point, point, a, b) <= margin_m:
            return "apoya"
    return "no_apoya"


def read_zoning_signal(
    samples: Sequence[TrailSample],
    segments: GridIndex[BoundarySegment],
    margin_m: float,
    no_data: Sequence[bool],
    provenance: tuple[Provenance, ...] = (),
) -> SignalReading:
    """Un veredicto por muestra, en el mismo orden. `no_data[i]` marca las muestras cuyo
    cuadrado de lado 2·margen toca alguna tesela que no se pudo obtener: su veredicto es
    `sin_dato` (un borde en esa tesela daría un falso `no_apoya`)."""
    if len(no_data) != len(samples):
        raise ValueError(f"no_data trae {len(no_data)} marcas para {len(samples)} muestras.")
    verdicts: list[SignalVerdict] = []
    for sample, missing in zip(samples, no_data, strict=True):
        if missing:
            verdicts.append("sin_dato")
            continue
        x, y = sample.point
        nearby = segments.query((x - margin_m, y - margin_m, x + margin_m, y + margin_m))
        verdicts.append(zoning_verdict(sample.point, nearby, margin_m))
    return SignalReading(
        signal=ZONING_SIGNAL,
        verdicts=tuple(verdicts),
        evidence=(Measurement(MARGIN_EVIDENCE, round(margin_m, DECIMALS), "m"),),
        provenance=provenance,
    )
