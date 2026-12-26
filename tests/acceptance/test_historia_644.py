"""Historia #644: señal interna `barrera_osm` por candidato a corte, en un fichero aparte
(hija B1 de #622, ADR 0121). Sin red: todo sale de cachés fabricadas con respuestas sintéticas."""

import ast
import hashlib
import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from pyproj import Transformer

from parcel_intel.adapters.barrier_signal_files import JsonBarrierSignalReader
from parcel_intel.adapters.cut_candidate_files.geojson_reader import GeoJsonCutCandidateReader
from parcel_intel.adapters.cut_candidate_files.geojson_writer import GeoJsonCutCandidateWriter
from parcel_intel.adapters.discrepancy_files.geojson_writer import GeoJsonDiscrepancyWriter
from parcel_intel.adapters.ign_admin_units.adapter import IgnAdministrativeUnitsAdapter
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.cli import main as cli
from parcel_intel.domain.barrier_signal import (
    BARRIER_SIGNAL_ACTIVE,
    BARRIER_WEIGHTS,
    BarrierReading,
    read_barriers,
    strip_half_width,
)
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, bbox_with_margin
from parcel_intel.domain.physical_barrier import PhysicalBarrier
from tests import barrier_signal_support as s
from tests import cut_signal_support as cs
from tests.municipal_layer_fixtures import FakeIgnHttp

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).parents[2]
SRC = ROOT / "src" / "parcel_intel"
D1 = date(2026, 12, 6)
INE = "28043"
INVENTED_ID = 987654321
_TO_4326 = Transformer.from_crs(25830, 4326, always_xy=True)

_QUERY_KIND = {
    '"barrier"="gate"': "gate",
    '"barrier"="fence"': "fence",
    '"access"="private"': "access_private",
    '"access"="no"': "access_no",
}


