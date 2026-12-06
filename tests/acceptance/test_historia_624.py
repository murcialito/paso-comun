"""Historia #624: capa interna de caminos del Callejero de la Comunidad de Madrid (por municipio).

ZIP SINTÉTICO de `tests/fixtures/callejero_madrid/generar_zip_sintetico.py` (DBF en CP850 con
los 11 campos reales y señuelos); feeds reales grabados (`feed_servicio_extracto.xml`, extracto
del feed de servicio, y `callejero_cm_feed.xml`); límites reales del IGN. Nada llama a la red;
CA9 lee la caché cruda real si existe y se salta si no. Los docstrings copian el criterio.
"""

import csv
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import MultiLineString, Polygon

from parcel_intel.adapters.callejero_madrid.client import SERVICE_FEED_URL
from parcel_intel.adapters.raw_cache.cache import HttpGet
from parcel_intel.cli import main as cli
from parcel_intel.domain.published_layers import INDEXED_LAYER_IDS, PUBLISHED_LAYERS
from parcel_intel.domain.road_name import RoadCriterion, classify_road
from tests.fixtures.callejero_madrid import generar_zip_sintetico as gen
from tests.fixtures.callejero_madrid.servidor import (
    DATASET_FEED,
    DATASET_FEED_URL,
    SERVICE_FEED,
    TODAY,
    ZIP_URL,
    FakeIdem,
    refuse_network,
    resources,
)
from tests.municipal_layer_fixtures import FakeIgnHttp, municipal_boundaries
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
FIXTURES = RAIZ / "tests" / "fixtures" / "callejero_madrid"
KIT_FIXTURES = RAIZ / "tests" / "fixtures" / "kit_campo" / "datos"
REGISTRY = (RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(encoding="utf-8")
BUILD = cli.build_street_directory_road_layers  # el original, antes de cualquier monkeypatch
LICENSE = "CC BY 4.0 Comunidad de Madrid"
ATTRIBUTION = (
    "Comunidad de Madrid. Instituto de Estadística, Callejero de la Comunidad de Madrid (CC BY 4.0)"
)
FEATURE_KEYS = {"cdvial", "tipo_via", "nombre", "municipio", "criterio"}
DBF_VALUES = ("Huerta Vieja", "04300001", "Valdelobos", "Cmno", "Camino del Cementerio")


def run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    callejero_get: HttpGet,
    *args: str,
    ign_get: HttpGet | None = None,
) -> tuple[int, str, str]:
    ign = ign_get if ign_get is not None else FakeIgnHttp()

    def patched(cache: Path, offline: bool, codes: list[str]) -> Any:
        return BUILD(
            cache,
            offline,
            codes,
            ign_http_get=ign,
            callejero_http_get=callejero_get,
            today=lambda: TODAY,
            sleep=lambda _: None,
        )

    monkeypatch.setattr(cli, "build_street_directory_road_layers", patched)
    monkeypatch.setattr(sys, "argv", ["parcel-intel", "callejero-caminos-municipios", *args])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    out, err = capsys.readouterr()
    code = exit_info.value.code
    assert isinstance(code, int)
    return code, out, err


def dirs(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "raw", tmp_path / "derived"


def layer_args(cache: Path, salida: Path, *extra: str) -> list[str]:
    return ["--cache", str(cache), "--salida", str(salida), *extra]


def read_layer(salida: Path, ine: str = "28043") -> Any:
    return json.loads((salida / f"{ine}.geojson").read_text(encoding="utf-8"))


def by_cdvial(layer: Any) -> dict[str, Any]:
    return {f["properties"]["cdvial"]: f for f in layer["features"]}


def cache_entry(cache: Path, url: str) -> Path:
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return cache / "callejero_madrid" / key[:2] / f"{key}.json"


def populate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> tuple[Path, Path]:
    cache, salida = dirs(tmp_path)
    code, _, err = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, salida, "--municipio", "28043", "--municipio", "28052"),
    )
    assert code == 0, err
    return cache, salida


