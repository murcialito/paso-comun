"""Ensayo REAL de `publicar-discrepancias` en la republicación (historia #831, CA6): sin ningún
stub del composition root, con una cobertura histórica real (unidad 280075-w1 de #313: un solo
tipo de documento con unidades, el resto vacío) y el reloj que lanza. Habría detectado el
fallo `reloj` de la cobertura vacía. Todo en `tmp_path`."""

import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main
from parcel_intel.cli.republicacion import CommandPublicationRehearsal
from parcel_intel.domain.republication import published_paths
from tests.acceptance.test_historia_313 import UNIT_ID, _add_unit
from tests.acceptance.test_historia_316 import FIXTURES, INE
from tests.indicio_publication_support import indicio_publication_options


def _run(args: list[str]) -> int:
    parsed = main._build_parser().parse_args(args)
    return int(parsed.func(parsed))


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    derived = tmp_path / "derived"
    args = ["discrepancias", "--entrada", str(FIXTURES), "--salida", str(derived)]
    assert _run([*args, "--municipio", INE]) == 0
    work = tmp_path / "work"
    options = indicio_publication_options(derived / "publicable", FIXTURES, work=work)
    curated, cache = tmp_path / "curated", tmp_path / "cache"
    (curated / "historico").mkdir(parents=True)
    _add_unit(curated / "historico", cache, UNIT_ID)
    mirror = tmp_path / "entradas" / INE
    shutil.copytree(FIXTURES, mirror)
    shutil.copytree(derived / "publicable", mirror / "discrepancias" / "publicable")
    shutil.copytree(derived / "interno", mirror / "discrepancias" / "interno")
    shutil.copytree(work / "comparacion_indicios", mirror / "comparacion_indicios")
    for name in ("tramos_indicio", "zona_edificada", "planeamiento_trozos", "red_ign_trozos"):
        shutil.copytree(work / name, mirror / name / "interno")
    direct = tmp_path / "directo"
    options[options.index("--curated-historico") + 1] = str(curated / "historico")
    options[options.index("--cache-historico") + 1] = str(cache)
    args = ["publicar-discrepancias", "--entrada", str(derived / "publicable")]
    args += ["--salida", str(direct), "--municipio", INE, *options]
    assert _run(args) == 0
    return {"tmp": tmp_path, "curated": curated, "cache": cache, "direct": direct}


def test_ensayo_real_reproduce_publicar_discrepancias_sin_reloj(world: dict[str, Path]) -> None:
    tmp = world["tmp"]
    published = tmp / "site"
    published.mkdir()
    rehearsal = CommandPublicationRehearsal(
        tmp / "entradas", published, world["cache"], world["curated"]
    )
    outcome = rehearsal.rehearse(INE, {})
    assert outcome.failure is None
    layer = f"discrepancias/{INE}.geojson"
    assert outcome.files[layer] == (world["direct"] / layer).read_bytes()
    assert outcome.files[layer + ".procedencia.json"] is not None
    again = rehearsal.rehearse(INE, outcome.files)
    assert dict(again.files) == dict(outcome.files)
    assert set(outcome.files) >= set(published_paths(INE))


def test_cualquier_otro_uso_del_reloj_sigue_fallando(
    world: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp = world["tmp"]
    original = main.build_historic_coverage_source

    def sneaky(curated: Path, cache: Path, today: Any = None, **kwargs: Any) -> Any:
        source = original(curated, cache, today, **kwargs)

        class Peeking:
            def get_coverage(self, kind: Any) -> Any:
                today()  # un `today()` escondido en la ruta de publicación
                return source.get_coverage(kind)

            def skipped_units(self) -> Any:
                return source.skipped_units()

        return Peeking()

    monkeypatch.setattr(main, "build_historic_coverage_source", sneaky)
    published = tmp / "site"
    published.mkdir()
    rehearsal = CommandPublicationRehearsal(
        tmp / "entradas", published, world["cache"], world["curated"]
    )
    assert rehearsal.rehearse(INE, {}).failure == "reloj"
