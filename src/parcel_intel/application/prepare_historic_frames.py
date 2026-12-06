"""Caso de uso: elegir y recortar los fotogramas históricos de los candidatos aprobados
(historia #626, hija A de #621; ADR de #621).

Por municipio: `reconcile(...).approved()` (solo aprobados vigentes) → por candidato, ventana
del tramo → por vuelo (`FRAME_FLIGHT_ORDER`), huellas del punto central, selección y recorte
por el WMS. Un candidato sin fotograma que valga sale `sin_fotograma` con motivo cerrado: no es
fallo. Cualquier otro error falla el municipio entero sin escribir nada (todo o nada); el
manifiesto va ordenado por `candidate_id` y vuelo. Sin LLM; la red solo entra por los ports.
"""

from dataclasses import dataclass

from parcel_intel.domain.candidate_review import InvalidCandidateReviewError, reconcile
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHT_ORDER,
    FRAME_FLIGHTS,
    CandidateFrames,
    FrameCropRecord,
    FrameFlight,
    FrameResult,
    HistoricFrameManifest,
    crop_key,
    frame_server_path,
    frame_window,
    select_frame,
    window_center,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CutCandidateFileError,
    FrameNotServedError,
    FrameOutsideImageError,
)
from parcel_intel.ports.historic_frames import (
    FrameFootprintPort,
    FrameImagePort,
    HistoricFrameManifestSink,
)


class HistoricFramePrepareError(Exception):
    """El municipio no se puede preparar (candidatos o revisiones ilegibles). El mensaje no
    repite valores de entrada."""


@dataclass(frozen=True)
class PrepareHistoricFramesResult:
    municipality_code: str
    status: str  # "sin_candidatos" | "escrito"
    path: str | None = None
    candidates: int = 0
    with_crop: int = 0
    without_frame: int = 0


class PrepareHistoricFramesUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        reviews: CandidateReviewSource,
        footprints: FrameFootprintPort,
        images: FrameImagePort,
        sink: HistoricFrameManifestSink,
    ) -> None:
        self._candidates = candidates
        self._reviews = reviews
        self._footprints = footprints
        self._images = images
        self._sink = sink

    def execute(self, municipality_code: str) -> PrepareHistoricFramesResult:
        approved = self._approved(municipality_code)
        if approved is None:
            return PrepareHistoricFramesResult(municipality_code, "sin_candidatos")
        crops: dict[str, bytes] = {}
        built = tuple(
            self._candidate(candidate, crops)
            for candidate in sorted(approved, key=lambda c: c.candidate_id)
        )
        manifest = HistoricFrameManifest(municipality_code, built)
        path = self._sink.write(manifest, crops)
        results = [result for item in built for result in item.results]
        return PrepareHistoricFramesResult(
            municipality_code,
            "escrito",
            str(path),
            candidates=len(built),
            with_crop=sum(1 for r in results if r.crop is not None),
            without_frame=sum(1 for r in results if r.skip_reason is not None),
        )

    def _approved(self, code: str) -> tuple[CutCandidate, ...] | None:
        try:
            report = self._candidates.get_report(code)
            if report is None:
                return None
            if report.municipality_code != code:
                raise HistoricFramePrepareError("el fichero de candidatos es de otro municipio")
            return reconcile(report, self._reviews.reviews(code)).approved()
        except (CutCandidateFileError, CandidateReviewFileError) as error:
            raise HistoricFramePrepareError(str(error)) from error
        except InvalidCandidateReviewError as error:
            raise HistoricFramePrepareError(f"revisión no válida: {error}") from error

    def _candidate(self, candidate: CutCandidate, crops: dict[str, bytes]) -> CandidateFrames:
        window = frame_window(candidate.stretch)
        if window is None:
            return CandidateFrames(
                candidate.candidate_id,
                None,
                tuple(
                    FrameResult(fid, skip_reason="tramo_demasiado_largo")
                    for fid in FRAME_FLIGHT_ORDER
                ),
            )
        results = tuple(
            self._flight(candidate.candidate_id, FRAME_FLIGHTS[fid], window, crops)
            for fid in FRAME_FLIGHT_ORDER
        )
        return CandidateFrames(candidate.candidate_id, window, results)

    def _flight(
        self,
        candidate_id: str,
        flight: FrameFlight,
        window: OrthophotoWindow,
        crops: dict[str, bytes],
    ) -> FrameResult:
        found = self._footprints.footprints_at(flight, window_center(window))
        frame = select_frame(flight, window, found)
        if frame is None:
            return FrameResult(flight.flight_id, skip_reason="sin_huella_que_contenga_el_tramo")
        frame_server_path(flight, frame.download_url)  # InvalidFrameUrlError: falla el municipio
        try:
            crop = self._images.frame_window(flight, frame, window)
        except FrameNotServedError:
            return FrameResult(flight.flight_id, skip_reason="servicio_no_sirve_el_fotograma")
        except FrameOutsideImageError:
            return FrameResult(flight.flight_id, skip_reason="fuera_del_fotograma")
        crops[crop_key(candidate_id, flight.flight_id)] = crop.content
        return FrameResult(
            flight.flight_id,
            crop=FrameCropRecord(frame, crop.sha256, len(crop.content), crop.provenance),
        )
