"""Caso de uso `SummarizeBatchUseCase` con dobles de los ports (historia #965, ADR 0166)."""

from datetime import date
from typing import Any, cast

import pytest

from parcel_intel.application.summarize_batch import SummarizeBatchUseCase
from parcel_intel.domain.comparison_image import DECLARED_GAPS
from parcel_intel.domain.comparison_series import SERIES_POLICY, SeriesManifest, flight_series
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.indicio_stretches import IndicioStretchFile
from parcel_intel.domain.published_legal_status import LivestockTrailPiece
from parcel_intel.domain.sentinel_ndvi_signal import Campaign, NdviCampaignIndex
from parcel_intel.ports.errors import DiscrepancyReportUnavailableError, TrailLayerUnavailableError
from parcel_intel.ports.sentinel_ndvi import SentinelNdviUnavailableError
from tests.indicio_comparison_support import line, record, report

INES = ("28040", "28147", "28091")


class _Pieces:
    def __init__(self, by_ine: dict[str, Any]) -> None:
        self._by_ine = by_ine

    def get_pieces(self, municipality_code: str) -> tuple[LivestockTrailPiece, ...]:
        value = self._by_ine.get(municipality_code)
        if value is None:
            raise TrailLayerUnavailableError("via_pecuaria_oficial", municipality_code, "sin")
        if isinstance(value, Exception):
            raise value
        return cast(tuple[LivestockTrailPiece, ...], value)


class _Series:
    def __init__(self, by_ine: dict[str, Any]) -> None:
        self._by_ine = by_ine

    def get_series(self, municipality_code: str) -> SeriesManifest | None:
        value = self._by_ine.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return cast(SeriesManifest | None, value)


class _Scenes:
    def __init__(self, by_ine: dict[str, Any]) -> None:
        self._by_ine = by_ine

    def campaign_scenes(self, municipality_code: str, campaign: Campaign) -> NdviCampaignIndex:
        value = self._by_ine.get(
            municipality_code, SentinelNdviUnavailableError("sin_cache_sentinel")
        )
        if isinstance(value, Exception):
            raise value
        return cast(NdviCampaignIndex, value)

    def scene_values(self, scene: Any, pixels: Any) -> Any:  # pragma: no cover
        raise AssertionError("el resumen no lee píxeles")


class _Reports:
    def __init__(self, by_ine: dict[str, Any]) -> None:
        self._by_ine = by_ine

    def get_report(self, municipality_code: str) -> MunicipalDiscrepancyReport:
        value = self._by_ine.get(municipality_code)
        if value is None:
            raise DiscrepancyReportUnavailableError(municipality_code, "sin")
        if isinstance(value, Exception):
            raise value
        return cast(MunicipalDiscrepancyReport, value)


class _Stretches:
    def __init__(self, by_ine: dict[str, Any]) -> None:
        self._by_ine = by_ine

    def get_stretches(self, municipality_code: str) -> IndicioStretchFile | None:
        value = self._by_ine.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return cast(IndicioStretchFile | None, value)


class _Candidates:
    def __init__(self, by_ine: dict[str, Any]) -> None:
        self._by_ine = by_ine

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        value = self._by_ine.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return cast(MunicipalCutCandidateReport | None, value)


def _piece(code: str, ine: str, n: int) -> LivestockTrailPiece:
    return LivestockTrailPiece(f"p{n}", code, f"Vía {code}", "Cañada", ine)


def _use_case(**overrides: dict[str, Any]) -> SummarizeBatchUseCase:
    empty: dict[str, Any] = {}
    return SummarizeBatchUseCase(
        pieces=_Pieces(overrides.get("pieces", empty)),
        series=_Series(overrides.get("series", empty)),
        scenes=_Scenes(overrides.get("scenes", empty)),
        internal_reports=_Reports(overrides.get("internal", empty)),
        publishable_reports=_Reports(overrides.get("publishable", empty)),
        stretches=_Stretches(overrides.get("stretches", empty)),
        candidates=_Candidates(overrides.get("candidates", empty)),
        idem_url="https://idem.example/wfs",
        layer_date=lambda ine: date(2026, 12, 20) if ine == "28040" else None,
    )


def _by(summary_checks: Any, ine: str, source: str) -> Any:
    (found,) = [c for c in summary_checks if c.ine_code == ine and c.source == source]
    return found


