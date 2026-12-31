"""Sink de `vias.json` (historia #404; #469 anchura legal; #522 divulgación del tipo). Datos
sintéticos etiquetados; la cita del art. 4 es la del catálogo normativo real."""

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.route_sink import (
    COLLECTION_KEYS,
    LEGAL_STATUS_SIDECAR_KEYS,
    PIECE_KEYS,
    ROUTE_KEYS,
    JsonLivestockTrailRouteSink,
    routes_to_texts,
)
from parcel_intel.domain.livestock_trail_route import RouteSet, build_routes
from parcel_intel.domain.published_legal_status import (
    LEGAL_STATUS_NO_DATA,
    LEGAL_STATUS_TEXT_VALIDATION,
    LEGAL_STATUS_USE_NOTICE,
    ROUTE_LEGAL_STATUS_METHOD,
    legal_status_notes,
    route_legal_statuses,
)
from parcel_intel.domain.published_legal_width import NO_LEGAL_WIDTH
from parcel_intel.domain.published_type_text import (
    TYPE_TEXT_VEREDA,
    PublishedTypeText,
    check_type_text_citation,
    published_type_text,
    type_text_citation,
)
from parcel_intel.domain.strip_axis import SecondaryAxisSummary
from tests.domain.test_livestock_trail_route import PROVENANCE, SLIVER, WIDE, layer, piece
from tests.fixtures.inventario.sintetico import normativa_real


def with_no_legal_status(routes: RouteSet) -> RouteSet:
    """Lo que hace el caso de uso sin `estado_juridico.json` (#523): toda vía con un elemento
    «Sin datos de estado jurídico»."""
    with_status = tuple(
        replace(
            r,
            legal_status=route_legal_statuses(
                r.route_id, r.trail_code, r.name, r.trail_type, r.idem_municipality_code, None
            ),
        )
        for r in routes.routes
    )
    return replace(
        routes,
        routes=with_status,
        legal_status_notes=legal_status_notes([r.legal_status or () for r in with_status]),
    )


def with_no_legal_width(routes: RouteSet) -> RouteSet:
    """Lo que hace el caso de uso sin dato curado (#469 y #523): toda vía «sin dato» de
    anchura y «Sin datos de estado jurídico»; y la divulgación del tipo con la cita del
    catálogo real (#522)."""
    catalog = normativa_real()
    source = check_type_text_citation(catalog)
    routes = with_no_legal_status(routes)
    return replace(
        routes,
        routes=tuple(
            replace(
                r,
                legal_width=NO_LEGAL_WIDTH,
                type_text=published_type_text(r.trail_type, source),
            )
            for r in routes.routes
        ),
        type_text_source=type_text_citation(catalog),
    )


def _routes(url: str = PROVENANCE.url) -> RouteSet:
    provenance = replace(PROVENANCE, url=url)
    return with_no_legal_width(
        build_routes(
            [
                layer("28013", piece("2805203,2", WIDE, share=0.123456, provenance=provenance)),
                layer("28052", piece("2805203,2", SLIVER, share=0.00001)),
                layer("28019"),
            ]
        )
    )


