"""Aceptación de la historia #1046 (hija D de #1037, ADR 0175): encadenar mapas
`traslados_tanda@1` y guarda de subida.

Datos SINTÉTICOS (`tests/fixtures/traslados_tanda`); el Worker, con los tests de Node
(`H1046 CA1`); la subida, con el publicador de doble. Nada llama a la red."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.application.transfer_tanda import (
    PREVIOUS_MAP_INVALID,
    TransferTandaReviewsUseCase,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import cadastre_codes, scope
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.scope import ScopeBatch, ScopeMunicipality, ScopeStage
from parcel_intel.domain.tanda_transfer import (
    TANDA_TRANSFER_FILE_NAME,
    TANDA_TRANSFER_MAX_CHAIN,
)
from tests.acceptance.test_historia_1043 import _entry
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.application.test_transfer_tanda import (
    Sink,
    _first_map,
    _run,
    _third_generation,
    _use_case,
    _with_map,
)
from tests.fixtures import traslados_tanda as fx
from tests.fixtures.backoffice.subir import clear_env, patch_world
from tests.fixtures.backoffice_indicios.generar import approved_mark
from tests.infra.nodo_revision import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

MAP = TANDA_TRANSFER_FILE_NAME


def test_ca1_cadena_a_b_c_y_el_worker_ve_la_decision_sobre_c() -> None:
    """CA1. Dados un mapa anterior A→B y una pasada B→C, el mapa nuevo lleva, por destino C, `origenes` = [B, A] en ese orden, y el Worker (fixture de la hija C con `MAX_CADENA_TANDA` = 8) ve sobre C una decisión tomada sobre A."""
    deployed = _with_map(fx.new_tramos(), fx.NEW_CRITERION, _first_map())
    sink = Sink()
    outcome = _run(
        _use_case(deployed, fx.files(_third_generation(), "discrepancia_trazados@6"), sink)
    )
    assert outcome.outcome == "trasladado"
    document: Any = sink.written[fx.INE]
    pair = next(p for p in document["pares"] if p["destino"]["tramo_id"] == fx.tramo_id("C3"))
    assert [o["tramo_id"] for o in pair["origenes"]] == [fx.tramo_id("C2"), fx.tramo_id("C")]
    assert TANDA_TRANSFER_MAX_CHAIN == 8
    assert_node_tests_pass(r"^H1046 CA1:", 1)


def test_ca2_sin_cambios_conserva_pares_y_sin_traslado() -> None:
    """CA2. Dada una regeneración sin cambios de id ni huella, el mapa nuevo conserva todos los pares y `sin_traslado` del anterior."""
    first = _first_map()
    sink = Sink()
    deployed = _with_map(fx.new_tramos(), fx.NEW_CRITERION, first)
    _run(_use_case(deployed, fx.files(fx.new_tramos(), fx.NEW_CRITERION), sink))
    document: Any = sink.written[fx.INE]
    assert document["pares"] == first["pares"]
    assert document["sin_traslado"] == first["sin_traslado"]


def test_ca3_b_sin_pareja_lleva_sus_origenes_a_sin_traslado() -> None:
    """CA3. Un B sin pareja lleva a `sin_traslado` sus orígenes A con el mismo motivo; los `sin_traslado` anteriores se conservan; ningún id de origen aparece dos veces."""
    first = _first_map()
    deployed = _with_map(fx.new_tramos(), fx.NEW_CRITERION, first)
    only_a = [fx.Tramo(fx.tramo_id("A"), fx.indicio("A"), fx.sha("A"))]
    sink = Sink()
    _run(_use_case(deployed, fx.files(only_a, "discrepancia_trazados@6"), sink))
    document: Any = sink.written[fx.INE]
    listed = {n["tramo_id"]: n["motivo"] for n in document["sin_traslado"]}
    assert listed[fx.tramo_id("C")] == listed[fx.tramo_id("C2")] == "sin_pareja"
    for origin, reason in fx.EXPECTED_NOT_TRANSFERRED.items():
        assert listed[origin] == reason
    ids = [n["tramo_id"] for n in document["sin_traslado"]] + [
        o["tramo_id"] for p in document["pares"] for o in p["origenes"]
    ]
    assert len(ids) == len(set(ids))


def test_ca4_mapa_anterior_invalido_o_cadena_por_encima_del_tope_fallan_sin_escribir() -> None:
    """CA4. Un mapa anterior inválido o una cadena por encima del tope hacen fallar el municipio con un mensaje fijo, sin escribir."""
    first: Any = json.loads(json.dumps(_first_map()))
    bad = json.loads(json.dumps(first))
    bad["esquema"] = "otro"
    current = fx.files(_third_generation(), "discrepancia_trazados@6")
    sink = Sink()
    outcome = _run(_use_case(_with_map(fx.new_tramos(), fx.NEW_CRITERION, bad), current, sink))
    assert (outcome.outcome, outcome.error) == ("fallo", PREVIOUS_MAP_INVALID)
    long = json.loads(json.dumps(first))
    pair = next(p for p in long["pares"] if p["destino"]["tramo_id"] == fx.tramo_id("C2"))
    pair["origenes"] = [
        {"tramo_id": fx.tramo_id(f"z{k}"), "tramo_sha256": fx.sha(f"z{k}")}
        for k in range(TANDA_TRANSFER_MAX_CHAIN)
    ]
    outcome = _run(_use_case(_with_map(fx.new_tramos(), fx.NEW_CRITERION, long), current, sink))
    assert outcome.outcome == "fallo" and "supera el máximo" in (outcome.error or "")
    assert sink.written == {}
    assert isinstance(_use_case(None, None, None), TransferTandaReviewsUseCase)


# --- CA5 -----------------------------------------------------------------------------------------

BATCH = fx.BATCH


@pytest.fixture
def _world(monkeypatch: pytest.MonkeyPatch) -> FakePrivateDataPublisher:
    clear_env(monkeypatch)
    from datetime import date

    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        (*scope.SCOPE_BATCHES, ScopeBatch(BATCH, ScopeStage.REVIEW, date(2026, 12, 25), "prueba")),
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_MUNICIPALITIES",
        (*scope.SCOPE_MUNICIPALITIES, ScopeMunicipality(BATCH, _entry(fx.INE))),
    )
    monkeypatch.setattr(cadastre_codes, "PREPARATION_CADASTRE_MUNICIPALITIES", ())
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    return publisher


def _upload(new: Path, deployed: Path) -> int:
    args = cli._build_parser().parse_args(
        [
            "datos-privados",
            "subir-paquetes-revision",
            "--tanda",
            BATCH,
            "--paquetes-indicios-revision",
            str(new),
            "--anterior",
            str(deployed),
        ]
    )
    return int(args.func(args))


def _sides(tmp_path: Path, *, new_with_map: bool) -> tuple[Path, Path]:
    deployed, new = tmp_path / "desplegados", tmp_path / "nuevos"
    fx.write(deployed, fx.new_tramos(), fx.NEW_CRITERION)
    (deployed / fx.INE / MAP).write_text(json.dumps(_first_map()), encoding="utf-8")
    fx.write(new, fx.new_tramos(), fx.NEW_CRITERION)
    if new_with_map:
        (new / fx.INE / MAP).write_text(json.dumps(_first_map()), encoding="utf-8")
    return deployed, new


def test_ca5_desplegados_con_mapa_y_nuevos_sin_el_falla_sin_publicar(
    tmp_path: Path, _world: FakePrivateDataPublisher, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. `subir-paquetes-revision` con paquetes desplegados con mapa y nuevos sin él falla ese municipio sin llamar al publicador; con los dos, sube."""
    deployed, new = _sides(tmp_path, new_with_map=False)
    assert _upload(new, deployed) == 1
    assert "pasa trasladar-tanda" in capsys.readouterr().err
    assert _world.calls == [] and _world.assets == {}
    # Con los dos, la guarda deja pasar.
    deployed, new = _sides(tmp_path / "b", new_with_map=True)
    both = replace(
        fx.files(fx.new_tramos(), fx.NEW_CRITERION),
        tanda_transfers=dict(_first_map()),
        tanda_transfers_state="legible",
    )
    assert cli._tanda_transfer_upload_guard(deployed)(fx.INE, both) is None
    assert _upload(new, deployed) == 0
    assert ": subido " in capsys.readouterr().out


