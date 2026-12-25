"""Historia #1028: descarga local de viales de OpenStreetMap por clase (hija H1 de #1019, ADR de
#1019 que amplía el ADR 0121). La pasada real contra Overpass es local y la lanza la sesión
principal con permiso del fundador: aquí, todo con respuestas grabadas y sin red."""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import requests

from parcel_intel.adapters.osm import client as osm_client
from parcel_intel.adapters.osm.parsing import OverpassResponseError, parse_roads
from parcel_intel.adapters.osm.query import bbox_4326, build_query, build_road_query
from parcel_intel.adapters.osm.roads import OverpassRoadAdapter
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.cli import main as cli
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES, OsmRoad
from parcel_intel.domain.provenance import Redistribution
from tests.municipal_layer_fixtures import FakeIgnHttp

pytestmark = pytest.mark.acceptance


@pytest.fixture(autouse=True)
def _fuera_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """El comando se niega a descargar con `CI` o `GITHUB_ACTIONS` definidas; CI las define.
    Los tests que comprueban esa negativa las vuelven a poner con `monkeypatch.setenv`."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "osm_viales"
D1 = date(2026, 12, 25)
INE = "28043"
URL = "https://overpass-api.de/api/interpreter"
STAMP = "2026-12-25T10:00:00Z"
COUNTS = (
    "motorway=1 trunk=2 primary=3 secondary=1 tertiary=2 unclassified=3 "
    "residential=1 service=2 track=3"
)
INVENTED = ["Zzz Nombre Inventado Uno", "Zzz Operador Inventado", "Zzz Dueno Inventado"]


def _fixture(road_class: str) -> bytes:
    return (FIXTURES / f"respuesta_{road_class}.json").read_bytes()


class FakeOverpass:
    """`http_get` inyectado: sirve la fixture de la clase pedida y anota las peticiones.
    `bodies` antepone respuestas (o excepciones) en orden; `override` fija la respuesta de una
    clase."""

    def __init__(
        self, bodies: list[Any] | None = None, override: dict[str, bytes] | None = None
    ) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []
        self._bodies = list(bodies or [])
        self._override = override or {}

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        if self._bodies:
            item = self._bodies.pop(0)
            if isinstance(item, Exception):
                raise item
            assert isinstance(item, bytes)
            return item
        match = re.search(r'"highway"[~=]"\^?\(?(\w+?)(?:\||\)|")', params["data"])
        assert match is not None
        road_class = match.group(1)
        return self._override.get(road_class, _fixture(road_class))


def _build(
    cache: Path,
    osm: FakeOverpass,
    sleeps: list[float],
    offline: bool = False,
    codes: list[str] | None = None,
) -> tuple[list[str], bool]:
    return cli.build_osm_road_download(
        cache,
        offline,
        codes or [INE],
        ign_http_get=FakeIgnHttp(),
        osm_http_get=osm,
        today=lambda: D1,
        sleep=sleeps.append,
        monotonic=lambda: 0.0,
    )


def _run(argv: list[str]) -> int:
    args = cli._build_parser().parse_args(["osm-viales-municipios", *argv])
    code: int = args.func(args)
    return code


def _colmenar_bbox(cache: Path) -> tuple[float, float, float, float]:
    from parcel_intel.adapters.ign_admin_units.adapter import IgnAdministrativeUnitsAdapter
    from parcel_intel.domain.geometry import bbox_with_margin

    adapter = IgnAdministrativeUnitsAdapter(
        cli.AMBITO_HITO_BBOX_ETRS89,
        fetcher=CachedRawFetcher(FakeIgnHttp(), cache, lambda: D1, sleep=lambda _: None),
        today=lambda: D1,
    )
    return bbox_with_margin(adapter.get_municipal_boundaries([INE])[0].geometry, 0.0)


def test_ca1_una_respuesta_por_clase_con_sidecar_procedencia_y_salida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. [integración] Dado un municipio del ámbito (cualquier tanda) y la caja de su límite
    ampliada 100 m, cuando se ejecuta `osm-viales-municipios` en local, entonces se cachea de
    forma inmutable en `data/raw/osm_viales/` una respuesta por clase (`motorway`, `trunk`,
    `primary`, `secondary`, `tertiary` con sus `_link`, `unclassified`, `residential`,
    `service`, `track`), con sidecar (URL canónica, fecha de descarga, sha256) y procedencia
    ODbL 1.0 `solo_uso_interno`; la salida es `<ine> <nombre>: motorway=N … track=N (base OSM
    <ts>)`. (La pasada real contra Overpass la lanza la sesión principal en local; aquí, con
    respuestas grabadas.)"""
    osm = FakeOverpass()
    sleeps: list[float] = []
    cache = tmp_path / "raw"
    lines, failed = _build(cache, osm, sleeps)
    assert not failed
    assert OSM_ROAD_CLASSES == (
        "motorway", "trunk", "primary", "secondary", "tertiary",
        "unclassified", "residential", "service", "track",
    )  # fmt: skip
    bbox = _colmenar_bbox(cache)
    assert [url for url, _ in osm.calls] == [URL] * 9
    assert [params["data"] for _, params in osm.calls] == [
        build_road_query(bbox, c) for c in OSM_ROAD_CLASSES
    ]
    assert all(params.keys() == {"data"} for _, params in osm.calls)
    assert len(sleeps) == 8 and all(wait >= 10.0 for wait in sleeps)
    sidecars = sorted((cache / "osm_viales").glob("*/*.json"))
    assert len(sidecars) == 9
    for sidecar in sidecars:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        assert meta["url"] == URL
        assert meta["retrieved_at"] == D1.isoformat()
        assert len(meta["sha256"]) == 64
    assert lines == [f"{INE} Colmenar de Oreja: {COUNTS} (base OSM {STAMP})"]
    # Sin sobrescribir: una segunda pasada sale de la caché y no pide nada.
    before = {p: p.read_bytes() for p in (cache / "osm_viales").glob("*/*")}
    again = FakeOverpass()
    _build(cache, again, [])
    assert again.calls == []
    assert {p: p.read_bytes() for p in (cache / "osm_viales").glob("*/*")} == before

    # Procedencia: ODbL 1.0, solo uso interno, con la fecha y la URL de la descarga.
    adapter = OverpassRoadAdapter(
        CachedRawFetcher(FakeOverpass(), cache / "osm_viales", lambda: D1, offline=True),
        lambda _: None,
    )
    download = adapter.get_roads_in_bbox(bbox, "tertiary")
    assert download.provenance.license == "ODbL 1.0"
    assert download.provenance.redistribution is Redistribution.INTERNAL_ONLY
    assert download.provenance.retrieved_at == D1
    assert download.data_timestamp == STAMP and len(download.roads) == 2

    # La línea sale por la CLI.
    original = cli.build_osm_road_download
    monkeypatch.setattr(
        cli,
        "build_osm_road_download",
        lambda cache, offline, codes: original(
            cache,
            offline,
            codes,
            ign_http_get=FakeIgnHttp(),
            osm_http_get=FakeOverpass(),
            today=lambda: D1,
            sleep=lambda _: None,
            monotonic=lambda: 0.0,
        ),
    )
    assert _run(["--municipio", INE, "--cache", str(tmp_path / "raw2")]) == 0
    assert capsys.readouterr().out.startswith(f"{INE} Colmenar de Oreja: motorway=1 trunk=2")