def test_escribe_los_dos_ficheros_compactos_y_deterministas(tmp_path: Path) -> None:
    sink = JsonLivestockTrailRouteSink(tmp_path)
    published = sink.publish(_routes())
    text = (tmp_path / "vias.json").read_text(encoding="utf-8")
    assert published.path == "vias.json"
    assert published.size_bytes == len(text.encode("utf-8"))
    document = json.loads(text)
    assert set(document) == COLLECTION_KEYS
    (via,) = document["vias"]
    assert set(via) == ROUTE_KEYS
    assert via["id"] == "vp-2805203-2"
    assert via["codigo_via"] == "2805203,2"
    assert via["municipios"] == ["28013"]
    assert via["longitud_idem_m"] == 1234.5
    assert via["parte_en_ambito"] == 0.1235
    assert [set(t) for t in via["trozos"]] == [PIECE_KEYS, PIECE_KEYS]
    assert [(t["municipio"], t["astilla"], t["parte_del_tramo"]) for t in via["trozos"]] == [
        ("28013", False, 0.1235),
        ("28052", True, 0.0),
    ]
    assert via["trozos"][0]["area_m2"] == 1000.0
    assert document["municipios_ambito"] == ["28013", "28019", "28052"]
    sidecar = json.loads((tmp_path / "vias.json.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["url"] == "https://idem.example/wfs"
    assert sidecar["procedencias"] == {
        "28013": {"url": PROVENANCE.url, "fecha_descarga": "2026-11-26"},
        "28052": {"url": PROVENANCE.url, "fecha_descarga": "2026-11-26"},
    }
    assert sorted(sidecar["procedencia_limites"]) == ["28013", "28019", "28052"]
    assert routes_to_texts(_routes()) == routes_to_texts(_routes())
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "vias.json",
        "vias.json.procedencia.json",
    ]


def test_varias_bases_de_url_fallan_sin_escribir(tmp_path: Path) -> None:
    sink = JsonLivestockTrailRouteSink(tmp_path)
    with pytest.raises(PublishedLayerError, match="más de un servicio"):
        sink.publish(_routes(url="https://otro.example/wfs?x=1"))
    assert list(tmp_path.iterdir()) == []


def test_sin_trozos_falla(tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError, match="ninguna vía"):
        JsonLivestockTrailRouteSink(tmp_path).publish(
            with_no_legal_width(build_routes([layer("28019")]))
        )


def test_palabra_prohibida_falla(tmp_path: Path) -> None:
    routes = with_no_legal_width(
        build_routes([layer("28013", piece("2801301", WIDE, name="Vereda del Titular"))])
    )
    # Desde #523 el nombre de la vía también va en `estado_juridico`, cuya barrera salta antes
    # que la comprobación global del texto: las dos impiden escribir.
    with pytest.raises(PublishedLayerError, match="no admitido|estado jurídico: .*vetada"):
        JsonLivestockTrailRouteSink(tmp_path).publish(routes)
    assert list(tmp_path.iterdir()) == []


# --- Estado jurídico (historia #523) -------------------------------------------------------


def test_estado_juridico_sin_datos_y_bloque_de_procedencia(tmp_path: Path) -> None:
    JsonLivestockTrailRouteSink(tmp_path).publish(_routes())
    (via,) = json.loads((tmp_path / "vias.json").read_text(encoding="utf-8"))["vias"]
    assert via["estado_juridico"] == [
        {
            "via": "Vereda Sintética",
            "estado": "sin_datos",
            "texto": LEGAL_STATUS_NO_DATA,
            "actos": [],
        }
    ]
    sidecar = json.loads((tmp_path / "vias.json.procedencia.json").read_text(encoding="utf-8"))
    block = sidecar["estado_juridico"]
    assert set(block) == LEGAL_STATUS_SIDECAR_KEYS
    assert block["metodo"] == ROUTE_LEGAL_STATUS_METHOD
    assert block["municipios_con_fichero"] == []
    assert block["disposiciones"] == []
    assert block["uso"] == LEGAL_STATUS_USE_NOTICE
    assert block["textos"]["huella"] == LEGAL_STATUS_TEXT_VALIDATION.text_hash


def test_estado_juridico_ausente_o_sin_notas_falla_sin_escribir(tmp_path: Path) -> None:
    routes = _routes()
    without = replace(routes, routes=tuple(replace(r, legal_status=None) for r in routes.routes))
    with pytest.raises(PublishedLayerError, match="vía vp-2805203-2: sin estado jurídico"):
        JsonLivestockTrailRouteSink(tmp_path).publish(without)
    with pytest.raises(PublishedLayerError, match="sin bloque de procedencia"):
        JsonLivestockTrailRouteSink(tmp_path).publish(replace(routes, legal_status_notes=None))
    assert list(tmp_path.iterdir()) == []


def test_fallo_al_colocar_no_deja_temporales_ni_toca_lo_anterior(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "vias.json").write_text("antes", encoding="utf-8")

    def failing_replace(src: str, dst: object) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError):
        JsonLivestockTrailRouteSink(tmp_path).publish(_routes())
    assert [p.name for p in tmp_path.iterdir()] == ["vias.json"]
    assert (tmp_path / "vias.json").read_text(encoding="utf-8") == "antes"


def test_divulgacion_del_tipo_en_la_via_y_en_la_procedencia(tmp_path: Path) -> None:
    JsonLivestockTrailRouteSink(tmp_path).publish(_routes())
    (via,) = json.loads((tmp_path / "vias.json").read_text(encoding="utf-8"))["vias"]
    assert via["divulgacion_tipo"] == {
        "tipo": "Vereda",
        "texto": TYPE_TEXT_VEREDA,
        "fuente": {
            "norma": "Ley 3/1995, de 23 de marzo, de Vías Pecuarias",
            "articulo": "Artículo 4. Tipos de vías pecuarias",
            "url": "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241#a4",
        },
    }
    sidecar = json.loads((tmp_path / "vias.json.procedencia.json").read_text(encoding="utf-8"))
    block = sidecar["divulgacion_tipo"]
    assert set(block) == {"metodo", "textos", "cita"}
    assert block["metodo"] == "divulgacion_tipo_via@1"
    assert block["cita"]["id"] == "ley-3-1995-art-04"


