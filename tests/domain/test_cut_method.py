"""Tests unitarios del método de candidatos a corte (historia #126)."""

from datetime import date

import pytest

from parcel_intel.domain.cut_candidate import SignalReading, SignalRef
from parcel_intel.domain.cut_method import (
    CANDIDATE_ID_METHOD,
    CUT_METHOD,
    SIGNAL_WEIGHTS,
    build_cut_candidates,
)
from parcel_intel.domain.discrepancy import Discrepancy, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.discrepancy_report import (
    DiscrepancyRecord,
    MunicipalDiscrepancyReport,
    TrailEvidence,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance


def _src(kind: str) -> SourceRef:
    return SourceRef(
        kind,  # type: ignore[arg-type]
        Provenance(kind, "https://example.invalid", date(2026, 11, 26)),
        None,
    )


def _report(geometry: MultiLineGeometry | None) -> MunicipalDiscrepancyReport:
    subject = TrailRef("VP-1", _src("via_pecuaria_oficial"))
    shape = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    discrepancy = Discrepancy(
        "AUSENTE_EN_FUENTE", shape, subject, _src("ign_red_transporte"), (), 0.7, (), CRITERION
    )
    evidence = TrailEvidence(
        "VP-1", "via_pecuaria_oficial", subject.source.provenance, None, geometry
    )
    record = DiscrepancyRecord("r1", discrepancy, (evidence,), False)
    return MunicipalDiscrepancyReport("28043", "x@1", (), (record,), False)


def test_el_metodo_esta_en_version_2_y_el_id_congelado_en_la_1() -> None:
    # #218 (ADR 0062): la corroboración sube el método; el identificador queda congelado.
    assert (CUT_METHOD.identifier, CUT_METHOD.version) == ("candidato_corte", 2)
    assert (CANDIDATE_ID_METHOD.identifier, CANDIDATE_ID_METHOD.version) == ("candidato_corte", 1)


def test_senal_sin_peso_lanza_error_explicito() -> None:
    shape = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    signal = SignalRef("senal_desconocida", 1, "dentro_de_cierre")
    assert "senal_desconocida" not in SIGNAL_WEIGHTS
    reading = SignalReading(signal, ("apoya",) * 20, (), ())
    with pytest.raises(ValueError, match="senal_desconocida"):
        build_cut_candidates(_report(shape), {("via_pecuaria_oficial", "VP-1"): [reading]})


def test_senal_repetida_lanza_error() -> None:
    shape = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    signal = SignalRef("parcela_no_camino", 1, "dentro_de_cierre")
    reading = SignalReading(signal, ("apoya",) * 20, (), ())
    with pytest.raises(ValueError, match="dos veces"):
        build_cut_candidates(_report(shape), {("via_pecuaria_oficial", "VP-1"): [reading, reading]})


def test_registro_sin_geometria_del_trazado_lanza_error() -> None:
    with pytest.raises(ValueError, match="geometría"):
        build_cut_candidates(_report(None), {})


# --- Corroboración en el entorno (historia #218, ADR 0062) -------------------------------

_PARCEL = SignalRef("parcela_no_camino", 1, "dentro_de_cierre")
_ZONING = SignalRef("limite_poligono_catastral", 1, "existencia_previa")
_LONG = MultiLineGeometry(lines=(((0.0, 0.0), (400.0, 0.0)),), srid=25830)  # 80 muestras


def _hand(signal: SignalRef, verdicts: list[str]) -> SignalReading:
    return SignalReading(signal, tuple(verdicts), (), ())  # type: ignore[arg-type]


def _parcel_160_240() -> SignalReading:
    # Apoyan las muestras de x = 162,5…237,5: el tramo va de (160, 0) a (240, 0).
    return _hand(_PARCEL, ["apoya" if 32 <= i < 48 else "no_apoya" for i in range(80)])


def _evidence(candidate: object) -> dict[str, float]:
    return {m.name: m.value for m in candidate.evidence}  # type: ignore[attr-defined]


def test_el_entorno_son_las_muestras_a_100_m_del_tramo() -> None:
    # El entorno va de x = 60 a 340 (56 muestras, 280 m); las de fuera no cuentan.
    zoning = _hand(_ZONING, ["apoya"] * 80)
    (candidate,) = build_cut_candidates(
        _report(_LONG), {("via_pecuaria_oficial", "VP-1"): [_parcel_160_240(), zoning]}
    )
    assert _evidence(candidate)["longitud_tramo_m"] == 80.0
    assert _evidence(candidate)["longitud_entorno_m"] == 280.0
    support = next(s for s in candidate.signals if s.signal == _ZONING)
    assert support.support_fraction == 1.0


def test_la_corroboracion_cuenta_aunque_solo_apoye_fuera_del_tramo() -> None:
    # §0 del diseño: con parcelas, la corroboración no puede apoyar dentro del tramo.
    verdicts = ["apoya" if 12 <= i < 32 or 48 <= i < 68 else "no_apoya" for i in range(80)]
    (candidate,) = build_cut_candidates(
        _report(_LONG),
        {("via_pecuaria_oficial", "VP-1"): [_parcel_160_240(), _hand(_ZONING, verdicts)]},
    )
    support = next(s for s in candidate.signals if s.signal == _ZONING)
    assert support.support_fraction == round(200.0 / 280.0, 3)
    assert candidate.conditions == ("dentro_de_cierre",)


def test_sin_dato_de_la_corroboracion_se_mide_en_el_entorno() -> None:
    # Sin dato en x = 62,5…97,5 (40 m del entorno) y en x < 60 (fuera: no cuenta).
    verdicts = ["sin_dato" if i < 20 else "apoya" for i in range(80)]
    (candidate,) = build_cut_candidates(
        _report(_LONG),
        {("via_pecuaria_oficial", "VP-1"): [_parcel_160_240(), _hand(_ZONING, verdicts)]},
    )
    support = next(s for s in candidate.signals if s.signal == _ZONING)
    assert support.no_data_fraction == round(40.0 / 280.0, 3)
    assert support.support_fraction == round(240.0 / 280.0, 3)


def test_sin_corroboracion_que_apoye_no_hay_longitud_de_entorno() -> None:
    zoning = _hand(_ZONING, ["no_apoya"] * 80)
    (candidate,) = build_cut_candidates(
        _report(_LONG), {("via_pecuaria_oficial", "VP-1"): [_parcel_160_240(), zoning]}
    )
    assert "longitud_entorno_m" not in _evidence(candidate)
    assert [s.signal for s in candidate.signals] == [_PARCEL]


def test_el_id_no_depende_de_la_version_del_metodo() -> None:
    (with_zoning,) = build_cut_candidates(
        _report(_LONG),
        {("via_pecuaria_oficial", "VP-1"): [_parcel_160_240(), _hand(_ZONING, ["apoya"] * 80)]},
    )
    (alone,) = build_cut_candidates(
        _report(_LONG), {("via_pecuaria_oficial", "VP-1"): [_parcel_160_240()]}
    )
    assert with_zoning.candidate_id == alone.candidate_id
    assert with_zoning.method == CUT_METHOD != CANDIDATE_ID_METHOD
