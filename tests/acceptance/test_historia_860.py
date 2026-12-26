"""Historia #860: manifiesto de comparación con todos los vuelos de la serie (hija A de #859,
ADR 0152). Los docstrings copian el criterio.

Entradas SINTÉTICAS, sin red (salvo CA2 `red`):
- `SeriesServers`: `http_get` falso del IGN y de la IDEM. El IGN responde un JPEG «con
  contenido» (0,03 bytes/píxel, como `FakeServers` de #208) o el blanco (0,005 bytes/píxel)
  según la capa y la ventana; la IDEM, la tesela real no blanca de #207. Puede fallar una capa.
- Tramos inventados en EPSG:25830 con ids opacos inventados.
- CA4 usa las fixtures de #172 y #456 tal cual; los sha256 se calcularon en `main` antes de
  tocar nada (2026-12-21) y no dependen de la fecha del día.
- CA2 graba en `tests/fixtures/pnoa/` las respuestas reales de Aranjuez `PNOA2012` y `PNOA2010`
  (blanca) y de Colmenar `PNOA2012` (blanca), descargadas el 2026-12-21 (REGISTRY.md).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import requests

import tests.acceptance.test_historia_172 as historia_172
import tests.acceptance.test_historia_316 as historia_316
import tests.acceptance.test_historia_456 as historia_456
from parcel_intel.adapters.comparison_files import (
    JsonComparisonManifestReader,
    JsonComparisonSeriesReader,
    JsonComparisonSeriesWriter,
    read_stretches,
    series_writer,
)
from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.adapters.pnoa import client as pnoa_client
from parcel_intel.adapters.pnoa.window import PnoaWindowAdapter
from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.application import build_comparison_series
from parcel_intel.application.build_comparison_series import (
    BuildComparisonSeriesUseCase,
    SeriesFailuresError,
)
from parcel_intel.cli import main
from parcel_intel.domain.comparison_image import (
    COMPARISON_SLOTS,
    FLIGHTS,
    ComparisonSlot,
    FlightInfo,
    StretchRequest,
    attribution_for,
    comparison_windows,
)
from parcel_intel.domain.comparison_series import (
    MAX_SERIES_REQUESTS_PER_MUNICIPALITY,
    SERIES_CANDIDATES,
    SERIES_POLICY,
    SeriesManifest,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_images import (
    INDICIO_IMAGES_TEXT_VALIDATION,
    compute_indicio_images_text_hash,
)
from parcel_intel.domain.orthophoto import HistoricalVintage, Orthophoto, OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import ComparisonManifestFileError, OrthophotoNotCoveredError
from tests.adapters.pnoa.helpers import FIXTURES_DIR
from tests.fixtures.candidatos_publicar import generar
from tests.fixtures.candidatos_publicar.generar_idem import IDEM_REAL_PNG

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
INE = "28043"
DAY = date(2026, 12, 21)
X0, Y0 = 470000, 4440000
CRS = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}}
CLM = (2012, 2015, 2018, 2021, 2024)  # vuelos de Castilla-La Mancha
SHORT_ID = "a" * 16  # tramo de 80 m: una ventana
LONG_ID = "b" * 16  # tramo de 600 m: dos ventanas
_JPEG = b"\xff\xd8"
CADASTRAL_REFERENCE = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z](?:\d{4}[A-Z]{2})?\b", re.IGNORECASE)

# sha256 de los ficheros publicados con las fixtures de #172 y #456, calculados en `main`
# (250119ed) antes de tocar nada. Los dos de candidatos se recalcularon en #846: el único
# cambio es la etiqueta del criterio (`discrepancia_trazados@3`/`v3` → `@4`/`v4`). Los dos de
# discrepancias y el manifiesto de indicios también: además de la etiqueta cambian los ids (de
# registro, públicos y `ids_anteriores`; el criterio va en el id, ADR 0044 §3); geometrías,
# imágenes y textos son los mismos. El de la procedencia de discrepancias se recalculó en #843:
# el bloque `tramos` pasa a `tramos_indicio@4`, con `umbrales.longitud_descarte_m` y la clave
# `sin_tramos_significativos` (ADR 0149); la capa no cambia. Los cinco se recalcularon en #1033
# (ADR 0176) con la misma regla que en #846: candidatos, solo la etiqueta (`@4`/`v4` → `@5`/`v5`);
# discrepancias y el manifiesto de indicios, la etiqueta y los ids (en el escenario no hay
# DESPLAZAMIENTO de menos de 50 m: `cambio_criterio` sale todo «sin cambios»).
BEFORE = {
    "candidatos.geojson": "7f6b22e1232871ad172f54f2b54c0d3459d650e07c2538978f9ae6fe3c67b8fa",
    "candidatos.procedencia": "ab6dd44c28229f0cf3b0e917def1f779fda9a4cbbf36ad9cf6e7687e1ebf36f0",
    "comparacion_v2": "1748369478be2601494a0b0972ea5485a90e16fcd704d085f859d3a4b4baac86",
    "discrepancias.geojson": "8dd177df643d9c0f4c25b9b8c786df928b0459d369e91377c1ae95569bd792d7",
    "discrepancias.procedencia": "f66f582bfd9f1264734d7d5558aae07fff65f9c6d5e7875f65e1ac7cb22c5f93",
    "comparacion_indicios_v2": "83ff0a3e217b46514858f7171f5a9e1b10f5b94ef74db714b96c3fc574c86b80",
}


# --- Utilidades -----------------------------------------------------------------------


def _layer(vintage: HistoricalVintage) -> str:
    if isinstance(vintage, int):
        return f"PNOA{vintage}"
    if vintage == "CM_1975":
        return "fotosAereasHistoricas_1970-1979_orto-1975-ed50"
    if vintage == "CM_1991":
        return "fotosAereasHistoricas_1990-1999_orto-1991-ed50"
    return vintage


class SeriesServers:
    """`http_get` falso del IGN y de la IDEM; registra cada llamada.

    `blank` = capas (nombre de vuelo) con imagen blanca en todas las ventanas;
    `blank_in` = (capa, bbox) blancos en una sola ventana; `fail` = capas que lanzan."""

    def __init__(
        self,
        blank: Sequence[HistoricalVintage] = CLM,
        blank_in: Sequence[tuple[HistoricalVintage, str]] = (),
        fail: Sequence[HistoricalVintage] = (),
    ) -> None:
        self.blank = {_layer(v) for v in blank}
        self.blank_in = {(_layer(v), bbox) for v, bbox in blank_in}
        self.fail = {_layer(v) for v in fail}
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        layer = params["layers"]
        if layer in self.fail:
            raise requests.ConnectionError("conexión rechazada")
        if layer.startswith("fotosAereasHistoricas"):
            return IDEM_REAL_PNG
        pixels = int(params["width"]) * int(params["height"])
        if layer in self.blank or (layer, params["bbox"]) in self.blank_in:
            return _JPEG + b"\x00" * math.ceil(0.005 * pixels)
        return _JPEG + b"\x00" * math.ceil(0.03 * pixels)


def _feature(stretch_id: str, x: int, y: int, length: int) -> dict[str, object]:
    return {
        "type": "Feature",
        "properties": {"id": stretch_id},
        "geometry": {"type": "LineString", "coordinates": [[x, y], [x + length, y]]},
    }


def _write_stretches(path: Path, features: Sequence[dict[str, object]]) -> Path:
    collection = {"type": "FeatureCollection", "crs": CRS, "features": list(features)}
    path.write_text(json.dumps(collection), encoding="utf-8")
    return path


def _two_stretches(tmp_path: Path) -> Path:
    return _write_stretches(
        tmp_path / "tramos.geojson",
        [_feature(LONG_ID, X0, Y0 + 2000, 600), _feature(SHORT_ID, X0, Y0, 80)],
    )


def _serie(tramos: Path, cache: Path, out: Path, http: SeriesServers | None, *extra: str) -> int:
    """`imagenes-serie` por la CLI con el `http_get` falso (o sin red si `http` es None)."""
    args = main._build_parser().parse_args(
        [
            "imagenes-serie",
            "--municipio",
            INE,
            "--tramos",
            str(tramos),
            "--cache",
            str(cache),
            "--salida",
            str(out),
            *extra,
        ]
    )
    if http is None:
        code: int = args.func(args)
        return code
    original = main.build_series_use_case

    def _build(cache_dir: Path, output_dir: Path, offline: bool) -> BuildComparisonSeriesUseCase:
        return original(
            cache_dir, output_dir, offline, http_get=http, today=lambda: DAY, sleep=lambda _s: None
        )

    main.build_series_use_case = _build  # type: ignore[assignment]
    try:
        code = args.func(args)
    finally:
        main.build_series_use_case = original
    return code


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _ortho(window: OrthophotoWindow, vintage: HistoricalVintage) -> Orthophoto:
    image = f"{window.min_x}-{window.min_y}-{vintage}".encode()
    return Orthophoto(
        image=image,
        vintage=vintage,
        provenance=Provenance(
            source=FLIGHTS[vintage].source,
            url=comparison_window_url(window, vintage),
            retrieved_at=DAY,
            license="CC BY 4.0",
            redistribution=Redistribution.PUBLIC,
        ),
    )


class FakeWindows:
    """`OrthophotoWindowPort` falso: imagen salvo lo que `covered` diga que no; cuenta."""

    def __init__(
        self,
        covered: Callable[[OrthophotoWindow, HistoricalVintage], bool] = lambda w, v: True,
        failing: Callable[[OrthophotoWindow, HistoricalVintage], bool] = lambda w, v: False,
    ) -> None:
        self._covered = covered
        self._failing = failing
        self.calls: list[tuple[OrthophotoWindow, HistoricalVintage]] = []

    def get_orthophoto_window(
        self, window: OrthophotoWindow, vintage: HistoricalVintage
    ) -> Orthophoto:
        self.calls.append((window, vintage))
        if self._failing(window, vintage):
            raise TimeoutError("sin respuesta")
        if not self._covered(window, vintage):
            raise OrthophotoNotCoveredError(vintage)
        return _ortho(window, vintage)


class MemorySink:
    def __init__(self) -> None:
        self.written: list[SeriesManifest] = []

    def write(self, manifest: SeriesManifest) -> None:
        self.written.append(manifest)


def _line(x: float, y: float, length: float) -> MultiLineGeometry:
    return MultiLineGeometry((((x, y), (x + length, y)),), 25830)


def _request(stretch_id: str, x: float, y: float, length: float) -> StretchRequest:
    return StretchRequest(stretch_id, INE, _line(x, y, length))


# --- CA1 ------------------------------------------------------------------------------


def test_ca1_una_entrada_por_vuelo_de_la_serie_en_cada_ventana(tmp_path: Path) -> None:
    """CA1. Dado un municipio con tramos y ventanas, cuando se ejecuta `imagenes-serie`
    (política `imagenes_comparacion` v3), entonces el manifiesto
    `data/derived/comparacion_serie/<ine>.json` lleva, en cada ventana, **una entrada por cada
    vuelo de la serie del municipio** en el orden de `SERIES_CANDIDATES` (no una por franja),
    cada una con vuelo, periodo, resolución y atribución de `FLIGHTS`; las que tienen imagen
    llevan además sha256, bytes y procedencia (fuente, URL canónica, fecha de descarga,
    licencia, redistribución). Las ventanas son exactamente las de `comparison_windows` (las
    mismas que en v2). Con fixtures y un port falso."""
    tramos = _two_stretches(tmp_path)
    out = tmp_path / "serie"
    assert _serie(tramos, tmp_path / "raw", out, SeriesServers()) == 0
    manifest = _load(out / f"{INE}.json")
    assert manifest["municipio"] == INE
    assert manifest["politica"] == {"id": "imagenes_comparacion", "version": 3}
    expected_series = [v for v in SERIES_CANDIDATES if v not in CLM]
    assert manifest["serie"]["vuelos"] == expected_series
    requests_ = {r.stretch_id: r for r in read_stretches(tramos, INE)}
    assert [t["id"] for t in manifest["tramos"]] == [SHORT_ID, LONG_ID]
    for tramo in manifest["tramos"]:
        planned = comparison_windows(requests_[tramo["id"]].stretch)
        assert planned is not None
        assert [w["bbox"] for w in tramo["ventanas"]] == [
            [w.min_x, w.min_y, w.max_x, w.max_y] for w in planned
        ]
        for ventana, window in zip(tramo["ventanas"], planned, strict=True):
            assert [f["vuelo"] for f in ventana["vuelos"]] == expected_series
            for entry in ventana["vuelos"]:
                flight = FLIGHTS[entry["vuelo"]]
                assert entry["periodo"] == flight.period
                assert entry["resolucion_m"] == flight.resolution_m
                assert entry["atribucion"] == attribution_for(entry["vuelo"])
                assert entry["estado"] == "imagen"
                image = entry["imagen"]
                assert re.fullmatch(r"[0-9a-f]{64}", image["sha256"]) and image["bytes"] > 0
                assert image["procedencia"] == {
                    "fuente": flight.source,
                    "url": comparison_window_url(window, entry["vuelo"]),
                    "fecha_descarga": DAY.isoformat(),
                    "licencia": "CC BY 4.0",
                    "redistribucion": "publicable",
                }
    # Las ventanas son las mismas que en v2.
    v2 = tmp_path / "v2"
    use_case = main.build_comparison_use_case(
        tmp_path / "raw", v2, offline=True, today=lambda: DAY, sleep=lambda _s: None
    )
    use_case.execute(INE, read_stretches(tramos, INE))
    v2_manifest = _load(v2 / f"{INE}.json")
    assert [[w["bbox"] for w in t["ventanas"]] for t in v2_manifest["tramos"]] == [
        [w["bbox"] for w in t["ventanas"]] for t in manifest["tramos"]
    ]
    assert [[w["trazo_px"] for w in t["ventanas"]] for t in v2_manifest["tramos"]] == [
        [w["trazo_px"] for w in t["ventanas"]] for t in manifest["tramos"]
    ]
    # Ruta por defecto del criterio.
    parsed = main._build_parser().parse_args(
        ["imagenes-serie", "--municipio", INE, "--tramos", "x"]
    )
    assert parsed.salida == Path("data/derived/comparacion_serie")
    assert parsed.cache == Path("data/raw")


def test_ca1_con_el_port_falso(tmp_path: Path) -> None:
    """CA1 (caso de uso con un port falso): una entrada por vuelo de la serie, en orden."""
    sink = MemorySink()
    use_case = BuildComparisonSeriesUseCase(FakeWindows(), sink)
    manifest = use_case.execute(INE, [_request(SHORT_ID, X0, Y0, 80)])
    assert sink.written == [manifest]
    assert manifest.policy == SERIES_POLICY
    assert manifest.series.flights == SERIES_CANDIDATES
    (window,) = manifest.stretches[0].windows
    assert tuple(f.vintage for f in window.flights) == SERIES_CANDIDATES
    assert all(f.image is not None for f in window.flights)


# --- CA2 ------------------------------------------------------------------------------


def test_ca2_vuelo_en_blanco_en_todas_las_ventanas_queda_excluido(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un vuelo candidato que da imagen en blanco (`OrthophotoNotCoveredError`) en
    **todas** las ventanas del municipio, cuando se calcula la serie, entonces ese vuelo no
    entra en la serie ni en ninguna ventana y queda en `serie.excluidos` con vuelo, motivo
    `sin_imagen_en_el_municipio` y `ventanas_probadas`; el INE es el del manifiesto y la salida
    del comando lo imprime. Un municipio sin ventanas excluye todos los candidatos con motivo
    `sin_ventanas`. El resultado es el mismo en dos ejecuciones con la misma caché
    (`--sin-red`, comparación byte a byte)."""
    tramos = _two_stretches(tmp_path)
    out = tmp_path / "serie"
    capsys.readouterr()
    assert _serie(tramos, tmp_path / "raw", out, SeriesServers()) == 0
    printed = capsys.readouterr().out
    manifest = _load(out / f"{INE}.json")
    assert manifest["municipio"] == INE
    assert manifest["serie"]["excluidos"] == [
        {"vuelo": v, "motivo": "sin_imagen_en_el_municipio", "ventanas_probadas": 3} for v in CLM
    ]
    for tramo in manifest["tramos"]:
        for ventana in tramo["ventanas"]:
            assert not {f["vuelo"] for f in ventana["vuelos"]} & set(CLM)
    assert (
        f"{INE}: 2 tramos, 3 ventanas; serie de 12 vuelos; excluidos: 2012, 2015, 2018, 2021, "
        f"2024 (sin_imagen_en_el_municipio) -> {out / (INE + '.json')}"
    ) in printed

    # Reproducible: dos ejecuciones sin red con la misma caché dan los mismos bytes.
    first = (out / f"{INE}.json").read_bytes()
    again, other = tmp_path / "otra", tmp_path / "otra_mas"
    assert _serie(tramos, tmp_path / "raw", again, None, "--sin-red") == 0
    assert _serie(tramos, tmp_path / "raw", other, None, "--sin-red") == 0
    assert (again / f"{INE}.json").read_bytes() == first
    assert (other / f"{INE}.json").read_bytes() == first

    # Sin ventanas (solo un tramo demasiado largo): todos excluidos por `sin_ventanas`.
    largo = _write_stretches(tmp_path / "largo.geojson", [_feature("c" * 16, X0, Y0, 3000)])
    http = SeriesServers()
    assert _serie(largo, tmp_path / "raw2", tmp_path / "vacio", http) == 0
    empty = _load(tmp_path / "vacio" / f"{INE}.json")
    assert http.calls == []
    assert empty["serie"] == {
        "vuelos": [],
        "excluidos": [
            {"vuelo": v, "motivo": "sin_ventanas", "ventanas_probadas": 0}
            for v in SERIES_CANDIDATES
        ],
    }
    assert empty["tramos"] == [{"id": "c" * 16, "estado": "tramo_demasiado_largo", "ventanas": []}]


