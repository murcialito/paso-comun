"""Fotogramas históricos de la Fototeca del CNIG como evidencia interna de un candidato
(historia #626, hija A de #621; ADR de #621).

Dos vuelos (Interministerial y Nacional): por candidato aprobado y vuelo se elige el
fotograma que mejor cubre la ventana de su tramo y se pide un recorte al WMS de imágenes.
Aquí solo hay lógica pura (ventana, validación de la ruta, selección y manifiesto);
el servicio y los ficheros viven en los adapters. Valores numéricos iniciales, NO validados.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Provenance

FrameFlightId = Literal["interministerial", "nacional"]
FRAME_FLIGHT_ORDER: tuple[FrameFlightId, ...] = ("interministerial", "nacional")


@dataclass(frozen=True)
class FrameFlight:
    flight_id: FrameFlightId
    code: str  # "A-0004" | "A-0005"
    label: str  # "Interministerial" | "Nacional"
    period: str  # "1973-1986" | "1981-1986" (título ISO)
    footprint_layer: str  # capa de huellas del WMS
    image_layer: str  # "imagen" + footprint_layer
    ftp_prefix: str  # ruta de `ruta_ftp` hasta el nombre del fichero
    file_suffix: str  # ".ecw" | "_cog.tif"
    metadata_id: str  # identificador del registro ISO en el CSW de idee.es

    @property
    def period_years(self) -> tuple[int, int]:
        first, last = self.period.split("-")
        return int(first), int(last)


FRAME_FLIGHTS: dict[FrameFlightId, FrameFlight] = {
    "interministerial": FrameFlight(
        flight_id="interministerial",
        code="A-0004",
        label="Interministerial",
        period="1973-1986",
        footprint_layer="interministerial_1973_86",
        image_layer="imageninterministerial_1973_86",
        ftp_prefix="/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/",
        file_suffix=".ecw",
        metadata_id="spaignVueloInterministerial",
    ),
    "nacional": FrameFlight(
        flight_id="nacional",
        code="A-0005",
        label="Nacional",
        period="1981-1986",
        footprint_layer="nacional_1980_86",
        image_layer="imagennacional_1980_86",
        ftp_prefix="/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/",
        file_suffix="_cog.tif",
        metadata_id="spaignVueloNacional",
    ),
}

FRAME_SERVER_ROOT = "/var/www/apps/fototeca/data"
FRAME_DOWNLOAD_HOST = "ftpcdd.cnig.es"
FRAME_LICENSE = "CC BY 4.0 scne.es"  # literal del WMS por el que se obtiene la imagen
FRAME_ATTRIBUTION = "Sistema Cartográfico Nacional (SCNE)"
FRAME_CODE_RE = re.compile(r"A-000[45]_[0-9]{4}_[0-9]{2}[A-Z]_[0-9]{4}")
FRAME_DATE_RE = re.compile(r"(?:[0-9]{2}/)?[0-9]{2}/[0-9]{4}")
_DOWNLOAD_URL_RE = re.compile(
    r"https?://" + re.escape(FRAME_DOWNLOAD_HOST) + r"(/[A-Za-z0-9_./-]+)"
)

FRAME_METHOD = "fotogramas_candidatos@1"
FRAME_SRID = 25830

# Ventana (valores iniciales, no validados)
FRAME_GROUND_RESOLUTION_M = 0.5
FRAME_MARGIN_M = 200.0
FRAME_MIN_SIDE_M = 512
FRAME_MAX_SIDE_M = 1536  # 3.072 px; el WMS aceptó 3.072 y 4.096 px (REGISTRY.md, #626 CA2)
FRAME_SIDE_STEP_M = 64
FRAME_EDGE_INSET_FRACTION = 0.12  # bordes con marcas fiduciales y rótulos del Nacional
MAX_CROP_BYTES = 25_000_000
MAX_MANIFEST_BYTES = 3_000_000

FrameSkipReason = Literal[
    "sin_huella_que_contenga_el_tramo",
    "tramo_demasiado_largo",
    "fuera_del_fotograma",
    "servicio_no_sirve_el_fotograma",
]


class InvalidFrameUrlError(Exception):
    """El `ruta_ftp` de un fotograma no está en la lista blanca. Nunca repite el valor."""

    def __init__(self) -> None:
        super().__init__("la ruta de descarga de un fotograma no está en la lista blanca")


class InvalidFrameFootprintError(Exception):
    """Una huella de la Fototeca no cumple el formato esperado. Nunca repite el valor."""

    def __init__(self, field: str) -> None:
        super().__init__(f"huella de fotograma no válida: {field}")
        self.field = field


@dataclass(frozen=True)
class FrameFootprint:
    frame_code: str  # FRAME_CODE_RE
    flight_code: str  # = FrameFlight.code
    date_text: str  # literal de `fecha_fotograma` (FRAME_DATE_RE)
    year: int  # dentro del periodo del vuelo
    download_url: str  # `ruta_ftp`, en lista blanca
    bbox_25830: tuple[float, float, float, float]  # min_x, min_y, max_x, max_y

    def __post_init__(self) -> None:
        if not FRAME_CODE_RE.fullmatch(self.frame_code):
            raise InvalidFrameFootprintError("cod_fotograma_a")
        if not self.frame_code.startswith(self.flight_code + "_"):
            raise InvalidFrameFootprintError("cod_vuelo")
        if not FRAME_DATE_RE.fullmatch(self.date_text):
            raise InvalidFrameFootprintError("fecha_fotograma")
        if self.year != int(self.date_text[-4:]):
            raise InvalidFrameFootprintError("año")
        min_x, min_y, max_x, max_y = self.bbox_25830
        if not (max_x > min_x and max_y > min_y):
            raise InvalidFrameFootprintError("huella")


def frame_year(flight: FrameFlight, date_text: str) -> int:
    """Año de `fecha_fotograma`, dentro del periodo del vuelo."""
    if not FRAME_DATE_RE.fullmatch(date_text):
        raise InvalidFrameFootprintError("fecha_fotograma")
    year = int(date_text[-4:])
    first, last = flight.period_years
    if not first <= year <= last:
        raise InvalidFrameFootprintError("año fuera del periodo del vuelo")
    return year


def _round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def frame_window(stretch: MultiLineGeometry) -> OrthophotoWindow | None:
    """Ventana de EPSG:25830 del tramo: su caja + 200 m, cuadrada, centro al metro, lado
    subido al múltiplo de 64 (mín. 512, máx. 1.536 m), a 0,5 m/px. `None` si no cabe
    (`tramo_demasiado_largo`)."""
    xs: list[float] = []
    ys: list[float] = []
    for line in stretch.lines:
        if len(line) < 2:
            continue
        for x, y in line:
            xs.append(x)
            ys.append(y)
    if not xs:
        raise ValueError("el tramo no tiene ninguna línea con dos puntos")
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    extent = max(max_x - min_x, max_y - min_y) + 2 * FRAME_MARGIN_M
    side = max(FRAME_MIN_SIDE_M, math.ceil(extent / FRAME_SIDE_STEP_M) * FRAME_SIDE_STEP_M)
    if side > FRAME_MAX_SIDE_M:
        return None
    half = side // 2
    cx = _round_half_up((min_x + max_x) / 2)
    cy = _round_half_up((min_y + max_y) / 2)
    pixels = round(side / FRAME_GROUND_RESOLUTION_M)
    return OrthophotoWindow(cx - half, cy - half, cx + half, cy + half, FRAME_SRID, pixels, pixels)


def frame_server_path(flight: FrameFlight, download_url: str) -> str:
    """Ruta del servidor (`IMAGEN`) de un fotograma: valida `https?://ftpcdd.cnig.es` +
    prefijo del vuelo + `<cod><sufijo>` y devuelve `FRAME_SERVER_ROOT` + la ruta.
    `InvalidFrameUrlError` (sin repetir el valor) si no casa."""
    match = _DOWNLOAD_URL_RE.fullmatch(download_url)
    if match is None:
        raise InvalidFrameUrlError()
    path = match.group(1)
    if not path.startswith(flight.ftp_prefix) or not path.endswith(flight.file_suffix):
        raise InvalidFrameUrlError()
    code = path[len(flight.ftp_prefix) : len(path) - len(flight.file_suffix)]
    if not FRAME_CODE_RE.fullmatch(code) or not code.startswith(flight.code + "_"):
        raise InvalidFrameUrlError()
    return FRAME_SERVER_ROOT + path


def _inset(bbox: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    min_x, min_y, max_x, max_y = bbox
    dx = (max_x - min_x) * FRAME_EDGE_INSET_FRACTION
    dy = (max_y - min_y) * FRAME_EDGE_INSET_FRACTION
    return min_x + dx, min_y + dy, max_x - dx, max_y - dy


def window_center(window: OrthophotoWindow) -> tuple[float, float]:
    return (window.min_x + window.max_x) / 2, (window.min_y + window.max_y) / 2


def select_frame(
    flight: FrameFlight, window: OrthophotoWindow, footprints: Sequence[FrameFootprint]
) -> FrameFootprint | None:
    """Fotograma de ese vuelo cuya huella, recortada un 12 % por cada lado, contiene la
    ventana entera; el de centro más cercano al de la ventana y, con empate, el de
    `frame_code` menor. `None` si ninguno la contiene."""
    cx, cy = window_center(window)
    best: tuple[float, str, FrameFootprint] | None = None
    for footprint in footprints:
        if footprint.flight_code != flight.code:
            continue
        min_x, min_y, max_x, max_y = _inset(footprint.bbox_25830)
        if not (
            min_x <= window.min_x
            and min_y <= window.min_y
            and window.max_x <= max_x
            and window.max_y <= max_y
        ):
            continue
        fx = (footprint.bbox_25830[0] + footprint.bbox_25830[2]) / 2
        fy = (footprint.bbox_25830[1] + footprint.bbox_25830[3]) / 2
        key = (round(math.hypot(fx - cx, fy - cy), 3), footprint.frame_code, footprint)
        if best is None or key[:2] < best[:2]:
            best = key
    return None if best is None else best[2]


@dataclass(frozen=True)
class FrameCrop:
    """Recorte PNG pedido al WMS (y su procedencia). `provenance.url` es la canónica."""

    content: bytes
    sha256: str
    provenance: Provenance


@dataclass(frozen=True)
class FrameCropRecord:
    frame: FrameFootprint
    sha256: str
    byte_size: int
    provenance: Provenance


@dataclass(frozen=True)
class FrameResult:
    """Resultado de un vuelo para un candidato: un recorte o un motivo cerrado."""

    flight_id: FrameFlightId
    crop: FrameCropRecord | None = None
    skip_reason: FrameSkipReason | None = None

    def __post_init__(self) -> None:
        if (self.crop is None) == (self.skip_reason is None):
            raise ValueError("un resultado lleva un recorte o un motivo, no ambos ni ninguno")


@dataclass(frozen=True)
class CandidateFrames:
    candidate_id: str
    window: OrthophotoWindow | None  # `None` con `tramo_demasiado_largo`
    results: tuple[FrameResult, ...]  # uno por vuelo, en FRAME_FLIGHT_ORDER


@dataclass(frozen=True)
class HistoricFrameManifest:
    municipality_code: str
    candidates: tuple[CandidateFrames, ...]  # por candidate_id


def crop_key(candidate_id: str, flight_id: FrameFlightId) -> str:
    """Nombre (sin extensión) de la copia de trabajo de un recorte."""
    return f"{candidate_id}-{flight_id}"
