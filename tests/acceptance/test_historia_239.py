"""Historia #239: adapter y caché de recintos SIGPAC de la Comunidad de Madrid (capa interna).

ZIP SINTÉTICO de `tests/fixtures/sigpac/generar_zip_sintetico.py` (once registros, con un campo
señuelo de titular); feeds reales grabados (`feed_servicio_extracto.xml`, extracto con las
entradas reales de 28013 y 28043, y `feed_municipio_28043.xml`). Nada llama a la red salvo CA9.
Los docstrings copian el criterio de la issue.
"""

import dataclasses
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import Polygon

from parcel_intel.adapters.raw_cache.cache import HttpGet, canonical_url
from parcel_intel.adapters.sigpac.adapter import SigpacEnclosureAdapter
from parcel_intel.adapters.sigpac.client import SERVICE_FEED_URL, default_http_getter
from parcel_intel.cli import main as cli
from parcel_intel.cli.main import AMBITO_HITO_INE
from parcel_intel.domain.published_layers import INDEXED_LAYER_IDS, PUBLISHED_LAYERS
from parcel_intel.domain.sigpac_enclosure import (
    KNOWN_SIGPAC_USE_CODES,
    SIGPAC_LICENSE,
    SigpacEnclosure,
)
from parcel_intel.ports.errors import SigpacFormatError
from tests.fixtures.sigpac import generar_zip_sintetico as gen
from tests.fixtures.sigpac.servidor import (
    FEED_28043,
    FEED_URL,
    SERVICE_FEED,
    TODAY,
    ZIP_URL,
    FakeIdem,
    dataset_feed,
    fetcher,
    refuse_network,
    resources,
)
from tests.network_guard import no_network
from tests.red_support import assert_exit_ok

pytestmark = pytest.mark.acceptance

KIT_FIXTURES = Path(__file__).parent.parent / "fixtures" / "kit_campo" / "datos"
BUILD_LAYERS = cli.build_municipal_sigpac_layers  # el original, antes de cualquier monkeypatch


def run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    http_get: HttpGet,
    *args: str,
) -> tuple[int, str, str]:
    def patched(cache: Path, offline: bool, codes: list[str]) -> Any:
        return BUILD_LAYERS(
            cache, offline, codes, http_get=http_get, today=lambda: TODAY, sleep=lambda _: None
        )

    monkeypatch.setattr(cli, "build_municipal_sigpac_layers", patched)
    monkeypatch.setattr(sys, "argv", ["parcel-intel", "sigpac-municipios", *args])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    out, err = capsys.readouterr()
    code = exit_info.value.code
    assert isinstance(code, int)
    return code, out, err


