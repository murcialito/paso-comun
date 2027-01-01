"""Historia #1151: Recorre, cruces con otras vías pecuarias (épica #1136, ADR 0185).

El cálculo se prueba con rectángulos sintéticos en EPSG:25830 (`tests/domain/test_trail_contacts.py`
y aquí); el visor, en `tests/site/visor.test.mjs` («H1151 CAn»). Sobre lo publicado
(`site/datos/ejes.json`) solo se comprueban invariantes."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers import axis_sink as sink
from parcel_intel.domain.geometry import Geometry, Ring
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_axis import PublishedAxisLine, PublishedRouteAxis
from parcel_intel.domain.trail_contacts import (
    CONTACT_MAX_AXIS_DISTANCE_M,
    CONTACT_TOLERANCE_M,
    ContactSide,
    ContactStrip,
    TrailContact,
    project_on_axis,
    trail_contacts,
)
from tests.site.ejes import (
    assert_published_axes,
    assert_published_contacts,
    load,
    not_electable_contact_routes,
)
from tests.site.encaje import buscar_chrome, medir_recorre
from tests.site.nodo import _node_json, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
CAPTURAS = RAIZ / "docs" / "diseno" / "capturas" / "recorre-1151"


def _rect(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def _line(
    n: int,
    points: tuple[tuple[float, float], ...],
    kind: str = "principal",
    parent: int | None = None,
    junction: float | None = None,
) -> PublishedAxisLine:
    km = [0.0]
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        km.append(km[-1] + ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5)
    return PublishedAxisLine(n, kind, parent, junction, km[-1], points, tuple(km), ())  # type: ignore[arg-type]


def _strip(route_id: str, rings: tuple[Ring, ...], *lines: PublishedAxisLine) -> ContactStrip:
    return ContactStrip(route_id, Geometry(rings, 25830), PublishedRouteAxis(route_id, lines))


def _h(route_id: str, x0: float, x1: float, half: float, y: float = 0.0) -> ContactStrip:
    return _strip(route_id, (_rect(x0, y - half, x1, y + half),), _line(0, ((x0, y), (x1, y))))


def _v(route_id: str, y0: float, y1: float, half: float, x: float) -> ContactStrip:
    return _strip(route_id, (_rect(x - half, y0, x + half, y1),), _line(0, ((x, y0), (x, y1))))


def _one(strips: list[ContactStrip]) -> TrailContact:
    [contact] = trail_contacts(strips)[0]
    return contact


def _km(side: ContactSide) -> float:
    assert side.km_from_m == side.km_to_m
    return side.km_from_m


def test_ca1_contacto_entre_franjas_a_5_m_o_menos(tmp_path: Path) -> None:
    """CA1. Dadas dos vías pecuarias publicadas con eje (no anejo) cuyas franjas completas de la
    IDEM se solapan o quedan a 5 m o menos (EPSG:25830), cuando se publica, entonces `ejes.json`
    recoge el contacto una sola vez con sus dos lados, cada uno con su vía, el `n` de su eje
    (principal, ramal o parte) y su km sobre ese eje; el visor sitúa el punto en ese km de su
    propio eje (no se publica otra geometría). A más de 5 m no hay contacto. Cubre cruce en X,
    empalme en T, unión por los extremos y vías que van juntas (también una franja entera dentro
    de la otra)."""
    assert CONTACT_TOLERANCE_M == 5.0
    x = _one([_h("vp-a", 0, 1000, 10), _v("vp-b", -500, 500, 10, 500)])
    assert (x.a.route_id, x.b.route_id) == ("vp-a", "vp-b")
    assert _km(x.a) == pytest.approx(500, abs=0.5)
    assert _km(x.b) == pytest.approx(500, abs=0.5)
    t = _one([_h("vp-a", 0, 1000, 37.5), _v("vp-b", 37.5, 1037.5, 10, 500)])  # 75 m y 20 m
    assert _km(t.a) == pytest.approx(500, abs=0.5) and _km(t.b) <= 5
    ends = _one([_h("vp-a", 0, 1000, 10), _h("vp-b", 1004.9, 2000, 10)])
    assert _km(ends.a) == pytest.approx(1000, abs=3) and _km(ends.b) == pytest.approx(0, abs=3)
    assert trail_contacts([_h("vp-a", 0, 1000, 10), _h("vp-b", 1005.1, 2000, 10)])[0] == ()
    together = _one([_h("vp-a", 0, 1000, 10), _h("vp-b", 200, 800, 10, y=22)])
    assert together.b.km_from_m == 0.0 and together.b.km_to_m == 600.0
    inside = _one([_h("vp-a", 0, 1000, 50), _h("vp-b", 300, 700, 5)])
    assert (inside.a.km_from_m, inside.a.km_to_m) == (300.0, 700.0)
    # En el fichero: una entrada con sus dos lados, sin geometría propia.
    assert sink.CONTACT_KEYS == {"a", "b"} and sink.CONTACT_SIDE_KEYS == {"via", "n", "km"}
    # El visor lo sitúa con su km sobre el eje propio.
    assert_node_tests_pass("^H1151 CA5:", tmp_path)


def _two_bumps(second_x: float) -> list[ContactStrip]:
    a = _h("vp-a", 0, 1000, 10)
    rings = (_rect(495, 10, 505, 40), _rect(second_x - 5, 10, second_x + 5, 40))
    return [a, _strip("vp-b", rings, _line(0, ((0, 30), (1000, 30))))]


def test_ca2_contactos_separados_e_intervalos() -> None:
    """CA2. Dadas dos vías que se tocan en varios sitios, entonces los contactos separados por más
    de 200 m de eje (en cualquiera de los dos ejes) salen como entradas distintas; los más
    próximos, como una. Un contacto que ocupa más de 200 m de un eje sale en ese lado como
    intervalo («del km a al km b»); si no, como un km."""
    assert len(trail_contacts(_two_bumps(650))[0]) == 1
    assert len(trail_contacts(_two_bumps(750))[0]) == 2
    short = _one([_h("vp-a", 0, 1000, 50), _h("vp-b", 400, 599, 5)])
    assert short.a.km_from_m == short.a.km_to_m == 499.5
    long = _one([_h("vp-a", 0, 1000, 50), _h("vp-b", 400, 601, 5)])
    assert (long.a.km_from_m, long.a.km_to_m) == (400.0, 601.0)


def _scene() -> list[ContactStrip]:
    return [
        _h("vp-a", 0, 1000, 10),
        _v("vp-b", -500, 500, 10, 500),
        _h("vp-c", 1003, 2000, 10),
        _h("vp-d", 200, 800, 10, y=22),
    ]


def test_ca3_determinista_con_lista_blanca_y_coherente() -> None:
    """CA3. El resultado es determinista (igual con las vías en otro orden y con A y B
    intercambiadas), va ordenado, con lista blanca de claves, sin fecha de generación y dentro
    del tope `AXES_MAX_BYTES`; la procedencia de `ejes.json` anota método, tolerancias y
    recuentos. Las `features` de `ejes.json` y `vias.json` no cambian ni un byte; un test de
    coherencia (`tests/site/ejes.py`) exige que cada lado apunte a una vía publicada y a un eje
    que existe, que las dos vías sean distintas y estén en orden, que no haya contactos
    repetidos, que ninguna vía sea anejo ni sin eje y que los km caigan dentro de la longitud de
    su eje."""
    expected = trail_contacts(_scene())
    shuffled = _scene()
    random.Random(1151).shuffle(shuffled)
    assert trail_contacts(shuffled) == expected
    swapped = [
        ContactStrip(
            {"vp-a": "vp-z", "vp-b": "vp-y"}.get(s.route_id, s.route_id),
            s.strip,
            PublishedRouteAxis(
                {"vp-a": "vp-z", "vp-b": "vp-y"}.get(s.route_id, s.route_id), s.axis.lines
            ),
        )
        for s in _scene()[:2]
    ]
    [ab] = trail_contacts(_scene()[:2])[0]
    [ba] = trail_contacts(swapped)[0]
    assert (ba.a.km_from_m, ba.b.km_from_m) == (ab.b.km_from_m, ab.a.km_from_m)
    # Sobre lo publicado: claves, coherencia, tope, sin fecha y procedencia.
    _, ejes = load()
    assert set(ejes) == sink.ROOT_KEYS
    assert_published_axes()
    count = assert_published_contacts()
    text = (SITE / "datos" / "ejes.json").read_text(encoding="utf-8")
    assert len(text.encode("utf-8")) <= sink.AXES_MAX_BYTES
    assert "generad" not in text
    sidecar = json.loads((SITE / "datos" / "ejes.json.procedencia.json").read_text("utf-8"))
    block = sidecar["contactos"]
    assert set(block) == sink.CONTACT_SIDECAR_KEYS
    assert block["metodo"] == "contacto_franjas@1"
    assert block["contactos"] == count
    assert block["parejas_en_contacto"] <= block["parejas_comprobadas"]
    assert (
        len({(c["a"]["via"], c["b"]["via"]) for c in ejes["contactos"]})
        == block["parejas_en_contacto"]
    )


def test_ca4_lista_en_recorre(tmp_path: Path) -> None:
    """CA4. Dada una vía elegida en Recorre con contactos, entonces se ve, con o sin
    geolocalización, una lista «Se cruza o se junta con» ordenada por km, con el nombre de la
    otra vía y «km aproximado x» (los de ramales y partes lo dicen). Sin contactos, lo dice en
    una línea. Sin eje, o si `ejes.json` falla o no trae `contactos`, no sale el bloque y
    Recorre funciona como hoy."""
    assert_node_tests_pass("^H1151 CA4:", tmp_path, minimum=3)
    # Invariante sobre lo publicado: el visor entiende todos los contactos.
    datos = _node_json(
        tmp_path,
        'import { readFileSync } from "node:fs";'
        'import { validarEjes, validarContactos } from "./eje.js";'
        "const json = JSON.parse(readFileSync(0, 'utf8'));"
        "const porVia = validarContactos(json, validarEjes(json));"
        "const n = [...porVia.values()].reduce((a, l) => a + l.length, 0);"
        "console.log(JSON.stringify({ n, total: json.contactos.length }));",
        (SITE / "datos" / "ejes.json").read_text(encoding="utf-8"),
    )
    assert isinstance(datos, dict)
    assert datos["n"] == 2 * datos["total"]


def test_ca5_centrar_y_elegir_sin_dibujar(tmp_path: Path) -> None:
    """CA5. Dada una entrada de la lista, se puede centrar el mapa en ese punto (marca puntual,
    como los extremos) y elegir la otra vía por el flujo de elección existente. No se dibuja el
    eje ni ningún enlace o tramo entre vías."""
    assert_node_tests_pass("^H1151 CA5:", tmp_path, minimum=2)
    # Sobre lo publicado: las vías de los contactos que no se pueden elegir (el visor no les pone
    # «Elegir») son las que solo tienen astillas en el ámbito; ninguna por otra causa.
    assert not_electable_contact_routes() <= {
        via["id"] for via in load()[0]["vias"] if via["longitud_eje_m"] is not None
    }
    mapa = (SITE / "mapa.js").read_text(encoding="utf-8")
    assert re.search(r"contacto|ejes\.json", mapa) is None


def test_ca6_fuera_de_la_zona_analizada(tmp_path: Path) -> None:
    """CA6. Dado un contacto cuyo km (el central, en un intervalo) cae fuera de la zona analizada
    (`fuera_ambito_km_m` de ese eje en `vias.json`), entonces la entrada se muestra y lo dice."""
    assert_node_tests_pass("^H1151 CA6:", tmp_path)


def _textos(tmp_path: Path) -> tuple[dict[str, str], dict[str, str]]:
    textos = _node_json(
        tmp_path,
        "import { RECORRE_CONTACTOS_TEXTOS as t, RECORRE_CONTACTOS_TEXTOS_VALIDACION as m }"
        ' from "./config.js";console.log(JSON.stringify([t, m]));',
    )
    assert isinstance(textos, list)
    return textos[0], textos[1]


def test_ca7_texto_con_marca_y_sin_vocabulario_excluido(tmp_path: Path) -> None:
    """CA7. La lista va acompañada de un texto con marca de validación (huella) que dice que sale
    de las franjas de la cartografía informativa, que tocarse en el mapa no dice que en el
    terreno se pueda ir de una a otra y que solo salen vías pecuarias de este mapa (puede haber
    otras, y otros caminos). Sin «enlace seguro», «paso», «puedes seguir» ni vocabulario excluido
    en #1136."""
    assert_node_tests_pass("^H1151 CA7:", tmp_path)
    textos, marca = _textos(tmp_path)
    canonico = json.dumps(textos, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert marca["sha256"] == hashlib.sha256(canonico.encode("utf-8")).hexdigest()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", marca["fecha"]) and "#1151" in marca["comentario"]
    aviso = textos["aviso"]
    assert "cartografía informativa" in aviso
    assert "no dice que en el terreno se pueda ir de una a otra" in aviso
    assert "Solo salen vías pecuarias de este mapa" in aviso and "otros caminos" in aviso
    excluidas = r"enlace seguro|\bpaso\b|puedes seguir|indicio|corte|cerrad|denuncia|sospecha"
    for texto in textos.values():
        assert not banned_words_in(texto), texto
        assert re.search(excluidas, texto.lower()) is None, texto
        assert re.search(r"puede[ns]? pasar|finca|propietari|parcela", texto.lower()) is None


def test_ca8_comprobado_en_navegador(tmp_path: Path) -> None:
    """CA8. Comprobado en navegador (escritorio y móvil) con una vía con varios contactos: la
    lista no tapa el km ni los extremos y es usable con teclado."""
    assert_node_tests_pass("^H1151 CA8:", tmp_path)
    for nombre in ("escritorio-contactos", "movil-375-contactos", "movil-375-siguiendo"):
        assert (CAPTURAS / f"{nombre}.png").stat().st_size < 400_000
    # El aviso de respeto de Recorre sigue a la vista.
    html = (SITE / "index.html").read_text(encoding="utf-8")
    control = re.search(r"<button[^>]*recorrer-aviso-control[^>]*>", html)
    assert control is not None and " hidden" not in control.group(0)


@pytest.mark.parametrize("seguir", [False, True], ids=["sin-seguir", "siguiendo"])
@pytest.mark.parametrize("pantalla", [(375, 667), (375, 812), (360, 640)], ids=str)
def test_ca8_encaje_movil(tmp_path: Path, pantalla: tuple[int, int], seguir: bool) -> None:
    """CA8 (encaje, segunda revisión de la PR #1158). En un móvil de 375×667, 375×812 o 360×640,
    siguiendo y sin seguir, la atribución de la cartografía («IGN · Comunidad de Madrid /
    Fuentes», CC BY 4.0) se ve sin que la tapen los botones de Recorre, la tarjeta de km ni el
    dock; «Aviso de respeto» se ve y el título de la lista de contactos cabe en la tarjeta."""
    chrome = buscar_chrome()
    if chrome is None:
        assert not os.environ.get("CI"), "en CI hace falta Chrome para medir el encaje"
        pytest.skip("sin Chrome: define CHROME para medir el encaje")
    ancho, alto = pantalla
    consulta = "municipio=28091&modo=recorre&via=vp-2809101"
    medida = medir_recorre(chrome, consulta, tmp_path / "perfil", ancho, alto, seguir)
    assert (medida["ancho"], medida["alto"], medida["siguiendo"]) == (ancho, alto, seguir), medida
    assert medida["atribucion"] and not medida["atribucion_tapada"], f"atribución tapada: {medida}"
    assert medida["respeto"] and medida["titulo"], medida


def test_ca9_ramal_parte_y_descarte() -> None:
    """CA9 (caso no trivial). Dado un punto de contacto más cerca de un ramal que del principal,
    pero a menos de 5 m más que este, entonces cuenta en el principal (misma preferencia que
    `situarEnEje`); dado un contacto sobre una parte separada, sale con el `n` de la parte; dado
    un punto de contacto a más de 100 m de cualquier eje de su vía, se descarta y se cuenta en
    la procedencia."""
    axis = PublishedRouteAxis(
        "vp-a",
        (
            _line(0, ((0, 0), (1000, 0))),
            _line(1, ((500, 0), (500, 300)), "ramal", parent=0, junction=500.0),
        ),
    )
    assert project_on_axis((503, 6), axis)[0] == 0  # ramal a 3 m, principal a 6 m
    assert project_on_axis((503, 20), axis)[0] == 1
    parte = _strip(
        "vp-b",
        (_rect(2000, 490, 3000, 510), _rect(490, -200, 510, 200)),
        _line(0, ((2000, 500), (3000, 500))),
        _line(1, ((500, -200), (500, 200)), "parte"),
    )
    assert _one([_h("vp-a", 0, 1000, 10), parte]).b.number == 1
    assert CONTACT_MAX_AXIS_DISTANCE_M == 100.0
    far = _strip("vp-b", (_rect(490, -100, 510, 100),), _line(0, ((700, -100), (700, 100))))
    contacts, summary = trail_contacts([_h("vp-a", 0, 1000, 10), far])
    assert contacts == () and summary.discarded_points > 0
    sidecar = json.loads((SITE / "datos" / "ejes.json.procedencia.json").read_text("utf-8"))
    assert isinstance(sidecar["contactos"]["puntos_descartados"], int)


def test_ca10_sin_geos_y_rapido() -> None:
    """CA10. El cálculo de los contactos de todo el ámbito no depende de GEOS y tarda menos de
    60 s en el equipo del fundador; se anota el tiempo medido en la PR."""
    source = (RAIZ / "src" / "parcel_intel" / "domain" / "trail_contacts.py").read_text("utf-8")
    assert re.search(r"^\s*(import|from)\s+(shapely|pyproj|geos)", source, re.M) is None
    strips = [_h(f"vp-h{i:02}", 0, 20_000, 30, y=i * 600.0) for i in range(25)]
    strips += [_v(f"vp-v{i:02}", -100, 15_000, 10, x=i * 800.0 + 300) for i in range(25)]
    start = time.perf_counter()
    _, summary = trail_contacts(strips)
    assert summary.pairs_in_contact == 25 * 25
    assert time.perf_counter() - start < 60
