"""Dominio de la revisión de trozos retirados (historia #783, ADR 0138). Todo sintético."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.strip_package import WITHDRAWN_STRIP_SIGNALS
from parcel_intel.domain.strip_review import StripIndicio
from parcel_intel.domain.withdrawn_pieces import StoredWithdrawnPieces, WithdrawnPieceRecord
from parcel_intel.domain.withdrawn_strip_review import (
    InvalidWithdrawnStripReviewError,
    TrailPieceRef,
    WithdrawnStripReview,
    WithdrawnStripReviewSet,
    associate_withdrawn_strips,
    midpoint,
    reconcile_withdrawn_strips,
    withdrawn_strip_fingerprint,
    withdrawn_strip_queue,
)

INE = "28043"
T0 = datetime(2026, 12, 3, 10, tzinfo=UTC)


def _rect(x: float, y: float, w: float = 100.0, h: float = 20.0) -> Geometry:
    return Geometry(((((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))),), 25830)


def _piece(
    piece_id: str, geometry: Geometry | MultiLineGeometry, code: str = "2804302"
) -> TrailPieceRef:
    return TrailPieceRef(piece_id, code, f"Vía {piece_id}", "Cañada", geometry)


def _indicio(
    piece: TrailPieceRef,
    signal: str = "parcela_en_franja",
    band: str = "media",
    fraction: float = 0.4,
) -> StripIndicio:
    return StripIndicio(
        municipality_code=INE,
        signal=signal,  # type: ignore[arg-type]
        method="m@1",
        piece_id=piece.piece_id,
        trail_code=piece.trail_code,
        name=piece.name,
        trail_type=piece.trail_type,
        confidence=band,  # type: ignore[arg-type]
        fraction=fraction,
        geometry=piece.geometry,
    )


def _record(
    x0: float, x1: float, y: float = 10.0, via: str | None = "vp-2804302"
) -> WithdrawnPieceRecord:
    return WithdrawnPieceRecord(
        via, "zona_edificada", x1 - x0, ((0.0, x1 - x0),) if via else (), ((x0, y), (x1, y))
    )


def _stored(*records: WithdrawnPieceRecord) -> StoredWithdrawnPieces:
    return StoredWithdrawnPieces(INE, "retirada_trozos@2", "ab" * 32, tuple(records))


def test_el_punto_medio_se_mide_a_lo_largo_de_la_linea() -> None:
    assert midpoint(((0.0, 0.0), (10.0, 0.0), (10.0, 10.0))) == (10.0, 0.0)
    assert midpoint(((0.0, 0.0), (0.0, 0.0))) == (0.0, 0.0)


def test_solo_la_pieza_que_contiene_el_punto_medio_con_ordinal_por_pieza() -> None:
    first, second = _piece("2804302-1", _rect(0, 0)), _piece("2804302-2", _rect(200, 0))
    indicios = [_indicio(second)]
    stored = _stored(_record(10, 30), _record(210, 230), _record(250, 290), _record(500, 600))
    result = associate_withdrawn_strips(INE, stored, [first, second], indicios)
    assert [(s.key, s.ordinal) for s in result.strips] == [
        ("retirado/2804302-2/1", 1),
        ("retirado/2804302-2/2", 2),
    ]
    assert (result.without_route, result.without_piece, result.without_signal) == (0, 1, 1)


def test_sin_eje_sin_pieza_y_vias_ajenas() -> None:
    piece = _piece("2804302-1", _rect(0, 0))
    stored = _stored(_record(10, 30, via=None), _record(10, 30, via="vp-9999999"), _record(10, 30))
    result = associate_withdrawn_strips(INE, stored, [piece], [_indicio(piece)])
    assert (result.without_route, result.without_piece, result.without_signal) == (1, 1, 0)
    assert [s.key for s in result.strips] == ["retirado/2804302-1/1"]


def test_empate_gana_la_pieza_con_mas_vertices_y_luego_el_menor_id() -> None:
    wide = _piece("2804302-2", _rect(0, 0, 300))
    narrow = _piece("2804302-1", _rect(0, 0, 100))
    record = WithdrawnPieceRecord(
        "vp-2804302",
        "zona_edificada",
        160.0,
        ((0.0, 160.0),),
        ((20.0, 10.0), (60.0, 10.0), (180.0, 10.0)),
    )
    # El punto medio (100, 10) cae en el borde de las dos; la ancha contiene los tres vértices.
    result = associate_withdrawn_strips(
        INE, _stored(record), [narrow, wide], [_indicio(wide), _indicio(narrow)]
    )
    assert [s.piece.piece_id for s in result.strips] == ["2804302-2"]
    twin_b, twin_a = _piece("2804302-2", _rect(0, 0)), _piece("2804302-1", _rect(0, 0))
    same = associate_withdrawn_strips(
        INE, _stored(_record(10, 30)), [twin_b, twin_a], [_indicio(twin_b), _indicio(twin_a)]
    )
    assert [s.piece.piece_id for s in same.strips] == ["2804302-1"]


def test_una_pieza_lineal_cuenta_a_un_metro() -> None:
    axis = _piece("2804302-1", MultiLineGeometry((((0.0, 0.0), (100.0, 0.0)),), 25830))
    near = associate_withdrawn_strips(
        INE, _stored(_record(10, 30, y=0.9)), [axis], [_indicio(axis)]
    )
    far = associate_withdrawn_strips(INE, _stored(_record(10, 30, y=1.5)), [axis], [_indicio(axis)])
    assert (len(near.strips), far.without_piece) == (1, 1)


def test_solo_cuentan_las_senales_de_la_lista_y_las_bandas_alta_o_media() -> None:
    piece = _piece("2804302-1", _rect(0, 0))
    assert WITHDRAWN_STRIP_SIGNALS == {"parcela_en_franja", "estrechamiento_via_pecuaria"}
    stored = _stored(_record(10, 30))
    for signal, band in (("ocupacion_franja_sigpac", "alta"), ("parcela_en_franja", "baja")):
        result = associate_withdrawn_strips(INE, stored, [piece], [_indicio(piece, signal, band)])
        assert (result.strips, result.without_signal) == ((), 1)
    width = _indicio(piece, "estrechamiento_via_pecuaria", "media", 0.5)
    parcel = _indicio(piece, "parcela_en_franja", "alta", 0.6)
    two = associate_withdrawn_strips(INE, stored, [piece], [width, parcel])
    assert [i.signal for i in two.strips[0].signals] == [
        "parcela_en_franja",
        "estrechamiento_via_pecuaria",
    ]


def _strip() -> tuple[TrailPieceRef, object]:
    piece = _piece("2804302-1", _rect(0, 0))
    result = associate_withdrawn_strips(INE, _stored(_record(10, 30)), [piece], [_indicio(piece)])
    return piece, result.strips[0]


def _review(
    status: str, sha: str, by: str = "revisora-a", note: str | None = None
) -> WithdrawnStripReview:
    return WithdrawnStripReview("2804302-1", 1, status, by, T0, sha, note)  # type: ignore[arg-type]


def test_aprobar_y_rechazar_resuelven_y_una_huella_distinta_caduca() -> None:
    _, strip = _strip()
    fingerprint = withdrawn_strip_fingerprint(strip)  # type: ignore[arg-type]
    cases = (
        (_review("approved", fingerprint), "approved"),
        (_review("rejected", fingerprint, note="calle urbana"), "rejected"),
        (_review("approved", "cd" * 32), "stale"),
        (_review("rejected", "cd" * 32, note="calle urbana"), "stale"),  # nunca se arrastra
    )
    for review, expected in cases:
        state = reconcile_withdrawn_strips(INE, [strip], WithdrawnStripReviewSet((review,)))  # type: ignore[list-item]
        assert state.strips[0].status == expected
        assert len(withdrawn_strip_queue(state)) == (1 if expected == "stale" else 0)
    empty = reconcile_withdrawn_strips(INE, [strip], WithdrawnStripReviewSet())  # type: ignore[list-item]
    assert [q.status for q in withdrawn_strip_queue(empty)] == ["proposed"]


def test_decisiones_huerfanas_y_repetidas() -> None:
    _, strip = _strip()
    orphan = WithdrawnStripReview("2804309", 4, "approved", "revisora-a", T0, "ab" * 32)
    state = reconcile_withdrawn_strips(INE, [strip], WithdrawnStripReviewSet((orphan,)))  # type: ignore[list-item]
    assert [o.key for o in state.orphans] == ["retirado/2804309/4"]
    twice = (_review("approved", "ab" * 32), _review("approved", "ab" * 32, by="Revisora-A"))
    with pytest.raises(InvalidWithdrawnStripReviewError, match="retirado/2804302-1/1"):
        reconcile_withdrawn_strips(INE, [strip], WithdrawnStripReviewSet(twice))  # type: ignore[list-item]


def test_la_entidad_de_revision_valida_sin_repetir_valores() -> None:
    good = _review("approved", "ab" * 32)
    for kwargs in (
        {"strip_sha256": "xx"},
        {"reviewed_by": "no valido!"},
        {"ordinal": 0},
        {"ordinal": 10000},
        {"piece_id": "mal"},
        {"reviewed_at": datetime(2026, 12, 3)},
        {"status": "rejected"},
    ):
        with pytest.raises(InvalidWithdrawnStripReviewError) as caught:
            replace(good, **kwargs)
        assert "xx" not in str(caught.value) and "no valido" not in str(caught.value)


def test_el_id_de_trozo_y_el_de_franja_se_distinguen() -> None:
    from parcel_intel.domain.strip_package import (
        STRIP_ID_RE,
        STRIP_ITEM_ID_RE,
        WITHDRAWN_STRIP_ID_RE,
    )

    good = ("retirado/2804301/1", "retirado/2804301,2-3/9999", "parcela_en_franja/2804301")
    bad = ("retirado/2804301/0", "retirado/2804301/10000", "retirado/mal/1", "retirado/2804301")
    assert all(STRIP_ITEM_ID_RE.fullmatch(value) for value in good)
    assert not any(STRIP_ITEM_ID_RE.fullmatch(value) for value in bad)
    assert STRIP_ID_RE.fullmatch("retirado/2804301/1") is None
    assert WITHDRAWN_STRIP_ID_RE.fullmatch("parcela_en_franja/2804301") is None