@pytest.fixture(autouse=True)
def _fuera_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """Si el comando tuviera guarda de `CI`/`GITHUB_ACTIONS`, los tests no dependen de ella."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


class FakeOverpass:
    """Sirve una respuesta Overpass sintética (sin etiquetas) por tipo, con coordenadas
    EPSG:25830 pasadas a 4326."""

    def __init__(self, by_kind: dict[str, list[list[tuple[float, float]]]]) -> None:
        self._by_kind = by_kind

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        kind = next(k for needle, k in _QUERY_KIND.items() if needle in params["data"])
        elements: list[dict[str, object]] = []
        for number, points in enumerate(self._by_kind.get(kind, [])):
            ll = [_TO_4326.transform(x, y) for x, y in points]
            if len(ll) == 1:
                elements.append(
                    {"type": "node", "id": INVENTED_ID + number, "lat": ll[0][1], "lon": ll[0][0]}
                )
            else:
                elements.append(
                    {
                        "type": "way",
                        "id": INVENTED_ID + number,
                        "geometry": [{"lat": lat, "lon": lon} for lon, lat in ll],
                    }
                )
        body = {"osm3s": {"timestamp_osm_base": "2026-12-05T20:00:00Z"}, "elements": elements}
        return json.dumps(body).encode()


def _centre(cache: Path) -> tuple[float, float]:
    adapter = IgnAdministrativeUnitsAdapter(
        cli.AMBITO_HITO_BBOX_ETRS89,
        fetcher=CachedRawFetcher(FakeIgnHttp(), cache, lambda: D1, sleep=lambda _: None),
        today=lambda: D1,
    )
    boundary = adapter.get_municipal_boundaries([INE])[0]
    minx, miny, maxx, maxy = bbox_with_margin(boundary.geometry, 0.0)
    return round((minx + maxx) / 2), round((miny + maxy) / 2)


def _download(cache: Path, by_kind: dict[str, list[list[tuple[float, float]]]]) -> None:
    lines, failed = cli.build_osm_barrier_download(
        cache,
        False,
        [INE],
        ign_http_get=FakeIgnHttp(),
        osm_http_get=FakeOverpass(by_kind),
        today=lambda: D1,
        sleep=lambda _: None,
        monotonic=lambda: 0.0,
    )
    assert not failed and lines


class World:
    """Directorios de un municipio: candidatos, discrepancias, caché y salida."""

    def __init__(self, tmp_path: Path) -> None:
        self.cache = tmp_path / "raw"
        self.candidates = tmp_path / "candidatos"
        self.discrepancies = tmp_path / "discrepancias"
        self.output = tmp_path / "barreras"
        self.cx, self.cy = _centre(self.cache)

    def stretch(self, dy: float = 0.0, length: float = 200.0) -> MultiLineGeometry:
        return s.line((self.cx, self.cy + dy), (self.cx + length, self.cy + dy))

    def write(self, *candidates: CutCandidate, subject: Geometry | None = None) -> None:
        report = MunicipalCutCandidateReport(
            municipality_code=INE,
            method=CUT_METHOD,
            discrepancy_criterion_id="discrepancia_trazados@4",
            base_record_ids=("r1",),
            signals=(),
            candidates=tuple(candidates),
        )
        GeoJsonCutCandidateWriter(self.candidates).write(report)
        record = cs.base_record("r1", self.stretch())
        if subject is not None:
            record = replace(record, trails=(replace(record.trails[0], geometry=subject),))
        GeoJsonDiscrepancyWriter(self.discrepancies, publishable=False).write(cs.report_of(record))

    def run(self, *extra: str) -> int:
        argv = [
            "barreras-osm-candidatos",
            "--municipio",
            INE,
            "--entrada",
            str(self.candidates),
            "--discrepancias",
            str(self.discrepancies),
            "--cache",
            str(self.cache),
            "--salida",
            str(self.output),
            *extra,
        ]
        args = cli._build_parser().parse_args(argv)
        code: int = args.func(args)
        return code

    @property
    def output_file(self) -> Path:
        return self.output / f"{INE}.json"


def _candidate(world: World, candidate_id: str = "0123456789abcdef") -> CutCandidate:
    return s.candidate(world.stretch(), candidate_id=candidate_id)


def test_ca1_ejemplo_trabajado_del_adr() -> None:
    """Dado el ejemplo trabajado del ADR (candidato con `confianza_base` d = 0,691 y `confianza`
    c = 0,415, sujeto línea), cuando hay una `gate` a 4 m del tramo, entonces `estado =
    con_barrera`, `peso = 0,3` y `confianza_revision = 0,498`; con solo una `access_private` a
    4 m, `0,443`; con solo una `fence` a 18 m, `0,456`; con solo una `access_no` a 18 m,
    `sin_barrera` y `confianza_revision = 0,415`. Con una `gate` a 4 m y diez `access_private`
    a 2 m, `peso = 0,3` (se aplica el mayor, no se suman)."""
    stretch = s.line((1000.0, 0.0), (1200.0, 0.0))
    candidate = s.candidate(stretch)

    def read(*barriers: PhysicalBarrier) -> BarrierReading:
        return read_barriers(candidate, 0.0, s.downloads(barriers))

    gate = read(s.barrier("gate", (1100.0, 4.0)))
    assert (gate.status, gate.weight, gate.review_confidence) == ("con_barrera", 0.3, 0.498)
    assert read(s.barrier("access_private", (1100.0, 4.0))).review_confidence == 0.443
    assert read(s.barrier("fence", (1100.0, 18.0))).review_confidence == 0.456
    access_no = read(s.barrier("access_no", (1100.0, 18.0)))
    assert (access_no.status, access_no.review_confidence) == ("sin_barrera", 0.415)
    many = read(
        s.barrier("gate", (1100.0, 4.0)),
        *[s.barrier("access_private", (1100.0 + i, 2.0)) for i in range(10)],
    )
    assert many.weight == 0.3 and many.review_confidence == 0.498
    assert BARRIER_SIGNAL_ACTIVE is False
    assert BARRIER_WEIGHTS[("gate", "cerca")] == 0.30


def test_ca2_franja_de_via_pecuaria_distancia_al_borde() -> None:
    """Dado un candidato cuyo sujeto es una franja de vía pecuaria de semianchura h ≈ 20 m
    (rectángulo de 40 m × 400 m; el tramo es el pseudo-eje), cuando hay una `gate` en el borde de
    la franja, entonces `distancia_m` = 0 (± 0,5) y apoya; una a 15 m fuera del borde da
    `distancia_m` ≈ 15 y cae en la banda. Caso no trivial: tramo multiparte (dos líneas) y una
    `fence` como vía de varios segmentos que cruza el tramo sin tener ningún vértice cerca
    (distancia 0)."""
    strip = Geometry(rings=(((0, 0), (400, 0), (400, 40), (0, 40), (0, 0)),), srid=25830)
    h = strip_half_width(strip)
    assert h == pytest.approx(20.0, abs=2.0)
    axis = s.line((1000.0, 0.0), (1400.0, 0.0))
    candidate = s.candidate(axis)
    edge = read_barriers(candidate, h, s.downloads([s.barrier("gate", (1200.0, h))]))
    assert edge.status == "con_barrera"
    assert edge.barriers[0].distance_m == pytest.approx(0.0, abs=0.5)
    far = read_barriers(candidate, h, s.downloads([s.barrier("gate", (1200.0, h + 15.0))]))
    assert far.barriers[0].distance_m == pytest.approx(15.0, abs=0.5)
    assert far.weight == 0.15  # banda

    multi = s.candidate(
        replace(axis, lines=(((1000.0, 0.0), (1100.0, 0.0)), ((1300.0, 0.0), (1400.0, 0.0))))
    )
    # Cruza la segunda parte por x = 1350 con vértices a 100 m del tramo (y la primera no la toca).
    crossing = s.barrier(
        "fence", (1350.0, -300.0), (1350.0, -100.0), (1350.0, 100.0), (1350.0, 300.0)
    )
    reading = read_barriers(multi, 0.0, s.downloads([crossing]))
    assert reading.barriers[0].distance_m == 0.0 and reading.weight == 0.3


def test_ca3_solo_los_candidatos_del_fichero_y_nada_cambia_en_ellos(tmp_path: Path) -> None:
    """Dado un municipio con barreras junto a tramos sin candidato, cuando se ejecuta
    `barreras-osm-candidatos`, entonces el fichero solo tiene entradas para los `candidate_id`
    del fichero interno de candidatos (mismo conjunto y orden) y el fichero de candidatos, la
    huella `candidate_fingerprint` y `confidence` no cambian (test que compara bytes del fichero
    de candidatos antes y después)."""
    world = World(tmp_path)
    near = _candidate(world, "ffffffffffffffff")
    other = s.candidate(world.stretch(dy=2000.0), candidate_id="0000000000000001")
    world.write(near, other)
    by_kind = {
        "gate": [
            [(world.cx + 100, world.cy + 4)],  # junto al candidato
            [(world.cx + 100, world.cy + 600)],  # junto a un tramo SIN candidato
        ],
        "fence": [[(world.cx + 150, world.cy + 900)]],
    }
    _download(world.cache, by_kind)
    candidates_file = world.candidates / f"{INE}.geojson"
    before = candidates_file.read_bytes()
    reader = GeoJsonCutCandidateReader(world.candidates)

    def _disk_candidates() -> list[CutCandidate]:
        disk_report = reader.get_report(INE)
        assert disk_report is not None
        return list(disk_report.candidates)

    fingerprints = [candidate_fingerprint(c) for c in _disk_candidates()]
    confidences = [c.confidence for c in _disk_candidates()]

    assert world.run() == 0

    assert candidates_file.read_bytes() == before
    # huella y confianza calculadas desde el fichero leído del disco, antes y después
    assert [candidate_fingerprint(c) for c in _disk_candidates()] == fingerprints
    assert [c.confidence for c in _disk_candidates()] == confidences
    assert (near.confidence, other.confidence) == (s.CONF, s.CONF)
    report = JsonBarrierSignalReader(world.output).get_report(INE)
    assert report is not None
    assert [r.candidate_id for r in report.readings] == ["ffffffffffffffff", "0000000000000001"]
    assert [r.status for r in report.readings] == ["con_barrera", "sin_barrera"]
    assert report.readings[0].review_confidence == 0.498
    assert report.readings[0].confidence == s.CONF  # la confianza del candidato no se toca


def test_ca4_sin_cache_de_osm_sin_datos_con_aviso_y_salida_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio sin caché de OSM de alguno de los 4 tipos, cuando se ejecuta, entonces
    todos sus candidatos salen `sin_datos` con motivo «sin caché de OSM de <tipo>; ejecuta
    osm-barreras-municipios en local», `confianza_revision = confianza`, `AVISO <ine>: …` en
    stderr, sale con 0 y nunca hay `sin_barrera`. Un candidato cuya caja ampliada (25 m + h)
    sale de la caja descargada, o cuyo registro de discrepancia base no está en el informe
    interno, sale `sin_datos` con su motivo; los demás no cambian."""
    world = World(tmp_path)  # deja el límite del IGN en la caché, pero ninguna descarga de OSM
    world.write(_candidate(world, "aaaaaaaaaaaaaaaa"), _candidate(world, "bbbbbbbbbbbbbbbb"))
    capsys.readouterr()
    assert world.run() == 0
    captured = capsys.readouterr()
    assert f"AVISO {INE}: " in captured.err
    report = JsonBarrierSignalReader(world.output).get_report(INE)
    assert report is not None
    assert {r.status for r in report.readings} == {"sin_datos"}
    for reading in report.readings:
        assert reading.reason == (
            "sin caché de OSM de gate; ejecuta osm-barreras-municipios en local"
        )
        assert reading.review_confidence == reading.confidence

    # Con la caché completa, un candidato con el registro base ausente es sin_datos y el otro no.
    _download(world.cache, {"gate": [[(world.cx + 100, world.cy + 4)]]})
    orphan = s.candidate(world.stretch(), candidate_id="cccccccccccccccc", discrepancy_id="r9")
    world.write(_candidate(world, "aaaaaaaaaaaaaaaa"), orphan)
    assert world.run() == 0
    report = JsonBarrierSignalReader(world.output).get_report(INE)
    assert report is not None
    assert [r.status for r in report.readings] == ["con_barrera", "sin_datos"]
    assert "registro de discrepancia base" in (report.readings[1].reason or "")
    assert report.readings[1].review_confidence == report.readings[1].confidence

    # Un tramo que sale de la caja descargada (más de 25 m + h) es sin_datos con su motivo.
    outside = read_barriers(
        s.candidate(s.line((900.0, 0.0), (1200.0, 0.0))),
        0.0,
        s.downloads(box=(950.0, -100.0, 1300.0, 100.0)),
    )
    assert outside.status == "sin_datos" and "sale de la caja" in (outside.reason or "")


