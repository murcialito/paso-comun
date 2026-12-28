"""Historia #965: preparar el lote 1 sin publicar (hija B de #961, ADR 0166).

Aquí se prueba la parte de código (tabla de ámbito, `resumen-tanda`, guardas); las cifras
reales del lote salen de la pasada local de la tubería y van a `docs/informes/lote-1.md`.
Fixtures sintéticas en `tmp_path`: sin red."""

import json
import os
import re
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import JsonComparisonSeriesWriter
from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.cli import main as cli
from parcel_intel.domain import scope
from parcel_intel.domain.comparison_image import DECLARED_GAPS, FLIGHTS, attribution_for
from parcel_intel.domain.comparison_series import (
    SERIES_POLICY,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
    flight_series,
)
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.scope import CadastreCodeStatus, ScopeStage
from tests.indicio_comparison_support import (
    line,
    record,
    report,
    write_internal,
    write_publishable,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
BATCH_INES = ("28040", "28147", "28091")
WINDOW = OrthophotoWindow(469888, 4439888, 470112, 4440112, 25830, 448, 448)
REPORT = ROOT / "docs" / "informes" / "lote-1.md"
RECORD_ID_RE = re.compile(r"\b[0-9a-f]{16}\b")


def _flight(vintage: HistoricalVintage, image: bool) -> SeriesFlight:
    flight = FLIGHTS[vintage]
    provenance = Provenance(
        flight.source,
        comparison_window_url(WINDOW, vintage),
        date(2026, 12, 21),
        "CC BY 4.0",
        Redistribution.PUBLIC,
    )
    return SeriesFlight(
        vintage,
        flight.period,
        flight.resolution_m,
        attribution_for(vintage),
        SeriesImage("a" * 64, 100, provenance) if image else None,
    )


def _manifest(ine: str) -> SeriesManifest:
    series = flight_series({"CM_1975": 1, 2023: 1}, 1)
    window = SeriesWindow(
        WINDOW,
        (((144.0, 224.0), (304.0, 224.0)),),
        (_flight("CM_1975", True), _flight(2023, True)),
    )
    return SeriesManifest(
        ine, SERIES_POLICY, series, DECLARED_GAPS, (StretchSeries("0" * 16, "generada", (window,)),)
    )


def _write_layer(derived: Path, ine: str) -> None:
    features = [
        {
            "type": "Feature",
            "id": f"{ine}-{n}",
            "geometry": None,
            "properties": {
                "codigo_via": code,
                "nombre": f"Vía {code}",
                "tipo": "Cañada",
                "municipio_tramo": town,
            },
        }
        for n, (code, town) in enumerate((("A", ine), ("A", ine), ("B", "28999")))
    ]
    directory = derived / "vias_pecuarias"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{ine}.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8"
    )


@pytest.fixture
def derived(tmp_path: Path) -> Path:
    base = tmp_path / "derived"
    rep = report(record("00000000000004b1", line(460000.0, 4438000.0)), municipality_code="28040")
    write_internal(base / "discrepancias" / "interno", rep)
    write_publishable(base / "discrepancias" / "publicable", rep)
    JsonComparisonSeriesWriter(base / "comparacion_serie_indicios").write(_manifest("28040"))
    _write_layer(base, "28040")
    return base


def _summary(derived: Path, tmp_path: Path, *extra: str, tanda: str = "lote-1") -> int:
    args = cli._build_parser().parse_args(
        [
            "resumen-tanda",
            "--tanda",
            tanda,
            "--entrada",
            str(derived),
            "--cache",
            str(tmp_path / "raw"),
            "--salida",
            str(tmp_path / "tandas"),
            *extra,
        ]
    )
    code: int = args.func(args)
    return code


def _document(tmp_path: Path, tanda: str = "lote-1") -> dict[str, list[dict[str, object]]]:
    return json.loads((tmp_path / "tandas" / tanda / "resumen.json").read_text("utf-8"))  # type: ignore[no-any-return]