def test_ca2_logica_con_el_port_falso() -> None:
    """CA2 (caso de uso): un vuelo con imagen en una sola ventana sí entra en la serie."""
    near = _request(SHORT_ID, X0, Y0, 80)
    far = _request(LONG_ID, X0, Y0 + 5000, 80)
    (near_window,) = comparison_windows(near.stretch) or ()

    def covered(window: OrthophotoWindow, vintage: HistoricalVintage) -> bool:
        if vintage == 2012:
            return window == near_window  # solo en una ventana
        return vintage != 2015  # 2015: en blanco en todas

    manifest = BuildComparisonSeriesUseCase(FakeWindows(covered), MemorySink()).execute(
        INE, [far, near]
    )
    assert 2012 in manifest.series.flights
    assert [(e.vintage, e.reason, e.windows_probed) for e in manifest.series.excluded] == [
        (2015, "sin_imagen_en_el_municipio", 2)
    ]


# Ventanas de la verificación del arquitecto (2026-12-21), 448 px.
ARANJUEZ = OrthophotoWindow(444988, 4435488, 445212, 4435712, 25830, 448, 448)
COLMENAR = OrthophotoWindow(467488, 4441888, 467712, 4442112, 25830, 448, 448)
RECORDED = {
    (ARANJUEZ, "PNOA2012"): FIXTURES_DIR / "window_224_aranjuez_pnoa2012.jpg",
    (ARANJUEZ, "PNOA2010"): FIXTURES_DIR / "window_224_aranjuez_pnoa2010_blanca.jpg",
    (COLMENAR, "PNOA2012"): FIXTURES_DIR / "window_224_colmenar_pnoa2012_blanca.jpg",
}