def test_ca5_el_fichero_lleva_solo_la_lista_blanca_y_nada_publico_lo_lee(tmp_path: Path) -> None:
    """El fichero `data/derived/barreras_osm/interno/<ine>.json` lleva por candidato solo
    `candidate_id`, `estado`, `motivo`, `confianza`, `confianza_base`, `confianza_revision`,
    `peso`, `barreras` = [{`tipo`, `distancia_m`}] (solo las de ≤ 25 m, ordenadas por distancia y
    tipo); en la colección, `formato`, `metodo`, `municipio`, `umbrales` con `umbral_validado:
    false`, `redistribucion: solo_uso_interno` y la procedencia de las 4 descargas. Nunca
    geometría, id de OSM ni etiquetas (lista blanca en el sink). Un test comprueba que ningún
    módulo de `publicar-*`, `publicar-kit-campo*`, `paquete-evidencia`, `armar-backoffice`,
    `dossier` ni `site/` importa el port o el adapter de esta señal ni menciona `barreras_osm`."""
    world = World(tmp_path)
    world.write(_candidate(world))
    _download(
        world.cache,
        {
            "gate": [[(world.cx + 100, world.cy + 4)], [(world.cx + 100, world.cy + 80)]],
            "access_private": [[(world.cx + 50, world.cy + 4.0)]],
        },
    )
    assert world.run() == 0
    text = world.output_file.read_text(encoding="utf-8")
    document = json.loads(text)
    assert list(document) == [
        "formato",
        "metodo",
        "municipio",
        "umbrales",
        "redistribucion",
        "procedencia",
        "candidatos",
    ]
    assert document["formato"] == "barreras_osm@1" and document["municipio"] == INE
    assert document["umbrales"]["umbral_validado"] is False
    assert document["redistribucion"] == "solo_uso_interno"
    assert len(document["procedencia"]) == 4
    assert {p["licencia"] for p in document["procedencia"]} == {"ODbL 1.0"}
    assert {p["redistribucion"] for p in document["procedencia"]} == {"solo_uso_interno"}
    (item,) = document["candidatos"]
    assert list(item) == [
        "candidate_id",
        "estado",
        "motivo",
        "confianza",
        "confianza_base",
        "confianza_revision",
        "peso",
        "barreras",
    ]
    assert [(b["tipo"], b["distancia_m"]) for b in item["barreras"]] == [
        ("access_private", 4.0),
        ("gate", 4.0),
    ]
    assert str(INVENTED_ID) not in text  # ningún id de OSM
    assert "coordinates" not in text and "geometry" not in text and "tags" not in text

    _assert_nothing_public_reads_the_signal()


