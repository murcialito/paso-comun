"""Historia #793: un tramo de indicio entero fuera de su municipio no se publica (enmienda del
ADR 0091). Geometrías sintéticas en EPSG:25830; la pasada de publicación reutiliza el
escenario de #459."""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_reader import JsonIndicioStretchReader
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.strip_axis import StripAxis
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _publish,
    pipeline,
    published,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

WORLD = (((-1e9, -1e9), (1e9, -1e9), (1e9, 1e9), (-1e9, 1e9)),)
X, Y = 460000.0, 4436000.0
AXIS = StripAxis("vp-2804399", ((X, Y), (X + 2000.0, Y)), 2000.0, 1, 0, (), 4000.0)


def _square(x0: float, x1: float) -> tuple[tuple[tuple[float, float], ...]]:
    return (((X + x0, Y - 100.0), (X + x1, Y - 100.0), (X + x1, Y + 100.0), (X + x0, Y + 100.0)),)


def _compute(*spans: tuple[float, float], rings: tuple[Any, ...] = WORLD) -> st.IndicioStretches:
    return st.compute_stretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        tuple(((X + a, Y + 1.0), (X + b, Y + 1.0)) for a, b in spans),
        AXIS,
        20.0,
        INE,
        (INE,),
        rings,
    )


def test_ca1_tramo_entero_fuera_no_se_escribe_y_sus_trozos_llevan_motivo() -> None:
    """CA1. Dado un tramo cuyo eje queda entero fuera del límite del municipio del informe,
    cuando se ejecuta `tramos-indicio`, entonces el tramo no se escribe y los trozos del
    indicio que iban a él llevan el motivo `tramo_fuera_del_municipio`."""
    result = _compute((100.0, 300.0), (1200.0, 1500.0), rings=_square(0.0, 600.0))
    assert [(s.km_start, s.km_end) for s in result.stretches] == [(100.0, 300.0)]
    assert result.no_axis_reason is None
    assert result.pieces[0].reason is None and result.pieces[0].stretch_id is not None
    assert result.pieces[1].reason == "tramo_fuera_del_municipio"
    assert result.pieces[1].stretch_id is None and result.pieces[1].km_intervals == ()


def test_ca2_tramo_parcialmente_dentro_se_escribe_entero_con_su_parte() -> None:
    """CA2. Dado un tramo con parte de su longitud dentro (p. ej. 60 %), entonces se escribe
    entero, con el mismo id, los mismos km y `parte_en_municipio` (0–1, 3 decimales) en el
    fichero interno."""
    whole = _compute((0.0, 1000.0))
    partial = _compute((0.0, 1000.0), rings=_square(-500.0, 600.0))
    [a], [b] = whole.stretches, partial.stretches
    assert (a.stretch_id, a.km_start, a.km_end) == (b.stretch_id, b.km_start, b.km_end)
    assert a.line == b.line
    assert a.share_in_municipality == 1.0
    assert b.share_in_municipality == pytest.approx(0.6, abs=1e-3)
    assert partial.no_axis_reason is None


def test_ca3_indicio_con_todos_sus_tramos_fuera_es_sin_tramos_en_municipio() -> None:
    """CA3 (dominio). Dado un indicio con eje cuyos tramos quedan todos fuera, entonces queda
    `sin_tramos_en_municipio` en el fichero interno."""
    result = _compute((100.0, 300.0), (800.0, 900.0), rings=_square(1500.0, 1900.0))
    assert result.stretches == ()
    assert result.no_axis_reason == "sin_tramos_en_municipio"
    assert {p.reason for p in result.pieces} == {"tramo_fuera_del_municipio"}
    assert _compute((5000.0, 5100.0)).no_axis_reason == "sin_tramos_sobre_eje"


def _without_stretches(data: dict[str, Any]) -> str:
    """Pasa a `sin_tramos_en_municipio` el primer indicio con eje; devuelve su `record_id`."""
    indicio = next(i for i in data["indicios"] if i["tramos"])
    indicio["tramos"] = []
    indicio["motivo"] = "sin_tramos_en_municipio"
    for piece in indicio["trozos"]:
        piece.update(
            tramo=None, otros_tramos=[], motivo="tramo_fuera_del_municipio", intervalos_km=[]
        )
    record_id: str = indicio["indicio"]
    return record_id