def test_ca1_el_lote_1_esta_en_la_tabla_en_preparacion() -> None:
    """Dado el lote, cuando se revisa el ámbito, entonces `SCOPE_BATCHES` tiene la tanda `lote-1`
    en `preparacion` (fecha 2026-12-24, decisión «#961, comentario del fundador»; desde #990 pasa
    a `revision` el 2026-12-25, y este test comprueba la tabla de entonces), y
    `SCOPE_MUNICIPALITIES` los tres municipios, cada uno con el código leído en el feed ATOM; un
    código pasa a `verificado` solo tras la comprobación local, y hasta entonces es
    `pendiente_local`, y `docs/informes/lote-1.md` y `REGISTRY.md` lo recogen."""
    batch = scope.scope_batch("lote-1")
    # Nació en preparación (#961, #965) y avanza por fases (#990, #1083): consta la decisión.
    assert batch.stage in (ScopeStage.REVIEW, ScopeStage.PUBLISHED)
    assert batch.decided_on >= date(2026, 12, 25)
    assert batch.decision
    assert scope.batch_codes("lote-1") == BATCH_INES
    names = {"28040": "Ciempozuelos", "28147": "Titulcia", "28091": "Morata de Tajuña"}
    for ine in BATCH_INES:
        entry = scope.scope_municipality(ine)
        assert entry is not None and entry.batch_id == "lote-1"
        assert entry.cadastre.name == names[ine]
        assert entry.cadastre.cadastre_code == ine  # leído en el feed ATOM (2026-12-24)
        assert entry.cadastre.status in (
            CadastreCodeStatus.PENDING_LOCAL,
            CadastreCodeStatus.VERIFIED,
        )
    text = REPORT.read_text(encoding="utf-8")
    registry = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text("utf-8")
    assert "Ámbito por tandas" in registry
    for ine in BATCH_INES:
        assert ine in text and ine in registry
    assert "MORATA DE TAJUÑA" in text


def test_ca2_resumen_tanda_da_por_fuente_y_municipio_cubre_no_cubre_o_no_legible(
    derived: Path, tmp_path: Path
) -> None:
    """Dado cada municipio del lote, cuando se ejecuta `resumen-tanda --tanda lote-1`, entonces
    da por fuente y municipio `cubre`, `no cubre` o `no legible`, con fecha y URL: vías IDEM,
    cada vuelo de la serie v3 y Sentinel-2. Un canal ilegible es `no legible`, nunca `no cubre`."""
    assert _summary(derived, tmp_path) == 0
    checks = _document(tmp_path)["fuentes"]
    by_key = {(c["ine"], c["fuente"]): c for c in checks}
    idem = by_key[("28040", "idem_vias_pecuarias")]
    assert idem["estado"] == "cubre" and idem["fecha"] is not None
    assert idem["url"] == "https://idem.comunidad.madrid/geoidem/Zonas/wfs"
    assert "1 vía" in str(idem["detalle"])
    flight = by_key[("28040", "vuelo:CM_1975")]
    assert flight["estado"] == "cubre" and flight["fecha"] == "2026-12-21"
    assert "?" not in str(flight["url"])
    assert by_key[("28040", "vuelo:AMS_1956-1957")]["estado"] == "no_cubre"
    assert by_key[("28040", "sentinel2:2026")]["estado"] == "no_legible"
    assert by_key[("28147", "idem_vias_pecuarias")]["estado"] == "no_legible"
    assert not any(c["estado"] == "no_cubre" for c in checks if c["ine"] == "28147")