def _detect(http_get: pnoa_client.HttpGetter, cache: Path) -> dict[str, bool]:
    adapter = PnoaWindowAdapter(CachedRawFetcher(http_get, cache, lambda: DAY))
    found: dict[str, bool] = {}
    for name, window, vintage in (
        ("aranjuez_2012", ARANJUEZ, 2012),
        ("aranjuez_2010", ARANJUEZ, 2010),
        ("colmenar_2012", COLMENAR, 2012),
    ):
        try:
            adapter.get_orthophoto_window(window, vintage)
        except OrthophotoNotCoveredError:
            found[name] = False
        else:
            found[name] = True
    return found


EXPECTED_DETECTION = {"aranjuez_2012": True, "aranjuez_2010": False, "colmenar_2012": False}


def test_ca2_deteccion_sobre_las_respuestas_grabadas(tmp_path: Path) -> None:
    """CA2 (sin red): la detección de blanco sobre las respuestas reales grabadas del IGN."""

    def recorded(url: str, params: dict[str, str]) -> bytes:
        for (window, layer), path in RECORDED.items():
            bbox = f"{window.min_x},{window.min_y},{window.max_x},{window.max_y}"
            if params["layers"] == layer and params["bbox"] == bbox:
                return path.read_bytes()
        raise AssertionError(params)

    assert _detect(recorded, tmp_path / "raw") == EXPECTED_DETECTION
    assert (FIXTURES_DIR / "window_224_aranjuez_pnoa2012.jpg").stat().st_size == 31456
    assert (FIXTURES_DIR / "window_224_colmenar_pnoa2012_blanca.jpg").stat().st_size == 1459


