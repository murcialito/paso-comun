"""Lector del informe interno de tramos de indicio (historia #459, ADR 0097)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_reader import (
    JsonIndicioStretchReader,
    parse_stretch_file,
)
from parcel_intel.adapters.indicio_stretch_files.json_writer import (
    JsonIndicioStretchWriter,
    report_to_json_text,
)
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.strip_axis import AXIS_METHOD
from parcel_intel.ports.errors import IndicioStretchFileUnreadableError
from tests.adapters.indicio_stretch_files.test_json_writer import report


def _close(a: tuple[tuple[float, float], ...], b: tuple[tuple[float, float], ...]) -> bool:
    return len(a) == len(b) and all(
        abs(xa - xb) <= 0.01 and abs(ya - yb) <= 0.01
        for (xa, ya), (xb, yb) in zip(a, b, strict=True)
    )


def test_ida_y_vuelta_con_el_escritor(tmp_path: Path) -> None:
    original = report()
    JsonIndicioStretchWriter(tmp_path).write(original)
    read = JsonIndicioStretchReader(tmp_path).get_stretches("28043")
    assert read is not None
    assert read.municipality_code == "28043"
    assert read.discrepancy_criterion_id == "discrepancia_trazados@5"
    assert (read.method, read.axis_method) == (st.STRETCH_METHOD, AXIS_METHOD)
    assert dict(read.thresholds) == st.stretch_thresholds()
    assert len(read.indicios) == len(original.indicios)
    for got, want in zip(read.indicios, original.indicios, strict=True):
        assert (got.record_id, got.kind, got.counterpart_source) == (
            want.record_id,
            want.kind,
            want.counterpart_source,
        )
        assert (got.route_id, got.no_axis_reason, got.no_axis_detail) == (
            want.route_id,
            want.no_axis_reason,
            want.no_axis_detail,
        )
        assert [p.piece_index for p in got.pieces] == [p.piece_index for p in want.pieces]
        assert [(p.stretch_id, p.other_stretch_ids, p.reason) for p in got.pieces] == [
            (p.stretch_id, p.other_stretch_ids, p.reason) for p in want.pieces
        ]
        assert [p.km_intervals for p in got.pieces] == [p.km_intervals for p in want.pieces]
        assert len(got.stretches) == len(want.stretches)
        for gs, ws in zip(got.stretches, want.stretches, strict=True):
            assert gs.stretch_id == ws.stretch_id and gs.too_short == ws.too_short
            assert abs(gs.km_start - ws.km_start) <= 0.01
            assert abs(gs.km_end - ws.km_end) <= 0.01
            assert gs.route_municipalities == ws.route_municipalities
            assert _close(gs.line, ws.line)
    # Lo leído pasa la comprobación de coherencia con su propio informe.
    st.check_stretch_file(
        read,
        "28043",
        "discrepancia_trazados@5",
        [(i.record_id, i.kind, i.counterpart_source, len(i.pieces)) for i in original.indicios],
    )


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert JsonIndicioStretchReader(tmp_path).get_stretches("28043") is None


@pytest.mark.parametrize(
    "text",
    [
        "no es json",
        "[]",
        json.dumps({"municipio": "28043"}),
    ],
)
def test_fichero_ilegible_lanza_sin_ruta_ni_valores(tmp_path: Path, text: str) -> None:
    (tmp_path / "28043.json").write_text(text, "utf-8")
    with pytest.raises(IndicioStretchFileUnreadableError) as error:
        JsonIndicioStretchReader(tmp_path).get_stretches("28043")
    assert str(tmp_path) not in str(error.value)


def test_clave_fuera_de_la_lista_blanca_no_se_lee() -> None:
    document = json.loads(report_to_json_text(report()))
    document["indicios"][0]["titular"] = "x"
    with pytest.raises(IndicioStretchFileUnreadableError) as error:
        parse_stretch_file(json.dumps(document), "28043")
    assert "titular" not in str(error.value)


def test_motivo_fuera_de_la_lista_cerrada_no_se_lee() -> None:
    document = json.loads(report_to_json_text(report()))
    document["indicios"][1]["motivo"] = "inventado"
    with pytest.raises(IndicioStretchFileUnreadableError):
        parse_stretch_file(json.dumps(document), "28043")


# --- Ejes secundarios (historia #904, ADR 0160 §5) ----------------------------------------


def _with_secondary() -> dict[str, object]:
    document: dict[str, object] = json.loads(report_to_json_text(report()))
    axes = document["ejes"]
    assert isinstance(axes, list)
    axes[0]["ejes_secundarios"] = [
        {"n": 1, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 12.5, "longitud_eje_m": 80.0},
        {"n": 2, "tipo": "parte", "sale_de": None, "km_empalme_m": None, "longitud_eje_m": 40.0},
        {"n": 3, "tipo": "ramal", "sale_de": 1, "km_empalme_m": 5.0, "longitud_eje_m": 30.0},
    ]
    return document


def test_ejes_secundarios_y_ternas_pasan_al_dominio() -> None:
    document = _with_secondary()
    read = parse_stretch_file(json.dumps(document), "28043")
    assert read.secondary_axes == (("vp-2804399", (1, 2, 3)),)
    [piece] = read.indicios[0].pieces
    assert all(isinstance(i, st.KmInterval) and i.axis == 0 for i in piece.km_intervals)
    assert [s.axis for s in read.indicios[0].stretches] == [0]


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s[0].update(n=2),  # no empieza en 1
        lambda s: s[1].update(sale_de=0),  # una parte con padre
        lambda s: s[0].update(km_empalme_m=None),  # un ramal sin km de empalme
        lambda s: s[2].update(sale_de=3),  # el padre no es anterior
        lambda s: s[0].update(tipo="otro"),
    ],
)
def test_ejes_secundarios_fuera_de_forma_no_se_leen(change: object) -> None:
    document = _with_secondary()
    axes = document["ejes"]
    assert isinstance(axes, list) and callable(change)
    change(axes[0]["ejes_secundarios"])
    with pytest.raises(IndicioStretchFileUnreadableError):
        parse_stretch_file(json.dumps(document), "28043")


def test_longitudes_del_eje_del_bloque_ejes(tmp_path: Path) -> None:
    """Historia #865: {vía: longitud_eje_m} tal cual del fichero; sin fichero, `None`."""
    from parcel_intel.adapters.indicio_stretch_files.json_reader import (
        JsonRouteAxisLengthReader,
        parse_axis_lengths,
    )

    original = report()
    text = report_to_json_text(original)
    lengths = parse_axis_lengths(text, "28043")
    ejes = json.loads(text)["ejes"]
    assert lengths == {e["via"]: e["longitud_eje_m"] for e in ejes}
    JsonIndicioStretchWriter(tmp_path).write(original)
    assert JsonRouteAxisLengthReader(tmp_path).axis_lengths("28043") == lengths
    assert JsonRouteAxisLengthReader(tmp_path).axis_lengths("28019") is None
    with pytest.raises(IndicioStretchFileUnreadableError):
        parse_axis_lengths("{}", "28043")
    if ejes:
        doble = json.loads(text)
        otra = dict(ejes[0], eje="si", longitud_eje_m=(ejes[0]["longitud_eje_m"] or 1.0) + 1)
        doble["ejes"] = [*ejes, otra]
        with pytest.raises(IndicioStretchFileUnreadableError):
            parse_axis_lengths(json.dumps(doble), "28043")


