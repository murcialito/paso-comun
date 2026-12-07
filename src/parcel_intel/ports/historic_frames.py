"""Ports de los fotogramas históricos de la Fototeca del CNIG (historia #626, ADR de #621)."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

from parcel_intel.domain.dossier_frames import DossierHistoricFrames
from parcel_intel.domain.historic_frame import (
    FrameCrop,
    FrameFlight,
    FrameFlightId,
    FrameFootprint,
    HistoricFrameManifest,
)
from parcel_intel.domain.historic_frame_fit import FrameUnitRead
from parcel_intel.domain.orthophoto import OrthophotoWindow


class FrameFootprintPort(Protocol):
    """Capacidad: fotogramas de un vuelo cuya huella contiene un punto (EPSG:25830)."""

    def footprints_at(
        self, flight: FrameFlight, point_25830: tuple[float, float]
    ) -> tuple[FrameFootprint, ...]: ...


class FrameImagePort(Protocol):
    """Capacidad: recorte PNG (EPSG:25830, ventana exacta) de un fotograma.

    Lanza `FrameNotServedError` si el servicio no lo sirve y `FrameOutsideImageError` si la
    ventana sale de la imagen; cualquier otra excepción es un fallo real."""

    def frame_window(
        self, flight: FrameFlight, frame: FrameFootprint, window: OrthophotoWindow
    ) -> FrameCrop: ...


class HistoricFrameManifestSink(Protocol):
    """Capacidad: dejar el manifiesto interno y las copias de trabajo de un municipio.

    `crops` va por `crop_key(candidate_id, flight_id)`. Todo o nada: si falla, no deja nada
    nuevo y lo anterior sigue igual."""

    def write(self, manifest: HistoricFrameManifest, crops: Mapping[str, bytes]) -> Path: ...


class HistoricFrameManifestSource(Protocol):
    """Capacidad: leer el manifiesto interno de #626 (`fotogramas_candidatos@2`). `None` si el
    municipio no tiene manifiesto. Lanza `HistoricFrameManifestError` si no es válido."""

    def get_manifest(self, municipality_code: str) -> HistoricFrameManifest | None: ...


class FrameCropBytesSource(Protocol):
    """Capacidad: los bytes de la copia de trabajo de un recorte (PNG), con su sha256 ya
    comprobado contra el manifiesto. Lanza `HistoricFrameManifestError`."""

    def get_crop(
        self, municipality_code: str, candidate_id: str, flight_id: FrameFlightId
    ) -> bytes: ...


class FrameControlPointSource(Protocol):
    """Capacidad: la entrada humana de `curated/fotogramas/<ine>/` (solo lectura), una lectura
    por directorio candidato/vuelo, en orden. Una unidad mal formada no lanza: lleva su error
    (campo y fichero, nunca el valor rechazado)."""

    def units(self, municipality_code: str) -> tuple[FrameUnitRead, ...]: ...


class FrameEvidenceRenderer(Protocol):
    """Capacidad: la imagen de evidencia (JPEG) con el trazado y su banda de ± `halo_px`
    sobre el recorte. `stretch_px` son las líneas del tramo en píxeles del recorte."""

    def render(
        self,
        crop_png: bytes,
        stretch_px: Sequence[Sequence[tuple[float, float]]],
        halo_px: float,
    ) -> bytes: ...


class FrameFitSink(Protocol):
    """Capacidad: dejar el `encaje.json` y la evidencia de una unidad en el derivado interno.
    `evidence_jpeg` es `None` si no hay evidencia (se retira la anterior). Devuelve la ruta del
    `encaje.json`. Lanza `HistoricFrameFileError`."""

    def write(
        self,
        municipality_code: str,
        unit_key: str,
        encaje_json: str,
        evidence_jpeg: bytes | None,
    ) -> Path: ...


class HistoricFrameEvidenceSource(Protocol):
    """Capacidad (#628): los fotogramas encajados de un candidato para el dossier, en orden de
    vuelo. Un vuelo sin encaje, o un municipio sin `data/derived/fotogramas/<ine>/`, sale «sin
    dato» (no es fallo). `candidate_sha256` es la huella del candidato de hoy: un encaje de
    otra huella está caducado. Lanza `HistoricFrameEvidenceError` si algo no es coherente."""

    def frames_for(
        self, municipality_code: str, candidate_id: str, candidate_sha256: str
    ) -> DossierHistoricFrames: ...