def _forged_type_text(text: str) -> PublishedTypeText:
    """Sintética: salta el `__post_init__` para probar la barrera propia del sink."""
    forged = object.__new__(PublishedTypeText)
    object.__setattr__(forged, "trail_type", None)
    object.__setattr__(forged, "text_class", "sin_dato")
    object.__setattr__(forged, "text", text)
    object.__setattr__(forged, "source", None)
    return forged


@pytest.mark.parametrize(
    ("change", "needle"),
    [
        ({"type_text": None}, "vía vp-2805203-2: sin divulgación del tipo"),
        (
            {"type_text": _forged_type_text("Tipo de vía: otro.")},
            "vía vp-2805203-2: divulgación del tipo: texto distinto del aprobado",
        ),
        (
            {"type_text": _forged_type_text("Tipo de vía: 28043A99109101.")},
            "vía vp-2805203-2: divulgación del tipo: texto con algo con forma de referencia",
        ),
        (
            {"type_text": _forged_type_text("Tipo de vía: del dueño.")},
            "vía vp-2805203-2: divulgación del tipo: texto con una palabra vetada",
        ),
    ],
)
def test_ultima_barrera_de_la_divulgacion_del_tipo(
    tmp_path: Path, change: dict[str, object], needle: str
) -> None:
    routes = _routes()
    routes = replace(routes, routes=tuple(replace(r, **change) for r in routes.routes))  # type: ignore[arg-type]
    with pytest.raises(PublishedLayerError) as info:
        JsonLivestockTrailRouteSink(tmp_path).publish(routes)
    assert needle in str(info.value)
    assert "28043A99109101" not in str(info.value)
    assert list(tmp_path.iterdir()) == []


def test_clase_que_no_es_la_del_tipo_de_la_via_falla(tmp_path: Path) -> None:
    """Sintética: un «sin dato» bien formado sobre una vía de tipo Vereda."""
    routes = _routes()
    no_data = published_type_text(None, check_type_text_citation(normativa_real()))
    routes = replace(routes, routes=tuple(replace(r, type_text=no_data) for r in routes.routes))
    with pytest.raises(PublishedLayerError, match="no corresponde al tipo de la vía"):
        JsonLivestockTrailRouteSink(tmp_path).publish(routes)
    assert list(tmp_path.iterdir()) == []


def test_sin_la_cita_del_catalogo_falla(tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError, match="sin la cita ley-3-1995-art-04"):
        JsonLivestockTrailRouteSink(tmp_path).publish(replace(_routes(), type_text_source=None))
    assert list(tmp_path.iterdir()) == []


def _with_axis(length: float | None, axes: tuple[SecondaryAxisSummary, ...] = ()) -> RouteSet:
    """#1148: la longitud del eje y los ejes secundarios van en la vía."""
    routes = _routes()
    [route] = routes.routes
    return replace(routes, routes=(replace(route, axis_length_m=length, secondary_axes=axes),))


