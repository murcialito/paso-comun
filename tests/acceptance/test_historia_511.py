"""Historia #511: tabla INE → código de Catastro de los 7 municipios del ámbito.

Todo sin red salvo CA6 (`integration` + `fuera_de_ci`, se salta sin `PASO_COMUN_CATASTRO_REAL=1`):
las respuestas de Catastro son las fixtures SINTÉTICAS de `tests/fixtures/caminos/` (#46) y el
límite del IGN, la fixture `ign_au_ambito_7_municipios.xml`. Hoy los seis códigos coinciden con el
INE; para que un error que los confunda no pase inadvertido, CA8 y CA10 sustituyen la tabla con
`monkeypatch` por una entrada sintética cuyo código de Catastro difiere del INE.
"""

from __future__ import annotations

import dataclasses
import json
import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from parcel_intel.adapters.catastro.client import DNPPP_URL, WFS_PARCEL_URL
from parcel_intel.adapters.ign_admin_units import IgnAdministrativeUnitsAdapter
from parcel_intel.application import publish_candidates
from parcel_intel.application.cadastral_shapefile_report import (
    BuildCadastralShapefileReportUseCase,
)
from parcel_intel.cli import main
from parcel_intel.domain import cadastre_codes
from parcel_intel.domain.cadastral_road import CadastralRoadLayer
from parcel_intel.domain.cadastre_codes import (
    CADASTRE_MUNICIPALITIES,
    CadastreCodeStatus,
    CadastreMunicipality,
    check_cadastre_table,
)
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES, MunicipalBoundary
from parcel_intel.domain.published_candidate import CANDIDATE_PUBLISHABLE_MUNICIPALITIES
from tests.acceptance.test_historia_170 import _publicar, _snapshot
from tests.caminos_catastro_support import TODAY, WINDOW, FixtureCatastroHttp
from tests.cut_signal_support import Boundaries
from tests.fixtures.catastro_shapefile import generar
from tests.network_guard import no_network

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).parents[2]
IGN_FIXTURE = ROOT / "tests" / "fixtures" / "caminos" / "ign_au_ambito_7_municipios.xml"
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
SIX = ("28013", "28019", "28052", "28157", "28170", "28180")
FEED_URL = "https://www.catastro.hacienda.gob.es/INSPIRE/CadastralParcels/28/ES.SDGC.CP.atom_28.xml"
WINDOW_ARG = ",".join(f"{v:g}" for v in WINDOW)
REAL_BUILD_LAYER = main.build_cadastral_road_layer
REAL_BUILD_SHAPEFILE = main.build_cadastral_shapefile_report


def _run(argv: list[str]) -> int:
    with no_network():
        args = main._build_parser().parse_args(argv)
        code: int = args.func(args)
    return code


def _entry(ine: str) -> CadastreMunicipality:
    return next(e for e in CADASTRE_MUNICIPALITIES if e.ine_code == ine)


def _swap_table(monkeypatch: pytest.MonkeyPatch, *entries: CadastreMunicipality) -> None:
    monkeypatch.setattr(cadastre_codes, "CADASTRE_MUNICIPALITIES", tuple(entries))


def _synthetic_aranjuez() -> CadastreMunicipality:
    """Entrada sintética: INE de Aranjuez, código de Catastro 28043 (el de la fixture WFS)."""
    return CadastreMunicipality(
        ine_code="28013",
        cadastre_code="28043",
        name="Aranjuez",
        cadastre_name="NOMBRE SINTETICO",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="sintética",
    )


def _fixture_layer(monkeypatch: pytest.MonkeyPatch) -> FixtureCatastroHttp:
    http = FixtureCatastroHttp()

    def layer(
        provincia: str, municipio: str, codigo: str, bbox: BBox, cache_dir: Path, offline: bool
    ) -> CadastralRoadLayer:
        return REAL_BUILD_LAYER(
            provincia,
            municipio,
            codigo,
            bbox,
            cache_dir,
            offline,
            http_get=http,
            today=lambda: TODAY,
            sleep=lambda _s: None,
        )

    monkeypatch.setattr(main, "build_cadastral_road_layer", layer)
    return http