def test_ca5_sin_directorio_desplegado_avisa_y_sigue(
    tmp_path: Path, _world: FakePrivateDataPublisher, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5 (sin directorio desplegado local no se puede saber): avisa y sube."""
    _, new = _sides(tmp_path, new_with_map=False)
    assert _upload(new, tmp_path / "no-existe") == 0
    captured = capsys.readouterr()
    assert "AVISO" in captured.err and ": subido " in captured.out


def test_ca5_con_los_dos_mapas_arma_y_sube_de_punta_a_punta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5 (extremo a extremo, #1044): desplegados con mapa -> `trasladar-tanda` compone -> `armar-backoffice --tanda` deja el mapa encadenado en `public/traslados/tanda/<ine>.json` y `subir-paquetes-revision` sube."""
    from tests.acceptance.test_historia_1043 import _parse, _table
    from tests.acceptance.test_historia_1044 import _arm_tanda, _transfer_path

    clear_env(monkeypatch)
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())
    _table(monkeypatch)
    deployed, new = tmp_path / "desplegados", tmp_path / "nuevos"
    fx.write(deployed, fx.new_tramos(), fx.NEW_CRITERION)
    (deployed / fx.INE / MAP).write_text(json.dumps(_first_map()), encoding="utf-8")
    fx.write(new, _third_generation(), "discrepancia_trazados@6")
    args = _parse(
        "trasladar-tanda", "--tanda", BATCH, "--anterior", str(deployed), "--paquetes", str(new),
        "--cruces", str(tmp_path / "sin-cruces"),
    )  # fmt: skip
    assert int(args.func(args)) == 0
    document: Any = json.loads((new / fx.INE / MAP).read_text(encoding="utf-8"))
    pair = next(p for p in document["pares"] if p["destino"]["tramo_id"] == fx.tramo_id("C3"))
    assert len(pair["origenes"]) == 2
    code, _out, err = _arm_tanda(tmp_path, new, capsys)
    assert code == 0, err
    assert _transfer_path(tmp_path).read_bytes() == (new / fx.INE / MAP).read_bytes()
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    assert _upload(new, deployed) == 0
    assert len(publisher.assets) == 1