def test_ejes_secundarios_del_bloque_ejes(tmp_path: Path) -> None:
    """Historia #906: {vía: ejes secundarios} tal cual del fichero, solo las vías con ellos."""
    from parcel_intel.adapters.indicio_stretch_files.json_reader import (
        JsonRouteAxisLengthReader,
        parse_secondary_axes,
    )

    document = _with_secondary()
    found = parse_secondary_axes(json.dumps(document), "28043")
    assert [
        (a.number, a.kind, a.parent, a.junction_km_m, a.length_m) for a in found["vp-2804399"]
    ] == [
        (1, "ramal", 0, 12.5, 80.0),
        (2, "parte", None, None, 40.0),
        (3, "ramal", 1, 5.0, 30.0),
    ]
    assert parse_secondary_axes(report_to_json_text(report()), "28043") == {}
    (tmp_path / "28043.json").write_text(json.dumps(document), encoding="utf-8")
    assert JsonRouteAxisLengthReader(tmp_path).secondary_axes("28043") == found
    assert JsonRouteAxisLengthReader(tmp_path).secondary_axes("28019") is None
    with pytest.raises(IndicioStretchFileUnreadableError):
        parse_secondary_axes("{}", "28043")
    document["ejes"][0]["ejes_secundarios"][0]["n"] = 2  # type: ignore[index]
    with pytest.raises(IndicioStretchFileUnreadableError):
        parse_secondary_axes(json.dumps(document), "28043")