def test_ca3_publicar_no_publica_el_indicio_y_lo_cuenta(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. ... `publicar-discrepancias` no lo publica, y lo cuenta en su línea de resumen y
    en el bloque `tramos` de `.procedencia.json` (`fuera_del_municipio`: recuento, sin ids)."""
    data = _load(pipeline["tramos"] / f"{INE}.json")
    record_id = _without_stretches(data)
    tramos = tmp_path / "tramos"
    tramos.mkdir()
    (tramos / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    site = tmp_path / "site"
    code, out, err = _publish(pipeline, site, capsys, tramos=tramos)
    assert code == 0, err
    layer = _load(site / "discrepancias" / f"{INE}.geojson")
    sidecar = _load(site / "discrepancias" / f"{INE}.geojson.procedencia.json")
    before = published["document"]["features"]
    removed = len(before) - len(layer["features"])
    assert removed >= 1
    assert sidecar["tramos"]["fuera_del_municipio"] == 1
    assert published["sidecar"]["tramos"]["fuera_del_municipio"] == 0
    assert "1 fuera del municipio" in out
    assert record_id not in json.dumps(sidecar) and record_id not in json.dumps(layer)
    assert "sin_tramos_en_municipio" not in json.dumps(sidecar["tramos"]["indicios_sin_tramos"])


def test_ca4_los_ids_y_los_km_de_los_tramos_que_quedan_no_cambian() -> None:
    """CA4. Los indicios sin eje no cambian. Los tramos que quedan conservan id y km."""
    pieces = ((100.0, 300.0), (800.0, 900.0))
    whole = _compute(*pieces)
    some = _compute(*pieces, rings=_square(0.0, 500.0))
    assert [s.stretch_id for s in some.stretches] == [whole.stretches[0].stretch_id]
    assert some.stretches[0].km_start == whole.stretches[0].km_start
    without = st.without_axis(
        "b" * 16, "AUSENTE_EN_FUENTE", "ign_red_transporte", (), None, "sin_eje_anejo", None
    )
    assert without.no_axis_reason == "sin_eje_anejo"


def test_ca5_metodo_3_con_id_estable_y_el_2_se_rechaza(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA5. `STRETCH_METHOD` pasa a `tramos_indicio@3` (`STRETCH_ID_KEY` sigue en @1); un
    fichero de tramos @2 falla en `publicar-discrepancias` con `STRETCH_FILE_METHOD`."""
    assert st.STRETCH_METHOD == "tramos_indicio@4" and st.STRETCH_ID_KEY == "tramos_indicio@1"
    data = _load(pipeline["tramos"] / f"{INE}.json")
    assert data["metodo"] == "tramos_indicio@4"
    data["metodo"] = "tramos_indicio@2"
    for indicio in data["indicios"]:
        for stretch in indicio["tramos"]:
            del stretch["parte_en_municipio"]
    tramos = tmp_path / "tramos"
    tramos.mkdir()
    (tramos / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    read = JsonIndicioStretchReader(tramos).get_stretches(INE)
    assert read is not None and read.method == "tramos_indicio@2"
    code, _, err = _publish(pipeline, tmp_path / "site", capsys, tramos=tramos)
    assert code == 1
    assert f"ERROR {INE}: tramos de indicio: {st.STRETCH_FILE_METHOD}" in err.splitlines()


def test_ca5_el_fichero_nuevo_lleva_la_parte_de_cada_tramo(
    pipeline: dict[str, Path],  # noqa: F811
) -> None:
    """CA2/CA5. El fichero interno lleva `parte_en_municipio` por tramo, de 3 decimales."""
    data = _load(pipeline["tramos"] / f"{INE}.json")
    shares = [s["parte_en_municipio"] for i in data["indicios"] for s in i["tramos"]]
    assert shares and all(0.0 < share <= 1.0 for share in shares)
    assert all(round(share, 3) == share for share in shares)


def test_ca6_parte_exacta_de_un_tramo_que_cruza_el_limite_dos_veces() -> None:
    """CA6. `parte_en_municipio` se mide exacta (longitud del eje del tramo dentro de los
    anillos del límite / longitud del tramo), en el dominio y sin dependencias, con test de
    un tramo que cruza el límite dos veces."""
    ring = (((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)),)
    line = ((-50.0, 50.0), (150.0, 50.0))  # entra en x=0 y sale en x=100
    assert st.line_share_inside(line, ring) == pytest.approx(0.5)
    zigzag = ((-20.0, 50.0), (40.0, 50.0), (40.0, 150.0), (60.0, 150.0), (60.0, 50.0))
    # 280 m en total, 140 m dentro (40 + 50 + 50)
    assert st.line_share_inside(zigzag, ring) == pytest.approx(140.0 / 280.0)
    assert st.line_share_inside(((5.0, 5.0), (5.0, 5.0)), ring) == 0.0
    assert st.line_share_inside(((200.0, 5.0), (300.0, 5.0)), ring) == 0.0
    index = st.MunicipalityRings(ring)
    assert st.line_share_inside(line, index) == st.line_share_inside(line, ring)
    assert not math.isnan(st.line_share_inside(line, index))
