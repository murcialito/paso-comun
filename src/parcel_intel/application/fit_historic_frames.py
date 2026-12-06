"""Caso de uso: encajar los fotogramas históricos de los candidatos aprobados por puntos de
control sobre PNOA (historia #627, hija B de #621; ADR de #621 §4).

Por municipio: candidatos aprobados vigentes (`reconcile(...).approved()`), manifiesto interno
de #626 y entrada humana de `curated/fotogramas/`. Las unidades son los (candidato, vuelo) del
manifiesto con recorte; por cada una:

- sin directorio curado: `pendiente_puntos` (no es fallo);
- directorio no válido, de un candidato o vuelo que no está en el manifiesto (huérfano), con un
  fotograma o sha256 que no son los del manifiesto o con un punto fuera del recorte: `fallo`;
- se ajusta la afín y se decide el veredicto con el perfil `fotograma_aproximada@1`;
- aprobación con otra huella: `caducada`; veredicto negativo o aprobación `rechazado`:
  `rechazada`; veredicto aceptable sin aprobación: `pendiente`; los dos: `escrita`.

Solo las `escritas` dejan ficheros (`encaje.json` y la evidencia con el trazado y su banda de
± LOO); de las demás no se escribe nada y se dice por qué. Sin LLM ni red; ningún agente escribe
en `curated/`.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.candidate_review import (
    InvalidCandidateReviewError,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHT_ORDER,
    FrameFlightId,
    HistoricFrameManifest,
)
from parcel_intel.domain.historic_frame_fit import (
    FrameFitReport,
    FrameUnitInput,
    build_frame_fit_report,
    evidence_file_name,
    frame_fit_document,
    stretch_to_frame_pixels,
)
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    CuratedFrameFormatError,
    CutCandidateFileError,
    HistoricFrameFileError,
    HistoricFrameManifestError,
)
from parcel_intel.ports.historic_frames import (
    FrameControlPointSource,
    FrameCropBytesSource,
    FrameEvidenceRenderer,
    FrameFitSink,
    HistoricFrameManifestSource,
)

UnitStatus = Literal["escrita", "rechazada", "pendiente", "pendiente_puntos", "caducada", "fallo"]


class HistoricFrameFitError(Exception):
    """El municipio no se puede encajar (candidatos, revisiones o manifiesto ilegibles). El
    mensaje nombra el campo, nunca el valor."""


@dataclass(frozen=True)
class FrameFitOutcome:
    unit_key: str  # `<candidate_id>-<vuelo>`
    status: UnitStatus
    reason: str | None = None  # motivo del fallo o de que no se escriba
    report: FrameFitReport | None = None
    path: str | None = None


@dataclass(frozen=True)
class FitHistoricFramesResult:
    municipality_code: str
    status: str  # "sin_candidatos" | "sin_unidades" | "evaluado"
    outcomes: tuple[FrameFitOutcome, ...] = ()

    def count(self, *statuses: UnitStatus) -> int:
        return sum(1 for o in self.outcomes if o.status in statuses)


class _UnitFailure(Exception):
    """Una unidad no se puede evaluar. Nunca repite valores de entrada."""


@dataclass(frozen=True)
class _Assessed:
    report: FrameFitReport
    evidence: bytes | None


class FitHistoricFramesUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        reviews: CandidateReviewSource,
        manifests: HistoricFrameManifestSource,
        crops: FrameCropBytesSource,
        curated: FrameControlPointSource,
        renderer: FrameEvidenceRenderer,
        sink: FrameFitSink,
    ) -> None:
        self._candidates = candidates
        self._reviews = reviews
        self._manifests = manifests
        self._crops = crops
        self._curated = curated
        self._renderer = renderer
        self._sink = sink

    def execute(self, municipality_code: str) -> FitHistoricFramesResult:
        approved = self._approved(municipality_code)
        if approved is None:
            return FitHistoricFramesResult(municipality_code, "sin_candidatos")
        try:
            manifest = self._manifests.get_manifest(municipality_code)
            reads = self._curated.units(municipality_code)
        except (HistoricFrameManifestError, CuratedFrameFormatError) as error:
            raise HistoricFrameFitError(str(error)) from error
        if manifest is None:
            raise HistoricFrameFitError(
                "no hay manifiesto de fotogramas: ejecuta fotogramas-candidatos preparar"
            )
        by_id = {c.candidate_id: c for c in approved}
        with_crop = self._manifest_units(manifest)
        outcomes: list[FrameFitOutcome] = []
        seen: set[str] = set()
        for read in reads:
            key = f"{read.candidate_dir}-{read.flight_dir}"
            seen.add(key)
            if read.unit is None:
                outcomes.append(FrameFitOutcome(key, "fallo", read.error))
            elif key not in with_crop:
                outcomes.append(
                    FrameFitOutcome(
                        key, "fallo", "huérfana: el manifiesto no tiene recorte de esa unidad"
                    )
                )
            else:
                outcomes.append(self._unit(municipality_code, key, read.unit, by_id, manifest))
        for key in sorted(with_crop - seen):
            outcomes.append(FrameFitOutcome(key, "pendiente_puntos", "pendiente de puntos"))
        outcomes.sort(key=lambda o: o.unit_key)
        if not outcomes:
            return FitHistoricFramesResult(municipality_code, "sin_unidades")
        return FitHistoricFramesResult(municipality_code, "evaluado", tuple(outcomes))

    @staticmethod
    def _manifest_units(manifest: HistoricFrameManifest) -> set[str]:
        return {
            f"{candidate.candidate_id}-{result.flight_id}"
            for candidate in manifest.candidates
            for result in candidate.results
            if result.crop is not None
        }

    def _approved(self, code: str) -> tuple[CutCandidate, ...] | None:
        try:
            report = self._candidates.get_report(code)
            if report is None:
                return None
            if report.municipality_code != code:
                raise HistoricFrameFitError("el fichero de candidatos es de otro municipio")
            return reconcile(report, self._reviews.reviews(code)).approved()
        except (CutCandidateFileError, CandidateReviewFileError) as error:
            raise HistoricFrameFitError(str(error)) from error
        except InvalidCandidateReviewError as error:
            raise HistoricFrameFitError(f"revisión no válida: {error}") from error

    def _unit(
        self,
        code: str,
        key: str,
        unit: FrameUnitInput,
        approved: dict[str, CutCandidate],
        manifest: HistoricFrameManifest,
    ) -> FrameFitOutcome:
        try:
            assessed = self._assess(code, unit, approved, manifest)
        except (_UnitFailure, ValueError, HistoricFrameManifestError, HistoricFrameFileError) as e:
            return FrameFitOutcome(key, "fallo", str(e))
        report = assessed.report
        if report.approval == "caducada":
            return FrameFitOutcome(
                key,
                "caducada",
                "la aprobación es de otra huella: cambió algo desde que se aprobó",
                report,
            )
        if not report.verdict.ok:
            return FrameFitOutcome(
                key,
                "rechazada",
                "encaje no aceptable: " + "; ".join(report.verdict.reasons),
                report,
            )
        if report.approval == "rechazada":
            return FrameFitOutcome(key, "rechazada", "la aprobación es un rechazo", report)
        if report.approval == "pendiente":
            return FrameFitOutcome(key, "pendiente", "pendiente de aprobación", report)
        assert assessed.evidence is not None
        try:
            path = self._sink.write(
                code,
                key,
                self._text(report, assessed.evidence),
                assessed.evidence,
            )
        except HistoricFrameFileError as error:
            return FrameFitOutcome(key, "fallo", str(error), report)
        return FrameFitOutcome(key, "escrita", None, report, str(path))

    @staticmethod
    def _text(report: FrameFitReport, evidence: bytes) -> str:
        document = frame_fit_document(
            report,
            evidence_file_name(report.spec.unit_key),
            hashlib.sha256(evidence).hexdigest(),
        )
        return json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n"

    def _assess(
        self,
        code: str,
        unit: FrameUnitInput,
        approved: dict[str, CutCandidate],
        manifest: HistoricFrameManifest,
    ) -> _Assessed:
        spec = unit.spec
        if spec.municipality_code != code:
            raise _UnitFailure("fotograma.json: municipio_ine no es el del municipio")
        candidate = approved.get(spec.candidate_id)
        if candidate is None:
            raise _UnitFailure("el candidato de la unidad no está aprobado vigente")
        flight: FrameFlightId = spec.flight_id
        assert flight in FRAME_FLIGHT_ORDER
        entry = next(c for c in manifest.candidates if c.candidate_id == spec.candidate_id)
        result = next(r for r in entry.results if r.flight_id == flight)
        window = entry.window
        if result.crop is None or window is None:
            raise _UnitFailure("el manifiesto no tiene recorte de esa unidad")
        if result.crop.frame.frame_code != spec.frame_code:
            raise _UnitFailure("fotograma.json: fotograma no es el del manifiesto")
        if result.crop.sha256 != spec.image_sha256:
            raise _UnitFailure(
                "fotograma.json: imagen_sha256 no es la del recorte del manifiesto "
                "(el recorte ha cambiado: hay que repetir el encaje)"
            )
        for control in unit.control_points:
            if control.pixel.col > window.width_px or control.pixel.row > window.height_px:
                raise _UnitFailure(f"{control.point_id}: cae fuera del recorte")
        for check_point in unit.check_points:
            if check_point.pixel.col > window.width_px or check_point.pixel.row > window.height_px:
                raise _UnitFailure(f"{check_point.point_id}: cae fuera del recorte")
        report = build_frame_fit_report(
            spec,
            window,
            candidate_fingerprint(candidate),
            candidate.stretch,
            unit.control_points,
            unit.check_points,
            unit.approval,
        )
        evidence: bytes | None = None
        if (
            report.verdict.ok
            and report.approval == "aprobada"
            and report.fit is not None
            and report.margin_m is not None
        ):
            crop = self._crops.get_crop(code, spec.candidate_id, flight)
            resolution = sum(report.fit.resolution_m_px) / 2
            evidence = self._renderer.render(
                crop,
                stretch_to_frame_pixels(report.fit.transform, candidate.stretch),
                report.margin_m / resolution,
            )
        return _Assessed(report, evidence)