@pytest.mark.integration
@pytest.mark.red
def test_ca2_deteccion_real_en_el_wms_historico_del_ign(tmp_path: Path) -> None:
    """CA2 [integración, `red`]. La detección real en el WMS histórico del IGN: `PNOA2012` con
    imagen y `PNOA2010` en blanco en la ventana de Aranjuez `444988,4435488,445212,4435712`
    (448 px), y `PNOA2012` en blanco en la de Colmenar `467488,4441888,467712,4442112`."""
    assert _detect(pnoa_client.default_http_getter, tmp_path / "raw") == EXPECTED_DETECTION


# --- CA3 ------------------------------------------------------------------------------

# Copia literal de las 12 entradas de `FLIGHTS` y de `COMPARISON_SLOTS` antes de #860.
_IGN, _IDEM = "pnoa-historico", "idem-vuelos-historicos"
_IDEM_ATTRIBUTION = (
    "Información geográfica de la Comunidad de Madrid. Acceso público y gratuito en "
    "CC BY 4.0 Comunidad de Madrid ."
)
_IDEM_NOTICE = (
    "Cartografía de carácter informativo, sin valor vinculante en procedimientos administrativos."
)
FLIGHTS_BEFORE: dict[HistoricalVintage, FlightInfo] = {
    "AMS_1956-1957": FlightInfo(
        "AMS_1956-1957",
        "1956-1957",
        0.5,
        "Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es",
        _IGN,
        None,
    ),
    "CM_1975": FlightInfo("CM_1975", "1975", 0.5, _IDEM_ATTRIBUTION, _IDEM, _IDEM_NOTICE),
    "CM_1991": FlightInfo("CM_1991", "1991", 0.5, _IDEM_ATTRIBUTION, _IDEM, _IDEM_NOTICE),
    "SIGPAC": FlightInfo(
        "SIGPAC", "1997-2003", 0.5, "Orto-SIGPAC 1997-2003 CC-BY 4.0 scne.es", _IGN, None
    ),
    "OLISTAT": FlightInfo(
        "OLISTAT", "1997-1999", 1.0, "Orto-OLISTAT 1997-1999 CC-BY 4.0 scne.es", _IGN, None
    ),
    2006: FlightInfo(2006, "2006", 0.5, "PNOA 2006 CC-BY 4.0 scne.es", _IGN, None),
    2009: FlightInfo(2009, "2009", 0.5, "PNOA 2009 CC-BY 4.0 scne.es", _IGN, None),
    2011: FlightInfo(2011, "2011", 0.25, "PNOA 2011 CC-BY 4.0 scne.es", _IGN, None),
    2014: FlightInfo(2014, "2014", 0.25, "PNOA 2014 CC-BY 4.0 scne.es", _IGN, None),
    2017: FlightInfo(2017, "2017", 0.25, "PNOA 2017 CC-BY 4.0 scne.es", _IGN, None),
    2020: FlightInfo(2020, "2020", 0.25, "PNOA 2020 CC-BY 4.0 scne.es", _IGN, None),
    2023: FlightInfo(2023, "2023", 0.25, "PNOA 2023 CC-BY 4.0 scne.es", _IGN, None),
}
SLOTS_BEFORE = (
    ComparisonSlot("1956-1957", ("AMS_1956-1957",)),
    ComparisonSlot("1975", ("CM_1975",)),
    ComparisonSlot("1991", ("CM_1991",)),
    ComparisonSlot("1997-2003", ("SIGPAC", "OLISTAT")),
    ComparisonSlot("2006-2011", (2009, 2006, 2011)),
    ComparisonSlot("2014-2020", (2017, 2014, 2020)),
    ComparisonSlot("reciente", (2023,)),
)


def _period_key(vintage: HistoricalVintage) -> tuple[int, int]:
    first, _, last = FLIGHTS[vintage].period.partition("-")
    return int(first), int(last or first)


def test_ca3_flights_gana_los_cinco_vuelos_de_castilla_la_mancha() -> None:
    """CA3. Dado `FLIGHTS`, cuando se amplía, entonces gana `2012`, `2015`, `2018`, `2021` y
    `2024` con la atribución literal del SCNE `PNOA <año> CC-BY 4.0 scne.es`, fuente
    `pnoa-historico`, sin aviso, y resolución 0,5 m (2012 y 2015) o 0,25 m (2018, 2021 y 2024);
    las 12 entradas existentes y `COMPARISON_SLOTS` no cambian (un test las compara con una
    copia literal), y `SERIES_CANDIDATES` contiene exactamente los 17 vuelos de `FLIGHTS`
    ordenados por (año inicial, año final) del periodo. `CM_1956` sigue fuera."""
    resolutions = {2012: 0.5, 2015: 0.5, 2018: 0.25, 2021: 0.25, 2024: 0.25}
    for year, resolution in resolutions.items():
        assert FLIGHTS[year] == FlightInfo(
            year, str(year), resolution, f"PNOA {year} CC-BY 4.0 scne.es", "pnoa-historico", None
        )
    assert {k: v for k, v in FLIGHTS.items() if k not in resolutions} == FLIGHTS_BEFORE
    assert len(FLIGHTS) == 17
    assert COMPARISON_SLOTS == SLOTS_BEFORE
    assert len(SERIES_CANDIDATES) == 17
    assert set(SERIES_CANDIDATES) == set(FLIGHTS)
    assert list(SERIES_CANDIDATES) == sorted(FLIGHTS, key=_period_key)
    assert "CM_1956" not in FLIGHTS and "CM_1956" not in SERIES_CANDIDATES


# --- CA4 ------------------------------------------------------------------------------


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


OLD_INDICIO_WARNING = (
    "Imágenes limitadas: este indicio no ha sido revisado por una persona. Cuando se revise, "
    "se mostrarán todas las ventanas y épocas disponibles. Las imágenes muestran el terreno; "
    "no prueban nada."
)