def test_ca1_una_entrada_por_municipio_del_ambito() -> None:
    """CA1. Dado el dominio, cuando se consulta la tabla de códigos de Catastro, entonces hay una
    entrada por cada uno de los 7 municipios de `HITO_MUNICIPALITY_CODES` con código INE, código de
    Catastro, nombre (el del límite del IGN) y estado (`verificado` | `pendiente_local`); un test
    falla si falta un municipio del ámbito o sobra uno."""
    assert sorted(e.ine_code for e in CADASTRE_MUNICIPALITIES) == sorted(HITO_MUNICIPALITY_CODES)
    for entry in CADASTRE_MUNICIPALITIES:
        assert entry.cadastre_code is not None and len(entry.cadastre_code) == 5
        assert entry.name
        assert entry.status in (CadastreCodeStatus.VERIFIED, CadastreCodeStatus.PENDING_LOCAL)
    with pytest.raises(ValueError, match="faltan 28157"):
        check_cadastre_table(CADASTRE_MUNICIPALITIES[:-1])
    extra = dataclasses.replace(CADASTRE_MUNICIPALITIES[0], ine_code="28002", cadastre_code="28002")
    with pytest.raises(ValueError, match="sobran 28002"):
        check_cadastre_table((*CADASTRE_MUNICIPALITIES, extra))


def test_ca2_colmenar_verificado_y_los_seis_pendientes() -> None:
    """CA2. Dado Colmenar (`28043`), cuando se consulta, entonces consta `verificado` con la
    procedencia ya registrada (ADR 0028). Los otros seis constan `pendiente_local` mientras el
    fundador no pase la comprobación.

    Pasada en local el 2026-12-05 y el 2026-12-10 (CA6, `REGISTRY.md`): desde el 2026-12-10 los seis
    constan `verificado` y su procedencia cita la comprobación."""
    colmenar = _entry("28043")
    assert colmenar.status is CadastreCodeStatus.VERIFIED
    assert colmenar.cadastre_code == "28043"
    assert "ADR 0028" in colmenar.evidence and "#37" in colmenar.evidence
    for ine in SIX:
        assert _entry(ine).status is CadastreCodeStatus.VERIFIED, ine
        assert "CA6 de #511" in _entry(ine).evidence, ine


