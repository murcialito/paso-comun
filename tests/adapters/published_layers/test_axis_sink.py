"""Sink de `ejes.json` (historia #1148, ADR 0184). Datos SINTÉTICOS."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers import axis_sink as sink
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain import published_axis as pa
from parcel_intel.domain.livestock_trail_route import RouteSet, build_routes
from parcel_intel.domain.published_axis import PublishedAxisLine, PublishedRouteAxis
from parcel_intel.domain.trail_contacts import ContactSide, ContactSummary, TrailContact
from tests.domain.test_livestock_trail_route import WIDE, layer, piece

X, Y = 460000.0, 4436000.0


def _line(number: int = 0, **changes: object) -> PublishedAxisLine:
    line = PublishedAxisLine(
        number=number,
        kind="principal" if number == 0 else "parte",
        parent=None,
        junction_km_m=None,
        length_m=1000.123,
        points=((X, Y), (X + 500.0, Y + 10.0), (X + 1000.0, Y)),
        km_m=(0.0, 500.2, 1000.1),
        gaps_km_m=((400.0, 450.0),) if number == 0 else (),
    )
    return replace(line, **changes)  # type: ignore[arg-type]


def _routes(*axes: PublishedRouteAxis) -> RouteSet:
    routes = build_routes(
        [layer("28043", piece("2804301", WIDE), piece("2804302", WIDE, trail_type="Abrevadero"))]
    )
    return replace(
        routes,
        axes=axes or (PublishedRouteAxis("vp-2804301", (_line(0), _line(1))),),
        axis_failures=(("vp-2804302", "anejo"),),
    )


def test_formato_y_lista_blanca(tmp_path: Path) -> None:
    published = sink.JsonLivestockTrailAxisSink(tmp_path).publish(_routes())
    assert (published.path, published.axes, published.lines) == ("ejes.json", 1, 2)
    text = (tmp_path / "ejes.json").read_text(encoding="utf-8")
    assert published.size_bytes == len(text.encode("utf-8"))
    document = json.loads(text)
    assert set(document) == sink.ROOT_KEYS
    assert document["formato"] == "ejes@1" and document["metodo"] == "eje_publicado@1"
    assert document["aviso"] == pa.PUBLISHED_AXIS_NOTICE
    principal, parte = document["features"]
    assert principal["geometry"]["type"] == "LineString"
    assert len(principal["geometry"]["coordinates"]) == 3
    lon, lat = principal["geometry"]["coordinates"][0]
    assert -4 < lon < -3 and 40 < lat < 41 and round(lon, 6) == lon
    assert principal["properties"] == {
        "via": "vp-2804301",
        "n": 0,
        "tipo": "principal",
        "sale_de": None,
        "km_empalme_m": None,
        "longitud_eje_m": 1000.12,
        "km": [0.0, 500.2, 1000.1],
        "huecos": [[400.0, 450.0]],
    }
    assert parte["properties"]["n"] == 1 and parte["properties"]["huecos"] == []
    sidecar = json.loads((tmp_path / "ejes.json.procedencia.json").read_text(encoding="utf-8"))
    assert set(sidecar) == sink.SIDECAR_KEYS
    assert sidecar["sin_eje"] == {
        "anejo": 1,
        "tipo_desconocido": 0,
        "bucle": 0,
        "sin_geometria": 0,
        "esqueleto_no_disponible": 0,
    }
    assert sidecar["licencia"] == "CC BY 4.0 Comunidad de Madrid"
    assert (sidecar["fuente"], sidecar["redistribucion"]) == ("idem", "publicable")
    assert sidecar["fecha_descarga"] == "2026-11-26"
    assert sidecar["procedencias"] == {
        "28043": {"url": "https://idem.example/wfs", "fecha_descarga": "2026-11-26"}
    }
    assert sidecar["metodo_eje"]["metodo"] == "eje_franja_voronoi@2"
    assert sidecar["textos"]["huella"] == pa.published_axis_text_hash()
    assert "generad" not in text and "generad" not in json.dumps(sidecar)


def test_determinista() -> None:
    assert sink.axes_to_texts(_routes()) == sink.axes_to_texts(_routes())


def test_por_encima_del_tope_no_escribe(tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError, match="tope"):
        sink.JsonLivestockTrailAxisSink(tmp_path, size_limit_bytes=100).publish(_routes())
    assert list(tmp_path.iterdir()) == []
    assert sink.AXES_MAX_BYTES == 300_000


@pytest.mark.parametrize(
    "line",
    [
        _line(km_m=(0.0, 500.0)),  # km y puntos no casan
        _line(km_m=(0.0, 600.0, 500.0)),  # km no creciente
        _line(km_m=(0.0, 500.0, 990.0)),  # no acaba en la longitud
        _line(km_m=(1.0, 500.0, 1000.1)),  # no empieza en 0
        _line(gaps_km_m=((900.0, 1200.0),)),  # hueco fuera de la línea
        _line(length_m=float("nan")),
    ],
)
def test_lineas_no_validas_fallan(line: PublishedAxisLine, tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError):
        sink.JsonLivestockTrailAxisSink(tmp_path).publish(
            _routes(PublishedRouteAxis("vp-2804301", (line,)))
        )
    assert list(tmp_path.iterdir()) == []


def test_sin_marca_del_aviso_no_escribe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pa, "PUBLISHED_AXIS_NOTICE", pa.PUBLISHED_AXIS_NOTICE + " Otro.")
    with pytest.raises(PublishedLayerError, match="aviso"):
        sink.JsonLivestockTrailAxisSink(tmp_path).publish(_routes())
    assert list(tmp_path.iterdir()) == []


def test_una_referencia_catastral_no_sale(tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError, match="referencia catastral"):
        sink.JsonLivestockTrailAxisSink(tmp_path).publish(
            _routes(PublishedRouteAxis("28043A01200034", (_line(0),)))
        )
    assert list(tmp_path.iterdir()) == []


def test_preparar_no_toca_lo_publicado_hasta_colocar(tmp_path: Path) -> None:
    """#1156: `prepare` deja temporales y no cambia `ejes.json`; `discard` los borra y `commit`
    los coloca."""
    (tmp_path / "ejes.json").write_text("antes", encoding="utf-8")
    staged = sink.JsonLivestockTrailAxisSink(tmp_path).prepare(_routes())
    assert (tmp_path / "ejes.json").read_text(encoding="utf-8") == "antes"
    assert len(list(tmp_path.glob("*.tmp"))) == 2
    staged.discard()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ejes.json"]
    assert (tmp_path / "ejes.json").read_text(encoding="utf-8") == "antes"
    published = sink.JsonLivestockTrailAxisSink(tmp_path).prepare(_routes()).commit()
    assert published.path == "ejes.json"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "ejes.json",
        "ejes.json.procedencia.json",
    ]
    assert json.loads((tmp_path / "ejes.json").read_text(encoding="utf-8"))


# --- contactos entre vías (historia #1151, ADR 0185) ----------------------------------------


def _with_contacts(*contacts: TrailContact) -> RouteSet:
    routes = _routes(
        PublishedRouteAxis("vp-2804301", (_line(0), _line(1))),
        PublishedRouteAxis("vp-2804303", (_line(0),)),
    )
    return replace(
        routes,
        contacts=contacts,
        contact_summary=ContactSummary(
            pairs_checked=3, pairs_in_contact=1, contacts=len(contacts), discarded_points=2
        ),
    )


def _contact(a_km: tuple[float, float], b_km: tuple[float, float], a_n: int = 0) -> TrailContact:
    return TrailContact(ContactSide("vp-2804301", a_n, *a_km), ContactSide("vp-2804303", 0, *b_km))


def test_sin_contactos_lista_vacia(tmp_path: Path) -> None:
    published = sink.JsonLivestockTrailAxisSink(tmp_path).publish(_routes())
    document = json.loads((tmp_path / "ejes.json").read_text(encoding="utf-8"))
    assert document["contactos"] == [] and published.contacts == 0
    sidecar = json.loads((tmp_path / "ejes.json.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["contactos"]["contactos"] == 0
    assert sidecar["contactos"]["parejas_comprobadas"] == 0


def test_contactos_ordenados_con_lista_blanca_y_procedencia(tmp_path: Path) -> None:
    routes = _with_contacts(
        _contact((900.0, 900.0), (5.0, 5.0)), _contact((10.0, 300.0), (0.0, 290.0), a_n=1)
    )
    published = sink.JsonLivestockTrailAxisSink(tmp_path).publish(routes)
    assert published.contacts == 2
    document = json.loads((tmp_path / "ejes.json").read_text(encoding="utf-8"))
    assert document["contactos"] == [
        {
            "a": {"via": "vp-2804301", "n": 0, "km": [900.0, 900.0]},
            "b": {"via": "vp-2804303", "n": 0, "km": [5.0, 5.0]},
        },
        {
            "a": {"via": "vp-2804301", "n": 1, "km": [10.0, 300.0]},
            "b": {"via": "vp-2804303", "n": 0, "km": [0.0, 290.0]},
        },
    ]
    for contact in document["contactos"]:
        assert set(contact) == sink.CONTACT_KEYS
        assert all(set(contact[s]) == sink.CONTACT_SIDE_KEYS for s in ("a", "b"))
    block = json.loads((tmp_path / "ejes.json.procedencia.json").read_text(encoding="utf-8"))[
        "contactos"
    ]
    assert set(block) == sink.CONTACT_SIDECAR_KEYS
    assert block["metodo"] == "contacto_franjas@1"
    assert (block["tolerancia_m"], block["muestreo_m"], block["agrupado_m"]) == (5.0, 2.0, 200.0)
    assert (block["distancia_eje_max_m"], block["preferencia_principal_m"]) == (100.0, 5.0)
    assert (block["parejas_comprobadas"], block["parejas_en_contacto"]) == (3, 1)
    assert (block["contactos"], block["puntos_descartados"]) == (2, 2)
    assert sink.axes_to_texts(routes) == sink.axes_to_texts(
        replace(routes, contacts=tuple(reversed(routes.contacts)))
    )


@pytest.mark.parametrize(
    "contact",
    [
        _contact((0.0, 0.0), (0.0, 0.0), a_n=7),  # eje que no existe
        _contact((0.0, 1000.2), (0.0, 0.0)),  # más allá de la longitud
        _contact((-0.1, 0.0), (0.0, 0.0)),
        _contact((20.0, 10.0), (0.0, 0.0)),  # desde > hasta
        TrailContact(
            ContactSide("vp-2804303", 0, 1.0, 1.0), ContactSide("vp-2804301", 0, 1.0, 1.0)
        ),
        TrailContact(
            ContactSide("vp-2804302", 0, 1.0, 1.0), ContactSide("vp-2804303", 0, 1.0, 1.0)
        ),
    ],
)
def test_contactos_no_validos_no_se_escriben(contact: TrailContact, tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError):
        sink.JsonLivestockTrailAxisSink(tmp_path).publish(_with_contacts(contact))
    assert not (tmp_path / "ejes.json").exists()


def test_contacto_repetido_no_se_escribe(tmp_path: Path) -> None:
    contact = _contact((1.0, 1.0), (2.0, 2.0))
    with pytest.raises(PublishedLayerError, match="repetido"):
        sink.JsonLivestockTrailAxisSink(tmp_path).publish(_with_contacts(contact, contact))


def test_el_tope_cuenta_los_contactos(tmp_path: Path) -> None:
    routes = _with_contacts(*(_contact((float(k), float(k)), (0.0, 0.0)) for k in range(200)))
    size = len(sink.axes_to_texts(routes)[0].encode("utf-8"))
    without = len(sink.axes_to_texts(_routes())[0].encode("utf-8"))
    with pytest.raises(PublishedLayerError, match="tope"):
        sink.JsonLivestockTrailAxisSink(tmp_path, size_limit_bytes=size - 1).publish(routes)
    assert size > without
