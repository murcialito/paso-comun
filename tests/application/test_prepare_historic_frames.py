"""`PrepareHistoricFramesUseCase` (historia #626) con dobles en memoria."""

import hashlib
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from parcel_intel.application.prepare_historic_frames import (
    HistoricFramePrepareError,
    PrepareHistoricFramesResult,
    PrepareHistoricFramesUseCase,
)
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewSet,
    candidate_fingerprint,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.historic_frame import (
    FrameCrop,
    FrameFlight,
    FrameFootprint,
    HistoricFrameManifest,
    InvalidFrameUrlError,
    crop_key,
    frame_window,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CutCandidateFileError,
    FrameNotServedError,
    FrameOutsideImageError,
)
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
CANDIDATES = generar.candidates()
APPROVED = CANDIDATES["aprobado"]
_WINDOW = frame_window(APPROVED.stretch)
assert _WINDOW is not None
WINDOW: OrthophotoWindow = _WINDOW
URL = {
    "A-0004": "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/{}.ecw",
    "A-0005": "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/{}_cog.tif",
}


def _review(
    candidate: CutCandidate, status: str = "approved", sha: str | None = None
) -> CandidateReview:
    return CandidateReview(
        candidate.candidate_id,
        status,  # type: ignore[arg-type]
        reviewed_by="revisora",
        reviewed_at=datetime(2026, 12, 6, tzinfo=UTC),
        review_note="Revisado contra la ortofoto.",
        candidate_sha256=sha or candidate_fingerprint(candidate),
    )


def _footprint(code: str, size: float = 4000.0) -> FrameFootprint:
    cx, cy = (WINDOW.min_x + WINDOW.max_x) / 2, (WINDOW.min_y + WINDOW.max_y) / 2
    flight_code = code[:6]
    year = 1977 if flight_code == "A-0004" else 1984
    return FrameFootprint(
        code,
        flight_code,
        "07/1977" if year == 1977 else "29/06/1984",
        year,
        URL[flight_code].format(code),
        (cx - size, cy - size, cx + size, cy + size),
    )


class _Candidates:
    def __init__(self, report: MunicipalCutCandidateReport | Exception | None) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        if isinstance(self._report, Exception):
            raise self._report
        return self._report


class _Reviews:
    def __init__(self, reviews: tuple[CandidateReview, ...] | Exception) -> None:
        self._reviews = reviews

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        if isinstance(self._reviews, Exception):
            raise self._reviews
        return CandidateReviewSet(self._reviews)


class _Footprints:
    def __init__(self, by_flight: Mapping[str, tuple[FrameFootprint, ...]]) -> None:
        self._by_flight = by_flight
        self.points: list[tuple[str, tuple[float, float]]] = []

    def footprints_at(
        self, flight: FrameFlight, point_25830: tuple[float, float]
    ) -> tuple[FrameFootprint, ...]:
        self.points.append((flight.flight_id, point_25830))
        return self._by_flight.get(flight.flight_id, ())


class _Images:
    def __init__(self, errors: dict[str, Exception] | None = None) -> None:
        self._errors = errors or {}
        self.calls: list[tuple[str, str, OrthophotoWindow]] = []

    def frame_window(
        self, flight: FrameFlight, frame: FrameFootprint, window: OrthophotoWindow
    ) -> FrameCrop:
        self.calls.append((flight.flight_id, frame.frame_code, window))
        if flight.flight_id in self._errors:
            raise self._errors[flight.flight_id]
        content = b"PNG-" + frame.frame_code.encode()
        return FrameCrop(
            content,
            hashlib.sha256(content).hexdigest(),
            Provenance(
                "fototeca-cnig",
                "https://example.invalid/wms",
                date(2026, 12, 6),
                "CC BY 4.0 scne.es",
                Redistribution.PUBLIC,
            ),
        )


class _Sink:
    def __init__(self) -> None:
        self.manifest: HistoricFrameManifest | None = None
        self.crops: Mapping[str, bytes] = {}

    def write(self, manifest: HistoricFrameManifest, crops: Mapping[str, bytes]) -> Path:
        self.manifest = manifest
        self.crops = dict(crops)
        return Path("data/derived/fotogramas/28043/manifiesto.json")


BOTH = {
    "interministerial": (_footprint("A-0004_0606_00D_0005"),),
    "nacional": (_footprint("A-0005_0606_00K_0002"),),
}


def _run(
    footprints: _Footprints,
    images: _Images,
    sink: _Sink,
    *,
    reviews: tuple[CandidateReview, ...] | Exception | None = None,
    report: MunicipalCutCandidateReport | Exception | None = None,
) -> PrepareHistoricFramesResult:
    use_case = PrepareHistoricFramesUseCase(
        _Candidates(generar.report() if report is None else report),
        _Reviews((_review(APPROVED),) if reviews is None else reviews),
        footprints,
        images,
        sink,
    )
    return use_case.execute(INE)