def test_ca3_carga_por_municipio_y_horas_con_el_ritmo_citado(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado el lote, cuando se ejecuta `resumen-tanda --tanda lote-1` y `--tanda piloto`, el
    informe da por municipio discrepancias, indicios, tramos y candidatos y las horas con el
    ritmo citado con su fuente (y el declarado por el fundador); sin dato es `sin dato`, no 0."""
    assert (
        _summary(
            derived,
            tmp_path,
            "--minutos-por-tramo",
            "3",
            "--fuente-ritmo",
            "cita de prueba",
            "--indicios-por-hora",
            "100",
        )
        == 0
    )
    first, second, _ = _document(tmp_path)["carga"]
    assert (first["discrepancias"], first["indicios"]) == (1, 1)
    assert first["tramos_de_indicio"] is None and first["candidatos"] is None
    assert second["discrepancias"] is None and second["indicios"] is None
    assert first["horas_con_ritmo_por_tramo"] == 0.0
    assert first["horas_con_ritmo_declarado"] == 0.0
    printed = capsys.readouterr().out
    assert "cita de prueba" in printed and "ritmo declarado por el fundador" in printed.lower()
    assert _summary(derived, tmp_path, tanda="piloto") == 0
    assert len(_document(tmp_path, "piloto")["carga"]) == 7
    assert _summary(derived, tmp_path, "--minutos-por-tramo", "3") == 2, (
        "un ritmo sin fuente se rechaza"
    )


def test_ca4_sin_manifiesto_sin_sentinel_o_sin_informe_la_fila_es_no_legible_y_es_determinista(
    derived: Path, tmp_path: Path
) -> None:
    """Dado `resumen-tanda` con fixtures sintéticas (sin red), cuando un municipio no tiene
    manifiesto de serie, no tiene búsqueda de Sentinel-2 en caché o le falta un informe,
    entonces su fila sale `no legible` con el motivo, y nunca `no cubre` ni 0. Con la misma
    entrada, dos ejecuciones dan los mismos bytes."""
    _summary(derived, tmp_path)
    first = {
        name: (tmp_path / "tandas" / "lote-1" / name).read_bytes()
        for name in ("resumen.json", "resumen.md")
    }
    _summary(derived, tmp_path)
    for name, content in first.items():
        assert (tmp_path / "tandas" / "lote-1" / name).read_bytes() == content
    document = _document(tmp_path)
    rows = {(c["ine"], c["fuente"]): c for c in document["fuentes"]}
    assert rows[("28147", "serie_vuelos")]["detalle"] == "sin manifiesto de serie"
    assert rows[("28147", "sentinel2:2026")]["detalle"] == "sin búsqueda en caché"
    assert all(c["estado"] == "no_legible" for c in document["fuentes"] if c["ine"] == "28091")
    assert all(load["indicios"] is None for load in document["carga"][1:])


def test_ca4b_un_fichero_ilegible_es_un_fallo_con_salida_1(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un fichero ilegible es un fallo del municipio: se dice en stderr, sigue con el resto y
    sale con 1."""
    (derived / "tramos_indicio" / "interno").mkdir(parents=True)
    (derived / "tramos_indicio" / "interno" / "28147.json").write_text("{roto", encoding="utf-8")
    assert _summary(derived, tmp_path) == 1
    assert "FALLO 28147: tramos de indicio" in capsys.readouterr().err
    assert len(_document(tmp_path)["carga"]) == 3


def test_ca5_el_lidar_no_entra_en_el_metodo(derived: Path, tmp_path: Path) -> None:
    """Dado el lote, cuando se ejecuta la tubería, entonces ningún paso pide ni lee LiDAR y el
    informe lo dice. La falta de hojas MDT02 no bloquea el lote."""
    _summary(derived, tmp_path)
    produced = (tmp_path / "tandas" / "lote-1" / "resumen.md").read_text("utf-8").lower()
    assert "lidar" not in produced and "mdt02" not in produced
    assert (
        "LiDAR (MDT02): no entra en el método (decisión del fundador, #961, 2026-12-24); "
        "ningún indicio ni candidato lo usa" in REPORT.read_text(encoding="utf-8")
    )


# Desde el cierre de tanda (ADR 0179, #1081) las decisiones del lote llegan a `curated/` antes de
# publicarse: solo en `curated/indicios/<ine>/{revisiones,traslados}/` y `curated/campo/<ine>/`.
# El ámbito publicado real, no el que simula la fixture del piloto.
REAL_PUBLISHED = frozenset(scope.published_codes())

CLOSURE_PATH = re.compile(
    r"^curated/(indicios/[0-9]{5}(/(revisiones|traslados)(/.*)?)?|campo/[0-9]{5}(/.*)?)$"
)


def test_ca6_nada_del_lote_llega_a_site_ni_a_curated() -> None:
    """Dado el lote preparado, cuando se comprueban el repo y las salidas, ningún fichero de
    `site/` ni de `curated/` lleva en la ruta un INE del lote y `indice.json` sigue con los 7
    municipios."""
    # Desde #1083 la regla: nada de una tanda sin publicar llega a `site/`, `curated/` ni al índice.
    hidden = set(scope.all_scope_codes()) - REAL_PUBLISHED
    for folder in ("site", "curated"):
        for path in (ROOT / folder).rglob("*"):
            if "node_modules" in path.parts:
                continue
            if folder == "curated" and CLOSURE_PATH.match(path.relative_to(ROOT).as_posix()):
                continue
            assert not any(ine in str(path.relative_to(ROOT)) for ine in hidden), path
    index = json.loads((ROOT / "site" / "datos" / "indice.json").read_text("utf-8"))
    municipios = index["municipios"] if isinstance(index, dict) else index
    assert not {m["ine"] for m in municipios} & set(hidden)


def test_ca6b_publicar_con_ambito_no_escribe_nada_del_lote_y_con_municipio_sale_con_2(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`publicar-discrepancias`, `publicar-candidatos` y `publicar-capas` con `--ambito`, sobre
    un `data/derived` de prueba con ficheros del lote, no escriben nada del lote; con
    `--municipio 28040` salen con 2."""
    out = tmp_path / "publicado"
    for command in ("publicar-discrepancias", "publicar-candidatos", "publicar-capas"):
        parser = cli._build_parser()
        # `publicar-candidatos` no tiene `--ambito`: con solo `--entrada` no hay municipios.
        ambit = [] if command == "publicar-candidatos" else ["--ambito"]
        args = parser.parse_args([command, *ambit, "--entrada", str(derived), "--salida", str(out)])
        try:
            args.func(args)
        except Exception:  # noqa: BLE001 - faltan insumos del piloto: solo importa qué escribe
            pass
        capsys.readouterr()
        refused = parser.parse_args([command, "--municipio", "28040"])
        assert refused.func(refused) == 2
        assert "28040" in capsys.readouterr().err
    written = [p for p in out.rglob("*") if p.is_file()] if out.exists() else []
    assert not any(ine in str(p) for p in written for ine in BATCH_INES)


def test_ca6c_ni_el_informe_ni_el_resumen_llevan_datos_prohibidos(
    derived: Path, tmp_path: Path
) -> None:
    """`docs/informes/lote-1.md` y la salida de `resumen-tanda` no llevan nombres de
    propietarios, referencias catastrales ni ids de parcela o de indicio."""
    _summary(derived, tmp_path)
    texts = [
        (tmp_path / "tandas" / "lote-1" / name).read_text("utf-8")
        for name in ("resumen.json", "resumen.md")
    ]
    texts.append(REPORT.read_text(encoding="utf-8"))
    for text in texts:
        assert not CADASTRAL_REFERENCE_RE.search(text)
        assert not PARCEL_LOCATOR_RE.search(text)
        assert not RECORD_ID_RE.search(text)
        assert "00000000000004b1" not in text
    assert redact_for_publication is not None  # el escritor publicable es el de las fixtures


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    os.environ.get("PASO_COMUN_CATASTRO_REAL") != "1",
    reason="CA1 se pasa en local contra Catastro real (PASO_COMUN_CATASTRO_REAL=1)",
)
@pytest.mark.parametrize("ine", BATCH_INES)
def test_ca1_integracion_wfs_y_dnppp_reales_confirman_el_codigo_del_lote(
    ine: str, tmp_path: Path
) -> None:
    """CA1 [integración]. Dado el código de Catastro leído en el feed ATOM, cuando se consulta una
    tesela de 900 m centrada en un punto interior del límite del IGN, entonces el WFS devuelve
    parcelas rústicas de ese término con su prefijo y `Consulta_DNPPP` con el nombre de Catastro
    reconoce una (método de #511). Comando local:
    `PASO_COMUN_CATASTRO_REAL=1 uv run pytest -m "acceptance and integration"
    tests/acceptance/test_historia_965.py -k ca1_integracion`
    """
    from shapely.geometry import Polygon

    from parcel_intel.adapters.catastro import client as catastro_client
    from parcel_intel.adapters.catastro.area_adapter import CatastroAreaAdapter
    from parcel_intel.adapters.ign_admin_units import IgnAdministrativeUnitsAdapter
    from parcel_intel.adapters.ign_admin_units import client as ign_client
    from parcel_intel.adapters.raw_cache import CachedRawFetcher
    from parcel_intel.domain.cadastral_road import parse_rural_reference

    entry = scope.scope_municipality(ine)
    assert entry is not None
    code, cadastre_name = entry.cadastre.cadastre_code, entry.cadastre.cadastre_name
    assert code is not None and cadastre_name is not None
    # Caja EPSG:4258 (lat_min, lon_min, lat_max, lon_max) que cubre el lote y sus vecinos.
    boundary_box = (39.95, -3.75, 40.35, -3.30)
    [boundary] = IgnAdministrativeUnitsAdapter(
        boundary_box, http_get=ign_client.default_http_getter
    ).get_municipal_boundaries([ine])
    point = Polygon(boundary.geometry.rings[0]).representative_point()
    tile = (point.x - 450.0, point.y - 450.0, point.x + 450.0, point.y + 450.0)
    fetcher = CachedRawFetcher(catastro_client.default_http_getter, tmp_path, date.today)
    adapter = CatastroAreaAdapter("MADRID", cadastre_name, fetcher)
    parcels = adapter.get_parcels_in_bbox(tile)
    rural = [
        ref
        for p in parcels
        if (ref := parse_rural_reference(p.cadastral_reference)) is not None
        and ref.municipality_code == code
    ]
    assert rural, "el WFS no devolvió parcelas rústicas con el prefijo del código de la tabla"
    adapter.get_land_use(rural[0])  # ParcelNotFoundError si DNPPP devuelve `lerr`
