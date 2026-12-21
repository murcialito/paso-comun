"""Caso de uso de la serie completa de vuelos (historia #860, ADR 0152)."""

from datetime import date

import pytest

from parcel_intel.application.build_comparison_series import (
    BuildComparisonSeriesUseCase,
    SeriesFailuresError,
    SeriesRequestLimitError,
)
from parcel_intel.application.build_municipal_comparisons import MunicipalWindowLimitError
from parcel_intel.domain.comparison_image import FLIGHTS, StretchRequest
from parcel_intel.domain.comparison_series import SERIES_CANDIDATES, SeriesManifest
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.orthophoto import HistoricalVintage, Orthophoto, OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import OrthophotoNotCoveredError

INE = "28043"


class _Windows:
    def __init__(
        self,
        blank: set[HistoricalVintage] | None = None,
        fail: set[HistoricalVintage] | None = None,
    ) -> None:
        self.blank = blank or set()
        self.fail = fail or set()
        self.calls: list[tuple[OrthophotoWindow, HistoricalVintage]] = []

    def get_orthophoto_window(
        self, window: OrthophotoWindow, vintage: HistoricalVintage
    ) -> Orthophoto:
        self.calls.append((window, vintage))
        if vintage in self.fail:
            raise OSError("red")
        if vintage in self.blank:
            raise OrthophotoNotCoveredError(vintage)
        provenance = Provenance(
            FLIGHTS[vintage].source, "u", date(2026, 12, 21), "CC BY 4.0", Redistribution.PUBLIC
        )
        return Orthophoto(b"img" + str(vintage).encode(), vintage, provenance)


class _Sink:
    def __init__(self) -> None:
        self.written: list[SeriesManifest] = []

    def write(self, manifest: SeriesManifest) -> None:
        self.written.append(manifest)


def _request(stretch_id: str, y: float, length: float = 80.0) -> StretchRequest:
    return StretchRequest(
        stretch_id, INE, MultiLineGeometry((((470000.0, y), (470000.0 + length, y)),), 25830)
    )


def test_orden_determinista_tramo_ventana_candidato() -> None:
    windows = _Windows()
    BuildComparisonSeriesUseCase(windows, _Sink()).execute(
        INE, [_request("b" * 16, 4441000), _request("a" * 16, 4440000)]
    )
    vintages = [v for _, v in windows.calls]
    assert vintages == list(SERIES_CANDIDATES) * 2
    assert windows.calls[0][0].min_y < windows.calls[17][0].min_y  # primero el tramo «a»


def test_blanco_queda_fuera_y_fallo_lanza() -> None:
    sink = _Sink()
    manifest = BuildComparisonSeriesUseCase(_Windows(blank={2012}), sink).execute(
        INE, [_request("a" * 16, 4440000)]
    )
    assert 2012 not in manifest.series.flights and sink.written == [manifest]
    sink = _Sink()
    with pytest.raises(SeriesFailuresError) as error:
        BuildComparisonSeriesUseCase(_Windows(fail={2012, 2024}), sink).execute(
            INE, [_request("a" * 16, 4440000)]
        )
    assert error.value.failures == (("a" * 16, 2012, "OSError"), ("a" * 16, 2024, "OSError"))
    assert sink.written == []


def test_validaciones_y_topes_antes_de_pedir(monkeypatch: pytest.MonkeyPatch) -> None:
    windows = _Windows()
    use_case = BuildComparisonSeriesUseCase(windows, _Sink())
    with pytest.raises(ValueError, match="repetidos"):
        use_case.execute(INE, [_request("a" * 16, 4440000), _request("a" * 16, 4441000)])
    with pytest.raises(ValueError, match="no son del municipio"):
        use_case.execute("28045", [_request("a" * 16, 4440000)])
    many = [_request(f"{i:016x}", 4440000 + 1000 * i) for i in range(401)]
    with pytest.raises(MunicipalWindowLimitError):
        use_case.execute(INE, many)
    from parcel_intel.application import build_comparison_series

    monkeypatch.setattr(build_comparison_series, "MAX_SERIES_REQUESTS_PER_MUNICIPALITY", 16)
    with pytest.raises(SeriesRequestLimitError) as error:
        use_case.execute(INE, [_request("a" * 16, 4440000)])
    assert (error.value.windows, error.value.requests) == (1, 17)
    assert windows.calls == []


def test_tramo_demasiado_largo_sin_ventanas() -> None:
    windows = _Windows()
    manifest = BuildComparisonSeriesUseCase(windows, _Sink()).execute(
        INE, [_request("a" * 16, 4440000, 3000)]
    )
    assert manifest.stretches[0].status == "tramo_demasiado_largo"
    assert windows.calls == []
    assert {e.reason for e in manifest.series.excluded} == {"sin_ventanas"}
