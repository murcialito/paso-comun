"""Contactos entre vías pecuarias (historia #1151, ADR 0185): rectángulos sintéticos en
EPSG:25830, sin red ni GEOS."""

import math
import random
import time

import pytest

from parcel_intel.domain.geometry import Geometry, Point, Ring
from parcel_intel.domain.published_axis import (
    PublishedAxisKind,
    PublishedAxisLine,
    PublishedRouteAxis,
)
from parcel_intel.domain.trail_contacts import (
    CONTACT_MERGE_M,
    AxisTree,
    ContactSide,
    ContactStrip,
    TrailContact,
    TrailContactError,
    group_samples,
    group_samples_brute_force,
    project_on_axis,
    sample_boundary,
    trail_contacts,
)


def rect(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def line(
    number: int,
    points: tuple[Point, ...],
    kind: PublishedAxisKind = "principal",
    parent: int | None = None,
    junction: float | None = None,
) -> PublishedAxisLine:
    km = [0.0]
    for a, b in zip(points, points[1:], strict=False):
        km.append(km[-1] + math.dist(a, b))
    return PublishedAxisLine(number, kind, parent, junction, km[-1], points, tuple(km), ())


def strip(route_id: str, rings: tuple[Ring, ...], *lines: PublishedAxisLine) -> ContactStrip:
    return ContactStrip(
        route_id, Geometry(rings=rings, srid=25830), PublishedRouteAxis(route_id, lines)
    )


def horizontal(route_id: str, x0: float, x1: float, half: float, y: float = 0.0) -> ContactStrip:
    return strip(route_id, (rect(x0, y - half, x1, y + half),), line(0, ((x0, y), (x1, y))))


def vertical(route_id: str, y0: float, y1: float, half: float, x: float) -> ContactStrip:
    return strip(route_id, (rect(x - half, y0, x + half, y1),), line(0, ((x, y0), (x, y1))))


def point(side: ContactSide) -> float:
    assert side.km_from_m == side.km_to_m, side
    return side.km_from_m


def test_cruce_en_x() -> None:
    contacts, summary = trail_contacts(
        [horizontal("vp-a", 0, 1000, 10), vertical("vp-b", -500, 500, 10, 500)]
    )
    [c] = contacts
    assert (c.a.route_id, c.b.route_id, c.a.number, c.b.number) == ("vp-a", "vp-b", 0, 0)
    assert point(c.a) == pytest.approx(500, abs=0.5)
    assert point(c.b) == pytest.approx(500, abs=0.5)
    assert (summary.pairs_checked, summary.pairs_in_contact, summary.contacts) == (1, 1, 1)
    assert summary.discarded_points == 0


def test_empalme_en_t_con_anchuras_distintas() -> None:
    """Una franja de 75 m y otra de 20 m que empieza en su borde: el eje de la estrecha acaba a
    37,5 m del de la ancha, pero las franjas se tocan."""
    ancha = horizontal("vp-a", 0, 1000, 37.5)
    estrecha = vertical("vp-b", 37.5, 1037.5, 10, 500)
    [c] = trail_contacts([ancha, estrecha])[0]
    assert point(c.a) == pytest.approx(500, abs=0.5)
    assert point(c.b) <= 5.0


def test_union_por_los_extremos() -> None:
    [c] = trail_contacts([horizontal("vp-a", 0, 1000, 10), horizontal("vp-b", 1003, 2000, 10)])[0]
    assert point(c.a) == pytest.approx(1000, abs=3)
    assert point(c.b) == pytest.approx(0, abs=3)


@pytest.mark.parametrize(("gap", "touch"), [(4.9, True), (5.0, True), (5.1, False)])
def test_tolerancia_de_5_m(gap: float, touch: bool) -> None:
    contacts, summary = trail_contacts(
        [horizontal("vp-a", 0, 1000, 10), horizontal("vp-b", 1000 + gap, 2000, 10)]
    )
    assert bool(contacts) is touch
    assert summary.pairs_checked == (1 if touch else 0) or not touch


def test_lejos_no_se_comprueba_la_pareja() -> None:
    contacts, summary = trail_contacts(
        [horizontal("vp-a", 0, 1000, 10), horizontal("vp-b", 0, 1000, 10, y=100)]
    )
    assert contacts == ()
    assert summary.pairs_checked == 0


def test_vias_que_van_juntas_salen_como_intervalo() -> None:
    a = horizontal("vp-a", 0, 1000, 10)
    b = horizontal("vp-b", 200, 800, 10, y=22)  # bordes a 2 m
    [c] = trail_contacts([a, b])[0]
    assert c.a.km_from_m == pytest.approx(196, abs=1)
    assert c.a.km_to_m == pytest.approx(804, abs=1)
    assert (c.b.km_from_m, c.b.km_to_m) == (0.0, 600.0)


def test_franja_entera_dentro_de_otra() -> None:
    """Sin bordes a menos de 5 m: el contacto sale del punto en polígono."""
    grande = horizontal("vp-a", 0, 1000, 50)
    dentro = horizontal("vp-b", 300, 700, 5)
    [c] = trail_contacts([grande, dentro])[0]
    assert (c.a.km_from_m, c.a.km_to_m) == (300.0, 700.0)
    assert (c.b.km_from_m, c.b.km_to_m) == (0.0, 400.0)


def two_bumps(second_x: float) -> list[ContactStrip]:
    """vp-b toca a vp-a en dos sitios (dos partes cuadradas) y su eje va paralelo a 30 m."""
    a = horizontal("vp-a", 0, 1000, 10)
    rings = (rect(495, 10, 505, 40), rect(second_x - 5, 10, second_x + 5, 40))
    return [a, strip("vp-b", rings, line(0, ((0, 30), (1000, 30))))]


def test_dos_contactos_a_150_m_salen_como_uno() -> None:
    [c] = trail_contacts(two_bumps(650))[0]
    assert point(c.a) == pytest.approx(575, abs=1)


def test_dos_contactos_a_250_m_salen_como_dos() -> None:
    first, second = trail_contacts(two_bumps(750))[0]
    assert point(first.a) == pytest.approx(500, abs=1)
    assert point(second.a) == pytest.approx(750, abs=1)


@pytest.mark.parametrize(("length", "interval"), [(199, False), (201, True)])
def test_intervalo_solo_por_encima_de_200_m(length: float, interval: bool) -> None:
    grande = horizontal("vp-a", 0, 1000, 50)
    dentro = horizontal("vp-b", 400, 400 + length, 5)
    [c] = trail_contacts([grande, dentro])[0]
    assert (c.a.km_from_m != c.a.km_to_m) is interval
    assert (c.b.km_from_m != c.b.km_to_m) is interval
    if not interval:
        assert point(c.a) == pytest.approx(400 + length / 2, abs=0.1)


def ramal_axis(route_id: str) -> PublishedRouteAxis:
    return PublishedRouteAxis(
        route_id,
        (
            line(0, ((0, 0), (1000, 0))),
            line(1, ((500, 0), (500, 300)), "ramal", parent=0, junction=500.0),
        ),
    )


def test_ramal_casi_tan_cerca_como_el_principal_cuenta_en_el_principal() -> None:
    axis = ramal_axis("vp-a")
    assert project_on_axis((503, 6), axis)[0] == 0  # ramal a 3 m, principal a 6 m
    number, distance, km = project_on_axis((503, 20), axis)  # ramal a 3 m, principal a 20 m
    assert number == 1
    assert distance == pytest.approx(3)
    assert km == pytest.approx(20)


def test_contacto_en_un_ramal_lejos_del_principal() -> None:
    a = strip("vp-a", (rect(0, -10, 1000, 10), rect(490, 10, 510, 300)), *ramal_axis("vp-a").lines)
    b = horizontal("vp-b", 0, 1000, 10, y=250)
    [c] = trail_contacts([a, b])[0]
    assert c.a.number == 1
    assert point(c.a) == pytest.approx(250, abs=1)  # el ramal empieza en el empalme


def test_contacto_sobre_una_parte_separada_sale_con_su_n() -> None:
    a = horizontal("vp-a", 0, 1000, 10)
    b = strip(
        "vp-b",
        (rect(2000, 490, 3000, 510), rect(490, -200, 510, 200)),
        line(0, ((2000, 500), (3000, 500))),
        line(1, ((500, -200), (500, 200)), "parte"),
    )
    [c] = trail_contacts([a, b])[0]
    assert c.b.number == 1
    assert point(c.b) == pytest.approx(200, abs=1)


def test_punto_a_mas_de_100_m_de_todo_eje_se_descarta_y_se_cuenta() -> None:
    a = horizontal("vp-a", 0, 1000, 10)
    b = strip("vp-b", (rect(490, -100, 510, 100),), line(0, ((700, -100), (700, 100))))
    contacts, summary = trail_contacts([a, b])
    assert contacts == ()
    assert summary.discarded_points > 0
    assert (summary.pairs_checked, summary.pairs_in_contact) == (1, 0)


def scene() -> list[ContactStrip]:
    return [
        horizontal("vp-a", 0, 1000, 10),
        vertical("vp-b", -500, 500, 10, 500),
        horizontal("vp-c", 1003, 2000, 10),
        horizontal("vp-d", 200, 800, 10, y=22),
        vertical("vp-e", -500, 500, 10, 1500),
    ]


def test_orden_de_entrada_e_intercambio_de_a_y_b_dan_lo_mismo() -> None:
    expected = trail_contacts(scene())
    shuffled = scene()
    random.Random(7).shuffle(shuffled)
    assert trail_contacts(shuffled) == expected
    assert trail_contacts(list(reversed(scene()))) == expected
    # Con los nombres cambiados de orden, cada contacto es el mismo con los lados al revés.
    rename = {"vp-a": "vp-z", "vp-b": "vp-y", "vp-c": "vp-x", "vp-d": "vp-w", "vp-e": "vp-v"}
    renamed = [
        ContactStrip(
            rename[s.route_id], s.strip, PublishedRouteAxis(rename[s.route_id], s.axis.lines)
        )
        for s in scene()
    ]
    back = {v: k for k, v in rename.items()}
    mirrored = {
        TrailContact(
            ContactSide(back[c.b.route_id], c.b.number, c.b.km_from_m, c.b.km_to_m),
            ContactSide(back[c.a.route_id], c.a.number, c.a.km_from_m, c.a.km_to_m),
        )
        for c in trail_contacts(renamed)[0]
    }
    assert mirrored == set(expected[0])
    contacts = expected[0]
    assert all(c.a.route_id < c.b.route_id for c in contacts)
    assert list(contacts) == sorted(
        contacts,
        key=lambda c: (c.a.route_id, c.b.route_id, c.a.number, c.a.km_from_m, c.b.number),
    )


def test_agrupado_por_barrido_igual_que_por_fuerza_bruta() -> None:
    tree_a = AxisTree(ramal_axis("vp-a"))
    tree_b = AxisTree(
        PublishedRouteAxis(
            "vp-b",
            (line(0, ((0, 0), (3000, 0))), line(1, ((0, 900), (1000, 900)), "parte")),
        )
    )
    rng = random.Random(1151)
    for _ in range(40):
        samples = [
            (
                rng.choice((0, 0, 1)),
                rng.uniform(0, 1000),
                rng.choice((0, 0, 1)),
                rng.uniform(0, 1000),
            )
            for _ in range(rng.randint(1, 60))
        ]
        lengths_a = {0: 1000.0, 1: 300.0}
        samples = [(na, min(ka, lengths_a[na]), nb, kb) for na, ka, nb, kb in samples]
        assert group_samples(samples, tree_a, tree_b) == group_samples_brute_force(
            samples, tree_a, tree_b
        )


def test_distancia_por_los_empalmes() -> None:
    tree = AxisTree(ramal_axis("vp-a"))
    assert tree.distance((1, 50.0), (0, 450.0)) == pytest.approx(100.0)
    assert tree.distance((1, 50.0), (0, 500.0)) == pytest.approx(50.0)
    assert tree.common([0, 1]) == 0
    assert tree.on_line((1, 50.0), 0) == 500.0
    partes = AxisTree(
        PublishedRouteAxis("vp-b", (line(0, ((0, 0), (10, 0))), line(1, ((0, 9), (9, 9)), "parte")))
    )
    assert partes.distance((0, 1.0), (1, 1.0)) == math.inf
    assert CONTACT_MERGE_M == 200.0


def test_contactos_juntos_en_ramales_cortos_del_empalme_salen_como_uno() -> None:
    """Dos ramales cortos que salen del mismo empalme y tocan la otra vía a pocos metros: un
    contacto, en la línea común (el principal), no uno por ramal."""
    b_axis = PublishedRouteAxis(
        "vp-b",
        (
            line(0, ((0, 60), (1000, 60))),
            line(1, ((500, 60), (480, 15)), "ramal", parent=0, junction=500.0),
            line(2, ((500, 60), (520, 15)), "ramal", parent=0, junction=500.0),
        ),
    )
    b = ContactStrip(
        "vp-b", Geometry(rings=(rect(0, 50, 1000, 70), rect(470, 10, 530, 50)), srid=25830), b_axis
    )
    [c] = trail_contacts([horizontal("vp-a", 0, 1000, 10), b])[0]
    assert c.b.number == 0
    assert point(c.b) == pytest.approx(500, abs=1)


def test_muestreo_sin_cerrar_dos_veces() -> None:
    samples = sample_boundary(Geometry(rings=(rect(0, 0, 4, 2),), srid=25830))
    assert len(samples) == len(set(samples)) == 6  # 4 vértices y 1 punto en cada lado de 4 m


def test_via_repetida_o_sin_eje() -> None:
    with pytest.raises(TrailContactError):
        trail_contacts([horizontal("vp-a", 0, 10, 1), horizontal("vp-a", 0, 10, 1)])
    with pytest.raises(TrailContactError):
        trail_contacts(
            [
                ContactStrip(
                    "vp-a", Geometry((rect(0, 0, 1, 1),), 25830), PublishedRouteAxis("vp-a", ())
                )
            ]
        )


def test_coste_acotado_con_franjas_largas() -> None:
    """Rejilla y bandas: 40 franjas de 10 km en rejilla, muy por debajo de lo que tarda el
    ámbito (CA10 se mide en la PR)."""
    strips = [horizontal(f"vp-h{i:02}", 0, 10_000, 10, y=i * 500.0) for i in range(20)]
    strips += [vertical(f"vp-v{i:02}", -100, 10_000, 10, x=i * 500.0 + 250) for i in range(20)]
    start = time.perf_counter()
    contacts, summary = trail_contacts(strips)
    assert summary.pairs_in_contact == 20 * 20
    assert len(contacts) == 400
    assert time.perf_counter() - start < 30


def test_km_del_final_no_pasa_de_la_longitud() -> None:
    """Longitud a 0,01 m: el km del final se redondea hacia abajo si no, pasaría del eje."""
    a = strip("vp-a", (rect(0, -10, 1000.16, 10),), line(0, ((0, 0), (1000.16, 0))))
    [c] = trail_contacts([a, horizontal("vp-b", 700, 2000, 10)])[0]
    assert c.a.km_to_m == 1000.1