def test_longitud_del_eje_por_via_o_null(tmp_path: Path) -> None:
    """Historia #865: `longitud_eje_m` sale de la vía (2 decimales, #1148); `None`, `null`.
    Nunca es `longitud_idem_m`."""
    sin_eje = json.loads(routes_to_texts(_routes())[0])["vias"][0]
    assert sin_eje["longitud_eje_m"] is None
    con_eje = json.loads(routes_to_texts(_with_axis(617.256))[0])["vias"][0]
    assert con_eje["longitud_eje_m"] == 617.26
    assert con_eje["longitud_idem_m"] == 1234.5
    JsonLivestockTrailRouteSink(tmp_path).publish(_with_axis(617.256))
    document = json.loads((tmp_path / "vias.json").read_text(encoding="utf-8"))
    assert document["vias"][0]["longitud_eje_m"] == 617.26
    sidecar = json.loads((tmp_path / "vias.json.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["longitud_eje"]["fichero"] == "ejes.json"
    assert "publicar-vias" in sidecar["longitud_eje"]["origen"]


@pytest.mark.parametrize("valor", [0.0, -3.0, float("nan"), float("inf"), True])
def test_longitud_del_eje_no_valida_falla(valor: float) -> None:
    with pytest.raises(PublishedLayerError, match="longitud del eje"):
        routes_to_texts(_with_axis(valor))


def _axes() -> tuple[SecondaryAxisSummary, ...]:
    """Datos sintéticos: un ramal del principal, una parte separada y un ramal del ramal 1."""
    return (
        SecondaryAxisSummary(1, "ramal", 0, 2100.456, 800.0),
        SecondaryAxisSummary(2, "parte", None, None, 400.0),
        SecondaryAxisSummary(3, "ramal", 1, 300.0, 150.123),
    )


def test_ejes_secundarios_solo_en_las_vias_que_los_tienen(tmp_path: Path) -> None:
    """Historia #906 (CA7): `ejes_secundarios` por número (2 decimales); `longitud_eje_m`
    sigue siendo la del principal; sin ellos, sin la clave."""
    sin = json.loads(routes_to_texts(_with_axis(7000.0))[0])
    assert "ejes_secundarios" not in sin["vias"][0]
    document = json.loads(routes_to_texts(_with_axis(7000.0, _axes()))[0])
    (via,) = document["vias"]
    assert via["longitud_eje_m"] == 7000.0
    assert via["ejes_secundarios"] == [
        {
            "n": 1,
            "tipo": "ramal",
            "sale_de": 0,
            "km_empalme_m": 2100.46,
            "longitud_eje_m": 800.0,
            "fuera_ambito_km_m": [],
        },
        {
            "n": 2,
            "tipo": "parte",
            "sale_de": None,
            "km_empalme_m": None,
            "longitud_eje_m": 400.0,
            "fuera_ambito_km_m": [],
        },
        {
            "n": 3,
            "tipo": "ramal",
            "sale_de": 1,
            "km_empalme_m": 300.0,
            "longitud_eje_m": 150.12,
            "fuera_ambito_km_m": [],
        },
    ]
    JsonLivestockTrailRouteSink(tmp_path).publish(_with_axis(7000.0, _axes()))
    escrito = json.loads((tmp_path / "vias.json").read_text(encoding="utf-8"))
    assert escrito["vias"][0]["ejes_secundarios"] == via["ejes_secundarios"]


@pytest.mark.parametrize(
    "ejes",
    [
        (SecondaryAxisSummary(2, "parte", None, None, 400.0),),  # no empieza en 1
        (SecondaryAxisSummary(1, "ramal", None, 5.0, 80.0),),  # ramal sin padre
        (SecondaryAxisSummary(1, "ramal", 0, None, 80.0),),  # ramal sin km de empalme
        (SecondaryAxisSummary(1, "ramal", 1, 5.0, 80.0),),  # el padre no es anterior
        (SecondaryAxisSummary(1, "ramal", 0, 9000.0, 80.0),),  # empalme fuera del eje padre
        (SecondaryAxisSummary(1, "parte", 0, None, 80.0),),  # una parte con padre
        (SecondaryAxisSummary(1, "ramal", 0, 5.0, float("nan")),),  # longitud no válida
        (SecondaryAxisSummary(1, "ramal", 0, 5.0, 0.0),),
    ],
)
def test_ejes_secundarios_no_validos_fallan(ejes: tuple[SecondaryAxisSummary, ...]) -> None:
    with pytest.raises(PublishedLayerError, match="ejes secundarios"):
        routes_to_texts(_with_axis(7000.0, ejes))


def test_ejes_secundarios_sin_eje_principal_fallan() -> None:
    with pytest.raises(PublishedLayerError, match="sin eje principal"):
        routes_to_texts(_with_axis(None, _axes()))


def test_km_fuera_de_la_zona_por_eje(tmp_path: Path) -> None:
    """#1156: `fuera_ambito_km_m` en la vía (eje principal) y en cada eje secundario, con
    intervalos crecientes dentro del eje; sin eje, lista vacía."""
    routes = _with_axis(7000.0, _axes())
    [route] = routes.routes
    fuera = ((0, ((0.0, 1200.5), (6000.0, 7000.0))), (2, ((100.0, 400.0),)))
    routes = replace(routes, routes=(replace(route, out_of_scope_km_m=fuera),))
    (via,) = json.loads(routes_to_texts(routes)[0])["vias"]
    assert via["fuera_ambito_km_m"] == [[0.0, 1200.5], [6000.0, 7000.0]]
    assert [e["fuera_ambito_km_m"] for e in via["ejes_secundarios"]] == [[], [[100.0, 400.0]], []]
    assert json.loads(routes_to_texts(_routes())[0])["vias"][0]["fuera_ambito_km_m"] == []


@pytest.mark.parametrize(
    "fuera",
    [
        ((0, ((500.0, 100.0),)),),  # al revés
        ((0, ((0.0, 9000.0),)),),  # más allá del eje
        ((0, ((0.0, 600.0), (500.0, 700.0))),),  # solapados
        ((0, ((float("nan"), 10.0),)),),
    ],
)
def test_km_fuera_de_la_zona_no_validos_fallan(
    fuera: tuple[tuple[int, tuple[tuple[float, float], ...]], ...],
) -> None:
    routes = _with_axis(7000.0)
    [route] = routes.routes
    routes = replace(routes, routes=(replace(route, out_of_scope_km_m=fuera),))
    with pytest.raises(PublishedLayerError, match="fuera de la zona"):
        routes_to_texts(routes)