def test_ca3_mismo_id_en_a_y_b_avisa_del_recuento_sin_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Revisión de #1071: en A->B->C con B del mismo id que A (otra huella) solo cabe una referencia por id; `trasladar-tanda` avisa con el recuento (sin ids) de que una aprobación sobre la huella anterior ya no viaja."""
    from tests.acceptance.test_historia_1043 import _parse, _table

    clear_env(monkeypatch)
    _table(monkeypatch)
    deployed, new = tmp_path / "desplegados", tmp_path / "nuevos"
    fx.write(deployed, fx.new_tramos(), fx.NEW_CRITERION)
    (deployed / fx.INE / MAP).write_text(json.dumps(_first_map()), encoding="utf-8")
    fx.write(new, _third_generation(), "discrepancia_trazados@6")
    args = _parse(
        "trasladar-tanda", "--tanda", BATCH, "--anterior", str(deployed), "--paquetes", str(new),
        "--cruces", str(tmp_path / "sin-cruces"),
    )  # fmt: skip
    capsys.readouterr()
    assert int(args.func(args)) == 0
    err = capsys.readouterr().err
    assert f"AVISO {fx.INE}: 1 referencias de origen con el mismo id y otra huella" in err
    assert fx.tramo_id("B") not in err
    document: Any = json.loads((new / fx.INE / MAP).read_text(encoding="utf-8"))
    pair = next(p for p in document["pares"] if p["destino"]["tramo_id"] == fx.tramo_id("B"))
    assert [o["tramo_id"] for o in pair["origenes"]] == [fx.tramo_id("B")]
