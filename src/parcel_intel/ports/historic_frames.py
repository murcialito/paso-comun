"""Ports de los fotogramas históricos de la Fototeca del CNIG (historia #626, ADR de #621)."""

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from parcel_intel.domain.historic_frame import (
    FrameCrop,
    FrameFlight,
    FrameFootprint,
    HistoricFrameManifest,
)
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
