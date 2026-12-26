"""Caso de uso `trasladar-tanda` — historia #1043, ADR 0175."""

import copy
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from parcel_intel.application.transfer_tanda import (
    NO_CROSSINGS_FILE,
    NO_CURRENT_PACKAGES,
    NO_DISCREPANCY_REPORT,
    PREVIOUS_MAP_INVALID,
    STALE_MAP,
    TandaTransferOutcome,
    TransferTandaReviewsUseCase,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.infrastructure_crossing import StoredInfrastructureCrossings
from parcel_intel.domain.tanda_transfer import TANDA_TRANSFER_FILE_NAME
from parcel_intel.ports.backoffice_deployment import MunicipalPackageFiles
from parcel_intel.ports.errors import (
    DiscrepancyReportUnavailableError,
    InfrastructureCrossingFileError,
    TandaTransferFileError,
)
from tests.fixtures import traslados_tanda as fx


class Sink:
    def __init__(self, fail: bool = False) -> None:
        self.written: dict[str, Mapping[str, object]] = {}
        self._fail = fail

    def write(self, municipality_code: str, document: Mapping[str, object]) -> str:
        if self._fail:
            raise TandaTransferFileError("no se pudo escribir el fichero")
        self.written[municipality_code] = document
        return f"{municipality_code}/{TANDA_TRANSFER_FILE_NAME}"


def _use_case(
    old: MunicipalPackageFiles | None,
    new: MunicipalPackageFiles | None,
    sink: Sink | None,
    **collaborators: Any,
) -> TransferTandaReviewsUseCase:
    return TransferTandaReviewsUseCase(
        previous=lambda code: old,
        current=lambda code: new,
        sink=sink,
        **collaborators,
    )


def _scenario() -> tuple[MunicipalPackageFiles, MunicipalPackageFiles]:
    return (
        fx.files(fx.old_tramos(), fx.OLD_CRITERION),
        fx.files(fx.new_tramos(), fx.NEW_CRITERION),
    )


def _run(use_case: TransferTandaReviewsUseCase) -> TandaTransferOutcome:
    return use_case.execute(fx.BATCH, [fx.INE])[0]


def test_escenario_completo_pares_y_motivos() -> None:
    old, new = _scenario()
    sink = Sink()
    outcome = _run(_use_case(old, new, sink))
    assert outcome.outcome == "trasladado" and outcome.pairs == 2
    assert dict(outcome.not_transferred) == {
        "ambiguo_varios_destinos": 1,
        "ambiguo_varios_origenes": 2,
        "sin_pareja": 1,
        "solape_insuficiente": 1,
        "tipo_distinto": 1,
        "via_distinta": 1,
    }
    document: Any = sink.written[fx.INE]
    pairs = {p["destino"]["tramo_id"]: p for p in document["pares"]}
    assert set(pairs) == set(fx.EXPECTED_PAIRS)
    for target, origin in fx.EXPECTED_PAIRS.items():
        assert [o["tramo_id"] for o in pairs[target]["origenes"]] == [origin]
    same = pairs[fx.tramo_id("B")]
    assert same["origenes"][0]["tramo_sha256"] != same["destino"]["tramo_sha256"]
    listed = {n["tramo_id"]: n["motivo"] for n in document["sin_traslado"]}
    assert listed == fx.EXPECTED_NOT_TRANSFERRED
    assert fx.tramo_id("A") not in str(document)
    assert document["criterio_origen"] == fx.OLD_CRITERION
    assert document["criterio_destino"] == fx.NEW_CRITERION
    assert outcome.written == f"{fx.INE}/{TANDA_TRANSFER_FILE_NAME}"


def test_ensayo_no_escribe_pero_cuenta() -> None:
    old, new = _scenario()
    outcome = _run(_use_case(old, new, None))
    assert (outcome.outcome, outcome.pairs, outcome.written) == ("trasladado", 2, None)
    assert sum(outcome.not_transferred.values()) == 7


def test_sin_cambios_no_escribe() -> None:
    old = fx.files(fx.old_tramos(), fx.OLD_CRITERION)
    sink = Sink()
    assert _run(_use_case(old, copy.deepcopy(old), sink)).outcome == "sin_cambios"
    assert sink.written == {}


def test_ca5_sin_paquetes_anteriores() -> None:
    _, new = _scenario()
    sink = Sink()
    assert _run(_use_case(None, new, sink)).outcome == "sin_anterior"
    assert sink.written == {}


def test_ca5_anterior_con_mapa_falla_con_mensaje_fijo() -> None:
    _, new = _scenario()
    old = replace(
        fx.files(fx.old_tramos(), fx.OLD_CRITERION),
        tanda_transfers={"esquema": "x"},
        tanda_transfers_state="legible",
    )
    sink = Sink()
    outcome = _run(_use_case(old, new, sink))
    assert (outcome.outcome, outcome.error) == ("fallo", PREVIOUS_MAP_INVALID)
    assert sink.written == {}


def _with_map(
    tramos: list[fx.Tramo], criterion: str, document: Mapping[str, object]
) -> MunicipalPackageFiles:
    return replace(
        fx.files(tramos, criterion),
        tanda_transfers=dict(document),
        tanda_transfers_state="legible",
    )


def _first_map() -> Mapping[str, object]:
    old, new = _scenario()
    sink = Sink()
    assert _run(_use_case(old, new, sink)).outcome == "trasladado"
    return sink.written[fx.INE]


def _third_generation() -> list[fx.Tramo]:
    return [
        fx.Tramo(fx.tramo_id("A"), fx.indicio("A"), fx.sha("A")),
        fx.Tramo(fx.tramo_id("B"), fx.indicio("B"), fx.sha("B-new2")),
        fx.Tramo(
            fx.tramo_id("C3"),
            fx.indicio("C3"),
            fx.sha("C-new2"),
            previous=(fx.indicio("C2"),),
        ),
    ]


def test_ca1_ca3_segunda_regeneracion_encadena_los_origenes() -> None:
    deployed = _with_map(fx.new_tramos(), fx.NEW_CRITERION, _first_map())
    current = fx.files(_third_generation(), "discrepancia_trazados@6")
    sink = Sink()
    outcome = _run(_use_case(deployed, current, sink))
    assert outcome.outcome == "trasladado"
    document: Any = sink.written[fx.INE]
    origins = {
        p["destino"]["tramo_id"]: [o["tramo_id"] for o in p["origenes"]] for p in document["pares"]
    }
    assert origins[fx.tramo_id("C3")] == [fx.tramo_id("C2"), fx.tramo_id("C")]
    assert origins[fx.tramo_id("B")] == [fx.tramo_id("B")]
    listed = [n["tramo_id"] for n in document["sin_traslado"]]
    assert set(fx.EXPECTED_NOT_TRANSFERRED) <= set(listed)
    all_origins = listed + [o for ids in origins.values() for o in ids]
    assert len(all_origins) == len(set(all_origins))
    assert sum(outcome.not_transferred.values()) == len(listed)


def test_ca2_regeneracion_sin_cambios_conserva_el_mapa_anterior() -> None:
    first = _first_map()
    deployed = _with_map(fx.new_tramos(), fx.NEW_CRITERION, first)
    current = fx.files(fx.new_tramos(), fx.NEW_CRITERION)
    sink = Sink()
    outcome = _run(_use_case(deployed, current, sink))
    assert outcome.outcome == "trasladado"
    document: Any = sink.written[fx.INE]
    assert document["pares"] == first["pares"]
    assert document["sin_traslado"] == first["sin_traslado"]


def test_ca4_mapa_anterior_invalido_o_cadena_demasiado_larga_falla_sin_escribir() -> None:
    first: Any = copy.deepcopy(dict(_first_map()))
    bad = copy.deepcopy(first)
    bad["pares"][0]["destino"]["tramo_sha256"] = fx.sha("otra")
    current = fx.files(_third_generation(), "discrepancia_trazados@6")
    sink = Sink()
    outcome = _run(_use_case(_with_map(fx.new_tramos(), fx.NEW_CRITERION, bad), current, sink))
    assert (outcome.outcome, outcome.error) == ("fallo", PREVIOUS_MAP_INVALID)
    long_chain = copy.deepcopy(first)
    pair = next(p for p in long_chain["pares"] if p["destino"]["tramo_id"] == fx.tramo_id("C2"))
    pair["origenes"] = [
        {"tramo_id": fx.tramo_id(f"z{k}"), "tramo_sha256": fx.sha(f"z{k}")} for k in range(8)
    ]
    outcome = _run(
        _use_case(_with_map(fx.new_tramos(), fx.NEW_CRITERION, long_chain), current, sink)
    )
    assert outcome.outcome == "fallo" and outcome.error is not None
    assert "supera el máximo" in outcome.error
    assert sink.written == {}


def test_sin_cambios_avisa_de_un_mapa_antiguo_en_el_directorio_nuevo() -> None:
    """#1044: el armado rechazaría ese mapa; el aviso lo dice sin borrarlo."""
    old = fx.files(fx.old_tramos(), fx.OLD_CRITERION)
    stale = replace(copy.deepcopy(old), tanda_transfers_state="legible")
    sink = Sink()
    outcome = _run(_use_case(old, stale, sink))
    assert outcome.outcome == "sin_cambios" and outcome.notes == (STALE_MAP,)
    assert sink.written == {}


def test_sin_paquetes_nuevos_o_ilegibles_falla() -> None:
    old, new = _scenario()
    assert _run(_use_case(old, None, Sink())).error == NO_CURRENT_PACKAGES
    unreadable = MunicipalPackageFiles(index=None, documents={}, sizes={})
    assert _run(_use_case(unreadable, new, Sink())).outcome == "fallo"
    assert _run(_use_case(old, unreadable, Sink())).outcome == "fallo"


def test_paquetes_incompletos_fallan_sin_valores() -> None:
    old, new = _scenario()
    broken = MunicipalPackageFiles(index=new.index, documents={}, sizes={})
    outcome = _run(_use_case(old, broken, Sink()))
    assert outcome.outcome == "fallo" and fx.tramo_id("B") not in str(outcome.error)


def test_fallo_al_escribir_se_devuelve_como_fallo() -> None:
    old, new = _scenario()
    outcome = _run(_use_case(old, new, Sink(fail=True)))
    assert (outcome.outcome, outcome.error) == ("fallo", "no se pudo escribir el fichero")


def test_un_municipio_que_falla_no_impide_los_demas() -> None:
    old, new = _scenario()
    use_case = TransferTandaReviewsUseCase(
        previous=lambda code: old if code == fx.INE else None,
        current=lambda code: new,
        sink=Sink(),
    )
    results = use_case.execute(fx.BATCH, ["28901", fx.INE])
    assert [r.outcome for r in results] == ["sin_anterior", "trasladado"]


class Crossings:
    def __init__(self, stored: StoredInfrastructureCrossings | None, fail: bool = False) -> None:
        self._stored, self._fail = stored, fail

    def read(self, municipality_code: str) -> StoredInfrastructureCrossings | None:
        if self._fail:
            raise InfrastructureCrossingFileError("fichero de cruces ilegible")
        return self._stored


def test_cruces_sin_fichero_avisa_y_con_fichero_ilegible_falla() -> None:
    old, new = _scenario()
    outcome = _run(_use_case(old, new, Sink(), crossings=Crossings(None)))
    assert outcome.outcome == "trasladado" and outcome.notes == (NO_CROSSINGS_FILE,)
    failed = _run(_use_case(old, new, Sink(), crossings=Crossings(None, fail=True)))
    assert (failed.outcome, failed.error) == ("fallo", "fichero de cruces ilegible")


def test_un_cruce_que_retira_el_tramo_da_su_motivo() -> None:
    from parcel_intel.domain.infrastructure_crossing import StoredInfrastructureCrossing

    old, new = _scenario()
    crossing = StoredInfrastructureCrossing(
        indicio_id=fx.indicio("F"),
        route_id=fx.VIA,
        km=((0.0, 1000.0),),
        length_m=1000.0,
        lonlat=(0.0, 0.0),
    )
    stored = StoredInfrastructureCrossings(fx.INE, "metodo", "0" * 64, 0, (crossing,))
    sink = Sink()
    outcome = _run(_use_case(old, new, sink, crossings=Crossings(stored)))
    assert outcome.not_transferred["retirado_por_cruce"] == 1
    assert "sin_pareja" not in outcome.not_transferred


class Discrepancies:
    def __init__(self, report: MunicipalDiscrepancyReport | None) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalDiscrepancyReport:
        if self._report is None:
            raise DiscrepancyReportUnavailableError(municipality_code, "sin informe")
        return self._report


def test_discrepancias_pedidas_y_sin_informe_falla() -> None:
    old, new = _scenario()
    outcome = _run(_use_case(old, new, Sink(), discrepancies=Discrepancies(None)))
    assert (outcome.outcome, outcome.error) == ("fallo", NO_DISCREPANCY_REPORT)