def test_todo_ausente_es_no_legible_o_sin_dato_nunca_no_cubre_ni_cero() -> None:
    summary = _use_case().execute("lote-1", 2026)
    assert [load.ine_code for load in summary.loads] == list(INES)
    for load in summary.loads:
        assert (load.discrepancies, load.indicios, load.indicio_stretches, load.candidates) == (
            None,
            None,
            None,
            None,
        )
    assert {c.state for c in summary.checks} == {"no_legible"}
    assert summary.failures == ()
    assert _by(summary.checks, "28040", "serie_vuelos").detail == "sin manifiesto de serie"
    assert _by(summary.checks, "28040", "sentinel2:2026").detail == "sin búsqueda en caché"


def test_vias_idem_cuenta_las_propias_y_distingue_la_capa_recortada() -> None:
    pieces = {
        "28040": (_piece("A", "28040", 1), _piece("A", "28040", 2), _piece("B", "28147", 3)),
        "28147": (_piece("Z", "28040", 4),),
    }
    summary = _use_case(pieces=pieces).execute("lote-1", 2026)
    own = _by(summary.checks, "28040", "idem_vias_pecuarias")
    assert own.state == "cubre" and own.checked_on == date(2026, 12, 20)
    assert own.detail.startswith("1 vía (capa recortada: 2 vías")
    assert own.url == "https://idem.example/wfs"
    assert _by(summary.checks, "28147", "idem_vias_pecuarias").state == "no_cubre"


def test_un_fichero_ilegible_es_un_fallo_y_el_resto_sigue() -> None:
    pieces = {"28040": ValueError("roto"), "28147": (_piece("A", "28147", 1),)}
    summary = _use_case(pieces=pieces).execute("lote-1", 2026)
    assert ("28040", "idem_vias_pecuarias") in summary.failures
    assert _by(summary.checks, "28040", "idem_vias_pecuarias").state == "no_legible"
    assert _by(summary.checks, "28147", "idem_vias_pecuarias").state == "cubre"


def test_sentinel_sin_tesela_es_no_cubre() -> None:
    scenes = {"28040": SentinelNdviUnavailableError("sin_tesela")}
    summary = _use_case(scenes=scenes).execute("lote-1", 2026)
    assert _by(summary.checks, "28040", "sentinel2:2026").state == "no_cubre"


def test_carga_con_informes_vacios_es_cero_y_no_sin_dato() -> None:
    rep = report(municipality_code="28040")
    publishable = redact_for_publication(rep)
    candidates = MunicipalCutCandidateReport("28040", CriterionRef("c", 1), "x@1", (), (), ())
    summary = _use_case(
        internal={"28040": rep},
        publishable={"28040": publishable},
        candidates={"28040": candidates},
    ).execute("lote-1", 2026)
    first, second, _ = summary.loads
    assert (first.discrepancies, first.indicios, first.candidates) == (0, 0, 0)
    assert first.indicio_stretches is None
    assert second.discrepancies is None


def test_los_indicios_son_los_que_se_publicarian() -> None:
    rep = report(record("00000000000004b1", line(460000.0, 4438000.0)), municipality_code="28040")
    summary = _use_case(
        internal={"28040": rep}, publishable={"28040": redact_for_publication(rep)}
    ).execute("lote-1", 2026)
    assert summary.loads[0].discrepancies == 1
    assert summary.loads[0].indicios == 1


def test_serie_sin_ventanas_es_no_legible_y_sin_imagen_es_no_cubre() -> None:
    no_windows = SeriesManifest("28040", SERIES_POLICY, flight_series({}, 0), DECLARED_GAPS, ())
    summary = _use_case(series={"28040": no_windows}).execute("lote-1", 2026)
    flights = [c for c in summary.checks if c.ine_code == "28040" and c.source.startswith("vuelo:")]
    assert flights and {c.state for c in flights} == {"no_legible"}
    assert flights[0].detail == "sin ventanas probadas"


def test_ritmo_y_fuente_pasan_al_resumen() -> None:
    summary = _use_case().execute("lote-1", 2026, 3.0, "cita", 100.0)
    assert (summary.minutes_per_stretch, summary.pace_source, summary.indicios_per_hour) == (
        3.0,
        "cita",
        100.0,
    )
    with pytest.raises(ValueError, match="fuente"):
        _use_case().execute("lote-1", 2026, 3.0, None)
