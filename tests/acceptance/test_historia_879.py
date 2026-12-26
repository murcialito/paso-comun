"""Historia #879: bloque `recorrido` en los tramos a verificar (hija 1 de #861, ADR 0155).

Datos SINTÉTICOS: el manifiesto v3 se deriva del v2 de las fixtures de #170/#172
(`tests/series_support.py`); no hay red ni peticiones al IGN.
"""

import dataclasses
import hashlib
import json
import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.comparison_files import (
    JsonComparisonManifestReader,
    JsonComparisonSeriesWriter,
)
from parcel_intel.adapters.comparison_windows.router import (
    COMPARISON_SERVERS,
    comparison_url_template,
    comparison_window_url,
    fill_url_template,
    frame_text,
)
from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.adapters.published_layers import (
    JsonMeasurementReportReader,
)
from parcel_intel.adapters.published_layers import comparison as comparison_module
from parcel_intel.adapters.published_layers.candidate_sink import GeoJsonPublishedCandidateSink
from parcel_intel.adapters.published_layers.comparison import (
    RECORRIDO_FLIGHT_KEYS,
    RECORRIDO_KEYS,
    RECORRIDO_WINDOW_KEYS,
    recorrido_document,
    recorrido_table_document,
    server_of,
)
from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import reconcile
from parcel_intel.domain.comparison_image import (
    DECLARED_GAPS,
    FLIGHTS,
    ComparisonManifest,
    ComparisonWindow,
    StretchComparison,
    attribution_for,
)
from parcel_intel.domain.comparison_series import (
    SERIES_CANDIDATES,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
    flight_series,
)
from parcel_intel.domain.convergence import prepare_layer
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_candidate import build_candidate_layer, summarize_measurement
from parcel_intel.domain.published_comparison import IMAGE_ALT_TEXT
from parcel_intel.domain.published_series import (
    SERIES_INCOHERENT,
    SERIES_NOT_IN_MANIFEST,
    build_recorrido,
    check_series_manifest,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import ComparisonManifestFileError
from tests.acceptance.test_historia_170 import (
    CANDIDATES_DIR,
    CAPAS_DIR,
    COMPARISON_DIR,
    CURATED_DIR,
    INE,
    MEASUREMENT,
)
from tests.convergence_support import candidate_tables
from tests.fixtures.candidatos_observaciones import generar as observaciones
from tests.fixtures.candidatos_revision import generar as revision
from tests.series_support import derive_series

pytestmark = [pytest.mark.acceptance, pytest.mark.serie_real]

ROOT = Path(__file__).resolve().parents[2]
OBSERVACIONES = ROOT / "tests" / "fixtures" / "candidatos_observaciones"
BANNED_KEYS = {"estado", "nota", "usuario", "fecha", "huella"}
NEW_YEARS = (2012, 2015, 2018, 2021, 2024)


def _manifest() -> ComparisonManifest:
    manifest = JsonComparisonManifestReader(COMPARISON_DIR).get_manifest(INE)
    assert manifest is not None
    return manifest


def _write_series(directory: Path, series: SeriesManifest) -> Path:
    JsonComparisonSeriesWriter(directory).write(series)
    return directory


def _publicar(
    salida: Path,
    serie: Path,
    curated: Path = CURATED_DIR,
) -> int:
    parsed = main._build_parser().parse_args(
        [
            "publicar-candidatos",
            "--municipio",
            INE,
            "--medicion",
            str(MEASUREMENT),
            "--entrada",
            str(CANDIDATES_DIR),
            "--curated",
            str(curated),
            "--comparacion",
            str(COMPARISON_DIR),
            "--serie",
            str(serie),
            "--salida",
            str(salida),
            "--capas",
            str(CAPAS_DIR),
            "--curated-historico",
            str(salida.parent / "sin_curated_historico"),
            "--cache-historico",
            str(salida.parent / "sin_cache_historico"),
        ]
    )
    code: int = parsed.func(parsed)
    return code


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _load(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


@pytest.fixture
def published(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    series = derive_series(_manifest(), extra=(2012, 2024, "CM_1975"))
    serie_dir = _write_series(tmp_path / "serie", series)
    site = tmp_path / "site" / "datos"
    assert _publicar(site, serie_dir) == 0, capsys.readouterr().err
    return {
        "site": site,
        "serie_dir": serie_dir,
        "series": series,
        "document": _load(site / "candidatos" / f"{INE}.geojson"),
        "sidecar": _load(site / "candidatos" / f"{INE}.geojson.procedencia.json"),
    }


# --- CA1 ------------------------------------------------------------------------------


def test_ca1_la_coleccion_lleva_la_tabla_y_cada_tramo_sus_ventanas(
    published: dict[str, Any],
) -> None:
    """CA1. Dado un municipio con manifiestos v2 y v3 coherentes, cuando se ejecuta
    `publicar-candidatos`, entonces la colección lleva `properties.recorrido = {"politica":
    "imagenes_comparacion v3", "vuelos": [...]}`, con los vuelos de `serie.vuelos` en su
    orden. Cada uno lleva `periodo`, `resolucion_m` y `atribucion` («Obra derivada de …») de
    `FLIGHTS`, `texto_alternativo` («Ortofoto de {periodo} con el tramo a verificar marcado»)
    y `plantilla_url`, más `aviso_fuente` si la fuente lo exige; cada tramo lleva
    `properties.recorrido`: una ventana `{"encuadre", "vuelos"}` por cada ventana de
    `imagenes_comparacion`, en el mismo orden; `vuelos` son los índices estrictamente
    crecientes de los vuelos con imagen en esa ventana. Un vuelo `sin_cobertura` no figura."""
    series: SeriesManifest = published["series"]
    table = published["document"]["properties"]["recorrido"]
    assert table["politica"] == "imagenes_comparacion v3"
    vintages = series.series.flights
    assert [f["periodo"] for f in table["vuelos"]] == [FLIGHTS[v].period for v in vintages]
    for flight, vintage in zip(table["vuelos"], vintages, strict=True):
        info = FLIGHTS[vintage]
        assert flight["resolucion_m"] == info.resolution_m
        assert flight["atribucion"] == attribution_for(vintage)
        assert flight["atribucion"].startswith("Obra derivada de ")
        assert flight["texto_alternativo"] == (
            f"Ortofoto de {info.period} con el tramo a verificar marcado"
        )
        assert flight["plantilla_url"] == comparison_url_template(vintage)
        assert ("aviso_fuente" in flight) == (info.notice is not None)
        if info.notice is not None:
            assert flight["aviso_fuente"] == info.notice
    assert 2012 in vintages and 2024 in vintages
    aviso = [f for f in table["vuelos"] if "aviso_fuente" in f]
    assert aviso and all(f["periodo"] in ("1975", "1991") for f in aviso)

    sin_cobertura = 0
    for feature in published["document"]["features"]:
        windows = feature["properties"]["imagenes_comparacion"]
        recorrido = feature["properties"]["recorrido"]
        assert len(recorrido) == len(windows) > 0
        for window in recorrido:
            assert set(window) == {"encuadre", "vuelos"}
            indexes = window["vuelos"]
            assert indexes == sorted(set(indexes))
            sin_cobertura += len(vintages) - len(indexes)
    assert sin_cobertura > 0  # hay vuelos de la serie sin imagen en alguna ventana
    # El índice de cada ventana es el de los vuelos con imagen en el v3.
    expected: dict[str, list[list[int]]] = {}
    for stretch in series.stretches:
        for window in stretch.windows:
            expected.setdefault(frame_text(window.window), []).append(
                [i for i, entry in enumerate(window.flights) if entry.image is not None]
            )
    for feature in published["document"]["features"]:
        for window in feature["properties"]["recorrido"]:
            assert window["vuelos"] in expected[window["encuadre"]]


# --- CA2 ------------------------------------------------------------------------------


def test_ca2_la_plantilla_rellena_es_la_url_canonica(published: dict[str, Any]) -> None:
    """CA2. Dado cualquier vuelo de cualquier ventana publicada, cuando se rellena su
    `plantilla_url` con `encuadre`, `ancho_px` y `alto_px` de la ventana alineada de
    `imagenes_comparacion`, entonces sale exactamente `comparison_window_url(ventana,
    vuelo)`, y el servidor está en la lista blanca (IGN histórico e IDEM)."""
    by_frame = {
        (frame_text(w.window), w.window.width_px, w.window.height_px): w.window
        for stretch in _manifest().stretches
        for w in stretch.windows
    }
    series: SeriesManifest = published["series"]
    table = published["document"]["properties"]["recorrido"]["vuelos"]
    vintages = series.series.flights
    checked = 0
    for feature in published["document"]["features"]:
        windows = feature["properties"]["imagenes_comparacion"]
        public = feature["properties"]["recorrido"]
        for aligned, window in zip(windows, public, strict=True):
            for index in window["vuelos"]:
                url = fill_url_template(
                    table[index]["plantilla_url"],
                    window["encuadre"],
                    aligned["ancho_px"],
                    aligned["alto_px"],
                )
                expected = comparison_window_url(
                    by_frame[(window["encuadre"], aligned["ancho_px"], aligned["alto_px"])],
                    vintages[index],
                )
                assert url == expected
                assert server_of(url) in COMPARISON_SERVERS
                checked += 1
    assert checked > 10
    assert {server_of(f["plantilla_url"]) for f in table} <= set(COMPARISON_SERVERS)


def _built(series: SeriesManifest | None) -> Any:
    reviews = CuratedCandidateReviewFiles(CURATED_DIR).reviews(INE)
    state = reconcile(revision.report(), reviews)
    measurement = JsonMeasurementReportReader(MEASUREMENT).get_measurement()
    summary = summarize_measurement(measurement, revision.report().method)
    manifest = _manifest()
    reader = main._trail_layer_reader(CAPAS_DIR)
    kinds: tuple[SourceKind, ...] = ("via_pecuaria_oficial", "ign_red_transporte", "catastro_vt")
    layers = {kind: prepare_layer(reader.get_layer(kind, INE)) for kind in kinds}
    tables, failures = candidate_tables(state.approved(), manifest, layers)
    return build_candidate_layer(
        state, summary, "Colmenar de Oreja", manifest, tables, failures, series=series
    ).publication


def test_ca2_el_sink_rechaza_una_url_que_no_es_la_canonica(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2 (sink). Si la plantilla rellena no da exactamente `comparison_window_url`, o su
    servidor no está en la lista blanca, el sink lanza `ValueError` con un motivo fijo y no
    escribe."""
    publication = _built(derive_series(_manifest()))
    site = tmp_path / "site"
    sink = GeoJsonPublishedCandidateSink(site, main.REPOSITORY_URL)
    monkeypatch.setattr(
        comparison_module,
        "comparison_url_template",
        lambda vintage: comparison_url_template(vintage).replace("PNOA", "PNOB"),
    )
    with pytest.raises(ValueError, match="la URL no es la canónica"):
        sink.publish([publication])
    monkeypatch.setattr(
        comparison_module,
        "comparison_url_template",
        lambda vintage: "https://otro.example/wms?bbox={encuadre}&width={ancho}&height={alto}",
    )
    with pytest.raises(PublishedLayerError, match="servidor fuera de la lista blanca"):
        sink.publish([publication])
    assert _snapshot(site) == {}


# --- CA3 ------------------------------------------------------------------------------


def _all_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for item in value.values() for k in _all_keys(item)}
    if isinstance(value, list):
        return {k for item in value for k in _all_keys(item)}
    return set()


def test_ca3_claves_cerradas_y_sin_observaciones(
    published: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado un `recorrido`, cuando se inspecciona el fichero, entonces sus claves son
    las listas cerradas del ADR 0155 §7: no hay `estado`, `nota`, `usuario`, `fecha`,
    `huella`, nombres, referencias catastrales ni localizadores. El sink lo comprueba como
    última barrera. Un test con un `observaciones.json` presente comprueba que el recorrido no
    cambia."""
    table = published["document"]["properties"]["recorrido"]
    assert set(table) == set(RECORRIDO_KEYS)
    for flight in table["vuelos"]:
        assert set(flight) - {"aviso_fuente"} == set(RECORRIDO_FLIGHT_KEYS)
    for feature in published["document"]["features"]:
        for window in feature["properties"]["recorrido"]:
            assert set(window) == set(RECORRIDO_WINDOW_KEYS)
    assert not _all_keys(table) & BANNED_KEYS
    assert (
        not _all_keys([f["properties"]["recorrido"] for f in published["document"]["features"]])
        & BANNED_KEYS
    )

    # Última barrera: una clave de más (o una prohibida) no se escribe.
    publication = _built(derive_series(_manifest()))
    real = comparison_module.recorrido_document

    def with_state(recorrido: Any) -> Any:
        windows = real(recorrido)
        return [{**window, "estado": "visible"} for window in windows]

    monkeypatch.setattr(comparison_module, "recorrido_document", with_state)
    # El sink importó la función por nombre: se sustituye también ahí.
    from parcel_intel.adapters.published_layers import candidate_sink

    monkeypatch.setattr(candidate_sink, "recorrido_document", with_state)
    site = tmp_path / "barrera"
    with pytest.raises(PublishedLayerError, match="clave no permitida"):
        GeoJsonPublishedCandidateSink(site, main.REPOSITORY_URL).publish([publication])
    assert _snapshot(site) == {}
    monkeypatch.undo()

    # Con un `observaciones.json` presente el recorrido no cambia.
    curated = tmp_path / "curated"
    shutil.copytree(CURATED_DIR, curated)
    shutil.copy(
        OBSERVACIONES / "curated" / INE / "observaciones.json",
        curated / INE / "observaciones.json",
    )
    assert observaciones.APPROVED_ID
    site = tmp_path / "con_observaciones"
    assert _publicar(site, published["serie_dir"], curated=curated) == 0
    other = _load(site / "candidatos" / f"{INE}.geojson")
    assert other["properties"]["recorrido"] == table
    assert [f["properties"]["recorrido"] for f in other["features"]] == [
        f["properties"]["recorrido"] for f in published["document"]["features"]
    ]
    assert any("desaparicion" in f["properties"] for f in other["features"])


# --- CA4 ------------------------------------------------------------------------------


def test_ca4_procedencia_con_el_bloque_recorrido(published: dict[str, Any]) -> None:
    """CA4. Dado el `.procedencia.json`, cuando se publica, entonces lleva el bloque
    `recorrido` del ADR 0155 §5: `politica` v3, `servidores`, `alojadas_en_el_sitio: false`,
    `vuelos`, `excluidos` con `periodo`, `motivo` y `ventanas_probadas`, y `atribucion`;
    `fuentes` tiene una entrada por vuelo publicado, también para 2012, 2015, 2018, 2021 y
    2024 si tienen imagen; `imagenes_comparacion` sigue en v2, sin cambios."""
    sidecar = published["sidecar"]
    series: SeriesManifest = published["series"]
    block = sidecar["recorrido"]
    assert set(block) == {
        "politica",
        "servidores",
        "alojadas_en_el_sitio",
        "vuelos",
        "excluidos",
        "atribucion",
    }
    assert block["politica"] == "imagenes_comparacion v3"
    assert block["alojadas_en_el_sitio"] is False
    assert set(block["servidores"]) <= set(COMPARISON_SERVERS)
    assert block["vuelos"] == [FLIGHTS[v].period for v in series.series.flights]
    assert block["excluidos"] == [
        {
            "periodo": FLIGHTS[item.vintage].period,
            "motivo": item.reason,
            "ventanas_probadas": item.windows_probed,
        }
        for item in series.series.excluded
    ]
    assert block["atribucion"] == sorted({attribution_for(v) for v in series.series.flights})
    periods = {s["periodo"] for s in sidecar["fuentes"] if "periodo" in s}
    for year in (2012, 2024):
        assert str(year) in periods
    for vintage in series.series.flights:
        assert FLIGHTS[vintage].period in periods
    assert sidecar["imagenes_comparacion"]["politica"] == "imagenes_comparacion v2"
    assert set(sidecar["imagenes_comparacion"]) == {
        "servidores",
        "alojadas_en_el_sitio",
        "politica",
        "atribucion",
    }


# --- CA5 ------------------------------------------------------------------------------


def test_ca5_sin_v3_o_con_v3_incoherente_falla_el_municipio_entero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un municipio sin manifiesto v3, o con un v3 de otro municipio, de otra
    política, con otros huecos o incoherente con el v2 (un tramo publicado ausente, otro
    estado, otras ventanas, otro trazo), cuando se publica, entonces falla el municipio
    entero, sin escribir nada, con un motivo fijo que nombra `imagenes-serie`."""
    derived = derive_series(_manifest())

    def each(change: Callable[[StretchSeries], StretchSeries]) -> SeriesManifest:
        return dataclasses.replace(derived, stretches=tuple(change(s) for s in derived.stretches))

    def moved(stretch: StretchSeries) -> StretchSeries:
        windows = tuple(
            dataclasses.replace(w, window=dataclasses.replace(w.window, min_x=w.window.min_x - 1))
            for w in stretch.windows
        )
        return dataclasses.replace(stretch, windows=windows)

    def other_trace(stretch: StretchSeries) -> StretchSeries:
        windows = tuple(
            dataclasses.replace(w, stretch_px=(((0.0, 0.0), (1.0, 1.0)),)) for w in stretch.windows
        )
        return dataclasses.replace(stretch, windows=windows)

    cases: dict[str, SeriesManifest | None] = {
        "sin v3": None,
        "otra política": dataclasses.replace(
            derived, policy=CriterionRef("imagenes_comparacion", 2)
        ),
        "otros huecos": dataclasses.replace(derived, gaps=DECLARED_GAPS[:-1]),
        "tramo ausente": dataclasses.replace(derived, stretches=()),
        "otro estado": each(lambda s: dataclasses.replace(s, status="tramo_demasiado_largo")),
        "otras ventanas": each(moved),
        "otro trazo": each(other_trace),
    }
    for name, series in cases.items():
        case_dir = tmp_path / name.replace(" ", "_")
        err = _fails_with_object(case_dir, series, capsys)
        if series is None:
            assert "sin manifiesto de la serie de vuelos" in err
    other_municipality = dataclasses.replace(derived, municipality_code="28999")
    _fails_with_object(tmp_path / "otro_municipio", other_municipality, capsys)


def _fails_with_object(
    tmp_path: Path, series: SeriesManifest | None, capsys: pytest.CaptureFixture[str]
) -> str:
    """El v3 se inyecta tal cual (el lector del v3 rechazaría algunos a su manera)."""
    tmp_path.mkdir(exist_ok=True)
    site = tmp_path / "site"
    parsed = main._build_parser().parse_args(
        [
            "publicar-candidatos",
            "--municipio",
            INE,
            "--medicion",
            str(MEASUREMENT),
            "--entrada",
            str(CANDIDATES_DIR),
            "--curated",
            str(CURATED_DIR),
            "--comparacion",
            str(COMPARISON_DIR),
            "--serie",
            str(tmp_path / "serie_inexistente"),
            "--salida",
            str(site),
            "--capas",
            str(CAPAS_DIR),
            "--curated-historico",
            str(tmp_path / "sin_curated_historico"),
            "--cache-historico",
            str(tmp_path / "sin_cache_historico"),
        ]
    )

    class _Source:
        def get_series(self, municipality_code: str) -> SeriesManifest | None:
            return series

    real = main.build_publish_candidates_use_case

    def inject(*args: Any, **kwargs: Any) -> Any:
        use_case = real(*args, **kwargs)
        use_case._series = _Source()
        return use_case

    main.build_publish_candidates_use_case = inject
    try:
        code: int = parsed.func(parsed)
    finally:
        main.build_publish_candidates_use_case = real
    err = capsys.readouterr().err
    assert code == 1, err
    assert _snapshot(site) == {}
    assert "imagenes-serie" in err
    return err


def test_ca5_el_dominio_distingue_ausente_de_incoherente() -> None:
    """CA5 (dominio): `build_recorrido` lanza los dos motivos fijos que nombran
    `imagenes-serie`."""
    from parcel_intel.domain.published_comparison import ComparisonNotPublishableError

    manifest = _manifest()
    derived = derive_series(manifest)
    notes = check_series_manifest(derived, INE, IMAGE_ALT_TEXT)
    comparison = manifest.stretches[0]
    with pytest.raises(ComparisonNotPublishableError) as absent:
        build_recorrido(comparison, None, notes)
    assert absent.value.reason == SERIES_NOT_IN_MANIFEST and "imagenes-serie" in absent.value.reason
    wrong = dataclasses.replace(derived.stretches[0], status="tramo_demasiado_largo")
    with pytest.raises(ComparisonNotPublishableError) as incoherent:
        build_recorrido(comparison, wrong, notes)
    assert incoherent.value.reason == SERIES_INCOHERENT and "imagenes-serie" in SERIES_INCOHERENT


def test_ca5_un_v3_ilegible_no_es_una_serie_vacia(tmp_path: Path) -> None:
    """CA5 (lector): un fichero v3 no válido es un error del lector, no un municipio sin v3."""
    (tmp_path / f"{INE}.json").write_text("{}", encoding="utf-8")
    from parcel_intel.adapters.comparison_files import JsonComparisonSeriesReader

    with pytest.raises(ComparisonManifestFileError):
        JsonComparisonSeriesReader(tmp_path).get_series(INE)


# --- CA6 ------------------------------------------------------------------------------


def _heavy_municipality() -> tuple[list[tuple[StretchComparison, StretchSeries]], Any]:
    """46 ventanas en 12 tramos, con los 17 vuelos de `SERIES_CANDIDATES` con imagen en todas."""
    flights: tuple[HistoricalVintage, ...] = SERIES_CANDIDATES
    series_info = flight_series(dict.fromkeys(flights, 46), 46)
    pairs: list[tuple[StretchComparison, StretchSeries]] = []
    remaining = 46
    for number in range(12):
        count = min(4, remaining)
        remaining -= count
        v2_windows: list[ComparisonWindow] = []
        v3_windows: list[SeriesWindow] = []
        for k in range(count):
            origin = 440_000 + 700 * number
            window = OrthophotoWindow(
                origin, 4_440_000 + 600 * k, origin + 512, 4_440_512 + 600 * k, 25830, 1024, 1024
            )
            trace = ((((10.0, 10.0), (500.0, 500.0)),),)[0]
            v2_windows.append(ComparisonWindow(window, trace, (), ()))
            entries = tuple(
                SeriesFlight(
                    vintage=v,
                    period=FLIGHTS[v].period,
                    resolution_m=FLIGHTS[v].resolution_m,
                    attribution=attribution_for(v),
                    image=SeriesImage(
                        "0" * 64,
                        1000,
                        Provenance(
                            FLIGHTS[v].source,
                            comparison_window_url(window, v),
                            date(2026, 12, 21),
                            "CC BY 4.0",
                            Redistribution.PUBLIC,
                        ),
                    ),
                )
                for v in series_info.flights
            )
            v3_windows.append(SeriesWindow(window, trace, entries))
        stretch_id = f"{number:016x}"
        pairs.append(
            (
                StretchComparison(
                    stretch_id,
                    INE,
                    CriterionRef("imagenes_comparacion", 2),
                    "generada",
                    tuple(v2_windows),
                    DECLARED_GAPS,
                ),
                StretchSeries(stretch_id, "generada", tuple(v3_windows)),
            )
        )
    manifest = SeriesManifest(
        INE,
        CriterionRef("imagenes_comparacion", 3),
        series_info,
        DECLARED_GAPS,
        tuple(s for _, s in pairs),
    )
    return pairs, manifest


def test_ca6_peso_del_recorrido_con_46_ventanas_y_17_vuelos() -> None:
    """CA6. [peso] Dado un municipio sintético de 46 ventanas y 17 vuelos con imagen en
    todas, cuando se publica, entonces los bytes que añade `recorrido` (colección más
    tramos, con el mismo volcado del sink) no pasan de **20.000 B**."""
    pairs, manifest = _heavy_municipality()
    assert sum(len(c.windows) for c, _ in pairs) == 46 and len(manifest.series.flights) == 17
    notes = check_series_manifest(manifest, INE, IMAGE_ALT_TEXT)
    added = len(dump_compact({"recorrido": recorrido_table_document(notes)}))
    for comparison, series in pairs:
        recorrido = build_recorrido(comparison, series, notes)
        added += len(dump_compact({"recorrido": recorrido_document(recorrido)}))
        assert all(len(window.images) == 17 for window in recorrido.windows)
    assert added <= 20_000, added


# --- CA7 ------------------------------------------------------------------------------

# sha256 del fichero publicado por `main` (oráculo: `git worktree` de origin/main, mismas
# fixtures: `tests/fixtures/historia_456/esperado/` antes de #879), tras quitar `recorrido`,
# `atribucion`, `fuentes` y `fecha_descarga` y volcar con claves ordenadas.
# Recalculados en #846: el único cambio es la etiqueta del criterio (`v3`/`@3` → `v4`/`@4`)
# y en #1033 (`v4`/`@4` → `v5`/`@5`).
ORACLE_SHA256 = {
    "base/28043.geojson": "6683795182d7bb25b8dd2f9974b8663535fb5fb573e3853c7e4a93ed7191786c",
    "base/28043.geojson.procedencia.json": (
        "d277c3699102f8c711f3ed279f554c842678ff656a4bdcd263a88ffaf1c918a9"
    ),
    "idem/28043.geojson": "b157428be5a8610a2240c1858179ad457f72805adb2275ba4dc656a9f985978b",
    "idem/28043.geojson.procedencia.json": (
        "bb6e7e025dc3515a4f0ee503405f2760fb87058afe106f36580677355936b8f5"
    ),
}


def _stripped_sha256(text: str, sidecar: bool) -> str:
    document = json.loads(text)
    if sidecar:
        for key in ("recorrido", "atribucion", "fuentes", "fecha_descarga"):
            document.pop(key, None)
    else:
        properties = document["properties"]
        for key in ("recorrido", "atribucion"):
            properties.pop(key, None)
        properties["procedencia"].pop("fecha_descarga", None)
        for feature in document["features"]:
            feature["properties"].pop("recorrido", None)
    dumped = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def test_ca7_sin_recorrido_todo_es_identico_a_main(tmp_path: Path) -> None:
    """CA7. Dados los ficheros de candidatos de una fixture publicados desde `main` (sha256
    anotados en el test, oráculo por `git worktree`, lección de #221/1227), cuando se
    republican con `recorrido`, entonces, quitando `recorrido` (colección, tramos y
    procedencia), `atribucion`, `fuentes` y `fecha_descarga`, todo es **idéntico byte a
    byte**. La geometría y los ids no cambian."""
    from tests.fixtures.historia_456.generar import publish_candidates

    out = tmp_path / "ahora"
    publish_candidates(out, tmp_path / "trabajo")
    for relative, expected in ORACLE_SHA256.items():
        text = (out / relative).read_text(encoding="utf-8")
        assert _stripped_sha256(text, relative.endswith("procedencia.json")) == expected, relative
        if not relative.endswith("procedencia.json"):
            assert '"recorrido"' in text


# --- CA8 ------------------------------------------------------------------------------


def test_ca8_notice_lista_la_atribucion_de_cada_vuelo_de_la_serie() -> None:
    """CA8. Dados `NOTICE` y `FLIGHTS`, cuando se ejecuta el test, entonces `NOTICE` lista
    «Obra derivada de <atribución>» para cada vuelo de `SERIES_CANDIDATES`: 2012, 2015, 2018,
    2021 y 2024 nuevos."""
    notice = " ".join((ROOT / "NOTICE").read_text(encoding="utf-8").split())
    for vintage in SERIES_CANDIDATES:
        flight = FLIGHTS[vintage]
        if flight.source == "pnoa-historico":
            assert f"`{attribution_for(vintage)}`" in notice, vintage
        else:
            assert flight.attribution in notice, vintage
    for year in NEW_YEARS:
        assert f"`Obra derivada de PNOA {year} CC-BY 4.0 scne.es`" in notice


# --- CA9 ------------------------------------------------------------------------------


def test_ca9_dos_ejecuciones_dan_los_mismos_bytes(tmp_path: Path) -> None:
    """CA9. Dos ejecuciones con las mismas entradas dan los mismos bytes, sin red."""
    serie = _write_series(tmp_path / "serie", derive_series(_manifest(), extra=(2012,)))
    first, second = tmp_path / "a" / "site", tmp_path / "b" / "site"
    assert _publicar(first, serie) == 0
    assert _publicar(second, serie) == 0
    assert _snapshot(first) == _snapshot(second)
    assert b'"recorrido"' in _snapshot(first)[f"candidatos/{INE}.geojson"]


# --- CA10 -----------------------------------------------------------------------------


def test_ca10_republicar_decisiones_pasa_la_serie() -> None:
    """CA10. `republicar-decisiones` pasa `comparacion_serie` a la publicación de candidatos.
    `comparacion_serie/<ine>.json` entra en `optional_input_members`. Un test de
    `tests/cli/test_republicacion.py` ensaya un municipio con candidatos y v3."""
    from parcel_intel.domain.republication import optional_input_members

    assert f"comparacion_serie/{INE}.json" in optional_input_members(INE)
    source = (ROOT / "src" / "parcel_intel" / "cli" / "republicacion.py").read_text(
        encoding="utf-8"
    )
    assert 'mirror / "comparacion_serie"' in source
    tests = (ROOT / "tests" / "cli" / "test_republicacion.py").read_text(encoding="utf-8")
    assert "def test_ensaya_un_municipio_con_candidatos_y_serie_v3" in tests