_TERMS = re.compile(
    r"barrier_signal|barrera_osm|barreras_osm|barreras-osm"
    r"|BarrierSignal|BarrierReading|MunicipalBarrierReport|ComputeBarrierSignal",
    re.IGNORECASE,
)
_ALLOWED = {
    "domain/barrier_signal.py",
    "ports/barrier_signal_sink.py",
    "ports/barrier_signal_source.py",
    "ports/errors.py",  # solo la clase BarrierSignalFileError
    "application/barrier_signal.py",
    "cli/main.py",
    # Desde #645: la medición (agregados) y el listado de revisión con la señal apagada.
    "domain/barrier_measurement.py",
    "application/measure_barrier_signal.py",
    "application/list_candidate_reviews.py",
    # Desde #1048: el catálogo de señales de revisión la nombra solo como señal fuera del minado.
    "domain/review_signals.py",
}
_ALLOWED_PREFIX = "adapters/barrier_signal_files/"
_CLI_OWN = {
    "build_barrier_signal_use_case",
    "_barreras_osm_candidatos",
    "_build_parser",
    # Desde #645: medición y uso en `revision-candidatos` (apagado por defecto).
    "build_barrier_measurement_use_case",
    "_medir_barreras_osm",
    "build_candidate_review_use_case",
    "_barrier_review_dir",
    "_barrier_review_line",
    # Desde #963: listas de nombres de subcomando (ADR 0166), sin leer la señal.
    "INTERNAL_COMMANDS",
    "PUBLISHING_COMMANDS",
}


