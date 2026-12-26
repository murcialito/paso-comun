import json
import re
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.application.list_indicio_reviews import ListIndicioReviewsUseCase
from parcel_intel.application.mine_rule_candidates import (
    NO_ENTRIES,
    MineRuleCandidatesUseCase,
    MiningBatch,
)
from parcel_intel.domain.rule_mining import MiningThresholds, RuleMiningError
from tests.rule_mining_support import INE, document, write_pilot

SENTINEL = "ZZCENTINELAZZ"


class _Sink:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def write(self, text: str) -> None:
        self.texts.append(text)


def _confidence(index: int, properties: dict[str, object]) -> None:
    properties["confianza"] = "baja" if index < 6 else "alta"


def _batch(root: Path, codes: tuple[str, ...] = (INE,)) -> MiningBatch:
    reviews = CuratedIndicioReviewFiles(root / "curated", root / "sin-revisoras.json")
    return MiningBatch(
        "actual",
        codes,
        ListIndicioReviewsUseCase(PublishedIndicioFileReader(root / "pub"), reviews),
        reviews,
    )


def _pilot(tmp_path: Path) -> None:
    decisions = {i: "rechazado" for i in range(6)} | {i: "aprobado" for i in range(6, 12)}
    notes = {i: f"{SENTINEL} motivo." for i in range(6)}
    write_pilot(tmp_path, document(14, _confidence), decisions, notes=notes)


def test_mina_el_piloto_y_escribe_un_informe_sin_ids_ni_notas(tmp_path: Path) -> None:
    _pilot(tmp_path)
    sink = _Sink()
    summary = MineRuleCandidatesUseCase([_batch(tmp_path)], sink).execute()
    (text,) = sink.texts
    assert SENTINEL not in text
    assert re.search(r"[0-9a-f]{16}", re.sub(r"[0-9a-f]{64}", "", text)) is None  # solo huellas
    document_ = json.loads(text)
    assert document_["recuento_decisiones"]["actual"]["leidas"] == 12
    assert document_["recuento_decisiones"]["actual"]["unida"] == 12
    rejected = summary.objectives[0]
    assert (rejected.target, rejected.cases, rejected.rest, rejected.proposed) == (
        "rechazado",
        6,
        6,
        1,
    )
    (candidate,) = document_["objetivos"][0]["candidatas"]
    assert candidate["impacto"]["actual"]["pendientes_afectados"] == 0
    assert [e.result for e in summary.rules] == ["no_medible"]


def test_dos_ejecuciones_con_la_misma_entrada_dan_el_mismo_fichero(tmp_path: Path) -> None:
    _pilot(tmp_path)
    first, second = _Sink(), _Sink()
    MineRuleCandidatesUseCase([_batch(tmp_path)], first).execute()
    MineRuleCandidatesUseCase([_batch(tmp_path)], second).execute()
    assert first.texts == second.texts


def test_los_umbrales_usados_van_en_el_informe(tmp_path: Path) -> None:
    _pilot(tmp_path)
    sink = _Sink()
    MineRuleCandidatesUseCase([_batch(tmp_path)], sink).execute(MiningThresholds(maximum=3))
    assert json.loads(sink.texts[0])["umbrales"]["maximo"] == 3


def test_un_municipio_que_falla_hace_fallar_todo_sin_escribir(tmp_path: Path) -> None:
    _pilot(tmp_path)
    sink = _Sink()
    with pytest.raises(RuleMiningError):
        MineRuleCandidatesUseCase([_batch(tmp_path, (INE, "x"))], sink).execute()
    assert sink.texts == []


def test_sin_entradas_falla_con_texto_fijo() -> None:
    with pytest.raises(RuleMiningError, match=NO_ENTRIES):
        MineRuleCandidatesUseCase([], _Sink()).execute()


def test_sin_rechazos_el_objetivo_sale_vacio_y_no_falla(tmp_path: Path) -> None:
    write_pilot(tmp_path, document(8, _confidence), {i: "aprobado" for i in range(8)})
    sink = _Sink()
    summary = MineRuleCandidatesUseCase([_batch(tmp_path)], sink).execute()
    assert summary.objectives[0].empty_reason == "pocos_casos"
    assert json.loads(sink.texts[0])["objetivos"][0]["candidatas"] == []
