"""`DetectParcelInStripUseCase` (historia #443): teselas, deduplicación, clasificación,
procedencia y que la referencia catastral no cruce el port."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyParcelStripCover
from parcel_intel.application.detect_parcel_in_strip import DetectParcelInStripUseCase
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.parcel_strip import ParcelStripCover
from parcel_intel.domain.provenance import Provenance
from tests.cut_signal_support import URBAN, ParcelsPort, parcel, rect
from tests.parcel_strip_support import (
    TILE_SIDE_M,
    Layers,
    ParcelStripSink,
    layer_of,
    oracle_parcels,
    ordinary_ref,
    road_ref,
    strip_piece,
)


class _RecordingCover:
    """Port falso: registra lo que recibe y delega en el adapter real."""

    def __init__(self) -> None:
        self.calls: list[
            tuple[Geometry, list[Geometry], list[Geometry], list[Geometry], float]
        ] = []

    def cover(
        self,
        strip: Geometry,
        road: Sequence[Geometry],
        non_road: Sequence[Geometry],
        other: Sequence[Geometry],
        tolerance_m: float,
    ) -> ParcelStripCover:
        self.calls.append((strip, list(road), list(non_road), list(other), tolerance_m))
        return ShapelyParcelStripCover().cover(strip, road, non_road, other, tolerance_m)


def _use_case(
    layer: object, port: ParcelsPort, cover: object = None, tile_side_m: float = TILE_SIDE_M
) -> DetectParcelInStripUseCase:
    return DetectParcelInStripUseCase(
        layer,  # type: ignore[arg-type]
        lambda _code: port,
        cover or ShapelyParcelStripCover(),  # type: ignore[arg-type]
        ParcelStripSink(),
        tile_side_m,
    )


def test_clasifica_por_referencia_ordena_y_no_pasa_referencias() -> None:
    parcels = [
        parcel(ordinary_ref(2), rect(-100, -100, 600, 5)),
        parcel(road_ref(1), rect(-100, 10, 600, 120)),
        parcel(URBAN, rect(-100, 5, 600, 10)),
        parcel(ordinary_ref(1), rect(-100, -100, 0, 0)),
    ]
    cover = _RecordingCover()
    _use_case(Layers(layer_of(strip_piece())), ParcelsPort(parcels), cover).execute("28043")
    [(strip, road, non_road, other, tolerance)] = cover.calls
    assert tolerance == 3.0
    assert road == [parcels[1].geometry]
    assert non_road == [parcels[3].geometry, parcels[0].geometry]  # por referencia
    assert other == [parcels[2].geometry]
    assert all(isinstance(g, Geometry) for g in (strip, *road, *non_road, *other))


def test_deduplica_por_referencia_gana_la_primera_y_filtra_por_bbox_ampliado() -> None:
    first = parcel(ordinary_ref(1), rect(-100, -100, 600, 8))
    duplicate = parcel(ordinary_ref(1), rect(-100, -100, 600, 20))
    near = parcel(road_ref(1), rect(-100, 22, 600, 30))  # a 2 m: dentro de la ampliación
    far = parcel(road_ref(2), rect(-100, 24, 600, 30))  # a 4 m: fuera
    cover = _RecordingCover()
    port = ParcelsPort([first, duplicate, near, far])
    _use_case(Layers(layer_of(strip_piece())), port, cover).execute("28043")
    [(_, road, non_road, _, _)] = cover.calls
    assert non_road == [first.geometry]
    assert road == [near.geometry]


def test_cada_tesela_se_pide_una_vez_y_solo_las_que_tocan() -> None:
    pieces = [strip_piece("A"), strip_piece("A", dx=100.0), strip_piece("B", dx=5000.0)]
    port = ParcelsPort(oracle_parcels("baja"))
    report = _use_case(Layers(layer_of(*pieces)), port, tile_side_m=1000.0).execute("28043")
    assert [p.piece_id for p in report.pieces] == ["A-1", "A-2", "B"]
    assert len(port.requests) == len(set(port.requests))
    assert all(t[0] < 6000.0 for t in port.requests)
    assert not any(t[0] >= 1000.0 and t[2] <= 5000.0 for t in port.requests)


def test_procedencia_solo_de_las_parcelas_usadas() -> None:
    other_date = Provenance("Catastro (sintético)", "https://example.invalid/b", date(2026, 1, 1))
    used = oracle_parcels("baja")
    unused = replace(parcel(road_ref(9), rect(-100, 200, 600, 260)), provenance=other_date)
    report = _use_case(Layers(layer_of(strip_piece())), ParcelsPort([*used, unused])).execute(
        "28043"
    )
    assert report.cadastral_provenance == (used[0].provenance,)
    assert report.trail_provenance == (strip_piece().provenance,)


def test_sin_vias_no_pide_catastro_ni_escribe() -> None:
    sink = ParcelStripSink()
    port = ParcelsPort([])
    use_case = DetectParcelInStripUseCase(
        Layers(layer_of()), lambda _c: port, ShapelyParcelStripCover(), sink, TILE_SIDE_M
    )
    report = use_case.execute("28043")
    assert report.outcome == "sin_vias" and report.pieces == ()
    assert port.requests == [] and sink.written == []


def test_anejos_no_se_evaluan() -> None:
    anejo = strip_piece("D", trail_type="Descansadero")
    report = _use_case(Layers(layer_of(anejo)), ParcelsPort([])).execute("28043")
    assert report.outcome == "sin_vias"


def test_un_error_que_no_es_de_tesela_se_propaga() -> None:
    def boom(_bbox: object) -> Exception:
        return RuntimeError("roto")

    port = ParcelsPort([], fail=boom)
    with pytest.raises(RuntimeError):
        _use_case(Layers(layer_of(strip_piece())), port).execute("28043")