def _como_antes_de_880(path: Path, *, with_sources: bool) -> str:
    """El fichero publicado de indicios sin el bloque `recorrido` y con el aviso viejo (#880)."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if with_sources:
        document.pop("recorrido")
        document["imagenes_comparacion"]["aviso"] = OLD_INDICIO_WARNING
        # `fuentes` y `atribucion` cuentan también los vuelos del recorrido: se vuelve a lo de
        # antes con las fuentes y atribuciones de las imágenes de «antes y ahora».
        document["fuentes"] = [
            f
            for f in document["fuentes"]
            if "periodo" not in f or f["periodo"] in ("1956-1957", "2023")
        ]
        return dump_provenance(document)
    document["properties"].pop("recorrido")
    for feature in document["features"]:
        feature["properties"].pop("recorrido")
        feature["properties"]["imagenes_comparacion"]["aviso"] = OLD_INDICIO_WARNING
    return dump_compact(document)


def _como_antes_de_851(text: str) -> str:
    """El `.procedencia.json` sin lo que trae #851 (ADR 0150): `retirada_trozos@4`, el bloque
    `red_ign` y los cuatro recuentos de la red del IGN."""
    document = json.loads(text)
    block = document["retirada"]
    assert block["metodo"] == "retirada_trozos@4"
    block["metodo"] = "retirada_trozos@2"
    block.pop("red_ign")
    block["metodos_senales"].pop("red_ign")
    block["umbrales"].pop("red_ign_racha_minima_m")
    block["umbrales"].pop("longitud_descarte_m")  # #1007 (enmienda al ADR 0149)
    block["recuento"].pop("partes_no_significativas")
    for key in (
        "cruces_red_ign",
        "metros_red_ign",
        "cruces_red_ign_parciales",
        "cruces_red_ign_sin_km",
    ):
        block["recuento"].pop(key)
    return dump_provenance(document)


def test_ca4_lo_publicado_no_cambia_ni_un_byte(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dados los manifiestos v2 existentes y las fixtures de las historias #172 y #456,
    cuando se ejecutan `publicar-candidatos` y `publicar-discrepancias` después del cambio,
    entonces sus ficheros publicados (`.geojson` y `.procedencia.json`) son **idénticos byte a
    byte** a los de antes del cambio (sha256 anotados en el test, calculados en `main` antes de
    tocar nada) y `imagenes-comparacion` / `imagenes-comparacion-indicios` escriben el mismo
    manifiesto v2."""
    site = tmp_path / "site" / "datos"
    assert historia_172._publicar(site) == 0
    candidatos = site / "candidatos"
    # Desde #879 (ADR 0155) los tramos llevan `recorrido`: sin él, lo publicado es idéntico byte
    # a byte a lo de antes (el v3 sintético de las fixtures tiene los mismos vuelos que el v2).
    layer_document = json.loads((candidatos / f"{INE}.geojson").read_text(encoding="utf-8"))
    layer_document["properties"].pop("recorrido")
    for feature in layer_document["features"]:
        feature["properties"].pop("recorrido")
    layer_text = dump_compact(layer_document)
    assert hashlib.sha256(layer_text.encode("utf-8")).hexdigest() == BEFORE["candidatos.geojson"]
    sidecar_document = json.loads(
        (candidatos / f"{INE}.geojson.procedencia.json").read_text(encoding="utf-8")
    )
    sidecar_document.pop("recorrido")
    sidecar_text = dump_provenance(sidecar_document)
    assert (
        hashlib.sha256(sidecar_text.encode("utf-8")).hexdigest() == BEFORE["candidatos.procedencia"]
    )
    # `imagenes-comparacion` (productor real de la fixture de #172) da el mismo manifiesto v2.
    regenerated = generar.manifest_text_for(historia_172.CANDIDATES_DIR / f"{INE}.geojson")
    assert hashlib.sha256(regenerated.encode("utf-8")).hexdigest() == BEFORE["comparacion_v2"]
    assert _sha(historia_172.MANIFEST) == BEFORE["comparacion_v2"]

    derived = tmp_path / "discrepancias"
    assert historia_316._discrepancias(derived, INE, "28045") == 0
    site2 = tmp_path / "site2"
    historia_456._publish(derived, site2, capsys, capas=historia_456.FIXTURES)
    layer, sidecar = historia_316._files(site2)
    # Desde #880 (ADR 0155) los indicios llevan `recorrido` y el aviso de sus imágenes es el
    # nuevo: deshaciendo esas dos cosas, lo publicado es idéntico byte a byte a lo de antes.
    layer_text = _como_antes_de_880(layer, with_sources=False)
    assert hashlib.sha256(layer_text.encode("utf-8")).hexdigest() == BEFORE["discrepancias.geojson"]
    sidecar_text = _como_antes_de_880(sidecar, with_sources=True)
    # Desde #904 (ADR 0160) el método del eje es `eje_franja_voronoi@2`; las vías de este
    # escenario no tienen ejes secundarios y es lo único que cambia.
    assert sidecar_text.count('"eje_franja_voronoi@2"') == 1
    sidecar_text = sidecar_text.replace('"eje_franja_voronoi@2"', '"eje_franja_voronoi@1"')
    # Desde #851 (ADR 0150) la retirada suma la red del IGN: método, bloque y recuentos nuevos.
    sidecar_text = _como_antes_de_851(sidecar_text)
    assert (
        hashlib.sha256(sidecar_text.encode("utf-8")).hexdigest()
        == BEFORE["discrepancias.procedencia"]
    )
    # `imagenes-comparacion-indicios` escribió el mismo manifiesto v2.
    assert (
        _sha(derived / "comparacion_indicios" / f"{INE}.json") == BEFORE["comparacion_indicios_v2"]
    )


