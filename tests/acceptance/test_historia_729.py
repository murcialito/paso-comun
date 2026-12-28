"""Historia #729: `tramos-indicio` guarda los intervalos de km de cada trozo (ADR 0091 §7).

Fixtures sintéticas en EPSG:25830; la pasada del CA1, CA3-CA5 reutiliza el escenario de #459.
"""

import contextlib
import hashlib
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_reader import JsonIndicioStretchReader
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.strip_axis import StripAxis
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _publish_argv,
    _run,
    _snapshot,
    pipeline,
    published,
)
from tests.km_support import k0, pairs

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

WORLD = (((-1e9, -1e9), (1e9, -1e9), (1e9, 1e9), (-1e9, 1e9)),)  # lo contiene todo

X, Y = 460000.0, 4436000.0
AXIS = StripAxis("vp-2804399", ((X, Y), (X + 2000.0, Y)), 2000.0, 1, 0, (), 4000.0)


def _compute(*pieces: tuple[float, float], dy: float = 1.0) -> st.IndicioStretches:
    return st.compute_stretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        tuple(((X + a, Y + dy), (X + b, Y + dy)) for a, b in pieces),
        AXIS,
        20.0,
        "28043",
        ("28043",),
        WORLD,
    )


def _merge(intervals: list[tuple[float, float]]) -> list[list[float]]:
    groups: list[list[float]] = []
    for start, end in sorted(intervals):
        if groups and start <= groups[-1][1] + st.STRETCH_MERGE_GAP_M:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])
    return groups


def test_ca1_cada_trozo_lleva_sus_intervalos_km(pipeline: dict[str, Path]) -> None:  # noqa: F811
    """CA1. Dado un indicio con eje, cuando se ejecuta `tramos-indicio`, entonces cada entrada
    de `trozos` lleva `intervalos_km`: lista de `[inicio, fin]` en metros del eje, con 2
    decimales, ordenada y sin solapes. Es la unión de los intervalos de sus piezas válidas,
    fundida con huecos de hasta `STRETCH_MERGE_GAP_M` (25 m, inclusivo). Un trozo con motivo
    lleva `[]`."""
    data = _load(pipeline["tramos"] / f"{INE}.json")
    mapped = 0
    for indicio in data["indicios"]:
        for trozo in indicio["trozos"]:
            intervals = trozo["intervalos_km"]
            if trozo["motivo"] is not None:
                assert intervals == []
                continue
            mapped += 1
            assert intervals
            # Desde #904 (ADR 0160) cada intervalo es `[eje, inicio, fin]`, ordenados por (eje,
            # km); el orden y los solapes se miran dentro de cada eje.
            assert intervals == sorted(intervals)
            previous: dict[int, float] = {}
            for axis, start, end in intervals:
                assert start < end and round(start, 2) == start and round(end, 2) == end
                assert axis not in previous or previous[axis] + st.STRETCH_MERGE_GAP_M < start
                previous[axis] = end
    assert mapped > 0
    # Sintético: un trozo con dos segmentos a 25 m exactos se funde; a 25,5 m no.
    gap = st.STRETCH_MERGE_GAP_M
    exact = _compute((100.0, 200.0), (200.0 + gap, 300.0))
    assert [p.km_intervals for p in exact.pieces] == [k0((100.0, 200.0)), k0((225.0, 300.0))]
    both = st.compute_stretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        (
            ((X + 100, Y + 1), (X + 200, Y + 1), (X + 200 + gap, Y + 1), (X + 300, Y + 1)),
            (
                (X + 400, Y + 1),
                (X + 440, Y + 1),
                (X + 500, Y + 500),  # excursión fuera del eje: hueco > 25 m
                (X + 500, Y + 1),
                (X + 600, Y + 1),
            ),
        ),
        AXIS,
        20.0,
        "28043",
        ("28043",),
        WORLD,
    )
    assert both.pieces[0].km_intervals == k0((100.0, 300.0))
    [(a1, b1), (a2, b2)] = pairs(both.pieces[1].km_intervals)
    assert a1 == 400.0 and 440.0 <= b1 < 450.0 and 475.0 < a2 <= 500.0 and b2 == 600.0
    assert a2 - b1 > gap
    # Con motivo: [] (fuera del eje y sin eje).
    outside = _compute((100.0, 200.0), dy=500.0)
    assert outside.pieces[0].reason == "fuera_del_eje" and outside.pieces[0].km_intervals == ()
    no_axis = st.without_axis(
        "b" * 16,
        "SOLAPE",
        "catastro_vt",
        (((X, Y), (X, Y + 1)),),
        None,
        "sin_eje_via_no_pecuaria",
        None,
    )
    assert no_axis.pieces[0].km_intervals == ()


def test_ca2_la_union_de_los_intervalos_da_los_tramos() -> None:
    """CA2. Dado un indicio sintético con dos trozos que proyectan sobre km distintos con un
    hueco de 40 m, y una franja cuyos dos bordes proyectan sobre el mismo intervalo, entonces
    la unión fundida a 25 m de los `intervalos_km` de todos sus trozos da exactamente sus
    tramos (`km_inicio`, `km_fin`), con una tolerancia de 0,01 m."""
    split = _compute((100.0, 300.0), (340.0, 600.0))
    edges = _compute((800.0, 900.0), (800.0, 900.0))
    for indicio, expected in ((split, 2), (edges, 1)):
        assert len(indicio.stretches) == expected
        merged = _merge([iv for p in indicio.pieces for iv in pairs(p.km_intervals)])
        assert len(merged) == len(indicio.stretches)
        for (start, end), stretch in zip(merged, indicio.stretches, strict=True):
            assert abs(start - stretch.km_start) <= 0.01
            assert abs(end - stretch.km_end) <= 0.01