def _assert_nothing_public_reads_the_signal() -> None:
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC).as_posix()
        if relative in _ALLOWED or relative.startswith(_ALLOWED_PREFIX):
            continue
        if _TERMS.search(path.read_text(encoding="utf-8")):
            offenders.append(relative)
    assert offenders == []

    # En el composition root solo la tocan su función de armado, su comando y el parser.
    source = (SRC / "cli" / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    leaking: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            continue
        target = node.target if isinstance(node, ast.AnnAssign) else None
        own_name = getattr(node, "name", None) or getattr(target, "id", None)
        if own_name in _CLI_OWN:
            continue
        segment = ast.get_source_segment(source, node) or ""
        if _TERMS.search(segment):
            leaking.append(f"{type(node).__name__}:{getattr(node, 'name', node.lineno)}")
    assert leaking == []

    # Ni el sitio, ni lo curado, ni los workers, ni los scripts la mencionan.
    for folder in ("site", "curated", "infra", "scripts"):
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if "node_modules" in path.parts or ".wrangler" in path.parts:
                continue
            if path.is_file() and path.stat().st_size < 5_000_000:
                try:
                    content = path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                assert not _TERMS.search(content), path


def test_ca6_reproducible_sin_red_y_guardas_del_lote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reproducible byte a byte (dos ejecuciones dan el mismo fichero); sin red (siempre lee la
    caché con el adapter de #643 en modo sin red; no hay `--sin-red`); sin LLM. Sin fichero de
    candidatos: «sin candidatos», no escribe, no es fallo. Un fichero de candidatos o informe
    roto: `FALLO <ine>: …`, el lote sigue y sale con 1. Sin `--municipio` ni `--ambito` sale
    con 1."""
    import requests

    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("la señal no debe pedir red")

    world = World(tmp_path)
    world.write(_candidate(world))
    _download(world.cache, {"gate": [[(world.cx + 100, world.cy + 4)]]})
    monkeypatch.setattr(requests, "get", no_network)

    assert world.run() == 0
    first = world.output_file.read_bytes()
    assert hashlib.sha256(first).digest() == hashlib.sha256(world.output_file.read_bytes()).digest()
    assert world.run() == 0
    assert world.output_file.read_bytes() == first
    assert (
        "--sin-red"
        not in cli._build_parser()
        .format_help()
        .split("barreras-osm-candidatos")[-1][:1500]
        .split("\n\n")[0]
    )
    with pytest.raises(SystemExit):
        cli._build_parser().parse_args(["barreras-osm-candidatos", "--sin-red"])

    # Sin fichero de candidatos: no escribe y no es fallo.
    empty = World(tmp_path / "otro")
    capsys.readouterr()
    args = cli._build_parser().parse_args(
        [
            "barreras-osm-candidatos",
            "--municipio",
            INE,
            "--entrada",
            str(empty.candidates),
            "--discrepancias",
            str(empty.discrepancies),
            "--cache",
            str(world.cache),
            "--salida",
            str(empty.output),
        ]
    )
    assert args.func(args) == 0
    assert "sin candidatos" in capsys.readouterr().out
    assert not empty.output.exists()

    # Un fichero de candidatos roto: FALLO, el lote sigue (segundo municipio) y sale con 1.
    (world.candidates / f"{INE}.geojson").write_text("{roto", encoding="utf-8")
    capsys.readouterr()
    assert world.run() == 1
    assert f"FALLO {INE}:" in capsys.readouterr().err

    # Sin --municipio ni --ambito sale con 1.
    args = cli._build_parser().parse_args(["barreras-osm-candidatos"])
    assert args.func(args) == 1
    assert "--municipio" in capsys.readouterr().err
