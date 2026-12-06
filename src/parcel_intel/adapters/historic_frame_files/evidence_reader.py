"""Lector de la evidencia de los fotogramas encajados para el dossier (historia #628; ADR de
#621 §3). Lee `data/derived/fotogramas/<ine>/` (solo lectura): el manifiesto de #626 (código,
fecha, descarga y procedencia del recorte) y, por vuelo, el `encaje.json` y la evidencia JPEG
de #627, comprobando coherencia y sha256. Todo o nada por candidato: cualquier incoherencia
lanza `HistoricFrameEvidenceError` nombrando el vuelo, sin repetir valores.
"""

import hashlib
import json
from pathlib import Path

from parcel_intel.adapters.historic_frame_files.fit_writer import FIT_DIRECTORY, FIT_SUFFIX
from parcel_intel.adapters.historic_frame_files.manifest_reader import HistoricFrameManifestFiles
from parcel_intel.domain.dossier_frames import (
    FRAME_CAPTION,
    DossierHistoricFrame,
    DossierHistoricFrames,
)
from parcel_intel.domain.dossier_validation import InvalidDossierError
from parcel_intel.domain.historic_frame import (
    FRAME_ATTRIBUTION,
    FRAME_FLIGHT_ORDER,
    FRAME_FLIGHTS,
    FrameCropRecord,
    FrameFlightId,
    crop_key,
)
from parcel_intel.domain.historic_frame_fit import (
    FRAME_FIT_FORMAT,
    MAX_EVIDENCE_BYTES,
    MAX_FIT_BYTES,
    evidence_file_name,
)
from parcel_intel.ports.errors import HistoricFrameEvidenceError, HistoricFrameManifestError

_REDO = "ejecuta fotogramas-candidatos encaje"


def _fail(flight_id: FrameFlightId, detail: str) -> HistoricFrameEvidenceError:
    label = FRAME_FLIGHTS[flight_id].label
    return HistoricFrameEvidenceError(f"fotograma del vuelo {label}: {detail}; {_REDO}")


def _object(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    return {str(k): v for k, v in value.items()}


class HistoricFrameEvidenceFiles:
    """Implementa `HistoricFrameEvidenceSource` sobre `directory` (= `data/derived/fotogramas`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._manifests = HistoricFrameManifestFiles(directory)

    def frames_for(
        self, municipality_code: str, candidate_id: str, candidate_sha256: str
    ) -> DossierHistoricFrames:
        none = DossierHistoricFrames((), tuple(FRAME_FLIGHTS[f].label for f in FRAME_FLIGHT_ORDER))
        if not (self._directory / municipality_code).is_dir():
            return none
        try:
            manifest = self._manifests.get_manifest(municipality_code)
        except HistoricFrameManifestError as error:
            raise HistoricFrameEvidenceError(
                f"fotogramas: manifiesto no válido ({error}); "
                "ejecuta fotogramas-candidatos preparar"
            ) from error
        if manifest is None:
            return none
        crops: dict[FrameFlightId, FrameCropRecord] = {}
        for candidate in manifest.candidates:
            if candidate.candidate_id == candidate_id:
                for result in candidate.results:
                    if result.crop is not None:
                        crops[result.flight_id] = result.crop
        frames: list[DossierHistoricFrame] = []
        missing: list[str] = []
        for flight_id in FRAME_FLIGHT_ORDER:
            frame = self._frame(
                municipality_code, candidate_id, candidate_sha256, flight_id, crops.get(flight_id)
            )
            if frame is None:
                missing.append(FRAME_FLIGHTS[flight_id].label)
            else:
                frames.append(frame)
        return DossierHistoricFrames(tuple(frames), tuple(missing))

    def _frame(
        self,
        municipality_code: str,
        candidate_id: str,
        candidate_sha256: str,
        flight_id: FrameFlightId,
        crop: FrameCropRecord | None,
    ) -> DossierHistoricFrame | None:
        unit_key = crop_key(candidate_id, flight_id)
        target = self._directory / municipality_code / FIT_DIRECTORY
        fit_file = target / f"{unit_key}{FIT_SUFFIX}"
        if crop is None or not fit_file.is_file():
            return None
        raw = fit_file.read_bytes()
        if len(raw) > MAX_FIT_BYTES:
            raise _fail(flight_id, "el encaje pasa del tope de tamaño")
        try:
            document = _object(json.loads(raw.decode("utf-8")))
        except ValueError as exc:
            raise _fail(flight_id, "el encaje no es JSON válido") from exc
        if document is None or document.get("formato") != FRAME_FIT_FORMAT:
            raise _fail(flight_id, f"el encaje no es {FRAME_FIT_FORMAT}")
        if (
            document.get("municipio") != municipality_code
            or document.get("candidato") != candidate_id
            or document.get("vuelo") != flight_id
        ):
            raise _fail(flight_id, "el encaje no es de esta unidad")
        if document.get("candidato_sha256") != candidate_sha256:
            raise _fail(flight_id, "el encaje está caducado: el candidato ha cambiado")
        if (
            document.get("fotograma") != crop.frame.frame_code
            or document.get("imagen_sha256") != crop.sha256
        ):
            raise _fail(flight_id, "el encaje no es del recorte del manifiesto")
        verdict = _object(document.get("veredicto"))
        approval = _object(document.get("aprobacion"))
        if verdict is None or verdict.get("ok") is not True:
            raise _fail(flight_id, "el encaje no tiene veredicto aceptable")
        if approval is None or approval.get("estado") != "aprobada":
            raise _fail(flight_id, "el encaje no está aprobado")
        accuracy = _object(document.get("exactitud"))
        margin = None if accuracy is None else accuracy.get("margen_m")
        if isinstance(margin, bool) or not isinstance(margin, int) or margin < 1:
            raise _fail(flight_id, "el encaje no declara su margen")
        evidence = _object(document.get("evidencia"))
        if evidence is None or evidence.get("archivo") != evidence_file_name(unit_key):
            raise _fail(flight_id, "el encaje no declara su evidencia")
        evidence_file = target / evidence_file_name(unit_key)
        if not evidence_file.is_file():
            raise _fail(flight_id, "falta la evidencia")
        content = evidence_file.read_bytes()
        if len(content) > MAX_EVIDENCE_BYTES:
            raise _fail(flight_id, "la evidencia pasa del tope de tamaño")
        if hashlib.sha256(content).hexdigest() != evidence.get("sha256"):
            raise _fail(flight_id, "la evidencia no casa con su sha256")
        label = FRAME_FLIGHTS[flight_id].label
        alt = FRAME_CAPTION.format(
            vuelo=label, fecha=crop.frame.date_text, codigo=crop.frame.frame_code
        )
        try:
            return DossierHistoricFrame(
                flight_label=label,
                frame_code=crop.frame.frame_code,
                date_text=crop.frame.date_text,
                content=content,
                alt_text=alt,
                margin_m=margin,
                attribution=FRAME_ATTRIBUTION,
                provenance=crop.provenance,
                download_url=crop.frame.download_url,
            )
        except InvalidDossierError as exc:
            raise _fail(flight_id, "la evidencia no es válida para el dossier") from exc