def test_ca4_el_lector_v2_no_lee_un_v3_y_viceversa(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. El lector v2 no lee un manifiesto v3 (y viceversa): falla con el motivo, sin
    traza."""
    sink = MemorySink()
    BuildComparisonSeriesUseCase(FakeWindows(), sink).execute(INE, [_request(SHORT_ID, X0, Y0, 80)])
    v3_dir = tmp_path / "v3"
    JsonComparisonSeriesWriter(v3_dir).write(sink.written[0])
    with pytest.raises(ComparisonManifestFileError) as v2_error:
        JsonComparisonManifestReader(v3_dir).get_manifest(INE)
    assert v2_error.value.detail.startswith("politica: el manifiesto es de imagenes_comparacion v3")
    with pytest.raises(ComparisonManifestFileError) as v3_error:
        JsonComparisonSeriesReader(historia_172.COMPARISON_DIR).get_series(INE)
    assert v3_error.value.detail == (
        "politica: el manifiesto es de imagenes_comparacion v2, no de imagenes_comparacion v3"
    )
    # Por la CLI: `publicar-candidatos` con un manifiesto v3 sale con 1, con el motivo.
    capsys.readouterr()
    assert historia_172._publicar(tmp_path / "site", v3_dir) == 1
    err = capsys.readouterr().err
    assert "serie" in err and "Traceback" not in err


# --- CA5 ------------------------------------------------------------------------------


def test_ca5_vuelo_sin_imagen_en_una_ventana_lleva_sin_cobertura(tmp_path: Path) -> None:
    """CA5. Dado un vuelo de la serie del municipio sin imagen en una ventana concreta, cuando
    se genera el manifiesto, entonces esa ventana lleva su entrada con `estado:
    "sin_cobertura"` e `imagen: null`; nunca se omite en silencio. Un vuelo excluido del
    municipio (CA2) se declara una sola vez en `serie.excluidos`, no en cada ventana."""
    tramos = _two_stretches(tmp_path)
    short = read_stretches(tramos, INE)[1]
    (window,) = comparison_windows(short.stretch) or ()
    bbox = f"{window.min_x},{window.min_y},{window.max_x},{window.max_y}"
    http = SeriesServers(blank_in=[(2009, bbox)])
    out = tmp_path / "serie"
    assert _serie(tramos, tmp_path / "raw", out, http) == 0
    manifest = _load(out / f"{INE}.json")
    assert 2009 in manifest["serie"]["vuelos"]
    for tramo in manifest["tramos"]:
        for ventana in tramo["ventanas"]:
            (entry,) = [f for f in ventana["vuelos"] if f["vuelo"] == 2009]
            if tramo["id"] == SHORT_ID:
                assert entry == {
                    "vuelo": 2009,
                    "periodo": "2009",
                    "resolucion_m": 0.5,
                    "atribucion": "Obra derivada de PNOA 2009 CC-BY 4.0 scne.es",
                    "estado": "sin_cobertura",
                    "imagen": None,
                }
            else:
                assert entry["estado"] == "imagen"
            assert len(ventana["vuelos"]) == len(manifest["serie"]["vuelos"])
    text = (out / f"{INE}.json").read_text(encoding="utf-8")
    # Cada vuelo excluido aparece una sola vez: en `serie.excluidos`.
    for year in CLM:
        assert text.count(f'"vuelo": {year}') == 1


# --- CA6 ------------------------------------------------------------------------------


def test_ca6_topes_antes_de_pedir_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dado un municipio con más de 400 ventanas o con ventanas × vuelos candidatos >
    `MAX_SERIES_REQUESTS_PER_MUNICIPALITY` (7.000), cuando se ejecuta el comando, entonces sale
    con 1 **antes de pedir nada** (un port que cuenta las llamadas da 0) y lo dice."""
    assert MAX_SERIES_REQUESTS_PER_MUNICIPALITY == 7_000
    # 401 tramos cortos = 401 ventanas.
    features = [_feature(f"{i:016x}", X0, Y0 + 1000 * i, 80) for i in range(401)]
    tramos = _write_stretches(tmp_path / "muchos.geojson", features)
    http = SeriesServers()
    capsys.readouterr()
    assert _serie(tramos, tmp_path / "raw", tmp_path / "out", http) == 1
    assert http.calls == []
    assert "401 ventanas superan el tope de 400" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()

    # Tope de peticiones (ventanas × 17); se rebaja para probarlo con pocas ventanas.
    monkeypatch.setattr(build_comparison_series, "MAX_SERIES_REQUESTS_PER_MUNICIPALITY", 50)
    tres = _write_stretches(
        tmp_path / "tres.geojson", [_feature(f"{i:016x}", X0, Y0 + 1000 * i, 80) for i in range(3)]
    )
    http = SeriesServers()
    assert _serie(tres, tmp_path / "raw", tmp_path / "out", http) == 1
    assert http.calls == []
    err = capsys.readouterr().err
    assert "3 ventanas x 17 vuelos = 51 peticiones superan el tope de 50" in err
    assert "no se ha pedido ni escrito nada" in err
    fake = FakeWindows()
    with pytest.raises(build_comparison_series.SeriesRequestLimitError):
        BuildComparisonSeriesUseCase(fake, MemorySink()).execute(INE, read_stretches(tres, INE))
    assert fake.calls == []


def test_ca6_mismo_fetcher_que_imagenes_comparacion_y_coste_documentado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Las peticiones pasan por el `CachedRawFetcher` de `imagenes-comparacion` (misma
    caché `data/raw`, pausa de 1 s, User-Agent del proyecto, `Accept-Encoding: identity`), y
    `docs/comandos.md` documenta el coste: ventanas × 17 peticiones por municipio, las ya
    cacheadas por v2 no se repiten (estimación del ámbito en el Diseño)."""
    tramos = _write_stretches(tmp_path / "t.geojson", [_feature(SHORT_ID, X0, Y0, 80)])
    # v2 primero: puebla la caché con sus vuelos.
    v2_http = SeriesServers()
    main.build_comparison_use_case(
        tmp_path / "raw", tmp_path / "v2", False, v2_http, lambda: DAY, lambda _s: None
    ).execute(INE, read_stretches(tramos, INE))
    v2_layers = {params["layers"] for _, params in v2_http.calls}
    http = SeriesServers()
    assert _serie(tramos, tmp_path / "raw", tmp_path / "serie", http) == 0
    asked = [params["layers"] for _, params in http.calls]
    assert len(asked) == len(set(asked)) == 17 - len(v2_layers)
    assert not set(asked) & v2_layers  # las cacheadas por v2 no se repiten
    # La pausa de 1 s entre peticiones reales.
    pauses: list[float] = []
    fresh = SeriesServers()
    main.build_series_use_case(
        tmp_path / "raw_nueva", tmp_path / "s2", False, fresh, lambda: DAY, pauses.append
    ).execute(INE, read_stretches(tramos, INE))
    assert len(fresh.calls) == 17
    assert pauses and all(0 < pause <= 1.0 for pause in pauses)
    # El getter por defecto manda `identity` y el User-Agent del proyecto.
    sent: list[dict[str, Any]] = []

    class _Response:
        content = b"\xff\xd8"

        def raise_for_status(self) -> None:
            return None

    def fake_get(url: str, **kwargs: Any) -> _Response:
        sent.append(kwargs)
        return _Response()

    monkeypatch.setattr(requests, "get", fake_get)
    pnoa_client.default_http_getter(pnoa_client.WMS_HISTORICO_URL, {"layers": "PNOA2012"})
    assert sent[0]["headers"] == {
        "Accept-Encoding": "identity",
        "User-Agent": pnoa_client.USER_AGENT,
    }
    # Coste documentado.
    docs = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    block = docs.split("(`imagenes-serie`, historia #860")[1].split("\n\n")[0]
    assert "ventanas × 17" in block
    assert "no se repiten" in block
    assert "3.230" in block


# --- CA7 ------------------------------------------------------------------------------


def test_ca7_un_fallo_no_escribe_y_no_es_blanco(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado un fallo de petición (red, `ServiceException`, caché ausente con `--sin-red`)
    en cualquier vuelo candidato de cualquier ventana, cuando se ejecuta el comando, entonces
    no se escribe el manifiesto de ese municipio, cada fallo sale como `FALLO <id> vuelo
    <vuelo>: <tipo de error>` y el comando sale con 1; un fallo no se trata como blanco (no
    excluye el vuelo)."""
    tramos = _write_stretches(tmp_path / "t.geojson", [_feature(SHORT_ID, X0, Y0, 80)])
    out = tmp_path / "serie"
    capsys.readouterr()
    assert _serie(tramos, tmp_path / "raw", out, SeriesServers(fail=[2014])) == 1
    err = capsys.readouterr().err
    assert f"FALLO {SHORT_ID} vuelo 2014: ConnectionError" in err
    assert f"No se ha escrito el manifiesto de {INE}." in err
    assert not (out / f"{INE}.json").exists()

    # `ServiceException` (respuesta XML del WMS en lugar de JPEG).
    class _ServiceException(SeriesServers):
        def __call__(self, url: str, params: dict[str, str]) -> bytes:
            if params["layers"] == "PNOA2018":
                self.calls.append((url, dict(params)))
                return (FIXTURES_DIR / "window_capa_inexistente_serviceexception.xml").read_bytes()
            return super().__call__(url, params)

    assert _serie(tramos, tmp_path / "raw_xml", out, _ServiceException()) == 1
    assert f"FALLO {SHORT_ID} vuelo 2018: NotJpegResponseError" in capsys.readouterr().err
    assert not (out / f"{INE}.json").exists()

    # Caché ausente con `--sin-red`: un fallo por cada vuelo, nada escrito.
    assert _serie(tramos, tmp_path / "vacia", out, None, "--sin-red") == 1
    err = capsys.readouterr().err
    assert err.count(f"FALLO {SHORT_ID} vuelo ") == 17
    assert not (out / f"{INE}.json").exists()

    # Un fallo no es blanco: el caso de uso no excluye el vuelo, falla.
    sink = MemorySink()
    use_case = BuildComparisonSeriesUseCase(FakeWindows(failing=lambda w, v: v == 2012), sink)
    with pytest.raises(SeriesFailuresError) as error:
        use_case.execute(INE, [_request(SHORT_ID, X0, Y0, 80)])
    assert error.value.failures == ((SHORT_ID, 2012, "TimeoutError"),)
    assert sink.written == []


# --- CA8 ------------------------------------------------------------------------------


def _serie_indicios(entrada: Path, cache: Path, out: Path, http: SeriesServers, *codes: str) -> int:
    args = main._build_parser().parse_args(
        [
            "imagenes-serie-indicios",
            *[part for code in codes for part in ("--municipio", code)],
            "--entrada",
            str(entrada),
            "--cache",
            str(cache),
            "--salida",
            str(out),
        ]
    )
    original = main.build_indicio_series_use_case

    def _build(input_dir: Path, cache_dir: Path, output_dir: Path, offline: bool) -> Any:
        return original(
            input_dir, cache_dir, output_dir, offline, http, lambda: DAY, lambda _s: None
        )

    main.build_indicio_series_use_case = _build  # type: ignore[assignment]
    try:
        code: int = args.func(args)
    finally:
        main.build_indicio_series_use_case = original
    return code


def test_ca8_imagenes_serie_indicios(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA8. Dado el informe INTERNO de discrepancias de un municipio, cuando se ejecuta
    `imagenes-serie-indicios --municipio <ine> [...] | --ambito`, entonces escribe
    `data/derived/comparacion_serie_indicios/<ine>.json` con un tramo por indicio publicable
    (id `record_id`, trazo `image_axis`, los mismos que `imagenes-comparacion-indicios`), con
    el mismo todo o nada por municipio, el lote sigue con los demás, sale con 1 si alguno falla
    y con 2 sin `--municipio` ni `--ambito`; un informe publicable (redactado) en `--entrada`
    falla."""
    derived = tmp_path / "discrepancias"
    assert historia_316._discrepancias(derived, INE, "28045") == 0
    interno = derived / "interno"
    # v2 de los indicios con el productor real, para comparar tramos, ventanas y trazo.
    v2 = tmp_path / "v2"
    main.build_indicio_comparison_use_case(
        interno, tmp_path / "raw", v2, False, SeriesServers(), lambda: DAY, lambda _s: None
    ).execute(INE)
    out = tmp_path / "serie_indicios"
    capsys.readouterr()
    assert _serie_indicios(interno, tmp_path / "raw", out, SeriesServers(), INE, "28045") == 0
    for code in (INE, "28045"):
        assert (out / f"{code}.json").is_file()
    series = _load(out / f"{INE}.json")
    v2_manifest = _load(v2 / f"{INE}.json")
    assert [t["id"] for t in series["tramos"]] == [t["id"] for t in v2_manifest["tramos"]]
    assert series["tramos"], "la fixture de #94 tiene indicios publicables"
    for mine, theirs in zip(series["tramos"], v2_manifest["tramos"], strict=True):
        assert [(w["bbox"], w["trazo_px"]) for w in mine["ventanas"]] == [
            (w["bbox"], w["trazo_px"]) for w in theirs["ventanas"]
        ]
    assert f"{INE}: {len(series['tramos'])} indicios" in capsys.readouterr().out

    # El lote sigue: un municipio sin informe falla, el otro se escribe; sale con 1.
    lote = tmp_path / "lote"
    assert _serie_indicios(interno, tmp_path / "raw", lote, SeriesServers(), "28099", INE) == 1
    assert (lote / f"{INE}.json").is_file() and not (lote / "28099.json").exists()
    # Todo o nada por municipio: un fallo no escribe ese municipio.
    nada = tmp_path / "nada"
    http = SeriesServers(fail=[2017])
    assert _serie_indicios(interno, tmp_path / "raw_fallo", nada, http, INE) == 1
    assert not (nada / f"{INE}.json").exists()
    assert "FALLO " in capsys.readouterr().err
    # Sin municipio ni ámbito: 2.
    args = main._build_parser().parse_args(["imagenes-serie-indicios"])
    assert args.func(args) == 2
    assert args.salida == Path("data/derived/comparacion_serie_indicios")
    assert args.entrada == Path("data/derived/discrepancias/interno")
    assert main._build_parser().parse_args(["imagenes-serie-indicios", "--ambito"]).ambito
    # El informe publicable (redactado) falla.
    capsys.readouterr()
    redactado = tmp_path / "redactado"
    assert (
        _serie_indicios(derived / "publicable", tmp_path / "raw", redactado, SeriesServers(), INE)
        == 1
    )
    assert "no se ha escrito nada" in capsys.readouterr().err
    assert not (redactado / f"{INE}.json").exists()


# --- CA9 ------------------------------------------------------------------------------


@pytest.fixture
def written_series(tmp_path: Path) -> tuple[Path, SeriesManifest]:
    def covered(window: OrthophotoWindow, vintage: HistoricalVintage) -> bool:
        return vintage not in (2015, 2018) and not (vintage == 2009 and window.min_y > Y0 + 1000)

    sink = MemorySink()
    BuildComparisonSeriesUseCase(FakeWindows(covered), sink).execute(
        INE,
        [_request(SHORT_ID, X0, Y0, 80), _request(LONG_ID, X0, Y0 + 2000, 600)],
    )
    directory = tmp_path / "v3"
    JsonComparisonSeriesWriter(directory).write(sink.written[0])
    return directory, sink.written[0]


def _variant(tmp_path: Path, source: Path, change: Callable[[dict[str, Any]], object]) -> Path:
    document = copy.deepcopy(_load(source / f"{INE}.json"))
    change(document)
    directory = tmp_path / f"variante_{len(list(tmp_path.glob('variante_*')))}"
    directory.mkdir()
    (directory / f"{INE}.json").write_text(json.dumps(document), encoding="utf-8")
    return directory


def _first_entry(document: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = document["tramos"][0]["ventanas"][0]["vuelos"][0]
    return entry


def _set_entry(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        _first_entry(document)[key] = value

    return change


def _set_provenance(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        _first_entry(document)["imagen"]["procedencia"][key] = value

    return change


def _cm_1956(document: dict[str, Any]) -> None:
    document["serie"]["vuelos"][0] = "CM_1956"


def _swap_entries(document: dict[str, Any]) -> None:
    flights = document["tramos"][0]["ventanas"][0]["vuelos"]
    flights[0], flights[1] = flights[1], flights[0]


def _both(document: dict[str, Any]) -> None:
    document["serie"]["vuelos"].append(2015)


def _policy_v2(document: dict[str, Any]) -> None:
    document["politica"]["version"] = 2


def test_ca9_ida_y_vuelta_y_rechazos_con_el_campo(
    tmp_path: Path, written_series: tuple[Path, SeriesManifest]
) -> None:
    """CA9. Dado un manifiesto v3, cuando lo lee `JsonComparisonSeriesReader`, entonces
    devuelve el mismo `SeriesManifest` que se escribió (ida y vuelta exacta) y rechaza con el
    campo que falla: política distinta de v3, vuelo fuera de `SERIES_CANDIDATES` (p. ej.
    `CM_1956`), URL distinta de `comparison_window_url(ventana, vuelo)`, fuente, periodo,
    resolución o atribución distintos de `FLIGHTS`, entradas de una ventana que no coinciden en
    orden con `serie.vuelos`, y un vuelo a la vez en la serie y en los excluidos."""
    directory, manifest = written_series
    assert JsonComparisonSeriesReader(directory).get_series(INE) == manifest
    assert JsonComparisonSeriesReader(tmp_path / "no_existe").get_series(INE) is None
    entry = "tramos.0.ventanas.0.vuelos.0"
    cases: list[tuple[Callable[[dict[str, Any]], object], str]] = [
        (_policy_v2, "politica:"),
        (_cm_1956, "serie.vuelos.0: el vuelo 'CM_1956' no es de la serie"),
        (
            _set_provenance("url", "https://www.ign.es/wms/pnoa-historico?layers=PNOA2009"),
            f"{entry}.imagen.procedencia.url:",
        ),
        (
            _set_provenance("fuente", "idem-vuelos-historicos"),
            f"{entry}.imagen.procedencia.fuente:",
        ),
        (_set_entry("periodo", "1955-1957"), f"{entry}.periodo:"),
        (_set_entry("resolucion_m", 0.25), f"{entry}.resolucion_m:"),
        (_set_entry("atribucion", "Obra derivada de otra cosa"), f"{entry}.atribucion:"),
        (_swap_entries, "tramos.0.ventanas.0.vuelos: las entradas no coinciden en orden"),
        (_both, "serie: el vuelo 2015 está a la vez en la serie y en los excluidos"),
    ]
    for change, fragment in cases:
        variant = _variant(tmp_path, directory, change)
        with pytest.raises(ComparisonManifestFileError) as error:
            JsonComparisonSeriesReader(variant).get_series(INE)
        assert fragment in error.value.detail, (fragment, error.value.detail)


# --- CA10 -----------------------------------------------------------------------------

_ALLOWED_KEYS = {
    "municipio", "politica", "id", "version", "serie", "vuelos", "excluidos", "vuelo",
    "motivo", "ventanas_probadas", "huecos", "desde", "hasta", "tramos", "estado", "ventanas",
    "bbox", "srid", "ancho_px", "alto_px", "trazo_px", "periodo", "resolucion_m", "atribucion",
    "imagen", "sha256", "bytes", "procedencia", "fuente", "url", "fecha_descarga", "licencia",
    "redistribucion",
}  # fmt: skip


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for item in value.values() for k in _keys(item)}
    if isinstance(value, list):
        return {k for item in value for k in _keys(item)}
    return set()


def test_ca10_solo_ine_ids_opacos_y_vuelos_fuera_de_site_y_tope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA10. Dado el manifiesto v3, cuando se inspecciona, entonces solo lleva el INE, ids
    opacos de tramo y datos de vuelo (sin referencia catastral, nombre de finca, paraje ni
    persona), nada se escribe en `site/`, y pesa como mucho 3.000.000 bytes (si no, sale con 1
    sin escribir, como v2)."""
    monkeypatch.chdir(tmp_path)
    tramos = _two_stretches(tmp_path)
    assert _serie(tramos, Path("raw"), Path("data/derived/comparacion_serie"), SeriesServers()) == 0
    path = tmp_path / "data" / "derived" / "comparacion_serie" / f"{INE}.json"
    text = path.read_text(encoding="utf-8")
    document = _load(path)
    assert _keys(document) <= _ALLOWED_KEYS
    assert not CADASTRAL_REFERENCE.search(text)
    assert not (tmp_path / "site").exists()
    assert len(text.encode("utf-8")) <= 3_000_000
    assert {t["id"] for t in document["tramos"]} == {SHORT_ID, LONG_ID}
    # Tope de tamaño: sale con 1 sin escribir.
    monkeypatch.setattr(series_writer, "MAX_MANIFEST_BYTES", 1_000)
    capsys.readouterr()
    assert _serie(tramos, Path("raw"), Path("grande"), SeriesServers()) == 1
    assert "no se ha escrito el manifiesto" in capsys.readouterr().err
    assert not (tmp_path / "grande" / f"{INE}.json").exists()


# --- CA11 -----------------------------------------------------------------------------


def test_ca11_adr_con_la_enmienda_y_aviso_sin_cambios() -> None:
    """CA11. Dado el ADR de esta historia, cuando se fusiona, entonces existe en `docs/adr/`
    con la enmienda al ADR 0092, el ADR 0092 gana una sección «Enmienda del <fecha> (historia
    #860)» que remite a él, y `INDICIO_IMAGES_WARNING` y su huella
    (`INDICIO_IMAGES_TEXT_VALIDATION`) **no cambian** en esta historia (test)."""
    adr_dir = ROOT / "docs" / "adr"
    (adr,) = adr_dir.glob("0152-*.md")
    text = adr.read_text(encoding="utf-8")
    assert "Historia: #860" in text
    assert "## Enmienda del ADR 0092" in text
    (adr_0092,) = adr_dir.glob("0092-*.md")
    text_0092 = adr_0092.read_text(encoding="utf-8")
    assert re.search(r"## Enmienda del \d{4}-\d{2}-\d{2} \(historia #860\)", text_0092)
    assert adr.name in text_0092
    assert INDICIO_IMAGES_TEXT_VALIDATION is not None
    assert INDICIO_IMAGES_TEXT_VALIDATION.text_hash == compute_indicio_images_text_hash()
    assert INDICIO_IMAGES_TEXT_VALIDATION.validation_url.endswith("issuecomment-7912241745")