@pytest.mark.parametrize(
    "bad",
    [
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": [{"type": "way", "id": 1, '
        b'"geometry": [{"lat": 1.0, "lon": 2.0}, {"lat": 1.1, "lon": 2.1}], '
        b'"tags": {"name": "Zzz Nombre Inventado Uno"}}]}',
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": [], '
        b'"remark": "runtime error: Query timed out"}',
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": '
        b'[{"type": "node", "id": 1, "lat": 1.0, "lon": 2.0}]}',
        b'{"elements": []}',
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": '
        b'[{"type": "way", "id": 1, "geometry": [{"lat": 1.0, "lon": 2.0}]}]}',
        b"<html><body>runtime error</body></html>",
    ],
    ids=["tags", "remark", "node", "sin_timestamp", "via_corta", "no_json"],
)
def test_ca2_respuesta_no_valida_no_se_cachea_reintenta_y_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad: bytes
) -> None:
    """CA2. Dada una respuesta con `tags`, con `remark`, con un `node`, sin
    `osm3s.timestamp_osm_base`, con una vía de menos de 2 puntos o que no es JSON, cuando se
    valida, entonces no se cachea y cuenta como intento fallido; tras 3 intentos sale `FALLO
    <ine>: <clase>: <motivo>`, el comando acaba con 1 y las otras clases y municipios siguen.
    Nunca un cero."""
    osm = FakeOverpass(bodies=[bad, bad, bad])
    sleeps: list[float] = []
    cache = tmp_path / "raw"
    lines, failed = _build(cache, osm, sleeps)
    assert failed and lines == []  # nunca una línea con motorway=0
    assert len(osm.calls) == 3 + 8
    assert sleeps.count(60.0) == 2
    out = capsys.readouterr()
    assert f"FALLO {INE}: motorway: " in out.err and "tras 3 intentos" in out.err
    assert "motorway=0" not in out.out
    assert len(list((cache / "osm_viales").glob("*/*.json"))) == 8  # las otras 8 validaron
    assert not any(value in out.err for value in INVENTED)
    for path in cache.rglob("*"):
        if path.is_file():
            text = path.read_bytes().decode("utf-8", errors="replace")
            assert not any(value in text for value in INVENTED)