def test_ca3_pendiente_usa_la_tabla_y_avisa(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. *(precisado por el arquitecto)* Dado un municipio `pendiente_local`, cuando un comando
    que necesita el código de Catastro lo pide, entonces usa el código de la tabla (nunca el INE por
    defecto) y avisa en stderr de que está sin verificar. Los comandos que **necesitan** el código
    son los que lo usan para filtrar o casar datos de Catastro: `catastro-caminos` (por `--codigo`,
    que pasa a ser el INE del ámbito: filtro de referencias, nombre del fichero y `Consulta_DNPPP`)
    y `catastro-shapefile-informe --comparar` (casa el código de Catastro de la descarga con el
    límite del IGN por INE). Un municipio fuera de la tabla falla con 1 y un mensaje claro, sin
    pedir nada a la red ni a la caché; uno `desconocido` también. Colmenar se comporta como hoy: sus
    tests y fixtures no cambian y las peticiones de `catastro-caminos` (WFS y DNPPP) tienen los
    mismos parámetros, así que la caché sigue valiendo."""
    # Pendiente: código de la tabla y aviso en stderr.
    http = _fixture_layer(monkeypatch)
    _swap_table(monkeypatch, _synthetic_aranjuez())
    out = tmp_path / "out"
    argv = ["catastro-caminos", "--codigo", "28013", "--bbox", WINDOW_ARG]
    paths = ["--cache-dir", str(tmp_path / "c1"), "--salida", str(out)]
    assert _run([*argv, *paths]) == 0
    captured = capsys.readouterr()
    assert (
        "aviso 28013 Aranjuez: código de Catastro 28043 sin verificar (pendiente_local)"
        in captured.err
    )
    assert "28043 NOMBRE SINTETICO" in captured.out  # el código del filtro es el de la tabla
    assert "caminos: 4" in captured.out
    assert http.calls

    # Fuera de la tabla y desconocido: 1, sin red ni caché.
    unknown = dataclasses.replace(
        _synthetic_aranjuez(), cadastre_code=None, status=CadastreCodeStatus.UNKNOWN
    )
    _swap_table(monkeypatch, unknown)
    http.calls.clear()
    cache = tmp_path / "c2"
    for codigo, message in (
        (
            "28002",
            "municipio 28002 fuera de la tabla de códigos de Catastro del ámbito (28013, "
            "28040, 28147, 28091)",
        ),
        ("28013", "código de Catastro de 28013 desconocido; ver REGISTRY.md"),
    ):
        argv = ["catastro-caminos", "--codigo", codigo, "--cache-dir", str(cache)]
        assert _run([*argv, "--cache", str(tmp_path / "ign"), "--salida", str(out)]) == 1
        assert message in capsys.readouterr().err
    assert http.calls == []
    assert not cache.exists() and not (tmp_path / "ign").exists()


def test_ca3_colmenar_mismos_parametros_y_sin_aviso(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3 (Colmenar se comporta como hoy). Con y sin `--provincia`/`--municipio`, las peticiones
    WFS y DNPPP de `catastro-caminos --codigo 28043` son las mismas, el fichero es idéntico y no hay
    aviso en stderr."""
    runs: list[tuple[list[tuple[str, dict[str, str]]], bytes]] = []
    for extra in (["--provincia", "MADRID", "--municipio", "COLMENAR DE OREJA"], []):
        http = _fixture_layer(monkeypatch)
        out = tmp_path / f"out{len(runs)}"
        argv = ["catastro-caminos", "--codigo", "28043", "--bbox", WINDOW_ARG, *extra]
        assert (
            _run([*argv, "--cache-dir", str(tmp_path / f"c{len(runs)}"), "--salida", str(out)]) == 0
        )
        assert "aviso" not in capsys.readouterr().err
        runs.append((list(http.calls), (out / "28043.geojson").read_bytes()))
    assert runs[0] == runs[1]
    dnppp = [params for url, params in runs[0][0] if url == DNPPP_URL]
    assert dnppp and all(
        p["Provincia"] == "MADRID" and p["Municipio"] == "COLMENAR DE OREJA" for p in dnppp
    )
    assert any(url == WFS_PARCEL_URL for url, _ in runs[0][0])


@pytest.mark.parametrize(
    "command",
    [
        "candidatos-corte",
        "estrechamiento-via-pecuaria",
        "parcela-en-franja",
        "zona-edificada",
    ],
)
def test_ca3b_comandos_por_teselas_no_consultan_la_tabla(
    command: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """CA3b. *(nuevo)* Dados `candidatos-corte`, `estrechamiento-via-pecuaria`, `parcela-en-franja`,
    `zona-edificada` y `catastro-poligonos`, cuando se ejecutan, entonces su comportamiento no
    cambia: piden Catastro por teselas del límite del IGN (por INE) y el código no entra en ninguna
    petición (`get_parcels_in_bbox` no lo usa y no llaman a DNPPP). No consultan la tabla ni avisan,
    y sus tests con códigos fuera del ámbito (p. ej. `28002` en #243 y #443) siguen igual. Lo dice
    el ADR (enmienda del 0028)."""

    def no_table(*_args: object) -> object:
        raise AssertionError(f"{command} no debe consultar la tabla de códigos de Catastro")

    for name in ("cadastre_municipality", "cadastre_code_for", "resolve_cadastre_municipality"):
        monkeypatch.setattr(main, name, no_table)
    argv = [command, "--municipio", "28002", "--sin-red", "--cache", str(tmp_path / "raw")]
    _run([*argv, "--salida", str(tmp_path / "salida")])  # sin la tabla; el resultado no importa
    assert "sin verificar" not in capsys.readouterr().err


def test_ca3b_catastro_poligonos_no_consulta_la_tabla(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA3b (`catastro-poligonos`): no consulta la tabla, tampoco con un código fuera del ámbito."""

    def no_table(*_args: object) -> object:
        raise AssertionError("catastro-poligonos no debe consultar la tabla")

    for name in ("cadastre_municipality", "cadastre_code_for", "resolve_cadastre_municipality"):
        monkeypatch.setattr(main, name, no_table)
    argv = ["catastro-poligonos", "--codigo", "28002", "--bbox", WINDOW_ARG, "--sin-red"]
    _run([*argv, "--cache-dir", str(tmp_path / "c")])


def test_ca4_publicar_solo_verificados(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Dado `publicar-candidatos`, cuando se pide un municipio, entonces solo se acepta uno
    `verificado` (el mismo conjunto que hoy publica `CANDIDATE_PUBLISHABLE_MUNICIPALITIES`, derivado
    ahora de la tabla); uno `pendiente_local` falla con 1 diciendo que falta verificar su código de
    Catastro. Pasar uno a `verificado` es un cambio de una línea en una PR del fundador tras la
    pasada local (CA6), sin tocar código."""
    verified = {
        e.ine_code: e.name
        for e in CADASTRE_MUNICIPALITIES
        if e.status is CadastreCodeStatus.VERIFIED
    }
    assert verified.items() <= dict(CANDIDATE_PUBLISHABLE_MUNICIPALITIES).items()
    assert {"28043", *SIX} <= set(verified)  # el piloto, desde el 2026-12-10
    # Un municipio pendiente sigue sin publicarse: tabla con los seis otra vez `pendiente_local`.
    _swap_table(
        monkeypatch,
        *(
            e
            if e.ine_code == "28043"
            else dataclasses.replace(e, status=CadastreCodeStatus.PENDING_LOCAL)
            for e in CADASTRE_MUNICIPALITIES
        ),
    )
    monkeypatch.setattr(
        publish_candidates,
        "CANDIDATE_PUBLISHABLE_MUNICIPALITIES",
        {"28043": "Colmenar de Oreja"},
    )
    site = tmp_path / "site"
    for ine in SIX:
        assert _publicar(site, ine) == 1
        err = capsys.readouterr().err
        assert (
            f"ERROR {ine}: solo se publican candidatos de municipios con código de Catastro" in err
        )
        assert "el código de Catastro de este municipio está sin verificar (pendiente_local)" in err
        assert _snapshot(site) == {}


def test_ca5_registry_con_los_seis_codigos() -> None:
    """CA5. `REGISTRY.md` gana una subsección con los seis códigos, la fuente de cada uno (documento
    primario leído, con URL y fecha de consulta; no un resultado de búsqueda) y su estado
    `pendiente-local`, y dice qué canales se consultaron y cuáles no se pudieron leer. Si un código
    no se puede determinar desde una fuente legible, la historia lo declara `desconocido` en la
    tabla en vez de suponerlo, y no se inventa."""
    text = REGISTRY.read_text(encoding="utf-8")
    section = text.split("### Códigos de Catastro del ámbito (#511)", 1)[1].split("\n### ", 1)[0]
    assert FEED_URL in section
    assert "2026-12-03" in section
    for ine in SIX:
        entry = _entry(ine)
        rows = [line for line in section.splitlines() if f"| {ine} |" in line]
        assert len(rows) == 1, ine
        assert f"| {entry.cadastre_code} |" in rows[0]
        assert f"{entry.cadastre_name}" in rows[0]
        assert "pendiente-local" in rows[0]
    assert "ovc.catastro.meh.es" in section  # canal no legible desde Actions
    assert "Comprobación local (CA6)" in section
    for entry in CADASTRE_MUNICIPALITIES:  # ninguno `desconocido`: todos leídos en el feed
        assert entry.status is not CadastreCodeStatus.UNKNOWN


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    os.environ.get("PASO_COMUN_CATASTRO_REAL") != "1",
    reason="CA6 se pasa en local contra Catastro real (PASO_COMUN_CATASTRO_REAL=1)",
)
@pytest.mark.parametrize("ine", SIX)
def test_ca6_wfs_real_devuelve_parcelas_del_termino(ine: str, tmp_path: Path) -> None:
    """CA6. [integración, `pendiente-local`, `fuera_de_ci`] Dado el servicio WFS de Catastro, cuando
    el fundador consulta una tesela de cada uno de los seis municipios con su código, entonces
    devuelve parcelas de ese término y no de otro; el resultado se anota en `REGISTRY.md` y los
    verificados pasan a `verificado` en una PR posterior suya. *(Precisado por el arquitecto)* La
    tesela es un cuadrado de 900 m centrado en un punto interior del límite del IGN
    (`representative_point`); se exige al menos una parcela con prefijo igual al código de la tabla
    y que **todas** las parcelas enteramente dentro del límite reducido 100 m hacia dentro lleven
    ese prefijo. Además, si la tesela trae una parcela rústica (sector `A`) del término, una
    `Consulta_DNPPP` con la provincia `MADRID` y el **nombre de Catastro** de la tabla la reconoce
    (no devuelve `lerr`). El test lleva `integration` + `fuera_de_ci`, se salta salvo con
    `PASO_COMUN_CATASTRO_REAL=1` y su docstring dice el comando local (LESSONS: no rompe CI y la PR
    lleva `pendiente-local`).

    Comando local (una sola línea):
    `PASO_COMUN_CATASTRO_REAL=1 uv run pytest -m "integration and fuera_de_ci"
    tests/acceptance/test_historia_511.py`
    """
    from shapely.geometry import Polygon

    from parcel_intel.adapters.catastro import client as catastro_client
    from parcel_intel.adapters.catastro.area_adapter import CatastroAreaAdapter
    from parcel_intel.adapters.ign_admin_units import client as ign_client
    from parcel_intel.adapters.raw_cache import CachedRawFetcher
    from parcel_intel.domain.cadastral_road import parse_rural_reference

    entry = _entry(ine)
    assert entry.cadastre_code is not None and entry.cadastre_name is not None
    [boundary] = IgnAdministrativeUnitsAdapter(
        main.AMBITO_HITO_BBOX_ETRS89, http_get=ign_client.default_http_getter
    ).get_municipal_boundaries([ine])
    outline = Polygon(boundary.geometry.rings[0])
    point = outline.representative_point()
    half = 450.0
    tile: BBox = (point.x - half, point.y - half, point.x + half, point.y + half)
    fetcher = CachedRawFetcher(catastro_client.default_http_getter, tmp_path, lambda: TODAY.today())
    adapter = CatastroAreaAdapter("MADRID", entry.cadastre_name, fetcher)
    parcels = adapter.get_parcels_in_bbox(tile)
    prefixes = [p.cadastral_reference[:5] for p in parcels]
    assert entry.cadastre_code in prefixes
    inner = outline.buffer(-100.0)
    # Solo las referencias rústicas llevan el código de municipio delante: las urbanas empiezan por
    # la manzana (p. ej. 12310…), así que una tesela que cae en el casco las traería sin prefijo
    # (pasada local del 2026-12-05 en 28019 y 28180).
    inside = [
        p
        for p in parcels
        if inner.contains(Polygon(p.geometry.rings[0]))
        and parse_rural_reference(p.cadastral_reference) is not None
    ]
    assert inside
    assert all(p.cadastral_reference.startswith(entry.cadastre_code) for p in inside)
    rural = [
        ref
        for p in parcels
        if (ref := parse_rural_reference(p.cadastral_reference)) is not None
        and ref.sector == "A"
        and ref.municipality_code == entry.cadastre_code
    ]
    if rural:
        adapter.get_land_use(rural[0])  # ParcelNotFoundError si DNPPP devuelve `lerr`


def test_ca7_notas_y_docstring_reflejan_la_tabla() -> None:
    """CA7. La nota `SHAPEFILE_CODE_NOTE` y el docstring de `CANDIDATE_PUBLISHABLE_MUNICIPALITIES`
    se actualizan para reflejar la tabla; `uv run pytest`, `mypy`, `ruff` y `lint-imports` en
    verde."""
    assert "CADASTRE_MUNICIPALITIES" in main.SHAPEFILE_CODE_NOTE
    assert "verificado solo en 28043" not in main.SHAPEFILE_CODE_NOTE
    source = (ROOT / "src" / "parcel_intel" / "domain" / "published_candidate.py").read_text(
        encoding="utf-8"
    )
    docstring = source.split("CANDIDATE_PUBLISHABLE_MUNICIPALITIES: Mapping", 1)[1].split(
        "# ---", 1
    )[0]
    assert "CADASTRE_MUNICIPALITIES" in docstring
    assert "exige ADR" not in docstring


def test_ca8_catastro_caminos_por_ine_con_codigo_de_catastro_distinto(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA8. *(nuevo)* Dado `catastro-caminos --codigo <ine>` sin `--provincia` ni `--municipio`,
    cuando se ejecuta, entonces usa `MADRID` y el nombre de Catastro de la tabla para
    `Consulta_DNPPP`, filtra las referencias por el código de Catastro de la tabla y escribe
    `<salida>/<ine>.geojson` con `"municipio": "<ine>"` (no el código de Catastro). Si se pasan
    `--provincia`/`--municipio`, mandan ellos (la orden de Colmenar de `CLAUDE.md` sigue igual). Un
    test con una entrada sintética de la tabla cuyo código de Catastro difiere del INE (inyectada
    con `monkeypatch`) comprueba las tres cosas: filtro por el código de Catastro, fichero y
    `municipio` por el INE."""
    _swap_table(monkeypatch, _synthetic_aranjuez())
    http = _fixture_layer(monkeypatch)
    out = tmp_path / "out"
    argv = ["catastro-caminos", "--codigo", "28013", "--bbox", WINDOW_ARG]
    assert _run([*argv, "--cache-dir", str(tmp_path / "c"), "--salida", str(out)]) == 0
    capsys.readouterr()
    dnppp = [params for url, params in http.calls if url == DNPPP_URL]
    assert dnppp and all(
        p["Provincia"] == "MADRID" and p["Municipio"] == "NOMBRE SINTETICO" for p in dnppp
    )
    assert sorted(path.name for path in out.iterdir()) == ["28013.geojson"]
    written = json.loads((out / "28013.geojson").read_text(encoding="utf-8"))
    assert written["properties"]["municipio"] == "28013"
    assert len(written["features"]) == 4  # filtradas por 28043, el código de Catastro

    # Con --provincia/--municipio mandan ellos.
    http = _fixture_layer(monkeypatch)
    extra = ["--provincia", "OTRA", "--municipio", "OTRO NOMBRE"]
    argv = [*argv, *extra, "--cache-dir", str(tmp_path / "c2"), "--salida", str(tmp_path / "o2")]
    assert _run(argv) == 0
    dnppp = [params for url, params in http.calls if url == DNPPP_URL]
    assert dnppp and all(
        p["Provincia"] == "OTRA" and p["Municipio"] == "OTRO NOMBRE" for p in dnppp
    )


def test_ca9_invariantes_de_la_tabla() -> None:
    """CA9. *(nuevo)* Dada la tabla, cuando se carga el módulo, entonces se validan sus invariantes
    y un test lo prueba con tablas mal formadas: INE y código de Catastro de 5 dígitos y únicos (la
    vuelta Catastro → INE no es ambigua); `desconocido` ⇔ sin código; `verificado` y
    `pendiente_local` con código, nombre de Catastro y procedencia no vacíos; el nombre coincide con
    el del límite del IGN de la fixture `tests/fixtures/caminos/ign_au_ambito_7_municipios.xml`
    (leída con el adapter del IGN sin red)."""
    base = CADASTRE_MUNICIPALITIES
    first = base[0]
    for bad in ("2804", "28O43", "280431"):
        with pytest.raises(ValueError, match="5 dígitos"):
            dataclasses.replace(first, ine_code=bad)
        with pytest.raises(ValueError, match="5 dígitos"):
            dataclasses.replace(first, cadastre_code=bad)
    with pytest.raises(ValueError, match="desconocido"):
        dataclasses.replace(first, cadastre_code=None)
    with pytest.raises(ValueError, match="desconocido"):
        dataclasses.replace(first, status=CadastreCodeStatus.UNKNOWN)
    dataclasses.replace(first, cadastre_code=None, status=CadastreCodeStatus.UNKNOWN)

    def mutated(index: int, **changes: object) -> tuple[CadastreMunicipality, ...]:
        return tuple(
            dataclasses.replace(e, **changes) if i == index else e  # type: ignore[arg-type]
            for i, e in enumerate(base)
        )

    with pytest.raises(ValueError, match="INE repetido"):
        check_cadastre_table((*base, base[0]))
    with pytest.raises(ValueError, match="código de Catastro repetido"):
        check_cadastre_table(mutated(1, cadastre_code=first.cadastre_code))
    with pytest.raises(ValueError, match="nombre de Catastro"):
        check_cadastre_table(mutated(1, cadastre_name=""))
    with pytest.raises(ValueError, match="nombre de Catastro"):
        check_cadastre_table(mutated(1, cadastre_name=None))
    with pytest.raises(ValueError, match="procedencia"):
        check_cadastre_table(mutated(1, evidence=" "))
    check_cadastre_table(base)  # la tabla real pasa (y se comprueba al importar el módulo)

    boundaries: Sequence[MunicipalBoundary]
    with no_network():
        boundaries = IgnAdministrativeUnitsAdapter(
            main.AMBITO_HITO_BBOX_ETRS89, http_get=lambda _url, _params: IGN_FIXTURE.read_bytes()
        ).get_municipal_boundaries(list(HITO_MUNICIPALITY_CODES))
    names = {b.ine_code: b.name for b in boundaries}
    assert {e.ine_code: e.name for e in base} == names


def test_ca10_shapefile_comparar_por_la_tabla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. *(nuevo)* Dado `catastro-shapefile-informe --municipio <código de Catastro>
    --comparar`, cuando el código no está en la tabla, entonces la comparación sale «no comparable:
    código de Catastro fuera de la tabla del ámbito» (sale con 1, como cualquier «no comparable» de
    #299) sin leer el límite; cuando está `pendiente_local`, la sección de comparación lo dice en
    una línea propia; el límite del IGN se busca por el INE de la tabla, no por el código de
    Catastro."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    cache = tmp_path / "catastro"
    cache.mkdir()
    asked: list[str] = []

    class Recording(Boundaries):
        def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
            asked.extend(ine_codes)
            return super().get_municipal_boundaries(ine_codes)

    def build(
        entrada: Path, comparar: Path | None, cache: Path
    ) -> BuildCadastralShapefileReportUseCase:
        return REAL_BUILD_SHAPEFILE(entrada, comparar, cache, boundaries=Recording(WINDOW))

    monkeypatch.setattr(main, "build_cadastral_shapefile_report", build)

    def shapefile(code: str) -> tuple[int, str]:
        argv = ["catastro-shapefile-informe", "--entrada", str(entrada), "--municipio", code]
        result = _run([*argv, "--comparar", str(cache)])
        return result, capsys.readouterr().out.split("Comparación con la caché de #37", 1)[1]

    # Fuera de la tabla: «no comparable», sale con 1, sin leer el límite.
    result, section = shapefile("99001")
    assert result == 1
    assert "no comparable: código de Catastro fuera de la tabla del ámbito" in section
    assert asked == []

    # Pendiente con código de Catastro distinto del INE: límite por INE y línea propia.
    _swap_table(monkeypatch, _synthetic_aranjuez())
    result, section = shapefile("28043")
    assert asked == ["28013"]
    assert "    código de Catastro 28043 → INE 28013 (pendiente_local: sin verificar)" in section

    # Colmenar verificado (tabla real): sin la línea de estado.
    monkeypatch.undo()
    monkeypatch.setattr(main, "build_cadastral_shapefile_report", build)
    asked.clear()
    _, section = shapefile("28043")
    assert asked == ["28043"]
    assert "(pendiente_local: sin verificar)" not in section and "→ INE" not in section
