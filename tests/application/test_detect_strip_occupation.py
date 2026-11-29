"""Tests del caso de uso de ocupación de la franja (historia #241, ADR 0071)."""

from collections.abc import Sequence
from dataclasses import replace

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyEnclosureCover
from parcel_intel.application.detect_strip_occupation import DetectStripOccupationUseCase
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.sigpac_enclosure import SigpacEnclosure
from parcel_intel.domain.strip_occupation import StripCover
from tests.strip_occupation_support import (
    SIGPAC_PROVENANCE,
    FakeSigpac,
    OccupationSink,
    enclosure,
    sigpac_of,
    square,
)
from tests.width_signal_support import Layers, layer_of, piece


class RecordingCover:
    """Envuelve el adapter real y anota qué recintos recibe y en qué orden."""

    def __init__(self) -> None:
        self.calls: list[list[int]] = []
        self._inner = ShapelyEnclosureCover()

    def cover(self, strip: Geometry, enclosures: Sequence[SigpacEnclosure]) -> StripCover:
        self.calls.append([e.record_number for e in enclosures])
        return self._inner.cover(strip, enclosures)


def _run(
    sigpac: FakeSigpac, *pieces: object, cover: object = None
) -> tuple[DetectStripOccupationUseCase, OccupationSink]:
    sink = OccupationSink()
    use_case = DetectStripOccupationUseCase(
        Layers(layer_of(*pieces)),  # type: ignore[arg-type]
        sigpac,
        cover or ShapelyEnclosureCover(),  # type: ignore[arg-type]
        sink,
    )
    return use_case, sink


def test_sin_vias_no_lee_sigpac_ni_escribe() -> None:
    sigpac = FakeSigpac(sigpac_of())
    use_case, sink = _run(sigpac, piece(code="VP-1", trail_type="Descansadero"))
    report = use_case.execute("28043")
    assert report.outcome == "sin_vias"
    assert sigpac.requests == [] and sink.written == []


def test_sin_sigpac_en_cache_queda_sin_datos_con_motivo() -> None:
    use_case, sink = _run(FakeSigpac(None), piece())
    report = use_case.execute("28043")
    assert report.outcome == "sin_datos"
    assert report.reason and "https://example.invalid/x.zip" in report.reason
    assert report.sigpac is None and report.pieces == ()
    assert sink.written == []


def test_municipio_distinto_es_error() -> None:
    use_case, _ = _run(FakeSigpac(sigpac_of(ine="28013")), piece())
    with pytest.raises(ValueError):
        use_case.execute("28043")


def test_procedencia_publicable_es_error() -> None:
    layer = replace(
        sigpac_of(),
        provenance=replace(SIGPAC_PROVENANCE, redistribution=Redistribution.PUBLIC),
    )
    use_case, _ = _run(FakeSigpac(layer), piece())
    with pytest.raises(ValueError):
        use_case.execute("28043")


def test_recintos_por_record_number_y_prefiltrados_por_bbox() -> None:
    # La capa ya llega ordenada por registro (lo exige `MunicipalSigpacEnclosures`).
    layer = sigpac_of(
        enclosure(1, "PR", square(0, 0, 400, 10)),
        enclosure(2, "TA", square(5000, 5000, 6000, 6000)),  # lejos: el índice lo descarta
        enclosure(3, "TA", square(0, 0, 1000, 10)),  # solapa al 1: solo aporta lo nuevo
    )
    cover = RecordingCover()
    use_case, sink = _run(FakeSigpac(layer), piece(), cover=cover)
    report = use_case.execute("28043")
    assert cover.calls == [[1, 3]]
    [result] = report.pieces
    assert result.piece_id == "VP-1"
    assert result.assessment.outcome == "indicio"
    assert result.assessment.agricultural_fraction == pytest.approx(0.6)
    assert result.assessment.non_agricultural_fraction == pytest.approx(0.4)
    assert sink.written == [report]


def test_evaluado_sin_indicios_tambien_se_escribe() -> None:
    use_case, sink = _run(FakeSigpac(sigpac_of()), piece())
    report = use_case.execute("28043")
    assert report.outcome == "evaluado"
    assert report.pieces[0].assessment.outcome == "sin_indicio"
    assert report.pieces[0].assessment.uncovered_fraction == pytest.approx(1.0)
    assert sink.written == [report]


def test_piezas_repetidas_reciben_id_con_sufijo() -> None:
    use_case, _ = _run(FakeSigpac(sigpac_of()), piece(), piece())
    report = use_case.execute("28043")
    assert [p.piece_id for p in report.pieces] == ["VP-1-1", "VP-1-2"]
