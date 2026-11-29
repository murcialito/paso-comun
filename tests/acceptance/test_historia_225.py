"""Historia #225: minuta MTN50 0606 Chinchón (IGN, 1963): georreferenciar y cargar trazados
aprobados. Los docstrings copian el criterio literal.

Todo con la fixture SINTÉTICA `c0606-w1` (recorte real del render del WMS, puntos y trazados
inventados, sin parecido con trazados reales), como en #62. Los puntos de control, la
digitalización y la aprobación reales son tarea humana en una PR (la historia lo dice: «los
puntos de control y la aprobación son del revisor humano»): ningún test crea
`curated/historico/c0606-*` y ningún agente marca nada como aprobado.
Notas, anotadas en la PR:
- El criterio habla de tipo `minuta`; el diseño cerrado de #221 lo nombra `minuta_mtn50` y la
  unidad `c0606-w1`.
- CA5: la descarga real es [integración] y lleva `red`.
"""

import contextlib
import hashlib
import json
import re
import shutil
from collections.abc import Iterator, Sequence
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_historic import CuratedHistoricFiles
from parcel_intel.adapters.ign_historic import IgnHistoricImageAdapter, default_http_get
from parcel_intel.cli import main
from parcel_intel.domain.georeferencing import (
    IGN_HISTORIC_LICENSE,
    GeoreferenceUnit,
    SyncOutcome,
)
from parcel_intel.domain.historic_trail import HistoricTrail, derived_work_attribution
from parcel_intel.domain.public_card import MINUTA_MTN50_ATTRIBUTION
from parcel_intel.domain.trail_evidence import layer_attributions
from parcel_intel.ports.georeference_repository import GeoreferenceRepositoryPort
from tests.adapters.evidence.helpers import PNOA_FIXTURE

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
CATASTRONES = REPO / "tests" / "fixtures" / "caminos" / "catastrones"
HISTORICO = REPO / "tests" / "fixtures" / "caminos" / "planimetrias" / "historico"
RECORTE = CATASTRONES / "recorte_0606_1km_2mpx.png"
UNIT = "c0606-w1"
SOURCE = "Minuta MTN50, IGN, hoja 0606"
ATTRIBUTION = f"Obra derivada de {SOURCE} 1963 CC-BY 4.0 © Instituto Geográfico Nacional de España"
DOWNLOAD_DATE = "2026-11-27"
TODAY = date(2026, 11, 29)


class RecordingRepository:
    """Doble de `GeoreferenceRepositoryPort`: registra cada llamada."""

    def __init__(self) -> None:
        self.calls: list[tuple[GeoreferenceUnit, tuple[HistoricTrail, ...]]] = []

    def sync_unit(self, unit: GeoreferenceUnit, approved: Sequence[HistoricTrail]) -> SyncOutcome:
        self.calls.append((unit, tuple(approved)))
        ids = tuple(sorted(t.identifier for t in approved))
        return SyncOutcome(inserted=ids, updated=(), unchanged=(), withdrawn=())

    def get_unit(self, unit_id: str) -> GeoreferenceUnit:  # pragma: no cover - no se usa
        raise AssertionError("no se usa")

    def list_unit_trail_ids(self, unit_id: str) -> tuple[str, ...]:  # pragma: no cover
        raise AssertionError("no se usa")


def _populate_cache(cache: Path) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    body = RECORTE.read_bytes()
    spec = CuratedHistoricFiles(HISTORICO).read_unit(UNIT)
    (cache / f"{UNIT}.png").write_bytes(body)
    (cache / f"{UNIT}.provenance.json").write_text(
        json.dumps(
            {
                "fuente": spec.provenance_source,
                "url": spec.image_url,
                "fecha_descarga": DOWNLOAD_DATE,
                "licencia": IGN_HISTORIC_LICENSE,
                "sha256": hashlib.sha256(body).hexdigest(),
                "formato": "image/png",
                "ancho_px": 500,
                "alto_px": 500,
                "crs": "EPSG:25830",
            }
        ),
        encoding="utf-8",
    )


@pytest.fixture
def workdir(tmp_path: Path) -> tuple[Path, Path]:
    """(curated, cache): copia de la fixture y caché con su imagen."""
    curated = tmp_path / "curated"
    cache = tmp_path / "cache"
    shutil.copytree(HISTORICO / UNIT, curated / UNIT)
    _populate_cache(cache)
    return curated, cache


@pytest.fixture
def fake_repository(monkeypatch: pytest.MonkeyPatch) -> RecordingRepository:
    repository = RecordingRepository()

    @contextlib.contextmanager
    def _fake() -> Iterator[GeoreferenceRepositoryPort]:
        yield repository

    monkeypatch.setattr(main, "_georeference_repository", _fake)
    return repository