def test_ca1_url_del_zip_desde_el_feed_y_cache_inmutable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado el feed ATOM de servicio (extracto grabado) y el del dataset (fixtures), cuando se
    resuelve la descarga, entonces la URL del ZIP sale del feed, debe ser de
    `https://idem.comunidad.madrid/` y se cachea inmutable en `data/raw/callejero_madrid/` con
    su sha256. Con `--sin-red` solo se lee la caché, y un hueco dice qué falta (feed de
    servicio, feed del dataset o ZIP) y su URL."""
    cache, salida = dirs(tmp_path)
    fake = FakeIdem(resources())
    code, _, err = run(
        monkeypatch, capsys, fake, *layer_args(cache, salida, "--municipio", "28043")
    )
    assert code == 0, err
    assert fake.calls == [SERVICE_FEED_URL, DATASET_FEED_URL, ZIP_URL]
    assert ZIP_URL.startswith("https://idem.comunidad.madrid/")
    zip_bytes = resources()[ZIP_URL]
    sidecar = json.loads(cache_entry(cache, ZIP_URL).read_text(encoding="utf-8"))
    assert sidecar["sha256"] == hashlib.sha256(zip_bytes).hexdigest()
    assert sidecar["url"] == ZIP_URL
    assert read_layer(salida)["properties"]["procedencia"]["sha256"] == sidecar["sha256"]

    # Sin red: solo la caché (otra IDEM distinta no cambia nada: no se llama).
    with no_network():
        code, _, err = run(
            monkeypatch,
            capsys,
            refuse_network,
            *layer_args(cache, tmp_path / "otra", "--municipio", "28043", "--sin-red"),
            ign_get=refuse_network,
        )
    assert code == 0, err

    for url, resource in (
        (ZIP_URL, "ZIP"),
        (DATASET_FEED_URL, "feed del dataset"),
        (SERVICE_FEED_URL, "feed de servicio"),
    ):
        cache_entry(cache, url).unlink()
        hole = tmp_path / f"hueco-{resource}"
        code, _, err = run(
            monkeypatch,
            capsys,
            refuse_network,
            *layer_args(cache, hole, "--municipio", "28043", "--sin-red"),
            ign_get=refuse_network,
        )
        assert code == 1
        assert f"falta en la caché el {resource} ({url})" in err
        assert not hole.exists()


def test_ca2_dbf_en_cp850_y_lista_blanca(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un Shapefile sintético con viales de varios municipios, cuando se lee, entonces el
    DBF se descodifica en **CP850**: `C¤ada` (byte `0xA4`) sale `Cñada` y su `tipo_via` es
    «Cañada»; un nombre con el byte `0xA2` sale con «ó». Solo salen, por lista blanca,
    `cdvial`, `tipo_via` (normalizado), `nombre` (`DSVIAL`), `municipio` (INE de 5 dígitos desde
    `CDMUNICIPI`) y la geometría; ningún otro campo del DBF (los señuelos de `DSVIAL_NOR`,
    `DSPART` y `CDVIAL_INE` no aparecen en el derivado)."""
    _, salida = populate(monkeypatch, capsys, tmp_path)
    layer = read_layer(salida)
    roads = by_cdvial(layer)
    canada = roads["04300004"]["properties"]
    assert canada["tipo_via"] == "Cañada"
    assert canada["nombre"] == "de Chinchón"
    assert roads["04300005"]["properties"]["nombre"] == "Cañada Morena"
    assert read_layer(salida, "28052")["features"][0]["properties"]["nombre"] == "Cañada"
    for feature in layer["features"]:
        assert set(feature["properties"]) == FEATURE_KEYS
        assert feature["properties"]["municipio"] == "28043"
    text = "".join(p.read_text("utf-8") for p in sorted(salida.iterdir()))
    for decoy in gen.DECOYS:
        assert decoy.decode("ascii") not in text
    for field in ("DSVIAL_NOR", "DSPART", "CDVIAL_INE", "CDID", "TIPOLOGIA", "GEOMETRY1_"):
        assert field not in text
    assert "¤" not in text and "¢" not in text