def paths(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "raw", tmp_path / "derived"


def layer_args(cache: Path, salida: Path, *extra: str) -> list[str]:
    return ["--cache", str(cache), "--salida", str(salida), *extra]


def read_layer(salida: Path, ine: str = "28043") -> Any:
    return json.loads((salida / f"{ine}.geojson").read_text(encoding="utf-8"))


def features_by_record(layer: Any) -> dict[int, Any]:
    return {int(f["id"].split("-")[1]): f for f in layer["features"]}


def written_text(directory: Path) -> str:
    return "".join(p.read_text("utf-8") for p in sorted(directory.rglob("*")) if p.is_file())


def adapter_layer(tmp_path: Path, zip_bytes: bytes | None = None) -> Any:
    fake = FakeIdem(resources(zip_bytes))
    return SigpacEnclosureAdapter(fetcher(tmp_path / "raw", fake)).get_municipal_enclosures("28043")


def utm30_reference(lon: float, lat: float) -> tuple[float, float]:
    """UTM 30N sobre GRS80 con las series de Krüger (Karney 2011, hasta n⁴), solo stdlib:
    independiente de `pyproj` (lección de la historia 0017)."""
    a, f = 6378137.0, 1 / 298.257222101
    n = f / (2 - f)
    big_a = a / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    alpha = (
        n / 2 - 2 * n**2 / 3 + 5 * n**3 / 16 + 41 * n**4 / 180,
        13 * n**2 / 48 - 3 * n**3 / 5 + 557 * n**4 / 1440,
        61 * n**3 / 240 - 103 * n**4 / 140,
        49561 * n**4 / 161280,
    )
    phi, dlam = math.radians(lat), math.radians(lon - (-3.0))
    c = 2 * math.sqrt(n) / (1 + n)
    t = math.sinh(math.atanh(math.sin(phi)) - c * math.atanh(c * math.sin(phi)))
    xi = math.atan2(t, math.cos(dlam))
    eta = math.atanh(math.sin(dlam) / math.sqrt(1 + t * t))
    easting = eta + sum(
        al * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, al in enumerate(alpha, 1)
    )
    northing = xi + sum(
        al * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, al in enumerate(alpha, 1)
    )
    return 500000.0 + 0.9996 * big_a * easting, 0.9996 * big_a * northing


def test_ca1_solo_geometria_y_uso_sigpac_sin_senuelo_ni_identificadores(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un ZIP SIGPAC sintético grabado en `tests/fixtures/sigpac/` (con los 20 campos del
    DBF real, entre ellos `DN_PK`, `POLIGONO`, `PARCELA`, `INCIDENCIA`, y un campo extra de
    titular inventado como señuelo), cuando se lee, entonces cada recinto sale solo con su
    geometría y su `USO_SIGPAC`; ningún otro campo aparece en la entidad, en el GeoJSON derivado
    ni en el manifiesto (las `properties` de la colección: procedencia y resumen) ni en el
    resumen por stdout. Ni el nombre ni el valor del señuelo ni los valores de
    `DN_PK`/`POLIGONO`/`PARCELA` de la fixture aparecen en ningún fichero escrito."""
    versioned = (gen.DIRECTORY / "recintos_sintetico.zip").read_bytes()
    assert versioned == gen.build_zip()  # el ZIP versionado es el del generador
    assert gen.DECOY_FIELD.encode() in versioned and gen.DECOY_VALUE.encode() in versioned

    entity_fields = {field.name for field in dataclasses.fields(SigpacEnclosure)}
    assert entity_fields == {"record_number", "use_code", "parts", "srid", "repaired"}
    layer = adapter_layer(tmp_path / "a")
    assert {e.use_code for e in layer.enclosures} == {"TA", "OV", "PR", "CA", "VI", "", "ZZ", "FO"}

    cache, salida = paths(tmp_path)
    code, out, err = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, salida, "--municipio", "28043"),
    )
    assert code == 0, err
    document = read_layer(salida)
    assert all(set(f["properties"]) == {"uso_sigpac", "reparado"} for f in document["features"])
    assert set(document["properties"]) == {
        "fuente", "municipio", "nombre_municipio", "procedencia", "aviso", "resumen",
    }  # fmt: skip
    assert set(document["properties"]["procedencia"]) == {
        "fuente", "url", "fecha_descarga", "licencia", "redistribucion", "sha256", "fecha_dato",
    }  # fmt: skip
    assert set(document["properties"]["resumen"]) == {
        "recintos", "reparados", "con_huecos", "uso_vacio", "usos_desconocidos", "descartados",
        "registros_descartados",
    }  # fmt: skip

    forbidden = [gen.DECOY_FIELD, gen.DECOY_VALUE, "DN_PK", "POLIGONO", "PARCELA", "INCIDENCIA"]
    for index in range(1, len(gen.RECORDS) + 1):
        forbidden += [gen.dn_pk(index), gen.poligono(index), gen.parcela(index)]
    text = written_text(salida) + out + err
    leaked = [value for value in forbidden if value in text]
    assert not leaked


def test_ca2_reproyeccion_a_25830_y_prj_distinto_falla(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado el `.prj` de la fixture (`GCS_ETRS_1989`) y un recinto con coordenadas en grados
    conocidas, cuando se reproyecta, entonces sus vértices salen en EPSG:25830 dentro de una
    tolerancia de 0,01 m respecto a la conversión de referencia calculada en el test **con una
    implementación independiente** (fórmulas de Krüger de UTM sobre GRS80 en stdlib, no la misma
    llamada a `pyproj`; lección de la historia 0017); y un `.prj` distinto de ETRS89 geográficas
    (p. ej. `ETRS89 / UTM zone 30N` o `GCS_WGS_1984`) hace fallar la lectura con error claro, sin
    coordenadas inventadas."""
    assert gen.PRJ_ETRS89.startswith('GEOGCS["GCS_ETRS_1989"')
    layer = adapter_layer(tmp_path / "a")
    first = layer.enclosures[0]
    assert first.record_number == 1 and first.srid == 25830
    expected = [utm30_reference(lon, lat) for lon, lat in gen.RECORDS[0].rings[0]]  # type: ignore[index]
    got = first.parts[0].exterior
    assert len(got) == len(expected)
    for (x, y), (ex, ey) in zip(got, expected, strict=True):
        assert abs(x - ex) < 0.01 and abs(y - ey) < 0.01
    x0, y0 = utm30_reference(-3.5, 40.1)
    assert 457000 < x0 < 458000 and 4438000 < y0 < 4439000  # la referencia es plausible

    for index, prj in enumerate((gen.PRJ_UTM, gen.PRJ_WGS84)):
        with pytest.raises(SigpacFormatError, match="ETRS89 en coordenadas geográficas"):
            adapter_layer(tmp_path / f"b{index}", gen.build_zip(prj=prj))
        cache, salida = paths(tmp_path / f"c{index}")
        code, _, err = run(
            monkeypatch,
            capsys,
            FakeIdem(resources(gen.build_zip(prj=prj))),
            *layer_args(cache, salida, "--municipio", "28043"),
        )
        assert code == 1
        assert "FALLO 28043" in err and ".prj no es ETRS89" in err
        assert not salida.exists()


def test_ca3_sin_red_es_identico_byte_a_byte_y_la_cache_ausente_dice_que_falta(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un municipio ya cacheado en `data/raw`, cuando se pide con `--sin-red`, entonces no
    hay ninguna llamada de red y el fichero derivado es idéntico byte a byte al de la ejecución
    con red. Una caché ausente con `--sin-red` falla con mensaje que dice qué falta (el feed de
    servicio, el feed del municipio o el ZIP, con su URL), sin escribir nada de ese municipio."""
    cache, salida = paths(tmp_path)
    code, _, _ = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, salida, "--municipio", "28043"),
    )
    assert code == 0
    online = (salida / "28043.geojson").read_bytes()
    offline_dir = tmp_path / "offline"
    with no_network():
        code, _, err = run(
            monkeypatch,
            capsys,
            refuse_network,
            *layer_args(cache, offline_dir, "--municipio", "28043", "--sin-red"),
        )
    assert code == 0, err
    assert (offline_dir / "28043.geojson").read_bytes() == online

    served = resources()
    stages = [
        ([], "feed de servicio", SERVICE_FEED_URL),
        ([SERVICE_FEED_URL], "feed del municipio", FEED_URL.format("28043")),
        ([SERVICE_FEED_URL, FEED_URL.format("28043")], "ZIP", ZIP_URL.format("28043")),
    ]
    for index, (cached, resource, url) in enumerate(stages):
        partial = tmp_path / f"parcial{index}"
        warm = fetcher(partial, FakeIdem(served))
        for cached_url in cached:
            warm.fetch(cached_url, {})
        missing_out = tmp_path / f"salida{index}"
        with no_network():
            code, _, err = run(
                monkeypatch,
                capsys,
                refuse_network,
                *layer_args(partial, missing_out, "--municipio", "28043", "--sin-red"),
            )
        assert code == 1
        assert f"falta en la caché el {resource} ({url})" in err
        assert not missing_out.exists()


def test_ca4_url_del_zip_desde_los_feeds_cacheados_y_fallos_de_resolucion(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un municipio presente en el feed, cuando se descarga, entonces la URL del ZIP se
    resuelve desde los feeds cacheados (feed de servicio → feed del municipio →
    `link rel="section"`; no se construye a mano) y los dos feeds y el ZIP quedan en la caché
    cruda inmutable con sha256 y fecha de descarga; si el feed de servicio no lista el
    municipio, si el del municipio no trae exactamente un enlace Shapefile o si un enlace apunta
    fuera de `https://idem.comunidad.madrid/`, falla sin escribir y lo dice."""
    # La URL del ZIP sale del feed: con otra ruta en el feed, se pide esa ruta.
    other_zip = "https://idem.comunidad.madrid/otra/ruta/recintos_28043.zip"
    served = resources()
    served[FEED_URL.format("28043")] = FEED_28043.replace(
        ZIP_URL.format("28043").encode(), other_zip.encode()
    )
    served[other_zip] = served.pop(ZIP_URL.format("28043"))
    fake = FakeIdem(served)
    cache, salida = paths(tmp_path)
    code, _, err = run(
        monkeypatch, capsys, fake, *layer_args(cache, salida, "--municipio", "28043")
    )
    assert code == 0, err
    assert fake.calls == [SERVICE_FEED_URL, FEED_URL.format("28043"), other_zip]
    sidecars = {
        json.loads(p.read_text("utf-8"))["url"]: json.loads(p.read_text("utf-8"))
        for p in cache.rglob("*.json")
    }
    assert set(sidecars) == set(fake.calls)
    for url, sidecar in sidecars.items():
        body = next(cache.rglob(f"{hashlib.sha256(url.encode()).hexdigest()}.body")).read_bytes()
        assert sidecar["sha256"] == hashlib.sha256(body).hexdigest()
        assert sidecar["retrieved_at"] == TODAY.isoformat()
    # Inmutable: una segunda ejecución con red no vuelve a pedir nada.
    again = FakeIdem(served)
    run(monkeypatch, capsys, again, *layer_args(cache, tmp_path / "otra", "--municipio", "28043"))
    assert again.calls == []

    outside_service = resources()
    outside_service[SERVICE_FEED_URL] = SERVICE_FEED.replace(
        b"https://idem.comunidad.madrid/recursos_cat_geo/Catalogo/atom/dataset_feeds/sigpac.tm.28043.xml",
        b"https://ejemplo.invalid/sigpac.tm.28043.xml",
    )
    outside_zip = resources()
    outside_zip[FEED_URL.format("28043")] = dataset_feed(
        "28043", ("https://ejemplo.invalid/a.zip",)
    )
    two_links = resources()
    two_links[FEED_URL.format("28013")] = dataset_feed(
        "28013", (ZIP_URL.format("28013"), ZIP_URL.format("28013") + "2")
    )
    cases = [
        ("28180", resources(), "el feed de servicio no lista sigpac.28180"),
        ("28013", two_links, "no trae exactamente un enlace Shapefile (2)"),
        ("28043", outside_service, "apunta fuera de https://idem.comunidad.madrid/"),
        ("28043", outside_zip, "apunta fuera de https://idem.comunidad.madrid/"),
    ]
    for index, (ine, case_served, message) in enumerate(cases):
        case_cache, case_out = paths(tmp_path / f"caso{index}")
        code, _, err = run(
            monkeypatch,
            capsys,
            FakeIdem(case_served),
            *layer_args(case_cache, case_out, "--municipio", ine),
        )
        assert code == 1
        assert f"FALLO {ine}" in err and message in err
        assert not case_out.exists()


def test_ca5_procedencia_completa_y_solo_uso_interno(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dada la capa derivada `data/derived/sigpac/<ine>.geojson` (EPSG:25830) y su
    procedencia, entonces la procedencia lleva fuente, URL del ZIP (sin `?` final), fecha de
    descarga, sha256 del ZIP, fecha del dato (`<updated>` del feed del municipio), licencia
    citada tal cual (`asumido`, con la atribución del FEGA) y `redistribucion: solo_uso_interno`."""
    cache, salida = paths(tmp_path)
    code, out, _ = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, salida, "--municipio", "28043"),
    )
    assert code == 0
    document = read_layer(salida)
    assert document["crs"]["properties"]["name"] == "urn:ogc:def:crs:EPSG::25830"
    procedencia = document["properties"]["procedencia"]
    assert procedencia == {
        "fuente": "sigpac",
        "url": ZIP_URL.format("28043"),
        "fecha_descarga": TODAY.isoformat(),
        "sha256": hashlib.sha256(gen.build_zip()).hexdigest(),
        "fecha_dato": "2025-12-15T15:00:00Z",
        "licencia": SIGPAC_LICENSE,
        "redistribucion": "solo_uso_interno",
    }
    assert not procedencia["url"].endswith("?")
    assert "asumido" in SIGPAC_LICENSE
    assert "Fuente de los datos: FONDO ESPAÑOL DE GARANTÍA AGRARIA O.A." in SIGPAC_LICENSE
    assert "redistribucion=solo_uso_interno" in out


def test_ca6_la_capa_sigpac_no_se_publica_ni_entra_en_el_kit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dada una capa SIGPAC derivada, cuando se intenta publicar con `publicar-capas`
    (`--capa sigpac` lo rechaza el analizador de argumentos) o con `publicar-kit-campo` (un
    `site/datos/sigpac/<ine>.geojson` plantado en la entrada no se lee ni aparece en el GPX/KML),
    entonces se rechaza o se ignora, sin escribir nada derivado de SIGPAC en `site/`; y `sigpac`
    no está en `PUBLISHED_LAYERS` ni en `INDEXED_LAYER_IDS`."""
    cache, derived = paths(tmp_path)
    code, _, _ = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, derived, "--municipio", "28043"),
    )
    assert code == 0

    parser = cli._build_parser()
    site = tmp_path / "site"
    with pytest.raises(SystemExit) as rejected:
        parser.parse_args(
            ["publicar-capas", "--municipio", "28043", "--capa", "sigpac", "--salida", str(site)]
        )
    assert rejected.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    assert not site.exists()

    entrada = tmp_path / "entrada"
    shutil.copytree(KIT_FIXTURES, entrada)
    (entrada / "sigpac").mkdir()
    shutil.copyfile(derived / "28043.geojson", entrada / "sigpac" / "28043.geojson")
    salida = tmp_path / "salida"
    namespace = parser.parse_args(
        [
            "publicar-kit-campo",
            "--municipio",
            "28043",
            "--entrada",
            str(entrada),
            "--salida",
            str(salida),
        ]
    )
    assert namespace.func(namespace) == 0
    capsys.readouterr()
    kit_text = written_text(salida).lower()
    assert kit_text and "sigpac" not in kit_text and "uso_sigpac" not in kit_text
    assert not (salida / "sigpac").exists()

    assert "sigpac" not in PUBLISHED_LAYERS
    assert "sigpac" not in INDEXED_LAYER_IDS


def test_ca7_geometrias_y_usos_anomalos_no_se_descartan_en_silencio(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un recinto con geometría inválida o vacía, o un `USO_SIGPAC` vacío o fuera de los
    códigos conocidos, cuando se lee, entonces el recinto no se descarta en silencio: la
    geometría inválida se repara si es posible (marcada `reparado: true`) o se cuenta como
    descartada con su motivo en el resumen (`geometria_vacia`,
    `geometria_invalida_no_reparable`, `registro_borrado`), y el uso vacío o desconocido se
    conserva tal cual (sin espacios) y se cuenta en el resumen para que #241 decida."""
    cache, salida = paths(tmp_path)
    code, out, _ = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, salida, "--municipio", "28043"),
    )
    assert code == 0
    document = read_layer(salida)
    by_record = features_by_record(document)
    assert set(by_record) == {1, 2, 3, 4, 5, 8, 9, 11}
    bowtie = by_record[5]
    assert bowtie["properties"] == {"uso_sigpac": "VI", "reparado": True}
    assert bowtie["geometry"]["type"] == "MultiPolygon"  # make_valid: dos triángulos
    assert by_record[11]["properties"]["reparado"] is True  # exterior antihorario
    assert by_record[1]["properties"]["reparado"] is False
    assert by_record[8]["properties"]["uso_sigpac"] == ""
    assert by_record[9]["properties"]["uso_sigpac"] == "ZZ"
    resumen = document["properties"]["resumen"]
    assert resumen["recintos"] == 8
    assert resumen["reparados"] == 2
    assert resumen["uso_vacio"] == 1
    assert resumen["usos_desconocidos"] == {"ZZ": 1}
    assert resumen["descartados"] == {
        "geometria_vacia": 1,
        "geometria_invalida_no_reparable": 1,
        "registro_borrado": 1,
    }
    assert resumen["registros_descartados"] == [
        {"registro": 6, "motivo": "geometria_vacia"},
        {"registro": 7, "motivo": "geometria_invalida_no_reparable"},
        {"registro": 10, "motivo": "registro_borrado"},
    ]
    assert "reparados: 2" in out and "uso_vacio: 1" in out and "usos_desconocidos: ZZ=1" in out
    assert "geometria_vacia=1" in out and "registro_borrado=1" in out


def test_ca8_lote_del_ambito_aislado_por_municipio(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado el ámbito de 7 municipios, cuando se ejecuta `sigpac-municipios --ambito`, entonces
    cada municipio se procesa por separado: uno que falla no frena el lote, se informa y la
    salida es 1; un municipio sin recintos queda como «sin recintos» y no es fallo. Sin
    `--municipio` ni `--ambito` sale con 1 sin hacer nada."""
    served = resources()
    served[FEED_URL.format("28013")] = dataset_feed("28013")
    served[ZIP_URL.format("28013")] = gen.build_zip(records=())
    cache, salida = paths(tmp_path)
    code, out, err = run(
        monkeypatch, capsys, FakeIdem(served), *layer_args(cache, salida, "--ambito")
    )
    assert code == 1
    assert sorted(p.name for p in salida.iterdir()) == ["28013.geojson", "28043.geojson"]
    assert "28013 ARANJUEZ" in out and "sin recintos" in out
    assert read_layer(salida, "28013")["features"] == []
    assert read_layer(salida, "28013")["properties"]["procedencia"]["url"] == ZIP_URL.format(
        "28013"
    )
    failed = {line.split()[1].rstrip(":") for line in err.splitlines() if line.startswith("FALLO")}
    assert failed == set(AMBITO_HITO_INE) - {"28013", "28043"}

    fake = FakeIdem(served)
    empty_cache, empty_out = paths(tmp_path / "vacio")
    code, _, err = run(monkeypatch, capsys, fake, *layer_args(empty_cache, empty_out))
    assert code == 1
    assert "--municipio" in err and "--ambito" in err
    assert fake.calls == [] and not empty_out.exists() and not empty_cache.exists()


@pytest.mark.integration
@pytest.mark.red
def test_ca9_colmenar_con_red_real(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """[integración] Dado 28043, cuando se descarga con red real, entonces se obtienen 21.633
    recintos (cifra de #216, que puede cambiar si el FEGA actualiza: el test comprueba el orden
    de magnitud y que todos los usos están en la tabla de #216), la caché cruda es inmutable y
    lleva fuente, URL, fecha y licencia."""
    cache, salida = paths(tmp_path)
    code, out, err = run(
        monkeypatch, capsys, default_http_getter, *layer_args(cache, salida, "--municipio", "28043")
    )
    assert_exit_ok(code, err)
    document = read_layer(salida)
    recintos = document["properties"]["resumen"]["recintos"]
    assert 10_000 <= recintos <= 50_000, recintos
    assert {f["properties"]["uso_sigpac"] for f in document["features"]} <= KNOWN_SIGPAC_USE_CODES
    procedencia = document["properties"]["procedencia"]
    assert procedencia["fuente"] == "sigpac" and procedencia["licencia"] == SIGPAC_LICENSE
    assert procedencia["url"] == ZIP_URL.format("28043")
    sidecars = [json.loads(p.read_text("utf-8")) for p in cache.rglob("*.json")]
    assert {s["url"] for s in sidecars} == {
        SERVICE_FEED_URL, FEED_URL.format("28043"), ZIP_URL.format("28043"),
    }  # fmt: skip
    assert all(s["retrieved_at"] and len(s["sha256"]) == 64 for s in sidecars)
    before = {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()}
    with no_network():
        code, _, _ = run(
            monkeypatch,
            capsys,
            refuse_network,
            *layer_args(cache, tmp_path / "otra", "--municipio", "28043", "--sin-red"),
        )
    assert code == 0
    assert {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()} == before
    assert (tmp_path / "otra" / "28043.geojson").read_bytes() == (
        salida / "28043.geojson"
    ).read_bytes()


def test_ca10_huecos_islas_y_multipoligonos(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado en la fixture un recinto con hueco y otro recinto («isla») que ocupa exactamente ese
    hueco, y un recinto de dos partes separadas, cuando se leen, entonces el hueco se conserva
    como anillo interior del primero (no se descarta ni se convierte en exterior), la isla es un
    recinto aparte, la suma de sus áreas es el área del exterior del primero (nada se cuenta dos
    veces) y el de dos partes sale como un recinto con dos partes y `MultiPolygon` en el GeoJSON
    (lecciones 0002, 0011, 0015)."""
    layer = adapter_layer(tmp_path / "a")
    by_record = {e.record_number: e for e in layer.enclosures}
    holed, island, two = by_record[3], by_record[4], by_record[2]
    assert len(holed.parts) == 1 and len(holed.parts[0].holes) == 1
    assert len(island.parts) == 1 and not island.parts[0].holes
    assert len(two.parts) == 2
    holed_area = Polygon(holed.parts[0].exterior, holed.parts[0].holes).area
    island_area = Polygon(island.parts[0].exterior).area
    exterior_area = Polygon(holed.parts[0].exterior).area
    assert holed_area + island_area == pytest.approx(exterior_area, abs=1e-6)
    assert island_area == pytest.approx(Polygon(holed.parts[0].holes[0]).area, abs=1e-6)
    assert layer.with_holes_count == 1

    cache, salida = paths(tmp_path)
    code, _, _ = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, salida, "--municipio", "28043"),
    )
    assert code == 0
    features = features_by_record(read_layer(salida))
    assert features[3]["geometry"]["type"] == "Polygon"
    assert len(features[3]["geometry"]["coordinates"]) == 2  # exterior + hueco
    assert features[4]["geometry"]["type"] == "Polygon"
    assert features[2]["geometry"]["type"] == "MultiPolygon"
    assert len(features[2]["geometry"]["coordinates"]) == 2
    assert read_layer(salida)["properties"]["resumen"]["con_huecos"] == 1


def test_ca11_canonical_url_sin_parametros_no_lleva_interrogacion() -> None:
    """Dado `canonical_url` de la caché cruda con parámetros vacíos, entonces devuelve la URL tal
    cual (sin `?`); con parámetros, el resultado no cambia respecto a hoy (las claves de caché
    ya guardadas de IGN, IDEM, Catastro y PNOA siguen valiendo)."""
    assert canonical_url(ZIP_URL.format("28043"), {}) == ZIP_URL.format("28043")
    assert canonical_url(SERVICE_FEED_URL, {}) == SERVICE_FEED_URL
    params = {"service": "WFS", "request": "GetFeature", "bbox": "1,2,3,4,EPSG:25830"}
    assert canonical_url("https://x.invalid/wfs", params) == (
        "https://x.invalid/wfs?bbox=1%2C2%2C3%2C4%2CEPSG%3A25830&request=GetFeature&service=WFS"
    )