def _run(command: str, curated: Path, cache: Path) -> int:
    args = main._build_parser().parse_args(
        ["historico", command, UNIT, "--curated", str(curated), "--cache", str(cache), "--sin-red"]
    )
    code: int = args.func(args)
    return code


def _parse(stdout: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in stdout.splitlines():
        key, _, value = line.partition(": ")
        fields.setdefault(key, value)
    return fields


def _no_network(url: str, headers: object) -> bytes:
    raise AssertionError("sin red")


# --- CA1 -----------------------------------------------------------------


def test_ca1_la_unidad_valida_como_minuta_de_1963_con_su_procedencia(
    workdir: tuple[Path, Path],
    fake_repository: RecordingRepository,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA1. Dada la unidad de la minuta 0606, cuando se carga la entrada curada, entonces
    valida con tipo `minuta`, año 1963, escala 25000 y la procedencia (URL del `GetMap`,
    sha256, fecha de descarga, atribución de #211)."""
    curated, cache = workdir

    assert _run("cargar", curated, cache) == 0

    out = capsys.readouterr().out
    spec = CuratedHistoricFiles(curated).read_unit(UNIT)
    assert spec.document_kind == "minuta_mtn50"
    assert spec.document_date == date(1963, 1, 1)
    assert spec.document_date_precision == "year"
    assert spec.scale_denominator == 25000
    assert spec.image_url.startswith("https://www.ign.es/wms/primera-edicion-mtn?")
    assert "REQUEST=GetMap" in spec.image_url and "LAYERS=catastrones" in spec.image_url
    image = IgnHistoricImageAdapter(
        raw_dir=cache, http_get=_no_network, clock=lambda: date(2030, 1, 1), offline=False
    ).fetch(spec)
    sidecar = json.loads((cache / f"{UNIT}.provenance.json").read_text(encoding="utf-8"))
    assert image.provenance.source == sidecar["fuente"] == SOURCE
    assert image.provenance.url == sidecar["url"] == spec.image_url
    assert image.provenance.retrieved_at == date.fromisoformat(DOWNLOAD_DATE)
    assert image.provenance.license == sidecar["licencia"] == IGN_HISTORIC_LICENSE
    assert image.sha256 == sidecar["sha256"] == hashlib.sha256(RECORTE.read_bytes()).hexdigest()
    assert f"atribucion: {ATTRIBUTION}" in out.splitlines()
    unit = fake_repository.calls[0][0]
    assert MINUTA_MTN50_ATTRIBUTION in layer_attributions(unit)


# --- CA2 -----------------------------------------------------------------


def test_ca2_ajuste_respeta_los_umbrales_de_1_25000(
    workdir: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dados los puntos de control, cuando se ejecuta `historico ajuste`, entonces el
    veredicto respeta los umbrales de RMSE y RMSE LOO del ADR 0043; si es negativo, la unidad
    no se carga."""
    curated, cache = workdir

    assert _run("ajuste", curated, cache) == 0

    out = capsys.readouterr().out
    fields = _parse(out)
    assert fields["umbral_rmse_loo_m"] == "15.00"
    assert fields["umbral_residuo_max_m"] == "35.00"
    assert fields["veredicto"] == "aceptable"
    assert float(fields["rmse_loo_m"]) <= 15.0
    assert float(fields["residuo_max_m"]) <= 35.0
    assert int(fields["retenidos"]) >= 6 and int(fields["cuadrantes"]) >= 3
    for point in ("P01", "P02", "P03", "P04", "P05", "P06", "P07"):
        assert point in out


def test_ca2_veredicto_negativo_no_carga_la_unidad(
    workdir: tuple[Path, Path],
    fake_repository: RecordingRepository,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA2. [...] si es negativo, la unidad no se carga."""
    curated, cache = workdir
    path = curated / UNIT / "puntos_control.csv"
    path.write_text(
        path.read_text(encoding="utf-8").replace("466882.0", "467282.0"), encoding="utf-8"
    )

    assert _run("ajuste", curated, cache) == 1
    assert _run("cargar", curated, cache) == 1

    text = capsys.readouterr()
    assert fake_repository.calls == []
    assert re.search(r"rmse_loo \d+\.\d\d m > umbral 15\.00 m \(1:25000\)", text.out + text.err)


# --- CA3 -----------------------------------------------------------------


def test_ca3_evidencia_de_dos_paneles_con_procedencia(tmp_path: Path) -> None:
    """CA3. Dados trazados `propuesto`, cuando se ejecuta `historico evidencia`, entonces se
    genera el PNG de dos paneles con su procedencia."""
    curated, cache, cache_pnoa = tmp_path / "curated", tmp_path / "cache", tmp_path / "pnoa"
    shutil.copytree(HISTORICO / UNIT, curated / UNIT)
    _populate_cache(cache)
    pnoa = PNOA_FIXTURE.read_bytes()
    use_case = main.build_evidence_use_case(
        curated,
        cache,
        cache_pnoa,
        False,
        image_http_get=_no_network,
        pnoa_http_get=lambda url, params: pnoa,
        today=lambda: TODAY,
        sleep=lambda _s: None,
    )
    assert [r.trail_id for r in use_case.execute(UNIT)] == ["T003"]
    folder = curated / UNIT / "evidencia"
    shutil.rmtree(folder)

    args = main._build_parser().parse_args(
        [
            "historico",
            "evidencia",
            UNIT,
            "--curated",
            str(curated),
            "--cache",
            str(cache),
            "--cache-pnoa",
            str(cache_pnoa),
            "--sin-red",
        ]
    )
    code: int = args.func(args)  # la misma orden por la CLI, desde las cachés

    assert code == 0
    assert sorted(p.name for p in folder.iterdir()) == ["T003.png", "T003.procedencia.json"]
    assert (folder / "T003.png").read_bytes().startswith(b"\x89PNG")
    record = json.loads((folder / "T003.procedencia.json").read_text(encoding="utf-8"))
    assert "propietario" not in json.dumps(record).lower()


# --- CA4 -----------------------------------------------------------------


def test_ca4_solo_se_cargan_los_aprobados_por_una_persona(
    workdir: tuple[Path, Path],
    fake_repository: RecordingRepository,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA4. Dados trazados `aprobado` por un humano en la PR, cuando se ejecuta `historico
    cargar`, entonces solo esos se sincronizan; ningún agente marca aprobado."""
    curated, cache = workdir

    assert _run("cargar", curated, cache) == 0

    fields = _parse(capsys.readouterr().out)
    assert fields["propuestos"] == "1" and fields["rechazados"] == "1"
    assert len(fake_repository.calls) == 1
    trails = fake_repository.calls[0][1]
    assert sorted(t.identifier for t in trails) == [f"{UNIT}-T001", f"{UNIT}-T002"]
    for trail in trails:
        assert trail.document_kind == "minuta_mtn50"
        assert trail.document_id == "0606"
        assert trail.document_date == date(1963, 1, 1)
        assert trail.status == "approved"
        assert trail.provenance.source == SOURCE
        assert derived_work_attribution(trail) == ATTRIBUTION
        assert trail.georeferencing_error_m == pytest.approx(float(fields["rmse_loo_m"]), abs=0.005)
    # Ningún agente marca aprobado: la unidad real no existe hasta que una persona la revisa.
    assert not (REPO / "curated" / "historico").exists() or not list(
        (REPO / "curated" / "historico").glob("c0606-*")
    )


# --- CA5 -----------------------------------------------------------------


def test_ca5_la_fixture_es_sintetica_y_reproduce_ajuste_y_carga_sin_red(
    workdir: tuple[Path, Path], fake_repository: RecordingRepository
) -> None:
    """CA5. Los tests usan fixtures grabadas y no llaman a red; la descarga real es
    [integración]."""
    curated, cache = workdir
    folder = HISTORICO / UNIT
    assert "fixture-sintetica" in (folder / "unidad.json").read_text(encoding="utf-8")
    assert "fixture sintética" in (folder / "puntos_control.csv").read_text(encoding="utf-8")
    assert "fixture-sintetica" in (folder / "trazados.geojson").read_text(encoding="utf-8")
    assert RECORTE.stat().st_size < 3_000_000

    assert _run("ajuste", curated, cache) == 0
    assert _run("cargar", curated, cache) == 0
    assert len(fake_repository.calls[0][1]) == 2


@pytest.mark.integration
@pytest.mark.red
def test_ca5_descarga_real_del_getmap_de_catastrones(tmp_path: Path) -> None:
    """CA5. [integración] La descarga real del `GetMap` de la capa `catastrones` devuelve un
    PNG de la ventana declarada. (La unidad es sintética: su sha256 es el del recorte grabado,
    no el de la ventana real, así que aquí solo se comprueban formato y tamaño.)"""
    spec = CuratedHistoricFiles(HISTORICO).read_unit(UNIT)

    body = default_http_get(spec.image_url, {})

    assert body.startswith(b"\x89PNG\r\n\x1a\n")
    assert int.from_bytes(body[16:20], "big") == spec.image_width_px == 500
    assert int.from_bytes(body[20:24], "big") == spec.image_height_px == 500
