"""Eje publicado (historia #1148, ADR 0184): simplificado, km por vértice y huecos."""

import dataclasses
import math

import pytest

from parcel_intel.domain import published_axis as pa
from parcel_intel.domain.geometry import Line
from parcel_intel.domain.strip_axis import AxisFailure, SecondaryAxis, StripAxis, line_length

X, Y = 460000.0, 4436000.0


def _zigzag(n: int) -> Line:
    """Línea casi recta con un zigzag de 1 m (cae a 5 m) y un quiebro real a mitad."""
    points = [(X + 10.0 * i, Y + (1.0 if i % 2 else 0.0)) for i in range(n)]
    points.append((X + 10.0 * n, Y + 100.0))
    return tuple(points)


def _axis() -> StripAxis:
    line = _zigzag(20)
    branch: Line = ((X + 100.0, Y), (X + 100.0, Y + 50.0), (X + 101.0, Y + 100.0))
    part: Line = ((X + 500.0, Y), (X + 600.0, Y), (X + 700.0, Y))
    return StripAxis(
        route_id="vp-2804399",
        line=line,
        length_m=line_length(line),
        parts_used=3,
        parts_discarded=0,
        gaps_m=(10.0,),
        idem_length_m=1.0,
        secondary=(
            SecondaryAxis(1, "ramal", 0, 100.0, branch, line_length(branch)),
            SecondaryAxis(2, "parte", None, None, part, 200.0, ((100.0, 120.0),)),
        ),
        gap_intervals_m=((50.0, 60.0),),
    )


def test_km_sobre_el_eje_sin_simplificar_y_ultimo_km_la_longitud() -> None:
    axis = _axis()
    published = pa.published_axis(axis)
    principal = published.lines[0]
    assert (principal.number, principal.kind, principal.parent) == (0, "principal", None)
    assert principal.points[0] == axis.line[0] and principal.points[-1] == axis.line[-1]
    assert len(principal.points) < len(axis.line)
    assert set(principal.points) <= set(axis.line)
    assert len(principal.km_m) == len(principal.points)
    assert principal.km_m[0] == 0.0
    assert principal.km_m[-1] == round(axis.length_m, 1)
    # El km es el del eje de 0,5 m (cuenta el zigzag), no el de la línea simplificada.
    simplified = line_length(principal.points)
    assert principal.km_m[-1] > round(simplified, 1)
    assert all(b >= a for a, b in zip(principal.km_m, principal.km_m[1:], strict=False))
    assert principal.gaps_km_m == ((50.0, 60.0),)
    assert principal.length_m == axis.length_m


def test_secundarios_con_su_numero_padre_empalme_y_huecos() -> None:
    published = pa.published_axis(_axis())
    assert [line.number for line in published.lines] == [0, 1, 2]
    ramal, parte = published.lines[1:]
    assert (ramal.kind, ramal.parent, ramal.junction_km_m, ramal.gaps_km_m) == (
        "ramal",
        0,
        100.0,
        (),
    )
    assert ramal.km_m[-1] == round(ramal.length_m, 1)
    assert (parte.kind, parte.parent, parte.junction_km_m) == ("parte", None, None)
    assert parte.points == ((X + 500.0, Y), (X + 700.0, Y))
    assert parte.km_m == (0.0, 200.0)
    assert parte.gaps_km_m == ((100.0, 120.0),)


def test_km_redondeado_a_un_decimal() -> None:
    line: Line = ((X, Y), (X + 12.34, Y + 30.0), (X + 0.0, Y + 60.0))
    axis = dataclasses.replace(_axis(), line=line, length_m=line_length(line), secondary=())
    [principal] = pa.published_axis(axis).lines
    assert principal.km_m == (
        0.0,
        round(math.dist(line[0], line[1]), 1),
        round(line_length(line), 1),
    )


@pytest.mark.parametrize("detail", ["bucle", "sin_geometria", "esqueleto_no_disponible"])
def test_motivos_publicados(detail: str) -> None:
    assert pa.no_axis_reason(AxisFailure("vp-1", detail)) == detail  # type: ignore[arg-type]


@pytest.mark.parametrize("detail", ["ramificado", "partes_no_encadenables"])
def test_motivos_muertos_no_se_publican(detail: str) -> None:
    with pytest.raises(ValueError):
        pa.no_axis_reason(AxisFailure("vp-1", detail))  # type: ignore[arg-type]


def test_marca_del_aviso() -> None:
    assert pa.check_published_axis_texts() == pa.PUBLISHED_AXIS_TEXT_VALIDATION
    with pytest.raises(pa.PublishedAxisError, match="sin marca"):
        pa.check_published_axis_texts(None)
    assert pa.PUBLISHED_AXIS_TEXT_VALIDATION is not None
    otra = dataclasses.replace(pa.PUBLISHED_AXIS_TEXT_VALIDATION, text_hash="0" * 64)
    with pytest.raises(pa.PublishedAxisError, match="distinto"):
        pa.check_published_axis_texts(otra)


def test_resumenes_de_los_secundarios() -> None:
    summaries = pa.secondary_summaries(_axis())
    assert [(s.number, s.kind, s.parent, s.junction_km_m) for s in summaries] == [
        (1, "ramal", 0, 100.0),
        (2, "parte", None, None),
    ]
