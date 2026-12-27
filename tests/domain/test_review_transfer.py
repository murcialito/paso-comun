"""Traslado de revisiones en el dominio (historia #847, ADR 0148). Datos sintéticos."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from parcel_intel.domain.review_transfer import (
    BAD_FINGERPRINT,
    ORIGIN_WITHOUT_REVIEW,
    TARGET_INDICIO_MISMATCH,
    TARGET_NOT_PUBLISHED,
    TARGET_REPEATED,
    UNKNOWN_REASON,
    CrossingFootprint,
    InvalidReviewTransferError,
    NoTransfer,
    ReviewTransfer,
    ReviewTransferFile,
    TransferElement,
    carry,
    km_overlap,
    match_elements,
    stretch_overlap,
    transfer_problem,
)
from parcel_intel.domain.review_transfer_elements import candidate_element, indicio_element
from tests.fixtures import traslados as tr

SHA_O, SHA_N = "1" * 64, "2" * 64


def _element(
    element_id: str,
    indicio: str | None = "c000000000000001",
    previous: tuple[str, ...] = (),
    kind: str = "solape_parcial",
    route: str | None = "vp",
    km: tuple[float, float] | None = (0.0, 1.0),
    lines: tuple[tuple[tuple[float, float], ...], ...] = (),
) -> TransferElement:
    return TransferElement(element_id, indicio, previous, kind, route, km, lines, SHA_O)


def _transfer(origin: str, target: str, collection: str = "indicios") -> ReviewTransfer:
    indicio = "c000000000000001" if collection == "indicios" else None
    return ReviewTransfer(
        collection,  # type: ignore[arg-type]
        origin, indicio, SHA_O, target, indicio, SHA_N, 1.0,
    )  # fmt: skip


def test_solape_de_km_sobre_la_mayor_longitud() -> None:
    assert km_overlap((0.0, 1.0), (0.5, 1.5)) == pytest.approx(0.5)
    assert km_overlap((0.0, 1.0), (0.0, 2.0)) == pytest.approx(0.5)
    assert km_overlap((0.0, 1.0), (2.0, 3.0)) == 0.0
    assert km_overlap(None, None) == 1.0
    assert km_overlap(None, (0.0, 1.0)) == 0.0
    # Por debajo de 1 m los dos: solo si son iguales.
    assert km_overlap((1.0, 1.0005), (1.0, 1.0005)) == 1.0
    assert km_overlap((1.0, 1.0005), (1.0001, 1.0006)) == 0.0


def test_solape_mutuo_de_polilineas_a_2_m() -> None:
    a = (((0.0, 0.0), (100.0, 0.0)),)
    assert stretch_overlap(a, a) == pytest.approx(1.0)
    assert stretch_overlap(a, (((0.0, 1.5), (100.0, 1.5)),)) == pytest.approx(1.0)
    assert stretch_overlap(a, (((0.0, 3.0), (100.0, 3.0)),)) == 0.0
    # La mitad del más largo: el mínimo de los dos cocientes.
    assert stretch_overlap(a, (((0.0, 0.0), (50.0, 0.0)),)) == pytest.approx(0.52, abs=0.03)
    assert stretch_overlap(a, ()) == 0.0


def test_correspondencia_1_a_1_y_motivos_en_el_orden_del_ca2() -> None:
    old = [
        _element("a000000000000001", "c000000000000001"),
        _element("a000000000000002", "c000000000000002"),
        _element("a000000000000003", "c000000000000003"),
    ]
    new = [
        _element("b000000000000001", "d000000000000001", previous=("c000000000000001",)),
        # Con el predecesor, pero de otra vía y además sin solape: cuenta el primero que falla.
        _element(
            "b000000000000002",
            "d000000000000002",
            previous=("c000000000000002",),
            route="otra",
            km=(5.0, 6.0),
        ),
        _element(
            "b000000000000003",
            "d000000000000003",
            previous=("c000000000000003",),
            route="otra",
        ),
    ]
    transfers, missing = match_elements(
        "indicios", old, new, {e.element_id for e in old} | {"a00000000000000f"}
    )
    (only,) = transfers
    assert (only.origin_id, only.target_id, only.overlap) == (
        "a000000000000001",
        "b000000000000001",
        1.0,
    )
    assert [(n.origin_id, n.reason) for n in missing] == [
        ("a000000000000002", "solape_insuficiente"),
        ("a000000000000003", "via_distinta"),
    ]


def test_solo_los_revisados_y_el_mismo_id_de_indicio_cuenta() -> None:
    old = [_element("a000000000000001"), _element("a000000000000002")]
    new = [_element("b000000000000001")]  # mismo indicio, sin ids_anteriores
    transfers, missing = match_elements("indicios", old, new, {"a000000000000001"})
    assert [t.origin_id for t in transfers] == ["a000000000000001"] and missing == ()


def test_candidatos_por_trazado_y_solape() -> None:
    old_c = tr.candidate("VP-1", 0, 0, 200)
    new_c = tr.candidate("VP-1", 0, 1.0, 180)
    other = tr.candidate("VP-2", 0, 0, 200)
    old = [candidate_element(old_c, SHA_O)]
    transfers, missing = match_elements(
        "candidatos", old, [candidate_element(new_c, SHA_N)], {old_c.candidate_id}
    )
    assert transfers[0].target_id == new_c.candidate_id and transfers[0].origin_indicio is None
    transfers, missing = match_elements(
        "candidatos", old, [candidate_element(other, SHA_N)], {old_c.candidate_id}
    )
    assert transfers == () and missing[0].reason == "sin_pareja"


def test_cubierto_por_red_ign_solo_sin_pareja_y_en_indicios() -> None:
    """#845 (ADR 0151): el motivo sustituye a `sin_pareja` o `solape_insuficiente` si el indicio
    viejo está en los ids cubiertos por la red del IGN; nunca a los demás ni en candidatos."""
    old = [
        _element("a000000000000001"),
        _element("a000000000000002", indicio="c000000000000002", kind="otro"),
    ]
    new = [_element("b000000000000002", indicio="d000000000000002", previous=("c000000000000002",))]
    covered = {"c000000000000001", "c000000000000002"}
    _, missing = match_elements(
        "indicios", old, new, {"a000000000000001", "a000000000000002"}, road_covered=covered
    )
    assert {m.origin_id: m.reason for m in missing} == {
        "a000000000000001": "cubierto_por_red_ign",
        "a000000000000002": "tipo_distinto",
    }
    short = [_element("b000000000000001", previous=("c000000000000001",), km=(0.9, 2.0))]
    _, missing = match_elements(
        "indicios", old[:1], short, {"a000000000000001"}, road_covered=covered
    )
    assert [m.reason for m in missing] == ["cubierto_por_red_ign"]  # era solape_insuficiente
    _, missing = match_elements("indicios", old[:1], short, {"a000000000000001"})
    assert [m.reason for m in missing] == ["solape_insuficiente"]
    old_c = tr.candidate("VP-1", 0, 0, 200)
    other = tr.candidate("VP-2", 0, 0, 200)
    _, missing = match_elements(
        "candidatos",
        [candidate_element(old_c, SHA_O)],
        [candidate_element(other, SHA_N)],
        {old_c.candidate_id},
        road_covered={old_c.candidate_id},
    )
    assert missing[0].reason == "sin_pareja"


def test_vista_de_un_indicio() -> None:
    (item,) = tr.items([tr.Spec("a000000000000001", "c000000000000001", (1.0, 0.5))])
    element = indicio_element(item)
    assert element.interval_km == (0.5, 1.0) and element.route == tr.VIA
    (no_axis,) = tr.items([tr.Spec("a000000000000001", "c000000000000001", None)])
    assert indicio_element(no_axis).interval_km is None


def test_invariantes_con_mensajes_fijos() -> None:
    good = _transfer("a000000000000001", "b000000000000001")
    with pytest.raises(InvalidReviewTransferError, match=BAD_FINGERPRINT):
        replace(good, target_fingerprint="XYZ")
    with pytest.raises(InvalidReviewTransferError) as error:
        replace(good, target_id="ID-SECRETO")
    assert "SECRETO" not in str(error.value)
    with pytest.raises(InvalidReviewTransferError, match=UNKNOWN_REASON):
        NoTransfer("indicios", "a000000000000001", "otro")  # type: ignore[arg-type]
    with pytest.raises(InvalidReviewTransferError):
        replace(good, overlap=1.5)
    with pytest.raises(InvalidReviewTransferError, match=TARGET_REPEATED):
        ReviewTransferFile(
            "indicios", "28043", "2026-12-21", "v3", "v4", 0.5, None, None,
            (good, replace(good, origin_id="a000000000000002")), (),
        )  # fmt: skip


def test_validacion_ante_lo_publicado() -> None:
    t1 = _transfer("a000000000000001", "b000000000000001")
    present = {"b000000000000001": "c000000000000001"}
    assert transfer_problem((t1,), present, {"a000000000000001"}) is None
    assert transfer_problem((t1,), present, set()) == ORIGIN_WITHOUT_REVIEW
    assert transfer_problem((t1,), {}, {"a000000000000001"}) == TARGET_NOT_PUBLISHED
    assert (
        transfer_problem((t1,), {"b000000000000001": "x"}, {"a000000000000001"})
        == TARGET_INDICIO_MISMATCH
    )
    assert (
        transfer_problem(
            (t1, replace(t1, origin_id="a000000000000002")),
            present,
            {"a000000000000001", "a000000000000002"},
        )
        == TARGET_REPEATED
    )
    # Cadena: el destino intermedio no se publica, pero es origen de uno posterior.
    t2 = _transfer("b000000000000001", "b000000000000002")
    chain = {"b000000000000002": "c000000000000001"}
    assert transfer_problem((t1, t2), chain, {"a000000000000001"}) is None


def test_destino_no_publicado_listado_en_sin_traslado_vale() -> None:
    """#1034: un destino intermedio que un traslado posterior lista en `sin_traslado` es una
    huérfana listada (#935): no rompe la publicación. Sin listar, sigue fallando."""
    t1 = _transfer("a000000000000001", "b000000000000001")
    origins = {"a000000000000001"}
    assert transfer_problem((t1,), {}, origins) == TARGET_NOT_PUBLISHED
    assert transfer_problem((t1,), {}, origins, {"b000000000000001"}) is None
    assert transfer_problem((t1,), {}, origins, {"b000000000000009"}) == TARGET_NOT_PUBLISHED


def test_carry_encadena_y_por_persona_gana_la_mas_reciente() -> None:
    when = datetime(2026, 12, 1, tzinfo=UTC)
    reviews = {
        "a000000000000001": [("ana", when, "ok")],
        "b000000000000001": [("ana", datetime(2026, 11, 1, tzinfo=UTC), "vieja")],
    }
    t1 = _transfer("a000000000000001", "b000000000000001")
    t2 = _transfer("b000000000000001", "b000000000000002")
    carried = carry(
        (t1, t2),
        reviews,
        lambda r: r[0],
        lambda r: r[1],
        lambda r, t: r[2] != "no",
        lambda r, t: (r[0], r[1], f"{r[2]}->{t.target_id[-1]}"),
    )
    # En el destino intermedio gana la trasladada (más reciente) sobre la directa vieja.
    assert [copy for copy, _ in carried["b000000000000002"]] == [("ana", when, "ok->1->2")]
    (_, root) = carried["b000000000000002"][0]
    assert root == ("ana", when, "ok")


def test_carry_mismo_id_dos_veces_gana_la_copia_que_el_traslado_admite() -> None:
    """#1034: candidato con el mismo id en @3 → @4 y @4 → @5. En el empate con la directa (que
    lleva la huella @3), viaja la copia con la huella @4 que admite el segundo traslado."""
    when = datetime(2026, 12, 1, tzinfo=UTC)
    same = "a000000000000001"
    t1 = replace(_transfer(same, same), origin_fingerprint="3" * 64, target_fingerprint="4" * 64)
    t2 = replace(_transfer(same, same), origin_fingerprint="4" * 64, target_fingerprint="5" * 64)
    carried = carry(
        (t1, t2),
        {same: [("ana", when, "3" * 64)]},
        lambda r: r[0],
        lambda r: r[1],
        lambda r, t: r[2] == t.origin_fingerprint,
        lambda r, t: (r[0], r[1], t.target_fingerprint),
    )
    assert [copy[2][0] for copy, _ in carried[same]] == ["4", "5"]


def test_tramo_viejo_corto_sin_traslado_es_no_significativo() -> None:
    """#843, ADR 0149: bajo `STRETCH_DISCARD_BELOW_M`, `sin_pareja` y `solape_insuficiente`
    pasan a `tramo_no_significativo`; los demás motivos y los traslados no cambian."""
    short = "a000000000000001"
    old = [
        replace(_element(short), length_m=8.0),
        replace(_element("a000000000000002"), length_m=10.0),
        replace(_element("a000000000000003", indicio="c000000000000003"), length_m=8.0),
        replace(_element("a000000000000004", indicio="c000000000000004"), length_m=8.0),
    ]
    new = [
        _element("b000000000000003", indicio="c000000000000003", km=(0.8, 2.0)),
        _element("b000000000000004", indicio="c000000000000004", kind="otro"),
    ]
    transfers, missing = match_elements("indicios", old, new, {o.element_id for o in old})
    assert transfers == ()
    assert {n.origin_id: n.reason for n in missing} == {
        short: "tramo_no_significativo",  # sin pareja y 8 m
        "a000000000000002": "sin_pareja",  # 10 m: la regla del ADR 0148 sin cambios
        "a000000000000003": "tramo_no_significativo",  # solape insuficiente y 8 m
        "a000000000000004": "tipo_distinto",
    }
    # Con pareja única se traslada aunque sea corto (no se adelanta al emparejamiento).
    pair = [_element("b000000000000001", km=(0.0, 1.2))]
    transfers, missing = match_elements("indicios", old[:1], pair, {short})
    assert [t.target_id for t in transfers] == ["b000000000000001"] and missing == ()


def test_vista_de_un_indicio_lleva_su_longitud() -> None:
    (item,) = tr.items([tr.Spec("a000000000000001", "c000000000000001", (0.0, 0.008))])
    assert indicio_element(item).length_m == 8.0
    (no_axis,) = tr.items([tr.Spec("a000000000000001", "c000000000000001", None)])
    assert indicio_element(no_axis).length_m is None


def _footprint(
    indicio: str = "c000000000000001",
    previous: tuple[str, ...] = (),
    route: str | None = "vp",
    km: tuple[tuple[float, float], ...] = ((0.0, 1000.0),),
    published: bool = True,
) -> CrossingFootprint:
    return CrossingFootprint(indicio, previous, route, km, published)


def test_852_retirado_por_cruce_con_eje_mide_la_mitad_de_los_km() -> None:
    """#852, ADR 0150 §6: con eje, si al menos la mitad de los km del tramo viejo cae en los km de
    cruces de su vía de un indicio que lo lleva (o el mismo), de cualquier origen."""
    old = [_element("a000000000000001", km=(0.0, 1.0))]
    new = [_element("b000000000000001", indicio="d000000000000009", km=(5.0, 6.0))]
    reviewed = {"a000000000000001"}

    def reason(crossings: list[CrossingFootprint]) -> str:
        transfers, missing = match_elements("indicios", old, new, reviewed, crossings=crossings)
        assert transfers == ()
        return missing[0].reason

    assert reason([]) == "sin_pareja"
    # La mitad exacta (500 de 1000 m): vale; dos cruces se unen sin contar dos veces lo solapado.
    assert reason([_footprint(km=((0.0, 500.0),))]) == "retirado_por_cruce"
    assert reason([_footprint(km=((0.0, 300.0), (200.0, 500.0)))]) == "retirado_por_cruce"
    assert reason([_footprint(km=((0.0, 300.0), (200.0, 480.0)))]) == "sin_pareja"
    assert reason([_footprint(km=((0.0, 499.0),))]) == "sin_pareja"
    # Otra vía, otro indicio o un id anterior distinto no cuentan; el id anterior sí.
    assert reason([_footprint(route="vp-2")]) == "sin_pareja"
    assert reason([_footprint(indicio="c000000000000009")]) == "sin_pareja"
    assert reason([_footprint(indicio="d000000000000009", previous=("c000000000000001",))]) == (
        "retirado_por_cruce"
    )
    # Un cruce de la red del IGN y otro de planeamiento suman: no hay distinción de origen.
    both = [_footprint(km=((0.0, 300.0),)), _footprint(km=((300.0, 600.0),))]
    assert reason(both) == "retirado_por_cruce"


def test_852_retirado_por_cruce_sin_eje_pide_indicio_no_publicado_con_cruce() -> None:
    old = [_element("a000000000000001", km=None, route=None)]
    new = [_element("b000000000000001", indicio="d000000000000009", km=(5.0, 6.0))]
    for published, expected in ((False, "retirado_por_cruce"), (True, "sin_pareja")):
        _, missing = match_elements(
            "indicios",
            old,
            new,
            {"a000000000000001"},
            crossings=[_footprint(published=published, route=None, km=())],
        )
        assert missing[0].reason == expected


def test_852_el_cruce_no_se_adelanta_a_lo_demas() -> None:
    """Va después de `tramo_no_significativo` y solo refina `sin_pareja` y `solape_insuficiente`;
    con pareja única se traslada y los candidatos no lo usan."""
    crossings = [_footprint()]
    short = replace(_element("a000000000000001", km=(0.0, 0.008)), length_m=8.0)
    other = _element("a000000000000002", indicio="c000000000000002", kind="otro")
    new = [_element("b000000000000002", indicio="d000000000000002", previous=("c000000000000002",))]
    _, missing = match_elements(
        "indicios", [short, other], new, {"a000000000000001", "a000000000000002"},
        crossings=crossings + [_footprint(indicio="c000000000000002")],
    )  # fmt: skip
    assert {m.origin_id: m.reason for m in missing} == {
        "a000000000000001": "tramo_no_significativo",
        "a000000000000002": "tipo_distinto",
    }
    pair = [_element("b000000000000001", km=(0.0, 1.2))]
    transfers, missing = match_elements(
        "indicios", [_element("a000000000000001")], pair, {"a000000000000001"}, crossings=crossings
    )
    assert len(transfers) == 1 and missing == ()
    old_c = tr.candidate("VP-1", 0, 0, 200)
    other_c = tr.candidate("VP-2", 0, 0, 200)
    _, missing = match_elements(
        "candidatos",
        [candidate_element(old_c, SHA_O)],
        [candidate_element(other_c, SHA_N)],
        {old_c.candidate_id},
        crossings=crossings,
    )
    assert missing[0].reason == "sin_pareja"
    assert NoTransfer("indicios", "a000000000000001", "retirado_por_cruce").reason == (
        "retirado_por_cruce"
    )


def test_mismo_id_trasladado_dos_veces_vale_y_otro_origen_no() -> None:
    """#1034: un candidato conserva el id en @3 → @4 y en @4 → @5: el segundo traslado sale del
    mismo id y no es un destino repetido. Otro origen hacia ese destino sí lo es."""
    same = _transfer("a000000000000001", "a000000000000001")
    present = {"a000000000000001": "c000000000000001"}
    origins = {"a000000000000001"}
    assert transfer_problem((same, same), present, origins) is None
    other = _transfer("a000000000000002", "a000000000000001")
    assert (
        transfer_problem((same, other), present, origins | {"a000000000000002"}) == TARGET_REPEATED
    )
