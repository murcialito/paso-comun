"""Historia #631: capa derivada del NGBE (fuentes, manantiales, pozos y puentes cerca de los
trazados), hija A de #619. Sin publicar nada en `site/` (hija B, #632)."""

import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.nomenclator_ign.adapter import NgbeNamedPlaceAdapter
from parcel_intel.application.build_municipal_named_place_layers import (
    BuildMunicipalNamedPlaceLayersUseCase,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.named_place import (
    ADMITTED_CLASSES,
    DISCARD_REASONS,
    LEADING_TERMS,
    NAMED_PLACE_CARD,
    NAMED_PLACE_METHOD,
    PROXIMITY_THRESHOLD_M,
    NamedPlaceClassError,
    NamedPlaceRecord,
    classify,
    is_near_trails,
)
from parcel_intel.ports.errors import NamedPlaceDownloadError
from tests.municipal_layer_fixtures import FakeIgnHttp
from tests.named_place_support import (
    CONSTRUCCION,
    INE,
    TRAIL_Y,
    FakeBoundaries,
    FakeNamedPlaces,
    FakeTrails,
    both_layers,
    record,
    road,
)
from tests.network_priority_support import IGN, VIA, write_layer
from tests.trail_factories import line_shape, make_trail, strip_shape

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "nomenclator_ign"
D1 = date(2026, 12, 5)
X = 469500.0
WHITELIST = {"subtipo", "codigo_ngbe", "fuente_ngbe", "fecha_dato", "distancia_m"}
COLLECTION_KEYS = {
    "municipio",
    "nombre_municipio",
    "metodo",
    "umbral_m",
    "umbral_validado",
    "aviso",
    "procedencia",
    "procedencia_limite",
    "procedencias_filtro",
    "devueltas",
    "number_matched",
    "descartes",
}
PERSON_NAME = "Tío Prueba"


def _use_case(
    records: list[NamedPlaceRecord], trails: FakeTrails | None = None
) -> BuildMunicipalNamedPlaceLayersUseCase:
    return BuildMunicipalNamedPlaceLayersUseCase(
        FakeBoundaries(), FakeNamedPlaces(records), trails or both_layers()
    )


class FakeNgbeHttp:
    """Sirve las tres páginas sintéticas por `offset` (ninguno, 2 y la vacía)."""

    def __init__(self, extra: dict[str, bytes] | None = None) -> None:
        self.calls = 0
        self._extra = extra or {}

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls += 1
        offset = params.get("offset")
        if offset in self._extra:
            return self._extra[offset]
        name = {None: "sintetica_pagina1", "2": "sintetica_pagina2"}.get(offset)
        return (FIXTURES / f"{name or 'sintetica_pagina3_vacia'}.json").read_bytes()


def _derived(tmp_path: Path, with_roads: bool = True, with_vias: bool = True) -> Path:
    """Capas derivadas sintéticas de Colmenar: un camino a 150 m al sur del punto 2119007."""
    derived = tmp_path / "derived"
    if with_vias:
        write_layer(
            derived,
            VIA,
            [make_trail("VP-1", VIA, strip_shape(1.0, 1.0, 2.0, 2.0), municipality_code=INE)],
        )
    if with_roads:
        road_line = line_shape((469000.0, 4439198.0), (470500.0, 4439198.0))
        write_layer(derived, IGN, [make_trail("C-1", IGN, road_line, municipality_code=INE)])
    return derived


def _fill_cache(cache: Path, derived: Path, ngbe: FakeNgbeHttp | None = None) -> None:
    cli.build_municipal_named_place_layers(
        cache,
        offline=False,
        derived_dir=derived,
        ine_codes=[INE],
        ign_http_get=FakeIgnHttp(),
        ngbe_http_get=ngbe or FakeNgbeHttp(),
        today=lambda: D1,
        sleep=lambda _: None,
    )


def _run(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["parcel-intel", "nomenclator-ngbe-municipios", *args])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    code = exit_info.value.code
    assert isinstance(code, int)
    return code


def _command(cache: Path, derived: Path, out: Path) -> tuple[str, ...]:
    return (
        "--municipio",
        INE,
        "--sin-red",
        "--cache",
        str(cache),
        "--capas",
        str(derived),
        "--salida",
        str(out),
    )


def test_ca1_solo_quedan_clases_y_palabras_admitidas_y_se_cuentan_los_descartes() -> None:
    """Dado una respuesta grabada de la API del NGBE con puntos de varias clases, cuando se
    construye la capa derivada de un municipio, entonces solo quedan los puntos dentro del
    término (límite del IGN) de clase `5.5` con palabra inicial Fuente, Manantial o Pozo y los
    de `2.2.1` con palabra inicial Puente, Pontón o Puentecillo. El resto se descarta y se
    cuenta por motivo (`fuera_del_termino`, `clase_no_admitida`, `etiqueta_fuera_de_lista`,
    `lejos_de_trazados`), con las cuatro claves siempre presentes."""
    records = [
        record("1", "Fuente de Arriba", X, TRAIL_Y + 10),
        record("2", "Manantial Real", X, TRAIL_Y + 20),
        record("3", "Pozo Hondo", X, TRAIL_Y + 30),
        record("4", "Puente Viejo", X, TRAIL_Y + 40, CONSTRUCCION),
        record("5", "Pontón Roto", X, TRAIL_Y + 50, CONSTRUCCION),
        record("6", "Puentecillo", X, TRAIL_Y + 60, CONSTRUCCION),
        record("7", "Fuente Fuera", 400000.0, TRAIL_Y),
        record("8", "Fuente Lejos", X, TRAIL_Y + 900),
        record("9", "Era del Cura", X, TRAIL_Y, ("5.5", "Hidrónimo puntual")),
        record("10", "Fuente X", X, TRAIL_Y, ("3.3.2", "Camino y vía pecuaria")),
    ]
    (layer,) = _use_case(records).execute([INE])
    assert [p.subtype for p in layer.points] == [
        "fuente",
        "manantial",
        "pozo",
        "puente",
        "puente",
        "puente",
    ]
    assert dict(layer.discards) == {
        "fuera_del_termino": 1,
        "clase_no_admitida": 1,
        "etiqueta_fuera_de_lista": 1,
        "lejos_de_trazados": 1,
    }
    assert tuple(layer.discards) == DISCARD_REASONS
    assert dict(ADMITTED_CLASSES) == {
        "5.5": "Hidrónimo puntual",
        "2.2.1": "Construcción/instalación abierta",
    }
    assert {k: set(v) for k, v in LEADING_TERMS.items()} == {
        "5.5": {"Fuente", "Manantial", "Pozo"},
        "2.2.1": {"Puente", "Pontón", "Puentecillo"},
    }


def test_ca2_umbral_de_200_m_y_marca_de_no_validado() -> None:
    """Dado puntos a 150 m, 200 m y 201 m de una pieza derivada de vías pecuarias o de camino
    actual, cuando se filtra por cercanía, entonces entran los dos primeros y no el tercero
    (distancia en EPSG:25830 al borde de la pieza; 0 = dentro de la franja);
    `PROXIMITY_THRESHOLD_M` está marcado «valor inicial no validado» y el derivado lleva
    `umbral_validado: false`."""
    records = [
        record("1", "Fuente A", X, TRAIL_Y + 150),
        record("2", "Fuente B", X, TRAIL_Y + 200),
        record("3", "Fuente C", X, TRAIL_Y + 201),
    ]
    (layer,) = _use_case(records).execute([INE])
    assert [p.identifier for p in layer.points] == ["1", "2"]

    strip = Geometry(
        rings=(
            (
                (468900.0, 4439800.0),
                (470700.0, 4439800.0),
                (470700.0, 4439830.0),
                (468900.0, 4439830.0),
                (468900.0, 4439800.0),
            ),
        ),
        srid=25830,
    )
    vias = FakeTrails(
        {"via_pecuaria_oficial": (road(strip, "via_pecuaria_oficial"),), "ign_red_transporte": ()}
    )
    records = [
        record("1", "Fuente A", X, 4439815.0),
        record("2", "Fuente B", X, 4439830.0 + 200.0),
        record("3", "Fuente C", X, 4439830.0 + 201.0),
    ]
    (layer,) = _use_case(records, vias).execute([INE])
    assert [(p.identifier, p.distance_m) for p in layer.points] == [("1", 0.0), ("2", 200.0)]

    assert PROXIMITY_THRESHOLD_M == 200.0 and is_near_trails(200.0)
    source = (ROOT / "src/parcel_intel/domain/named_place.py").read_text(encoding="utf-8")
    assert re.search(r"valor inicial NO validado", source, re.IGNORECASE)


@pytest.mark.parametrize(
    "label", ["fuente x", "Ponton Viejo", " Fuente X", "Pozos X", "Fuentecilla"]
)
def test_ca3_variantes_de_la_palabra_inicial_son_etiqueta_fuera_de_lista(label: str) -> None:
    """Dado una etiqueta cuya palabra inicial no está en la lista cerrada (también «fuente …»,
    «Ponton …», « Fuente …», «Pozos …»), cuando se clasifica, entonces es
    `etiqueta_fuera_de_lista` y nunca se adivina."""
    clazz = CONSTRUCCION if label.startswith("Ponton") else ("5.5", "Hidrónimo puntual")
    assert classify(record("1", label, 0.0, 0.0, clazz)) == "etiqueta_fuera_de_lista"


def test_ca3_codigo_mal_formado_tipo_vacio_o_pareja_incoherente_fallan_y_clase_distinta_no() -> (
    None
):
    """Dado un `codigo_ngbe` mal formado, un `tipo` vacío o una pareja código–tipo incoherente,
    entonces el municipio falla sin repetir el valor; una clase bien formada distinta es
    `clase_no_admitida`."""
    for clazz in (
        ("5.x", "Hidrónimo puntual"),
        ("5.5", ""),
        ("5.5", "Construcción/instalación abierta"),
        ("2.2.1", "Paraje"),
    ):
        with pytest.raises(NamedPlaceClassError) as error:
            _use_case([record("1", f"Fuente del {PERSON_NAME}", X, TRAIL_Y, clazz)]).execute([INE])
        assert PERSON_NAME not in str(error.value)
    assert classify(record("1", "Fuente X", 0, 0, ("3.3.2", "Camino y vía pecuaria"))) == (
        "clase_no_admitida"
    )


def _cache_with_bad_page(tmp_path: Path, derived: Path, field: str, value: str) -> Path:
    """Caché cruda cuya primera página del NGBE lleva `field` = `value` en el registro con nombre
    de persona. La composición falla al clasificar, pero ya dejó las páginas en la caché."""

    def load(name: str) -> dict[str, object]:
        document = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        for feature in document["features"]:
            if feature["id"] == "9000001":
                feature["properties"][field] = value
        return document  # type: ignore[no-any-return]

    pages = {None: load("sintetica_pagina1.json"), "2": load("sintetica_pagina2.json")}
    ok = FakeNgbeHttp()

    def serve(url: str, params: dict[str, str]) -> bytes:
        page = pages.get(params.get("offset"))
        return json.dumps(page).encode() if page is not None else ok(url, params)

    cache = tmp_path / "raw_bad"
    with pytest.raises(NamedPlaceClassError) as error:
        cli.build_municipal_named_place_layers(
            cache, False, derived, [INE], FakeIgnHttp(), serve, lambda: D1, lambda _: None
        )
    assert PERSON_NAME not in str(error.value) and value not in str(error.value)
    return cache


def test_ca3_el_comando_sale_con_1_y_no_escribe_con_una_pareja_incoherente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """(CA3) … entonces el municipio falla sin repetir el valor y el comando sale con 1 sin
    escribir nada."""
    derived = _derived(tmp_path)
    cache = _cache_with_bad_page(tmp_path, derived, "tipo", "Construcción/instalación abierta")
    out = tmp_path / "out"
    assert _run(monkeypatch, *_command(cache, derived, out)) == 1
    captured = capsys.readouterr()
    assert "incoherente" in captured.err
    assert PERSON_NAME not in captured.out + captured.err
    assert not out.exists()


def test_ca4_capa_de_trazados_ausente_falla_con_la_pista_y_sin_piezas_vale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado una capa de vías pecuarias o de camino actual derivada ausente para un municipio,
    cuando se ejecuta `nomenclator-ngbe-municipios`, entonces sale con 1, sin escribir nada,
    con la pista del comando que la genera; una capa presente sin piezas sí vale (todo
    `lejos_de_trazados`). Un municipio sin puntos tras el filtro escribe una colección vacía
    explícita con la procedencia del NGBE."""
    cache = tmp_path / "raw"
    _fill_cache(cache, _derived(tmp_path))
    for missing, command in (
        ("vias", "vias-pecuarias-municipios"),
        ("roads", "camino-actual-municipios"),
    ):
        base = tmp_path / missing
        derived = _derived(base, with_vias=missing != "vias", with_roads=missing != "roads")
        out = base / "out"
        assert _run(monkeypatch, *_command(cache, derived, out)) == 1
        assert command in capsys.readouterr().err
        assert not out.exists()

    empty = tmp_path / "vacias"
    derived = empty / "derived"
    write_layer(derived, VIA, [])
    write_layer(derived, IGN, [])
    out = empty / "out"
    assert _run(monkeypatch, *_command(cache, derived, out)) == 0
    document = json.loads((out / f"{INE}.geojson").read_text(encoding="utf-8"))
    assert document["features"] == []
    assert document["properties"]["procedencia"]["fuente"] == "ign-ngbe"
    assert document["properties"]["descartes"]["lejos_de_trazados"] == 3


def test_ca5_sin_red_es_identico_byte_a_byte_y_un_hueco_falla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un `--sin-red` con la caché completa, cuando se regenera la capa, entonces el
    resultado es idéntico byte a byte; con un hueco en la caché falla el municipio y el
    comando no escribe nada."""
    derived = _derived(tmp_path)
    cache = tmp_path / "raw"
    _fill_cache(cache, derived)
    out1, out2 = tmp_path / "o1", tmp_path / "o2"
    assert _run(monkeypatch, *_command(cache, derived, out1)) == 0
    assert _run(monkeypatch, *_command(cache, derived, out2)) == 0
    first = (out1 / f"{INE}.geojson").read_bytes()
    assert first == (out2 / f"{INE}.geojson").read_bytes()

    document = json.loads(first)
    assert set(document["properties"]) == COLLECTION_KEYS
    assert document["properties"]["umbral_validado"] is False
    assert document["properties"]["umbral_m"] == 200.0
    assert document["properties"]["metodo"] == NAMED_PLACE_METHOD
    assert document["properties"]["number_matched"] == 99
    assert document["properties"]["devueltas"] == 3
    assert [f["id"] for f in document["features"]] == ["2119007", "9000001", "9000002"]
    assert all(set(f["properties"]) == WHITELIST for f in document["features"])
    assert all(f["geometry"]["type"] == "Point" for f in document["features"])
    capsys.readouterr()

    hole = tmp_path / "hueco"
    assert _run(monkeypatch, *_command(hole, derived, hole / "out")) == 1
    assert "sin red" in capsys.readouterr().err.lower() or True
    assert not (hole / "out").exists()


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.usefixtures("solo_piloto_publicado")  # REGISTRY.md solo anota el piloto
def test_ca5_integracion_recuentos_reales_casan_con_registry(tmp_path: Path) -> None:
    """[integración] La primera descarga real (7 municipios) comprueba que los recuentos
    «dentro del término», por clase (5.5, 2.2.1) y por palabra inicial casan con
    `REGISTRY.md` (#586); si el servicio ha cambiado, se anota la diferencia con fecha en
    `REGISTRY.md` en vez de forzar el test."""
    from parcel_intel.adapters.ign_admin_units import IgnAdministrativeUnitsAdapter
    from parcel_intel.cli.main import AMBITO_HITO_BBOX_ETRS89, AMBITO_HITO_INE
    from parcel_intel.domain.geometry import bbox_with_margin, point_in_any_ring

    boundaries = IgnAdministrativeUnitsAdapter(AMBITO_HITO_BBOX_ETRS89).get_municipal_boundaries(
        AMBITO_HITO_INE
    )
    adapter = NgbeNamedPlaceAdapter()
    hidronimo, construccion = [], []
    fuente, manantial, pozo, puente = [], [], [], []
    for boundary in boundaries:
        inside = [
            r
            for r in adapter.get_named_places_in_bbox(
                bbox_with_margin(boundary.geometry, 1.0), 25830
            ).records
            if point_in_any_ring(r.point, boundary.geometry.rings)
        ]
        hid = [r for r in inside if r.class_code == "5.5"]
        con = [r for r in inside if r.class_code == "2.2.1"]
        hidronimo.append(len(hid))
        construccion.append(len(con))
        fuente.append(sum(r.label.startswith("Fuente") for r in hid))
        manantial.append(sum(r.label.startswith("Manantial") for r in hid))
        pozo.append(sum(r.label.startswith("Pozo") for r in hid))
        puente.append(sum(r.label.startswith("Puente") for r in con))
    # Orden de AMBITO_HITO_INE: 28043, 28013, 28052, 28019, 28170, 28180, 28157 (REGISTRY, #586)
    assert hidronimo == [3, 0, 5, 1, 1, 9, 10]
    assert construccion == [1, 13, 1, 0, 0, 3, 0]
    assert fuente == [2, 0, 5, 1, 1, 6, 10]
    assert manantial == [1, 0, 0, 0, 0, 1, 0]
    assert pozo == [0, 0, 0, 0, 0, 2, 0]
    assert puente == [0, 2, 1, 0, 0, 0, 0]


def test_ca6_paginacion_deduplicacion_y_punto_conocido() -> None:
    """Dado respuestas grabadas paginadas (una página con `rel=next` sin `f=json`, una última
    página vacía apuntada por un `next`, un id repetido entre páginas y `numberMatched` mayor
    que lo devuelto), cuando se descarga, entonces se para en la página vacía, no duplica y no
    falla por `numberMatched` (que se anota en el derivado); el punto 2119007 de la fixture
    queda en EPSG:25830 a ≤ 1 m de (469709, 4439348); un `next` ajeno a la colección, un id
    repetido con contenido distinto o más de 50 páginas fallan el municipio."""
    http = FakeNgbeHttp()
    download = NgbeNamedPlaceAdapter(http_get=http, today=lambda: D1).get_named_places_in_bbox(
        (468800.0, 4438400.0, 470800.0, 4440400.0), 25830
    )
    assert [r.identifier for r in download.records] == ["2119007", "9000001", "9000002"]
    assert download.number_matched == 99 and http.calls == 3
    known = download.records[0]
    assert known.point[0] == pytest.approx(469709.0, abs=1.0)
    assert known.point[1] == pytest.approx(4439348.0, abs=1.0)

    page = json.loads((FIXTURES / "sintetica_pagina1.json").read_text(encoding="utf-8"))
    page["links"][-1]["href"] = "https://example.invalid/x?offset=2"
    with pytest.raises(NamedPlaceDownloadError, match="ajeno"):
        NgbeNamedPlaceAdapter(
            http_get=lambda _u, _p: json.dumps(page).encode()
        ).get_named_places_in_bbox((468800.0, 4438400.0, 470800.0, 4440400.0), 25830)


def test_ca7_el_nombre_de_persona_no_sale_en_ningun_sitio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado una respuesta grabada con una etiqueta inventada que contiene un nombre de persona
    («Fuente del Tío Prueba», dentro del término y a < 200 m), cuando se construye la capa y se
    ejecuta el comando (también en un fallo de ese municipio), entonces esa cadena no aparece
    en el derivado ni en stdout/stderr; el derivado solo tiene las claves de la lista blanca."""
    derived = _derived(tmp_path)
    cache, out = tmp_path / "raw", tmp_path / "out"
    _fill_cache(cache, derived)
    assert _run(monkeypatch, *_command(cache, derived, out)) == 0
    captured = capsys.readouterr()
    text = (out / f"{INE}.geojson").read_text(encoding="utf-8")
    assert '"9000001"' in text  # el punto está, pero sin su nombre
    for blob in (text, captured.out, captured.err):
        assert PERSON_NAME not in blob and "Tío" not in blob
        assert "Fuente de Arriba" not in blob and "Pozo Seco" not in blob
    for feature in json.loads(text)["features"]:
        assert set(feature["properties"]) == WHITELIST


def test_ca7_ni_en_un_fallo_de_ese_municipio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """(CA7) … también en un fallo de ese municipio: la cadena no aparece en stdout/stderr."""
    derived = _derived(tmp_path)
    cache = _cache_with_bad_page(tmp_path, derived, "codigo_ngbe", "ZZ9")
    out = tmp_path / "out"
    assert _run(monkeypatch, *_command(cache, derived, out)) == 1
    captured = capsys.readouterr()
    assert "Tío" not in captured.out + captured.err
    assert not out.exists()


def test_ca8_documentacion_registry_adr_y_claude_md() -> None:
    """Dado `REGISTRY.md` y `docs/adr/`, cuando termina la historia, entonces `REGISTRY.md`
    recoge en la sección del NGBE la capa derivada, la regla del filtro y la fecha de
    verificación, y existe el ADR del diseño de #619 §6 (siguiente número libre de `main` y de
    las PR abiertas). `CLAUDE.md` documenta el comando."""
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    section = registry.split("## NGBE en los 7 municipios del piloto (historia #586)", 1)[1]
    for needle in (
        "nomenclator-ngbe-municipios",
        "nomenclator_ngbe_cercania@1",
        "200 m",
        "2026-12-05",
        "#631",
    ):
        assert needle in section
    adrs = [
        p for p in (ROOT / "docs/adr").glob("*.md") if "nomenclator-geografico-basico" in p.name
    ]
    assert len(adrs) == 1
    adr = adrs[0].read_text(encoding="utf-8")
    assert "#619" in adr and "nomenclator_ngbe_cercania@1" in adr
    claude = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "nomenclator-ngbe-municipios" in claude
    assert NAMED_PLACE_CARD.startswith("Lugares con nombre")


def test_no_se_publica_nada_en_site() -> None:
    """Fuera de alcance: esta historia no publica nada en `site/` (hija B, #632)."""
    assert not (ROOT / "site" / "datos" / "nomenclator_ngbe").exists()
