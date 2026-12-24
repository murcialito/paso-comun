"""Sondeo por lotes del WMS de ortofotos provisionales del PNOA (historia #950, hija A de #948).

El `GetCapabilities` declara todas las capas con el bbox de España, así que no dice dónde hay
datos; un `GetMap` sin cobertura da 200 con una imagen vacía (667 bytes a 256 px), igual que un
año sin vuelo en el histórico (ADR 0152). El sondeo pide ventanas pequeñas repartidas por el
término de cada municipio y mira si alguna trae imagen. Un fallo nunca cuenta como «sin
cobertura» (CA4). Interno: no publica nada.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import requests

from parcel_intel.adapters.pnoa.window import BLANK_MAX_BYTES_PER_PIXEL
from parcel_intel.adapters.raw_cache.cache import CachedRawFetcher
from parcel_intel.domain.geometry import bbox_with_margin
from parcel_intel.domain.municipality import MunicipalBoundary

WMS_PROVISIONALES_URL = "https://wms-pnoa.idee.es/pnoa-provisionales"
LAYERS = ("OrtoimagenExpedita", "OrtoimagenRapida")
MOSAIC_LAYER = "OI.MosaicElement"

GRID_SIDE = 3
WINDOW_SIZE_M = 500.0
WINDOW_PX = 256
MAX_REQUESTS_PER_MUNICIPALITY_LAYER = GRID_SIDE * GRID_SIDE
"""Tope fijo de `GetMap` por municipio y capa (CA3). Pausa de 1 s entre peticiones, la de
`CachedRawFetcher` (ADR 0152 §4)."""

SIN_COBERTURA = "sin_cobertura"
CON_COBERTURA = "con_cobertura"
ERROR = "error"

_JPEG_MAGIC = b"\xff\xd8"
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_ES_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_DATE_ELEMENT = re.compile(r"<(?:\w+:)?(\w*(?:fecha|date)\w*)[^>]*>\s*([^<]+?)\s*</", re.IGNORECASE)
_DATE_ATTRIBUTE = re.compile(
    r"""name=["']\w*(?:fecha|date)\w*["']\s+value=["']([^"']+)["']""", re.IGNORECASE
)


class ProvisionalesResponseError(Exception):
    """La respuesta del WMS no es una imagen JPEG (p. ej. un `ServiceException` XML)."""


@dataclass(frozen=True)
class MunicipioProvisionales:
    ine_code: str
    name: str
    estado: str
    capa: str | None = None
    ventanas_con_imagen: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    ventanas_muestreadas: int = 0
    fecha: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class SondeoProvisionales:
    comprobado: date
    municipios: tuple[MunicipioProvisionales, ...]

    def hay_errores(self) -> bool:
        return any(m.estado == ERROR for m in self.municipios)


def _require_jpeg(content: bytes) -> None:
    if not content.startswith(_JPEG_MAGIC):
        raise ProvisionalesResponseError(
            f"La respuesta del WMS no empieza por la cabecera JPEG: {content[:80]!r}"
        )


def sample_windows(
    boundary: MunicipalBoundary,
) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Ventanas de muestra: una por celda de una rejilla `GRID_SIDE`² sobre el bbox del término
    (EPSG:25830), centrada en la celda. Devuelve `(id de celda, bbox)`."""
    min_x, min_y, max_x, max_y = bbox_with_margin(boundary.geometry, 0.0)
    half = WINDOW_SIZE_M / 2
    windows = []
    for row in range(GRID_SIDE):
        for col in range(GRID_SIDE):
            cx = min_x + (col + 0.5) * (max_x - min_x) / GRID_SIDE
            cy = min_y + (row + 0.5) * (max_y - min_y) / GRID_SIDE
            windows.append((f"f{row}c{col}", (cx - half, cy - half, cx + half, cy + half)))
    return windows


def _getmap_params(layer: str, bbox: tuple[float, float, float, float]) -> dict[str, str]:
    return {
        "service": "WMS",
        "version": "1.3.0",
        "request": "GetMap",
        "layers": layer,
        "styles": "",
        "crs": "EPSG:25830",
        "bbox": ",".join(f"{value:.1f}" for value in bbox),
        "width": str(WINDOW_PX),
        "height": str(WINDOW_PX),
        "format": "image/jpeg",
    }


def _featureinfo_params(bbox: tuple[float, float, float, float]) -> dict[str, str]:
    params = _getmap_params(MOSAIC_LAYER, bbox)
    del params["format"]
    params.update(
        {
            "request": "GetFeatureInfo",
            "query_layers": MOSAIC_LAYER,
            "info_format": "application/vnd.ogc.gml",
            "i": str(WINDOW_PX // 2),
            "j": str(WINDOW_PX // 2),
        }
    )
    return params


def is_blank(content: bytes) -> bool:
    return len(content) / (WINDOW_PX * WINDOW_PX) < BLANK_MAX_BYTES_PER_PIXEL


def parse_flight_date(content: bytes) -> str | None:
    """Fecha del vuelo (`AAAA-MM-DD`) del `GetFeatureInfo` de `OI.MosaicElement`, o `None`.

    Busca un elemento o atributo cuyo nombre contenga «fecha» o «date». Si no lo hay, o no es una
    fecha válida, `None`: nunca se inventa."""
    text = content.decode("utf-8", errors="replace")
    candidates = [match.group(2) for match in _DATE_ELEMENT.finditer(text)]
    candidates += _DATE_ATTRIBUTE.findall(text)
    for candidate in candidates:
        iso = _ISO_DATE.search(candidate)
        if iso:
            year, month, day = (int(part) for part in iso.groups())
        else:
            es = _ES_DATE.search(candidate)
            if not es:
                continue
            day, month, year = (int(part) for part in es.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            continue
    return None


def _flight_date(fetcher: CachedRawFetcher, bbox: tuple[float, float, float, float]) -> str | None:
    try:
        response = fetcher.fetch(WMS_PROVISIONALES_URL, _featureinfo_params(bbox))
    except requests.RequestException:
        return None
    return parse_flight_date(response.content)


def probe_municipality(
    boundary: MunicipalBoundary, fetcher: CachedRawFetcher
) -> MunicipioProvisionales:
    """Sondea un municipio. Cualquier fallo de red o de contenido lo deja en `error` (CA4)."""
    windows = sample_windows(boundary)
    found: dict[str, tuple[str, ...]] = {}
    sampled = 0
    first_bbox: tuple[float, float, float, float] | None = None
    try:
        for layer in LAYERS:
            cells = []
            for cell_id, bbox in windows[:MAX_REQUESTS_PER_MUNICIPALITY_LAYER]:
                response = fetcher.fetch(
                    WMS_PROVISIONALES_URL, _getmap_params(layer, bbox), validate=_require_jpeg
                )
                sampled += 1
                if not is_blank(response.content):
                    cells.append(cell_id)
                    if first_bbox is None:
                        first_bbox = bbox
            if cells:
                found[layer] = tuple(cells)
        fecha = _flight_date(fetcher, first_bbox) if first_bbox is not None else None
    except (requests.RequestException, ProvisionalesResponseError) as error:
        return MunicipioProvisionales(
            ine_code=boundary.ine_code,
            name=boundary.name,
            estado=ERROR,
            ventanas_muestreadas=sampled,
            error=f"{type(error).__name__}: {error}",
        )
    if not found:
        return MunicipioProvisionales(
            ine_code=boundary.ine_code,
            name=boundary.name,
            estado=SIN_COBERTURA,
            ventanas_muestreadas=sampled,
        )
    return MunicipioProvisionales(
        ine_code=boundary.ine_code,
        name=boundary.name,
        estado=CON_COBERTURA,
        capa=next(layer for layer in LAYERS if layer in found),
        ventanas_con_imagen=found,
        ventanas_muestreadas=sampled,
        fecha=fecha,
    )


def probe(
    boundaries: Sequence[MunicipalBoundary], fetcher: CachedRawFetcher, today: date
) -> SondeoProvisionales:
    return SondeoProvisionales(
        comprobado=today,
        municipios=tuple(probe_municipality(boundary, fetcher) for boundary in boundaries),
    )


def to_state_json(result: SondeoProvisionales) -> str:
    """`estado.json`: interno, sin coordenadas, ids de indicios ni nombres de vía (CA5)."""
    payload = {
        "comprobado": result.comprobado.isoformat(),
        "url_base": WMS_PROVISIONALES_URL,
        "municipios": [
            {
                "ine": m.ine_code,
                "nombre": m.name,
                "estado": m.estado,
                "capa": m.capa,
                "ventanas_con_imagen": {k: list(v) for k, v in m.ventanas_con_imagen.items()},
                "ventanas_muestreadas": m.ventanas_muestreadas,
                "fecha": m.fecha,
                "fecha_comprobacion": result.comprobado.isoformat(),
                "url_base": WMS_PROVISIONALES_URL,
                "error": m.error,
            }
            for m in result.municipios
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def read_previous_states(path: Path) -> dict[str, str]:
    """Estado por INE de una comprobación anterior; sin fichero, vacío."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {item["ine"]: item["estado"] for item in data.get("municipios", [])}


def new_coverage(
    result: SondeoProvisionales, previous: Mapping[str, str]
) -> tuple[MunicipioProvisionales, ...]:
    """Municipios que pasan a `con_cobertura` (CA7). Sin estado previo cuenta como sin cobertura."""
    return tuple(
        m
        for m in result.municipios
        if m.estado == CON_COBERTURA and previous.get(m.ine_code) != CON_COBERTURA
    )


def notice_table(result: SondeoProvisionales, new: Sequence[MunicipioProvisionales]) -> str:
    """Cuerpo markdown de la issue de aviso: tabla del resultado."""
    new_codes = {m.ine_code for m in new}
    lines = [
        f"El sondeo del {result.comprobado.isoformat()} de `{WMS_PROVISIONALES_URL}` detecta "
        "ortofotos provisionales en municipios que antes no tenían.",
        "",
        "| INE | Municipio | Estado | Capa | Fecha del vuelo | Nuevo |",
        "|---|---|---|---|---|---|",
    ]
    for m in result.municipios:
        lines.append(
            f"| {m.ine_code} | {m.name} | {m.estado} | {m.capa or '-'} | {m.fecha or '-'} | "
            f"{'sí' if m.ine_code in new_codes else 'no'} |"
        )
    return "\n".join(lines) + "\n"