def test_ca2_estados_http_y_errores_de_red_y_codigo_de_salida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(CA2) `502`/`429`/`504` repetidos agotan los intentos, un `400` no se reintenta, un
    intento posterior válido recupera y el comando acaba con 1 si algo falla."""
    status = osm_client.OverpassHttpStatusError
    osm = FakeOverpass(bodies=[status(502), status(429), status(504)])
    lines, failed = _build(tmp_path / "a", osm, [])
    assert failed and lines == [] and len(osm.calls) == 3 + 8

    osm = FakeOverpass(bodies=[status(502), requests.ConnectionError("x")])
    lines, failed = _build(tmp_path / "b", osm, [])
    assert not failed and len(lines) == 1 and len(osm.calls) == 2 + 9

    osm = FakeOverpass(bodies=[status(400)])
    _, failed = _build(tmp_path / "c", osm, [])
    assert failed and len(osm.calls) == 1 + 8

    monkeypatch.setattr(cli, "build_osm_road_download", lambda *a, **k: ([], True))
    assert _run(["--municipio", INE, "--cache", str(tmp_path / "d")]) == 1


def test_ca3_en_ci_se_niega_y_sin_red_sin_cache_falla_por_clase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) y sin `--sin-red`, el comando
    sale con 1 y el mensaje fijo `la descarga de OSM es solo local; usa --sin-red` sin pedir
    nada. Con `--sin-red` y sin caché: `FALLO <ine>: <clase>: sin caché de viales de OSM;
    ejecuta osm-viales-municipios en local`."""
    called: list[object] = []
    original = cli.build_osm_road_download
    monkeypatch.setattr(cli, "build_osm_road_download", lambda *a, **k: called.append(a))
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv("CI", raising=False)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        monkeypatch.setenv(name, "")
        assert _run(["--municipio", INE, "--cache", str(tmp_path)]) == 1
        assert "la descarga de OSM es solo local; usa --sin-red" in capsys.readouterr().err
    assert called == []

    monkeypatch.setattr(cli, "build_osm_road_download", original)
    osm = FakeOverpass()
    _colmenar_bbox(tmp_path / "raw")  # deja el límite del IGN en la caché
    lines, failed = _build(tmp_path / "raw", osm, [], offline=True)
    assert failed and lines == [] and osm.calls == []
    err = capsys.readouterr().err
    for road_class in OSM_ROAD_CLASSES:
        assert (
            f"FALLO {INE}: {road_class}: sin caché de viales de OSM; "
            "ejecuta osm-viales-municipios en local" in err
        )


def test_ca4_barreras_intactas_y_cache_separada(tmp_path: Path) -> None:
    """CA4. La consulta de barreras (`build_query`) sale byte a byte igual que en `main` para
    los 7 límites del piloto, y la descarga de viales no lee ni escribe en `data/raw/osm/`."""
    pilot = {
        "28043": ((449341.61482322315, 4431623.856813069, 470701.7482376015, 4442905.023392788),
                  "40.03240,-3.59583,40.13688,-3.34222"),
        "28013": ((425172.10479054373, 4415271.891606754, 456193.9524819986, 4442416.443386027),
                  "39.88329,-3.87945,40.13184,-3.51116"),
        "28052": ((450483.2643447236, 4438905.484455425, 467199.7415247015, 4452068.124828265),
                  "40.09807,-3.58313,40.21930,-3.38364"),
        "28019": ((467822.37365793594, 4438690.06911732, 474729.49294687604, 4447561.199614294),
                  "40.09698,-3.37913,40.17896,-3.29529"),
        "28170": ((453174.18168090016, 4437297.510828527, 461566.46545723954, 4443409.475342063),
                  "40.08374,-3.55088,40.14105,-3.44963"),
        "28180": ((470175.1391980562, 4433517.89948871, 483162.45611997315, 4451631.093908208),
                  "40.05047,-3.35169,40.21583,-3.19622"),
        "28157": ((463993.92430815106, 4442659.263763404, 472725.6139578066, 4452140.9347686665),
                  "40.13258,-3.42436,40.22015,-3.31897"),
    }  # fmt: skip
    assert len(pilot) == 7
    for bbox, box in pilot.values():
        assert build_query(bbox, "gate") == (
            f"[out:json][timeout:120][bbox:{box}];"
            '(node["barrier"="gate"];way["barrier"="gate"];);out skel geom;'
        )
        assert build_query(bbox, "access_no") == (
            f"[out:json][timeout:120][bbox:{box}];"
            '(node["access"="no"];way["access"="no"];);out skel geom;'
        )
    cache = tmp_path / "raw"
    _build(cache, FakeOverpass(), [])
    assert not (cache / "osm").exists()
    assert (cache / "osm_viales").is_dir()
    # Con una caché de barreras previa: ni se lee ni se toca.
    barriers = cache / "osm"
    barriers.mkdir()
    (barriers / "marca.txt").write_text("intacta", encoding="utf-8")
    _build(cache, FakeOverpass(), [])
    assert sorted(p.name for p in barriers.iterdir()) == ["marca.txt"]
    assert (barriers / "marca.txt").read_text(encoding="utf-8") == "intacta"


