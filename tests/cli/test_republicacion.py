"""Ensayo de la republicación (`CommandPublicationRehearsal`) con las fixtures reales de
`publicar-candidatos` y un `data/` inexistente (historia #831). Todo en `tmp_path`."""

import json
import shutil
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from parcel_intel.adapters.comparison_files import (
    JsonComparisonManifestReader,
    JsonComparisonSeriesWriter,
)
from parcel_intel.cli import main
from parcel_intel.cli.republicacion import CommandPublicationRehearsal
from parcel_intel.domain.historic_coverage import HistoricCoverage
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.republication import optional_input_members, published_paths
from tests.acceptance.test_historia_170 import (
    CANDIDATES_DIR,
    CAPAS_DIR,
    COMPARISON_DIR,
    CURATED_DIR,
    INE,
    MEASUREMENT,
)
from tests.series_support import derive_series

DAY = date(2026, 12, 1)


class _EmptyHistoric:
    """Cobertura histórica vacía con fecha fija: no pide el reloj (unidades «aceptadas»)."""

    def get_coverage(self, document_kind: Any) -> HistoricCoverage:
        provenance = Provenance(
            "curated/historico", "https://example.invalid", DAY, "CC BY 4.0", Redistribution.PUBLIC
        )
        return HistoricCoverage(document_kind, provenance, (), ())

    def skipped_units(self) -> tuple[()]:
        return ()


def _historic_without_clock(
    curated: Path, cache: Path, today: Any = None, **kwargs: Any
) -> _EmptyHistoric:
    return _EmptyHistoric()


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    entries = tmp_path / "entradas"
    mirror = entries / INE
    (mirror / "candidatos" / "interno").mkdir(parents=True)
    shutil.copy(CANDIDATES_DIR / f"{INE}.geojson", mirror / "candidatos" / "interno")
    (mirror / "validacion").mkdir()
    shutil.copy(MEASUREMENT, mirror / "validacion" / "medicion.json")
    shutil.copytree(COMPARISON_DIR, mirror / "comparacion")
    # #879: la entrada trae el manifiesto v3 (sintético, derivado del v2 de la fixture).
    comparison = JsonComparisonManifestReader(COMPARISON_DIR).get_manifest(INE)
    assert comparison is not None
    JsonComparisonSeriesWriter(mirror / "comparacion_serie").write(derive_series(comparison))
    for layer in CAPAS_DIR.iterdir():
        shutil.copytree(layer, mirror / layer.name)
    curated = tmp_path / "curated"
    shutil.copytree(CURATED_DIR, curated / "candidatos")
    discrepancy_calls: list[dict[str, Any]] = []

    def fake_discrepancies(*args: Any, **kwargs: Any) -> Any:
        discrepancy_calls.append(kwargs)
        return SimpleNamespace(execute=lambda codes: SimpleNamespace(failures=()))

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", fake_discrepancies)
    monkeypatch.setattr(main, "build_historic_coverage_source", _historic_without_clock)
    published = tmp_path / "site"
    published.mkdir()
    rehearsal = CommandPublicationRehearsal(entries, published, tmp_path / "sin_cache", curated)
    return SimpleNamespace(
        rehearsal=rehearsal,
        curated=curated,
        calls=discrepancy_calls,
        tmp=tmp_path,
        published=published,
    )


def test_ensaya_candidatos_y_es_idempotente(world: SimpleNamespace) -> None:
    first = world.rehearsal.rehearse(INE, {})
    assert first.failure is None and not first.no_approved_candidates
    assert first.files[f"candidatos/{INE}.geojson"] is not None
    assert first.counts.stretches > 0
    again = world.rehearsal.rehearse(INE, first.files)
    assert dict(again.files) == dict(first.files)
    assert not list(world.published.iterdir())  # el ensayo no toca el árbol real


def test_sin_aprobados_borra_la_capa_y_su_entrada_del_indice(world: SimpleNamespace) -> None:
    first = world.rehearsal.rehearse(INE, {})
    (world.curated / "candidatos" / INE / "revision.json").write_text(
        json.dumps({"municipio": INE, "revisiones": []}), encoding="utf-8"
    )
    outcome = world.rehearsal.rehearse(INE, first.files)
    assert outcome.failure is None and outcome.no_approved_candidates
    assert outcome.files[f"candidatos/{INE}.geojson"] is None
    assert outcome.files[f"candidatos/{INE}.geojson.procedencia.json"] is None
    index = json.loads(outcome.files["indice.json"] or b"{}")
    assert all("candidatos" not in m["capas"] for m in index["municipios"])


def test_la_cobertura_vacia_de_produccion_no_pide_el_reloj(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    # El de producción: cobertura real sin unidades aceptadas; su fecha es constante.
    monkeypatch.undo()
    monkeypatch.setattr(
        main,
        "build_publish_discrepancies_use_case",
        lambda *a, **k: SimpleNamespace(execute=lambda codes: SimpleNamespace(failures=())),
    )
    outcome = world.rehearsal.rehearse(INE, {})
    assert outcome.failure is None


def test_cruces_retirados_y_revisables_van_a_un_temporal(world: SimpleNamespace) -> None:
    world.rehearsal.rehearse(INE, {})
    kwargs = world.calls[0]
    for key in ("crossings_dir", "withdrawn_dir", "revisables_dir"):
        path = Path(kwargs[key]).resolve()
        assert world.tmp not in path.parents and "data" not in path.parts[-3:]
        assert not path.exists()  # el temporal ya se borró


def test_los_ficheros_ensayados_son_los_publicados(world: SimpleNamespace) -> None:
    outcome = world.rehearsal.rehearse(INE, {})
    assert set(outcome.files) == {*published_paths(INE), "indice.json.procedencia.json"}


def test_ensaya_un_municipio_con_candidatos_y_serie_v3(world: SimpleNamespace) -> None:
    """CA10 de #879. La entrada con `comparacion_serie/<ine>.json` publica los candidatos con
    `recorrido`; el miembro es opcional en la entrada y se pasa a `publicar-candidatos`."""
    outcome = world.rehearsal.rehearse(INE, {})
    assert outcome.failure is None
    document = json.loads(outcome.files[f"candidatos/{INE}.geojson"] or b"{}")
    assert document["properties"]["recorrido"]["politica"] == "imagenes_comparacion v3"
    assert all("recorrido" in f["properties"] for f in document["features"])
    assert f"comparacion_serie/{INE}.json" in optional_input_members(INE)


@pytest.mark.serie_real
def test_sin_serie_v3_en_la_entrada_no_publica_candidatos(world: SimpleNamespace) -> None:
    """Hasta que el fundador suba la entrada con el v3, el ensayo falla con motivo fijo."""
    shutil.rmtree(world.tmp / "entradas" / INE / "comparacion_serie")
    outcome = world.rehearsal.rehearse(INE, {})
    assert outcome.failure == "publicacion_fallida" and outcome.files == {}


def test_el_ensayo_devuelve_la_coleccion_revisable(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#871, ADR 0153 §4: la guarda recibe la revisable que deja el ensayo en su temporal."""
    assert world.rehearsal.rehearse(INE, {}).revisable is None  # sin revisable: None

    def writing(*args: Any, **kwargs: Any) -> Any:
        target = Path(kwargs["revisables_dir"]) / f"{INE}.geojson"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'{"features": []}')
        return SimpleNamespace(execute=lambda codes: SimpleNamespace(failures=()))

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", writing)
    outcome = world.rehearsal.rehearse(INE, {})
    assert outcome.failure is None and outcome.revisable == b'{"features": []}'
