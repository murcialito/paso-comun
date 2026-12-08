"""Historia #643: descarga local de barreras y accesos de OpenStreetMap con caché cruda sin
etiquetas (hija A de #622, ADR 0121). La pasada real contra Overpass es local."""

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import requests
from pyproj import Transformer

from parcel_intel.adapters.osm import client as osm_client
from parcel_intel.adapters.osm.adapter import OverpassBarrierAdapter
from parcel_intel.adapters.osm.parsing import parse_barriers
from parcel_intel.adapters.osm.query import bbox_4326, build_query, padded_bbox
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import Geometry, bbox_with_margin
from parcel_intel.domain.physical_barrier import (
    BARRIER_KINDS,
    OSM_BBOX_PAD_M,
    PhysicalBarrier,
)
from parcel_intel.ports.physical_barrier import BarrierDataUnavailableError
from tests.municipal_layer_fixtures import FakeIgnHttp

pytestmark = pytest.mark.acceptance


@pytest.fixture(autouse=True)
def _fuera_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """El comando se niega a descargar con `CI` o `GITHUB_ACTIONS` definidas; CI las define.
    Los tests que comprueban esa negativa las vuelven a poner con `monkeypatch.setenv`."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "osm"
D1 = date(2026, 12, 6)
INE = "28043"
INVENTED = [
    "Zzz Nombre Inventado Uno",
    "Zzz Nombre Inventado Dos",
    "Zzz Operador Inventado",
    "Zzz Dueno Inventado",
    "Zzz nota inventada",
    "Zzz descripcion inventada",
]
VALID = (FIXTURES / "respuesta_valida.json").read_bytes()


class FakeOverpass:
    """`http_get` inyectado: sirve una respuesta por petición y las anota."""

    def __init__(self, bodies: list[Any] | None = None, default: bytes = VALID) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []
        self._bodies = list(bodies or [])
        self._default = default

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        if self._bodies:
            item = self._bodies.pop(0)
            if isinstance(item, Exception):
                raise item
            assert isinstance(item, bytes)
            return item
        return self._default


def _build(
    cache: Path,
    osm: FakeOverpass,
    sleeps: list[float],
    offline: bool = False,
    codes: list[str] | None = None,
) -> tuple[list[str], bool]:
    return cli.build_osm_barrier_download(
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
    args = cli._build_parser().parse_args(["osm-barreras-municipios", *argv])
    code: int = args.func(args)
    return code


def _colmenar_bbox(cache: Path) -> tuple[float, float, float, float]:
    from parcel_intel.adapters.ign_admin_units.adapter import IgnAdministrativeUnitsAdapter

    adapter = IgnAdministrativeUnitsAdapter(
        cli.AMBITO_HITO_BBOX_ETRS89,
        fetcher=CachedRawFetcher(FakeIgnHttp(), cache, lambda: D1, sleep=lambda _: None),
        today=lambda: D1,
    )
    boundary = adapter.get_municipal_boundaries([INE])[0]
    return bbox_with_margin(boundary.geometry, 0.0)


def test_ca1_cuatro_peticiones_con_la_consulta_exacta_ua_pausa_y_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio del ámbito con su límite del IGN en la caché, cuando se ejecuta
    `osm-barreras-municipios --municipio <ine>`, entonces hace exactamente 4 peticiones GET a
    `https://overpass-api.de/api/interpreter` (una por tipo) con la consulta exacta del ADR, con
    `User-Agent` `paso-comun/0.1`, al menos 10 s entre peticiones, y guarda cada respuesta en
    `data/raw/osm/` con su sidecar (URL canónica, fecha, sha256), sin sobrescribir. Imprime
    `<ine> <nombre>: gate=N fence=N access_private=N access_no=N (base OSM <timestamp>)`."""
    osm = FakeOverpass()
    sleeps: list[float] = []
    cache = tmp_path / "raw"
    lines, failed = _build(cache, osm, sleeps)
    assert not failed
    bbox = _colmenar_bbox(cache)
    assert [url for url, _ in osm.calls] == ["https://overpass-api.de/api/interpreter"] * 4
    assert [params["data"] for _, params in osm.calls] == [
        build_query(bbox, k) for k in BARRIER_KINDS
    ]
    south, west, north, east = bbox_4326(bbox)
    assert osm.calls[0][1]["data"] == (
        f"[out:json][timeout:120][bbox:{south:.5f},{west:.5f},{north:.5f},{east:.5f}];"
        '(node["barrier"="gate"];way["barrier"="gate"];);out skel geom;'
    )
    assert '["access"="private"]' in osm.calls[2][1]["data"]
    assert '["access"="no"]' in osm.calls[3][1]["data"]
    assert all(params.keys() == {"data"} for _, params in osm.calls)
    assert len(sleeps) == 3 and all(wait >= 10.0 for wait in sleeps)
    sidecars = sorted((cache / "osm").glob("*/*.json"))
    assert len(sidecars) == 4
    for sidecar in sidecars:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        assert meta["url"] == "https://overpass-api.de/api/interpreter"
        assert meta["retrieved_at"] == D1.isoformat()
        assert len(meta["sha256"]) == 64
    assert lines == [
        f"{INE} Colmenar de Oreja: gate=2 fence=2 access_private=2 access_no=2 "
        "(base OSM 2026-12-05T20:00:00Z)"
    ]
    # Sin sobrescribir: una segunda pasada sale de la caché y no pide nada.
    before = {p: p.read_bytes() for p in (cache / "osm").glob("*/*")}
    again = FakeOverpass()
    _build(cache, again, [])
    assert again.calls == []
    assert {p: p.read_bytes() for p in (cache / "osm").glob("*/*")} == before

    # El User-Agent real del cliente.
    seen: dict[str, object] = {}

    class _Response:
        ok = True
        content = VALID

    def fake_get(
        url: str, params: dict[str, str], headers: dict[str, str], timeout: int
    ) -> _Response:
        seen["headers"] = headers
        return _Response()

    monkeypatch.setattr(requests, "get", fake_get)
    osm_client.default_http_getter("https://overpass-api.de/api/interpreter", {"data": "x"})
    assert seen["headers"] == {"User-Agent": "paso-comun/0.1"}

    # La línea sale por la CLI.
    original = cli.build_osm_barrier_download
    monkeypatch.setattr(
        cli,
        "build_osm_barrier_download",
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
    assert capsys.readouterr().out.startswith(f"{INE} Colmenar de Oreja: gate=2 fence=2")


def test_ca2_el_parser_solo_devuelve_tipo_y_geometria(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dada la fixture `respuesta_con_etiquetas.json` (sintética: un nodo y una vía con `tags`
    que llevan `name`, `operator`, `owner`, `note`, `description` y `access` inventados), cuando
    la lee el parser, entonces devuelve solo `PhysicalBarrier(kind, points)` en EPSG:25830;
    ningún valor de esas etiquetas aparece en el resultado, en su `repr`, en stdout, en stderr
    ni en ningún fichero escrito."""
    body = (FIXTURES / "respuesta_con_etiquetas.json").read_bytes()
    barriers = parse_barriers(body, "gate")
    assert [type(b) for b in barriers] == [PhysicalBarrier, PhysicalBarrier]
    assert [len(b.points) for b in barriers] == [
        1,
        2,
    ]  # orden (tipo OSM, id): el nodo antes que la vía
    to_utm = Transformer.from_crs(4326, 25830, always_xy=True)
    x, y = to_utm.transform(-3.4, 40.1)
    node = next(b for b in barriers if len(b.points) == 1)
    assert node.points[0] == pytest.approx((x, y))
    assert 400000 < x < 600000 and 4_000_000 < y < 5_000_000
    text = repr(barriers) + str(barriers)
    out = capsys.readouterr()
    for value in INVENTED:
        assert value not in text and value not in out.out and value not in out.err
    assert not list(tmp_path.iterdir())


def test_ca2_ninguna_etiqueta_llega_a_la_cache_ni_a_la_salida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """(CA2, ficheros) Una respuesta con etiquetas no se cachea ni se vuelca."""
    tagged = (FIXTURES / "respuesta_con_etiquetas.json").read_bytes()
    cache = tmp_path / "raw"
    lines, failed = _build(cache, FakeOverpass(default=tagged), [])
    assert failed and lines == []
    for path in cache.rglob("*"):
        if path.is_file():
            content = path.read_bytes().decode("utf-8", errors="replace")
            assert not any(value in content for value in INVENTED)
    assert not list((cache / "osm").glob("*/*")) if (cache / "osm").exists() else True
    out = capsys.readouterr()
    assert not any(value in out.out + out.err for value in INVENTED)


@pytest.mark.parametrize(
    "bad",
    [
        (FIXTURES / "respuesta_con_etiquetas.json").read_bytes(),
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": [], '
        b'"remark": "runtime error: Query timed out"}',
        b"<html><body>runtime error: open64: 2 No such file</body></html>",
        b'{"osm3s": {"timestamp_osm_base": "t"}}',
        b'{"elements": []}',
        b'{"osm3s": {"timestamp_osm_base": "t"}, '
        b'"elements": [{"type": "node", "id": 1, "lat": 1.0}]}',
        b'{"osm3s": {"timestamp_osm_base": "t"}, "elements": '
        b'[{"type": "way", "id": 1, "geometry": [{"lat": 1.0, "lon": 2.0}]}]}',
    ],
    ids=["tags", "remark", "html", "sin_elements", "sin_timestamp", "nodo_sin_lon", "via_corta"],
)
def test_ca3_respuesta_no_valida_no_se_cachea_reintenta_y_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad: bytes
) -> None:
    """Dada una respuesta 200 que trae algún elemento con `tags`, o un `remark`, o HTML, o JSON
    sin `elements` o sin `osm3s.timestamp_osm_base`, o un nodo sin `lat`/`lon` finitos, o una vía
    con menos de 2 puntos, cuando se descarga, entonces no se cachea, cuenta como intento
    fallido y, tras 3 intentos (pausas de 60 s, `sleep` inyectado), sale `FALLO <ine>: <tipo>:
    <motivo>` en stderr y el comando sale con 1; nunca se informa 0 de ese tipo. Los demás tipos
    y municipios siguen y lo que validó queda en caché."""
    # El primer tipo (gate) falla siempre; los otros tres validan.
    osm = FakeOverpass(bodies=[bad, bad, bad], default=VALID)
    sleeps: list[float] = []
    cache = tmp_path / "raw"
    lines, failed = _build(cache, osm, sleeps)
    assert failed and lines == []  # nunca una línea con gate=0
    assert len(osm.calls) == 3 + 3
    assert sleeps.count(60.0) == 2
    err = capsys.readouterr().err
    assert f"FALLO {INE}: gate: " in err and "tras 3 intentos" in err
    assert "gate=0" not in capsys.readouterr().out
    assert len(list((cache / "osm").glob("*/*.json"))) == 3  # fence, private y no validaron
    assert not any(value in err for value in INVENTED)


def test_ca3_el_comando_sale_con_1_y_los_estados_repetidos_agotan_los_intentos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(CA3) `429`/`502`/`503`/`504` repetidos y errores de red agotan los tres intentos; un
    `400` no se reintenta; un intento posterior válido recupera."""
    status = osm_client.OverpassHttpStatusError
    osm = FakeOverpass(bodies=[status(502), status(429), status(504)])
    sleeps: list[float] = []
    lines, failed = _build(tmp_path / "a", osm, sleeps)
    assert failed and lines == [] and len(osm.calls) == 3 + 3

    osm = FakeOverpass(bodies=[status(502), requests.ConnectionError("x")])
    lines, failed = _build(tmp_path / "b", osm, [])
    assert not failed and len(lines) == 1 and len(osm.calls) == 2 + 4

    osm = FakeOverpass(bodies=[status(400)])
    _, failed = _build(tmp_path / "c", osm, [])
    assert failed and len(osm.calls) == 1 + 3

    monkeypatch.setattr(cli, "build_osm_barrier_download", lambda *a, **k: ([], True))
    assert _run(["--municipio", INE, "--cache", str(tmp_path / "d")]) == 1


def test_ca4_en_ci_se_niega_sin_pedir_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) y sin `--sin-red`, cuando se lanza
    el comando, entonces sale con 1 sin ninguna petición («la descarga de OSM es solo local; usa
    --sin-red»). Con `--sin-red` y un tipo ausente de la caché, sale `FALLO <ine>: <tipo>: sin
    caché de OSM; ejecuta osm-barreras-municipios en local` y sale con 1."""
    called: list[object] = []
    original = cli.build_osm_barrier_download
    monkeypatch.setattr(cli, "build_osm_barrier_download", lambda *a, **k: called.append(a))
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv("CI", raising=False)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        monkeypatch.setenv(name, "")
        assert _run(["--municipio", INE, "--cache", str(tmp_path)]) == 1
        assert "la descarga de OSM es solo local; usa --sin-red" in capsys.readouterr().err
    assert called == []

    # Con --sin-red y la caché vacía: un FALLO por tipo y salida 1.
    monkeypatch.setattr(cli, "build_osm_barrier_download", original)
    osm = FakeOverpass()
    _colmenar_bbox(tmp_path / "raw")  # deja el límite del IGN en la caché
    lines, failed = _build(tmp_path / "raw", osm, [], offline=True)
    assert failed and lines == [] and osm.calls == []
    err = capsys.readouterr().err
    for kind in BARRIER_KINDS:
        assert (
            f"FALLO {INE}: {kind}: sin caché de OSM; ejecuta osm-barreras-municipios en local"
            in err
        )


def test_ca5_la_url_es_estable_y_la_caja_contiene_las_esquinas_ampliadas(tmp_path: Path) -> None:
    """Dado el mismo límite del IGN, cuando se calcula la consulta dos veces, entonces la URL
    canónica es idéntica byte a byte y la caja en EPSG:4326 contiene las cuatro esquinas de la
    caja del término ampliada 100 m transformadas a EPSG:4326. Caso no trivial: un límite
    multipolígono (dos partes)."""
    two_parts = Geometry(
        rings=(
            (
                (449000.0, 4431000.0),
                (452000.0, 4431000.0),
                (452000.0, 4433000.0),
                (449000.0, 4431000.0),
            ),
            (
                (468000.0, 4440000.0),
                (470702.0, 4440000.0),
                (470702.0, 4442906.0),
                (468000.0, 4440000.0),
            ),
        ),
        srid=25830,
    )
    bbox = bbox_with_margin(two_parts, 0.0)
    assert bbox == (449000.0, 4431000.0, 470702.0, 4442906.0)
    first, second = build_query(bbox, "gate"), build_query(bbox, "gate")
    assert first == second and first.encode() == second.encode()
    fetcher = CachedRawFetcher(FakeOverpass(), tmp_path, lambda: D1)
    assert fetcher is not None
    from parcel_intel.adapters.raw_cache import canonical_url

    url = "https://overpass-api.de/api/interpreter"
    assert canonical_url(url, {"data": first}) == canonical_url(url, {"data": second})
    south, west, north, east = bbox_4326(bbox)
    to_geo = Transformer.from_crs(25830, 4326, always_xy=True)
    minx, miny, maxx, maxy = padded_bbox(bbox)
    assert (minx, miny) == (449000.0 - OSM_BBOX_PAD_M, 4431000.0 - OSM_BBOX_PAD_M)
    for x, y in ((minx, miny), (minx, maxy), (maxx, miny), (maxx, maxy)):
        lon, lat = to_geo.transform(x, y)
        assert south <= lat <= north and west <= lon <= east
    for value in (south, west, north, east):
        assert math.isclose(value, round(value, 5), abs_tol=1e-12)
    assert f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}" in first


def test_ca6_un_municipio_fuera_del_ambito_sale_con_1_antes_de_pedir_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio fuera de los 7 del ámbito, cuando se pide, entonces sale con 1 antes de
    pedir nada. Sin `--municipio` ni `--ambito`, el ámbito."""
    seen: list[tuple[object, ...]] = []

    def spy(cache: Path, offline: bool, codes: list[str], *a: object, **k: object):  # type: ignore[no-untyped-def]
        seen.append(tuple(codes))
        return [], False

    monkeypatch.setattr(cli, "build_osm_barrier_download", spy)
    assert _run(["--municipio", "28079", "--cache", str(tmp_path)]) == 1
    assert "fuera del ámbito" in capsys.readouterr().err and seen == []
    assert _run(["--cache", str(tmp_path)]) == 0
    assert seen == [tuple(cli.AMBITO_HITO_INE)]


def test_ca7_registry_notice_adr_y_comandos() -> None:
    """(CA8 de #622) `REGISTRY.md`: la fila y la subsección de OSM pasan a `verificado` con la
    tabla de los números locales del 2026-12-05, el canal `overpass-api.de` y el método (`out
    skel geom`, sin etiquetas). Uso: Interno. Sin las palabras vetadas por #214 CA5. `NOTICE`:
    «uso interno como señal de revisión; no se publica» y la atribución. Se crea el ADR. La
    referencia de comandos documenta el comando."""
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    start = registry.index("### OpenStreetMap: barreras y accesos")
    section = registry[start : registry.index("\n---", start)]
    for needle in ("`verificado`", "out skel geom", "overpass-api.de", "Interno", "ODbL", "28052"):
        assert needle in section
    assert "| 28052 | Chinchón | 1.297 | 11 | 32 | 12 | 8 | 7 / 43 | 7 / 50 |" in section
    assert "osm-barreras-municipios" in section
    for banned in ("titular", "propietario"):
        assert banned not in section.lower()
    row = next(
        line for line in registry.splitlines() if line.startswith("| OpenStreetMap | Overpass")
    )
    assert "`verificado`" in row
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    block = notice[notice.index("### OpenStreetMap (ODbL)") :].split("\n### ")[0]
    assert "uso interno como señal de revisión; no se publica" in block
    assert "© OpenStreetMap contributors, ODbL 1.0" in block
    adrs = sorted((ROOT / "docs/adr").glob("0121-*.md"))
    assert len(adrs) == 1
    adr = adrs[0].read_text(encoding="utf-8")
    for needle in ("out skel geom", "ODbL", "#622", "#643"):
        assert needle in adr
    comandos = (ROOT / "docs/comandos.md").read_text(encoding="utf-8")
    assert "osm-barreras-municipios" in comandos


def test_adapter_sin_red_con_cache_devuelve_la_descarga(tmp_path: Path) -> None:
    """La lectura de la caché con `offline=True` da la misma descarga, con su procedencia."""
    cache = tmp_path / "raw"
    _build(cache, FakeOverpass(), [])
    bbox = _colmenar_bbox(cache)
    fetcher = CachedRawFetcher(
        FakeOverpass(), cache / "osm", lambda: date(2030, 1, 1), offline=True
    )
    adapter = OverpassBarrierAdapter(fetcher, lambda _: None)
    download = adapter.get_barriers_in_bbox(bbox, "fence")
    assert len(download.barriers) == 2 and download.data_timestamp == "2026-12-05T20:00:00Z"
    assert download.provenance.retrieved_at == D1
    assert download.provenance.license == "ODbL 1.0"
    assert download.provenance.url.startswith("https://overpass-api.de/api/interpreter?data=")
    with pytest.raises(BarrierDataUnavailableError):
        OverpassBarrierAdapter(
            CachedRawFetcher(FakeOverpass(), tmp_path / "vacia", lambda: D1, offline=True),
            lambda _: None,
        ).get_barriers_in_bbox(bbox, "gate")