def test_un_recorte_por_vuelo_del_candidato_aprobado() -> None:
    footprints, images, sink = _Footprints(BOTH), _Images(), _Sink()
    result = _run(footprints, images, sink)
    assert (result.status, result.candidates, result.with_crop, result.without_frame) == (
        "escrito",
        1,
        2,
        0,
    )
    assert sink.manifest is not None
    candidate = sink.manifest.candidates[0]
    assert candidate.candidate_id == APPROVED.candidate_id and candidate.window == WINDOW
    assert [r.flight_id for r in candidate.results] == ["interministerial", "nacional"]
    assert candidate.results[0].crop is not None
    assert candidate.results[0].crop.frame.frame_code == "A-0004_0606_00D_0005"
    assert set(sink.crops) == {
        crop_key(APPROVED.candidate_id, "interministerial"),
        crop_key(APPROVED.candidate_id, "nacional"),
    }
    # El punto de huellas es el centro de la ventana.
    assert footprints.points[0][1] == (
        (WINDOW.min_x + WINDOW.max_x) / 2,
        (WINDOW.min_y + WINDOW.max_y) / 2,
    )
    assert all(call[2] == WINDOW for call in images.calls)


def test_solo_los_aprobados_vigentes_se_piden() -> None:
    reviews = (
        _review(APPROVED),
        _review(CANDIDATES["rechazado"], "rejected"),
        _review(CANDIDATES["caducado"], sha="0" * 64),  # aprobación con otra huella: caducada
    )
    footprints, images, sink = _Footprints(BOTH), _Images(), _Sink()
    result = _run(footprints, images, sink, reviews=reviews)
    assert result.candidates == 1
    assert {call[0:2] for call in images.calls} == {
        ("interministerial", "A-0004_0606_00D_0005"),
        ("nacional", "A-0005_0606_00K_0002"),
    }
    assert len(footprints.points) == 2  # ni los propuestos, ni los rechazados, ni los caducados


def test_sin_candidatos_no_es_fallo_ni_escribe() -> None:
    sink = _Sink()
    use_case = PrepareHistoricFramesUseCase(
        _Candidates(None), _Reviews(()), _Footprints({}), _Images(), sink
    )
    result = use_case.execute(INE)
    assert result.status == "sin_candidatos" and sink.manifest is None


def test_sin_aprobados_escribe_un_manifiesto_vacio() -> None:
    sink = _Sink()
    result = _run(_Footprints(BOTH), _Images(), sink, reviews=())
    assert result.status == "escrito" and result.candidates == 0
    assert sink.manifest is not None and sink.manifest.candidates == ()


def test_sin_huella_que_contenga_el_tramo() -> None:
    narrow = {"interministerial": (_footprint("A-0004_0606_00D_0005", size=100.0),)}
    images, sink = _Images(), _Sink()
    result = _run(_Footprints(narrow), images, sink)
    assert result.with_crop == 0 and result.without_frame == 2
    assert sink.manifest is not None
    reasons = [r.skip_reason for r in sink.manifest.candidates[0].results]
    assert reasons == ["sin_huella_que_contenga_el_tramo"] * 2
    assert images.calls == []


def test_servicio_que_no_sirve_o_fuera_del_fotograma_no_es_fallo() -> None:
    errors: dict[str, Exception] = {
        "interministerial": FrameNotServedError(),
        "nacional": FrameOutsideImageError(),
    }
    sink = _Sink()
    result = _run(_Footprints(BOTH), _Images(errors), sink)
    assert result.without_frame == 2
    assert sink.manifest is not None
    assert [r.skip_reason for r in sink.manifest.candidates[0].results] == [
        "servicio_no_sirve_el_fotograma",
        "fuera_del_fotograma",
    ]
    assert sink.crops == {}


def test_tramo_demasiado_largo_no_pide_nada() -> None:
    long_candidate = generar.make_candidate(
        "via_pecuaria_oficial",
        "VP-SINT-9",
        (((460000.0, 4436000.0), (461500.0, 4436000.0)),),
        0.8,
        0.5,
    )
    report = generar.report()
    report = MunicipalCutCandidateReport(
        report.municipality_code,
        report.method,
        report.discrepancy_criterion_id,
        report.base_record_ids,
        report.signals,
        (*report.candidates, long_candidate),
    )
    footprints, images, sink = _Footprints(BOTH), _Images(), _Sink()
    _run(footprints, images, sink, report=report, reviews=(_review(long_candidate),))
    assert sink.manifest is not None
    only = sink.manifest.candidates[0]
    assert only.window is None
    assert [r.skip_reason for r in only.results] == ["tramo_demasiado_largo"] * 2
    assert footprints.points == [] and images.calls == []


def test_ruta_ftp_fuera_de_lista_falla_el_municipio_sin_escribir() -> None:
    bad = FrameFootprint(
        "A-0004_0606_00D_0005",
        "A-0004",
        "07/1977",
        1977,
        "http://otro.example/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0005.ecw",
        _footprint("A-0004_0606_00D_0005").bbox_25830,
    )
    sink = _Sink()
    with pytest.raises(InvalidFrameUrlError):
        _run(_Footprints({"interministerial": (bad,)}), _Images(), sink)
    assert sink.manifest is None


def test_errores_de_candidatos_o_revisiones_son_un_fallo_del_municipio() -> None:
    with pytest.raises(HistoricFramePrepareError):
        _run(_Footprints({}), _Images(), _Sink(), report=CutCandidateFileError("x.geojson", "roto"))
    with pytest.raises(HistoricFramePrepareError):
        _run(
            _Footprints({}), _Images(), _Sink(), reviews=CandidateReviewFileError("x.json", "roto")
        )


def test_otros_errores_del_recorte_se_propagan() -> None:
    with pytest.raises(RuntimeError):
        _run(_Footprints(BOTH), _Images({"interministerial": RuntimeError("caída")}), _Sink())