def test_ca3_criterio_por_tipo_y_por_nombre(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado el conjunto, cuando se filtra, entonces es camino un vial cuyo `CDTVIA`
    (descodificado en CP850) ∈ {`Cmno`, `Vreda`, `Cñada`, `Senda`, `Crril`, `Pista`} **o** cuyo
    nombre contiene como palabra entera (sin tildes ni mayúsculas) `camino`, `vereda`,
    `cañada`, `cordel`, `colada`, `senda`, `carril`, `pista`, `azagador`, `trocha`,
    `abrevadero` o `descansadero`. Cada feature anota `criterio` = `tipo` | `nombre` |
    `tipo_y_nombre`. Un vial de tipo `Calle` llamado «Camino del Cementerio» entra; uno llamado
    «Calle Mayor» no; «Caminos Nuevos» no entra (no es la palabra entera). Sobre
    `calles_ambito_caminos.csv` (cada texto se vuelve a descodificar con
    `texto.encode("latin-1").decode("cp850")`), por municipio: `tipo` + `tipo_y_nombre` = la
    columna «por tipo» de `REGISTRY.md` (97 en Colmenar de Oreja, etc.); `nombre` = la columna
    «por nombre» (6 en Colmenar, etc.); el recuento de `tipo_y_nombre` lo da el código y se
    fija en el test."""
    _, salida = populate(monkeypatch, capsys, tmp_path)
    roads = by_cdvial(read_layer(salida))
    assert roads["04300006"]["properties"]["criterio"] == "nombre"
    assert roads["04300006"]["properties"]["tipo_via"] == "Calle"
    assert roads["04300005"]["properties"]["criterio"] == "tipo_y_nombre"
    assert roads["04300001"]["properties"]["criterio"] == "tipo"
    assert "04300007" not in roads  # Calle «Calle Mayor»
    assert "04300008" not in roads  # Calle «Caminos Nuevos»

    counts: dict[str, dict[str, int]] = {}
    with (FIXTURES / "calles_ambito_caminos.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            tipo = row["CDTVIA"].encode("latin-1").decode("cp850")
            nombre = row["DSVIAL"].encode("latin-1").decode("cp850")
            criterion = classify_road(tipo, nombre)
            assert criterion is not None
            per = counts.setdefault("28" + row["CDMUNICIPI"], {c.value: 0 for c in RoadCriterion})
            per[criterion.value] += 1
    table = registry_rows()
    assert set(counts) == set(table)
    for ine, expected in table.items():
        got = counts[ine]
        assert got["tipo"] + got["tipo_y_nombre"] == expected["por_tipo"], ine
        # El CSV de #584 se filtró con Latin-1: no trae los viales cuyo único motivo es
        # «Ca¤ada» en el nombre. Por eso se compara con la columna de #584.
        assert got["nombre"] == expected["por_nombre_584"], ine
    assert {ine: got["tipo_y_nombre"] for ine, got in counts.items()} == {
        "28043": 1,
        "28013": 0,
        "28052": 0,
        "28019": 2,
        "28170": 0,
        "28180": 1,
        "28157": 0,
    }


def test_ca4_multilinestring_recortada_y_manda_cdmunicipi(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un vial multiparte, cuando se escribe, entonces la feature es una `MultiLineString`
    en EPSG:25830 con el id `<ine>-<cdvial>` (siempre `MultiLineString`, también con una sola
    parte), recortada con el límite del IGN del municipio. Manda `CDMUNICIPI`: un vial que cruza
    el límite se recorta y la parte de fuera no pasa al vecino. Un vial de dos partes, una
    dentro y otra fuera, sale con una sola parte. Una geometría vacía tras recortar se descarta
    y se cuenta (`descartados_fuera_del_termino`)."""
    _, salida = populate(monkeypatch, capsys, tmp_path)
    layer = read_layer(salida)
    assert layer["crs"]["properties"]["name"] == "urn:ogc:def:crs:EPSG::25830"
    roads = by_cdvial(layer)
    for cdvial, feature in roads.items():
        assert feature["id"] == f"28043-{cdvial}"
        assert feature["geometry"]["type"] == "MultiLineString"
    assert len(roads["04300001"]["geometry"]["coordinates"]) == 2
    assert len(roads["04300002"]["geometry"]["coordinates"]) == 1
    assert "043A0003" not in roads
    assert layer["properties"]["resumen"]["descartados_fuera_del_termino"] == 1

    colmenar = Polygon(
        next(b for b in municipal_boundaries() if b.ine_code == "28043").geometry.rings[0]
    ).buffer(0.05)
    crossing = MultiLineString(roads["04300010"]["geometry"]["coordinates"])
    assert colmenar.covers(crossing)
    raw_crossing = gen.RECORDS[9].parts[0]
    original = sum(
        ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        for (x1, y1), (x2, y2) in zip(raw_crossing, raw_crossing[1:], strict=False)
    )
    assert 0 < crossing.length < original - 100
    for feature in roads.values():
        assert colmenar.covers(MultiLineString(feature["geometry"]["coordinates"]))
    neighbour = by_cdvial(read_layer(salida, "28052"))
    assert set(neighbour) == {"05200001"}


def test_ca5_municipio_sin_caminos_escribe_capa_vacia(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un municipio con viales pero sin ninguno de camino, cuando se procesa, entonces sale
    «sin caminos en el callejero» y escribe una capa vacía con procedencia; no es fallo. Se usa
    siempre `Callejero_CM.zip` (los ZIP municipales de Valdelaguna, Villaconejos y Villarejo de
    Salvanés no traen `GDIE_G_CALLES`). Un municipio pedido del que el ZIP no trae **ningún**
    vial sí es fallo (CA6)."""
    cache, salida = dirs(tmp_path)
    fake = FakeIdem(resources())
    code, out, err = run(
        monkeypatch, capsys, fake, *layer_args(cache, salida, "--municipio", "28170")
    )
    assert code == 0, err
    assert "28170 Villaconejos" in out and "  sin caminos en el callejero" in out
    assert ZIP_URL in fake.calls and all("Por_Municipios" not in url for url in fake.calls)
    layer = read_layer(salida, "28170")
    assert layer["features"] == []
    assert layer["properties"]["procedencia"]["url"] == ZIP_URL
    assert layer["properties"]["procedencia"]["licencia"] == LICENSE
    assert layer["properties"]["resumen"]["viales_municipio"] == 2
    assert layer["properties"]["resumen"]["caminos"] == 0

    code, _, err = run(
        monkeypatch,
        capsys,
        FakeIdem(resources()),
        *layer_args(cache, tmp_path / "x", "--municipio", "28013"),
    )
    assert code == 1
    assert "no trae ningún vial de 28013" in err
    assert not (tmp_path / "x").exists()


def _incoherent_zips() -> dict[str, tuple[bytes, str]]:
    duplicated = gen.with_record(1, cdvial=b"04300001")
    return {
        "sin_shp": (gen.build_zip(drop=("shp",)), "GDIE_G_CALLES.SHP"),
        "sin_dbf": (gen.build_zip(drop=("dbf",)), "GDIE_G_CALLES.DBF"),
        "cdvial_repetido": (gen.build_zip(duplicated), "CDVIAL repetidos"),
        "cdvial_otra_forma": (
            gen.build_zip(gen.with_record(0, cdvial=b"0430-001")),
            "CDVIAL sin la forma esperada",
        ),
        "no_polyline": (gen.build_zip(gen.with_record(0, shape_type=5)), "no PolyLine"),
        "cabecera_no_polyline": (gen.build_zip(header_shape_type=5), "no PolyLine"),
        "forma_nula": (gen.build_zip(gen.with_record(0, shape_type=0)), "no PolyLine"),
        "registros_distintos": (gen.build_zip(extra_dbf_records=1), "registros"),
        "prj_geograficas": (gen.build_zip(prj=gen.GEOGRAPHIC_PRJ), "ETRS89 / UTM huso 30N"),
    }


@pytest.mark.parametrize("case", sorted(_incoherent_zips()))
def test_ca6_zip_incoherente_falla_todo_o_nada(
    case: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Dado un ZIP incoherente (sin `GDIE_G_CALLES`, `CDVIAL` repetido o con otra forma,
    geometría no `PolyLine`, forma nula, registros distintos en `.shp` y `.dbf`, `.prj` que no
    es ETRS89 / UTM 30N, ningún vial de un municipio pedido) o un municipio fuera de los 7
    pedido con `--municipio`, cuando se procesa, entonces falla todo o nada: sale con 1, no
    escribe ningún fichero y el mensaje nombra el motivo sin repetir valores del DBF. El
    municipio fuera del ámbito falla antes de pedir nada."""
    zip_bytes, reason = _incoherent_zips()[case]
    cache, salida = dirs(tmp_path)
    code, out, err = run(
        monkeypatch,
        capsys,
        FakeIdem(resources(zip_bytes)),
        *layer_args(cache, salida, "--municipio", "28043", "--municipio", "28170"),
    )
    assert code == 1
    assert reason in err
    assert not salida.exists()
    for value in DBF_VALUES:
        assert value not in err and value not in out


def test_ca6_municipio_fuera_del_ambito_falla_antes_de_pedir_nada(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado un municipio fuera de los 7 pedido con `--municipio`, cuando se procesa, entonces
    sale con 1 sin escribir y antes de pedir nada."""
    cache, salida = dirs(tmp_path)
    with no_network():
        code, _, err = run(
            monkeypatch,
            capsys,
            refuse_network,
            *layer_args(cache, salida, "--municipio", "28043", "--municipio", "28079"),
            ign_get=refuse_network,
        )
    assert code == 1
    assert "28079 no es uno de los 7 municipios del ámbito" in err
    assert not salida.exists() and not cache.exists()


def test_ca7_procedencia_y_reproducible(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado el derivado, cuando se escribe, entonces lleva procedencia (fuente, URL, fecha de
    descarga, sha256 del ZIP, fecha del dato, licencia literal «CC BY 4.0 Comunidad de Madrid»
    **leída del `<rights>` del feed del dataset**, atribución «Comunidad de Madrid. Instituto de
    Estadística, Callejero de la Comunidad de Madrid (CC BY 4.0)» y el aviso «meramente
    orientativo»), `redistribucion: solo_uso_interno`, y es reproducible byte a byte (dos
    ejecuciones con la misma caché dan los mismos bytes)."""
    cache, salida = populate(monkeypatch, capsys, tmp_path)
    properties = read_layer(salida)["properties"]
    provenance = properties["procedencia"]
    assert provenance == {
        "fuente": "callejero_madrid",
        "url": ZIP_URL,
        "fecha_descarga": TODAY.isoformat(),
        "licencia": LICENSE,
        "redistribucion": "solo_uso_interno",
        "sha256": hashlib.sha256(resources()[ZIP_URL]).hexdigest(),
        "fecha_dato": "2026-01-28T15:00:00Z",
        "atribucion": ATTRIBUTION,
    }
    assert "meramente orientativo" in properties["aviso"]
    assert "meramente orientativo" in properties["aviso_fuente"]
    assert properties["metodo"]["validado"] is False

    # La licencia es la leída del feed: con otro <rights> no se escribe nada (CA10).
    assert f"<rights>{LICENSE}</rights>".encode() in DATASET_FEED

    again = tmp_path / "otra"
    code, _, err = run(
        monkeypatch,
        capsys,
        refuse_network,
        *layer_args(cache, again, "--municipio", "28043", "--municipio", "28052", "--sin-red"),
        ign_get=refuse_network,
    )
    assert code == 0, err
    for ine in ("28043", "28052"):
        name = f"{ine}.geojson"
        assert (salida / name).read_bytes() == (again / name).read_bytes()


def test_ca8_no_se_publica_ni_entra_en_el_kit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Dado `publicar-capas` y el kit de campo, cuando se pide `callejero_caminos`, entonces no
    existe: `--capa callejero_caminos` lo rechaza el analizador, no está en `PUBLISHED_LAYERS`
    ni en `INDEXED_LAYER_IDS`, y un `site/datos/callejero_caminos/<ine>.geojson` plantado en la
    entrada del kit no se lee (test que lo comprueba)."""
    _, derived = populate(monkeypatch, capsys, tmp_path)
    parser = cli._build_parser()
    site = tmp_path / "site"
    with pytest.raises(SystemExit) as rejected:
        parser.parse_args(
            [
                "publicar-capas",
                "--municipio",
                "28043",
                "--capa",
                "callejero_caminos",
                "--salida",
                str(site),
            ]
        )
    assert rejected.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    assert not site.exists()
    assert "callejero_caminos" not in PUBLISHED_LAYERS
    assert "callejero_caminos" not in INDEXED_LAYER_IDS

    entrada = tmp_path / "entrada"
    shutil.copytree(KIT_FIXTURES, entrada)
    (entrada / "callejero_caminos").mkdir()
    shutil.copyfile(derived / "28043.geojson", entrada / "callejero_caminos" / "28043.geojson")
    salida = tmp_path / "kit"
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
    written = "".join(p.read_text("utf-8") for p in sorted(salida.rglob("*")) if p.is_file())
    assert written
    assert "callejero" not in written.lower()
    assert "Huerta Vieja" not in written and "04300001" not in written
    assert not (salida / "callejero_caminos").exists()


def registry_rows() -> dict[str, dict[str, int]]:
    """Tabla de cobertura del Callejero en `REGISTRY.md`, por INE."""
    section = REGISTRY.split("### Cobertura en los 7 municipios del ámbito", 1)[1]
    section = section.split("\n### ", 1)[0]
    rows: dict[str, dict[str, int]] = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not (line.startswith("|") and len(cells) >= 9 and re.fullmatch(r"28\d{3}", cells[1])):
            continue

        def first_int(cell: str) -> int:
            match = re.match(r"\d+", cell)
            assert match is not None, cell
            return int(match.group(0))

        rows[cells[1]] = {
            "viales": first_int(cells[2]),
            "por_tipo": first_int(cells[3]),
            "por_nombre": first_int(cells[4]),
            "tipo_y_nombre": first_int(cells[7]),
            "por_nombre_584": first_int(cells[8]),
        }
    assert len(rows) == 7
    return rows


REAL_CACHE = RAIZ / "data" / "raw"


@pytest.mark.integration
@pytest.mark.skipif(
    not cache_entry(REAL_CACHE, ZIP_URL).exists(),
    reason="sin Callejero_CM.zip en data/raw/callejero_madrid (pasada real: local)",
)
def test_ca9_recuentos_reales_del_ambito(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """[integración] Dado el ZIP real de 32 MB en la caché, cuando se ejecuta
    `callejero-caminos-municipios --ambito`, entonces los recuentos por municipio y criterio
    coinciden con la tabla de `REGISTRY.md`. Esa tabla se **recalcula** con este código (CP850)
    y se corrige en la misma PR, con una nota del cambio respecto a #584. La IDEM respondió
    desde Actions al arquitecto el 2026-12-05 (sha256 `f969a4fc…` igual al de #584): el
    desarrollador hace la pasada real en su sesión. Si no puede, queda `pendiente-local` y el
    test se salta sin la caché."""
    salida = tmp_path / "derived"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "parcel-intel",
            "callejero-caminos-municipios",
            "--ambito",
            "--sin-red",
            "--cache",
            str(REAL_CACHE),
            "--salida",
            str(salida),
        ],
    )
    with no_network(), pytest.raises(SystemExit) as exit_info:
        cli.main()
    _, err = capsys.readouterr()
    assert exit_info.value.code == 0, err
    for ine, row in registry_rows().items():
        summary = read_layer(salida, ine)["properties"]["resumen"]
        per = summary["por_criterio"]
        assert summary["viales_municipio"] == row["viales"], ine
        assert per["tipo"] + per["tipo_y_nombre"] == row["por_tipo"], ine
        assert per["nombre"] == row["por_nombre"], ine
        assert per["tipo_y_nombre"] == row["tipo_y_nombre"], ine
        assert summary["descartados_fuera_del_termino"] == 0, ine


def _service_feed_without_calles() -> bytes:
    return re.sub(rb"<entry><!--CALLEJERO-->.*?</entry>", b"", SERVICE_FEED, count=1, flags=re.S)


def _service_feed_twice() -> bytes:
    entry = re.search(rb"<entry><!--CALLEJERO-->.*?</entry>", SERVICE_FEED, re.S)
    assert entry is not None
    return SERVICE_FEED.replace(b"</feed>", entry.group(0) + b"</feed>")


def _feed_cases() -> dict[str, tuple[bytes, bytes, str]]:
    outside = b"https://example.org/"
    shp_link = re.search(rb'<link rel="section"[^>]*/>', DATASET_FEED)
    assert shp_link is not None
    return {
        "sin_entrada": (
            _service_feed_without_calles(),
            DATASET_FEED,
            "exactamente una entrada IDEM_GDIE_G_CALLES (0)",
        ),
        "dos_entradas": (
            _service_feed_twice(),
            DATASET_FEED,
            "exactamente una entrada IDEM_GDIE_G_CALLES (2)",
        ),
        "feed_dataset_fuera": (
            SERVICE_FEED.replace(
                b'rel="alternate" href="https://idem.comunidad.madrid/',
                b'rel="alternate" href="' + outside,
            ),
            DATASET_FEED,
            "al feed del dataset apunta fuera",
        ),
        "zip_fuera": (
            SERVICE_FEED,
            DATASET_FEED.replace(
                b'rel="section" href="https://idem.comunidad.madrid/',
                b'rel="section" href="' + outside,
            ),
            "al ZIP apunta fuera",
        ),
        "sin_enlace_shp": (
            SERVICE_FEED,
            DATASET_FEED.replace(shp_link.group(0), b""),
            "exactamente un enlace application/x-shapefile (0)",
        ),
        "dos_enlaces_shp": (
            SERVICE_FEED,
            DATASET_FEED.replace(shp_link.group(0), shp_link.group(0) * 2),
            "exactamente un enlace application/x-shapefile (2)",
        ),
        "rights_distinto": (
            SERVICE_FEED,
            DATASET_FEED.replace(
                b"<rights>CC BY 4.0 Comunidad de Madrid</rights>",
                b"<rights>CC BY-NC 4.0 Comunidad de Madrid</rights>",
            ),
            "<rights>",
        ),
    }


@pytest.mark.parametrize("case", sorted(_feed_cases()))
def test_ca10_feeds_incoherentes_fallan_todo_o_nada(
    case: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Dado el feed de servicio sin la entrada `IDEM_GDIE_G_CALLES` o con dos, un enlace (al
    feed del dataset o al ZIP) fuera de `https://idem.comunidad.madrid/`, un feed del dataset
    sin exactamente un enlace `application/x-shapefile` o un `<rights>` distinto del literal,
    cuando se resuelve la descarga, entonces falla todo o nada (sale con 1, no escribe)
    nombrando el motivo."""
    service, dataset, reason = _feed_cases()[case]
    served = resources(service_feed=service, dataset_feed=dataset)
    served[DATASET_FEED_URL.replace("https://idem.comunidad.madrid/", "https://example.org/")] = (
        dataset
    )
    cache, salida = dirs(tmp_path)
    fake = FakeIdem(served)
    code, _, err = run(
        monkeypatch, capsys, fake, *layer_args(cache, salida, "--municipio", "28043")
    )
    assert code == 1
    assert "Callejero: feed no válido" in err and reason in err
    assert not salida.exists()
    assert not any("example.org" in url for url in fake.calls)