def test_ca5_consulta_de_viales_fijada(tmp_path: Path) -> None:
    """CA5. Consulta de viales fijada en un test:
    `[out:json][timeout:180][bbox:S,W,N,E];(way["highway"~"^(tertiary|tertiary_link)$"];);out
    skel geom;` para las 5 primeras clases y `way["highway"="track"]` para las otras 4; misma
    caja que barreras para el mismo límite."""
    bbox = (449341.61482322315, 4431623.856813069, 470701.7482376015, 4442905.023392788)
    box = "40.03240,-3.59583,40.13688,-3.34222"
    head = f"[out:json][timeout:180][bbox:{box}];(way["
    tail = "];);out skel geom;"
    assert build_road_query(bbox, "tertiary") == (
        head + '"highway"~"^(tertiary|tertiary_link)$"' + tail
    )
    for road_class in OSM_ROAD_CLASSES[:5]:
        assert build_road_query(bbox, road_class) == (
            head + f'"highway"~"^({road_class}|{road_class}_link)$"' + tail
        )
    for road_class in OSM_ROAD_CLASSES[5:]:
        assert build_road_query(bbox, road_class) == head + f'"highway"="{road_class}"' + tail
    south, west, north, east = bbox_4326(bbox)
    assert f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}" in build_query(bbox, "gate")
    assert box in build_road_query(bbox, "track")
    # Sin etiquetas: la salida es `skel geom` y el parser solo devuelve clase y geometría.
    body = _fixture("track")
    roads = parse_roads(body, "track")
    assert all(isinstance(r, OsmRoad) and r.road_class == "track" for r in roads)
    assert all(len(r.points) >= 2 and 400000 < r.points[0][0] < 600000 for r in roads)
    with pytest.raises(OverpassResponseError):
        parse_roads(b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": [{"type": "node", '
                    b'"id": 1, "lat": 40.1, "lon": -3.4}]}', "track")  # fmt: skip


def test_ca6_registry_comandos_adr_y_leccion() -> None:
    """CA6. REGISTRY.md («OpenStreetMap: viales», canal, clases, licencia, estado
    `pendiente-local` de la pasada), `docs/comandos.md` (bloque del comando), el ADR nuevo
    (borrador de la madre, con el número libre siguiente y una línea «Ampliado por el ADR NNNN»
    en el ADR 0121) y una lección."""
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    start = registry.index("### OpenStreetMap: viales")
    section = registry[
        start : registry.find("\n---", start) if "\n---" in registry[start:] else None
    ]
    for needle in ("overpass-api.de", "ODbL", "pendiente-local", "osm-viales-municipios", "track"):
        assert needle in section
    for banned in ("titular", "propietario"):
        assert banned not in section.lower()
    comandos = (ROOT / "docs/comandos.md").read_text(encoding="utf-8")
    assert "osm-viales-municipios" in comandos
    adrs = [p for p in (ROOT / "docs/adr").glob("*viales-de-openstreetmap*.md")]
    assert len(adrs) == 1
    number = adrs[0].name[:4]
    adr = adrs[0].read_text(encoding="utf-8")
    assert "vial_osm@1" in adr and "ODbL" in adr and "#1019" in adr
    adr_0121 = next((ROOT / "docs/adr").glob("0121-*.md")).read_text(encoding="utf-8")
    assert f"Ampliado por el ADR {number}" in adr_0121
    lessons = (ROOT / "docs/lessons/LESSONS.md").read_text(encoding="utf-8")
    assert "#1028" in lessons
    assert cli.INTERNAL_COMMANDS >= {"osm-viales-municipios"}