def test_ca3_metodo_2_con_ids_estables(published: Any) -> None:  # noqa: F811
    """CA3. El método pasa a `tramos_indicio@3`. Los ids `ti-…` no cambian: su clave de hash
    sigue empezando por `tramos_indicio@1|`, que queda en una constante aparte
    (`STRETCH_ID_KEY`). Un fichero `@1` lo rechaza `check_stretch_file` con
    `STRETCH_FILE_METHOD` (el mensaje manda a `tramos-indicio`)."""
    assert st.STRETCH_METHOD == "tramos_indicio@4"
    assert st.STRETCH_ID_KEY == "tramos_indicio@1"
    digest = hashlib.sha256(b"tramos_indicio@1|" + b"a" * 16 + b"|vp-2804303|11|100")
    assert st.stretch_id("a" * 16, "vp-2804303", 10.5, 100.0) == "ti-" + digest.hexdigest()[:16]
    assert published["stretch_file"]["metodo"] == "tramos_indicio@4"
    old = Path(published["site"]).parent / "tramos_v1"
    old.mkdir(exist_ok=True)
    data = dict(published["stretch_file"], metodo="tramos_indicio@1")
    (old / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    read = JsonIndicioStretchReader(old).get_stretches(INE)
    assert read is not None and read.method == "tramos_indicio@1"
    with pytest.raises(st.StretchFileMismatchError) as error:
        st.check_stretch_file(read, INE, read.discrepancy_criterion_id, [])
    assert error.value.reason == st.STRETCH_FILE_METHOD
    assert "tramos-indicio" in error.value.reason


def _first_piece(data: dict[str, Any], mapped: bool) -> dict[str, Any]:
    for indicio in data["indicios"]:
        for trozo in indicio["trozos"]:
            if (trozo["motivo"] is None) == mapped:
                found: dict[str, Any] = trozo
                return found
    raise AssertionError("sin trozo")


def _mutation(name: str) -> Callable[[dict[str, Any]], None]:
    def change(data: dict[str, Any]) -> None:
        trozo = _first_piece(data, name != "con motivo")
        # Desde #904 (ADR 0160) los intervalos son ternas `[eje, inicio, fin]`.
        a, start, end = trozo["intervalos_km"][0] if trozo["intervalos_km"] else (0, 0.0, 1.0)
        if name == "desordenados":
            trozo["intervalos_km"] = [[a, end + 100.0, end + 110.0], [a, start, end]]
        elif name == "solapados":
            trozo["intervalos_km"] = [[a, start, end], [a, start + 0.01, end + 0.02]]
        elif name == "inicio mayor":
            trozo["intervalos_km"] = [[a, end, start]]
        elif name == "inicio igual":
            trozo["intervalos_km"] = [[a, start, start]]
        elif name == "fuera de tramos":
            trozo["intervalos_km"] = [[a, 1e6, 1e6 + 1.0]]
        else:
            trozo["intervalos_km"] = [[0.0, 1.0]]

    return change


def _read_and_check(directory: Path) -> None:
    file = JsonIndicioStretchReader(directory).get_stretches(INE)
    assert file is not None
    indicios = [(i.record_id, i.kind, i.counterpart_source, len(i.pieces)) for i in file.indicios]
    st.check_stretch_file(file, INE, file.discrepancy_criterion_id, indicios)


@pytest.mark.parametrize(
    "name",
    ["desordenados", "solapados", "inicio mayor", "inicio igual", "fuera de tramos", "con motivo"],
)
def test_ca4_intervalos_no_validos_se_rechazan(
    name: str,
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA4. Dado un fichero con `intervalos_km` desordenados, solapados, con inicio ≥ fin,
    fuera de todo tramo del indicio, o no vacíos en un trozo con motivo, entonces el lector o
    `check_stretch_file` lo rechazan con `STRETCH_FILE_INVALID`."""
    _read_and_check(pipeline["tramos"])  # el fichero sin tocar pasa
    data = _load(pipeline["tramos"] / f"{INE}.json")
    _mutation(name)(data)
    (tmp_path / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(st.StretchFileMismatchError) as error:
        _read_and_check(tmp_path)
    assert error.value.reason == st.STRETCH_FILE_INVALID


def test_ca5_lo_publicado_no_depende_de_los_intervalos(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA5. Dado `publicar-discrepancias` sobre un fichero `@2`, entonces lo publicado es
    igual byte a byte al de `@1`, salvo `tramos.metodo` del `.procedencia.json`. Ningún
    intervalo ni id `ti-` sale en `site/`."""
    bare = tmp_path / "tramos"
    bare.mkdir()
    data = _load(pipeline["tramos"] / f"{INE}.json")
    for indicio in data["indicios"]:
        for trozo in indicio["trozos"]:
            trozo["intervalos_km"] = []
    (bare / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    site = tmp_path / "site"
    with contextlib.redirect_stdout(io.StringIO()):
        assert _run(_publish_argv(dict(pipeline, tramos=bare), site)) == 0
    assert _snapshot(site) == _snapshot(published["site"])
    assert published["sidecar"]["tramos"]["metodo"] == "tramos_indicio@4"
    for name, content in _snapshot(published["site"]).items():
        text = content.decode("utf-8", errors="ignore")
        assert "intervalos_km" not in text and '"ti-' not in text, name
