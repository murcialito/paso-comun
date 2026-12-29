"""Historia #1000: tramos-indicio y las lecturas internas usan los municipios de la tanda.

Todo sintético: ningún id, coordenada ni nombre de vía reales. Los docstrings copian los
criterios.
"""

import argparse
import dataclasses
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.scope import batch_codes
from parcel_intel.ports.errors import LivestockTrailCacheUnavailableError
from tests.municipal_layer_fixtures import municipal_boundaries

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
LESSONS = (ROOT / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")


def _parse(argv: list[str]) -> argparse.Namespace:
    return main._build_parser().parse_args(argv)


def _layers_with_batch_municipality(code: str) -> tuple[MunicipalLivestockTrailLayer, ...]:
    boundaries = municipal_boundaries()
    moved = dataclasses.replace(boundaries[0], ine_code=code)
    return tuple(
        MunicipalLivestockTrailLayer(municipality=b, trails=()) for b in [*boundaries[1:], moved]
    )


def test_ca1_las_capas_se_leen_para_los_municipios_de_la_tanda(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Con `--tanda <id>` (o `--municipio` de una tanda en preparación en un comando interno),
    las capas de vías pecuarias se leen para los municipios de esa tanda; `tramos-indicio
    --tanda lote-1` produce tramos con fixtures sintéticas de un municipio fuera del piloto."""
    code = batch_codes("lote-1")[0]
    assert code not in main.AMBITO_HITO_INE
    seen: list[Any] = []

    def build(cache: Path, offline: bool, **kwargs: Any) -> Any:
        seen.append(tuple(kwargs["ine_codes"]))
        return _layers_with_batch_municipality(code)

    monkeypatch.setattr(main, "build_municipal_layers", build)
    layers = main._ScopeLivestockLayers(
        tmp_path, lambda u, p: b"", lambda u, p: b"", [*main.AMBITO_HITO_INE, code]
    )

    assert layers.get_layer(code).municipality.ine_code == code
    assert code in seen[0]
    with pytest.raises(LivestockTrailCacheUnavailableError):
        layers.get_layer("00000")


def test_ca1_tramos_indicio_con_tanda_pasa_los_municipios_de_la_tanda(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`tramos-indicio --tanda lote-1` produce tramos con fixtures sintéticas de un municipio
    fuera del piloto."""
    captured: dict[str, Any] = {}

    class _Stop:
        def execute(self, code: str) -> None:
            return None

    def build(entrada: Path, salida: Path, cache: Path, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return _Stop()

    monkeypatch.setattr(main, "build_indicio_stretches_use_case", build)
    args = _parse(["tramos-indicio", "--tanda", "lote-1", "--salida", str(tmp_path)])

    assert args.func(args) == 0
    assert set(batch_codes("lote-1")) <= set(captured["ine_codes"])
    assert set(main.AMBITO_HITO_INE) <= set(captured["ine_codes"])


def test_ca2_otras_lecturas_internas_ya_usan_la_tanda() -> None:
    """Busca y corrige cualquier otra lectura interna que dependa de la lista fija del ámbito
    publicado en vez de la tanda pedida; lista en la PR lo que encuentres."""
    source = (ROOT / "src" / "parcel_intel" / "cli" / "main.py").read_text(encoding="utf-8")
    assert "ine_codes=_layer_scope_codes(codes)" in source
    assert main._layer_scope_codes([]) == list(main.AMBITO_HITO_INE)


def test_ca3_la_guarda_de_publicacion_no_cambia() -> None:
    """Ningún comando de `PUBLISHING_COMMANDS` ni de `REVIEW_DEPLOYMENT_COMMANDS` gana acceso a
    municipios de una tanda en preparación (la guarda de #963 no cambia)."""
    assert "tramos-indicio" in main.INTERNAL_COMMANDS
    assert "tramos-indicio" not in main.PUBLISHING_COMMANDS | main.REVIEW_DEPLOYMENT_COMMANDS
    assert main._layer_scope_codes([]) == list(main.AMBITO_HITO_INE)
    assert (
        main.build_indicio_stretches_use_case.__defaults__ is not None
        or main.build_indicio_stretches_use_case.__kwdefaults__ is not None
    )


def test_ca4_sin_tanda_el_ambito_es_el_del_piloto(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Las salidas del piloto no cambian."""
    captured: dict[str, Any] = {}

    class _Stop:
        def execute(self, code: str) -> None:
            return None

    def build(entrada: Path, salida: Path, cache: Path, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return _Stop()

    monkeypatch.setattr(main, "build_indicio_stretches_use_case", build)
    args = _parse(["tramos-indicio", "--ambito", "--salida", str(tmp_path)])

    assert args.func(args) == 0
    assert tuple(captured["ine_codes"]) == tuple(main.AMBITO_HITO_INE)


def test_ca5_leccion() -> None:
    """Lección en `docs/lessons/LESSONS.md`."""
    assert "## Historia #1000:" in LESSONS
