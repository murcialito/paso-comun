from collections.abc import Callable

import requests

from parcel_intel.adapters.osm.client import OVERPASS_URL, OverpassHttpStatusError
from parcel_intel.adapters.osm.parsing import (
    OverpassResponseError,
    parse_barriers,
    parse_timestamp,
    validate_response,
)
from parcel_intel.adapters.osm.query import build_query, padded_bbox
from parcel_intel.adapters.raw_cache import (
    CachedRawFetcher,
    RawCacheCorruptError,
    RawCacheMissError,
)
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.physical_barrier import (
    OSM_LICENSE,
    OSM_SOURCE,
    BarrierDownload,
    BarrierKind,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.physical_barrier import BarrierDataUnavailableError

MAX_ATTEMPTS = 3
RETRY_PAUSE_S = 60.0
MIN_INTERVAL_S = 10.0
RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})
OFFLINE_REASON = "sin caché de OSM; ejecuta osm-barreras-municipios en local"


def _validate(body: bytes) -> None:
    validate_response(body)


class OverpassBarrierAdapter:
    """Implementa `PhysicalBarrierPort` contra Overpass (ADR 0121, REGISTRY.md «OpenStreetMap:
    barreras y accesos»). El `fetcher` lleva la caché cruda inmutable, la pausa mínima entre
    peticiones y el modo sin red; aquí viven los reintentos: una respuesta que no valida por su
    contenido cuenta como intento fallido y no se cachea."""

    def __init__(self, fetcher: CachedRawFetcher, sleep: Callable[[float], None]) -> None:
        self._fetcher = fetcher
        self._sleep = sleep

    def get_barriers_in_bbox(self, bbox: BBox, kind: BarrierKind) -> BarrierDownload:
        params = {"data": build_query(bbox, kind)}
        last_reason = "sin intentos"
        for attempt in range(MAX_ATTEMPTS):
            if attempt:
                self._sleep(RETRY_PAUSE_S)
            try:
                response = self._fetcher.fetch(OVERPASS_URL, params, validate=_validate)
            except RawCacheMissError as exc:
                raise BarrierDataUnavailableError(OFFLINE_REASON) from exc
            except RawCacheCorruptError as exc:
                raise BarrierDataUnavailableError("caché de OSM corrupta") from exc
            except OverpassResponseError as exc:
                last_reason = f"respuesta no válida ({exc})"
            except OverpassHttpStatusError as exc:
                last_reason = f"HTTP {exc.status}"
                if exc.status not in RETRYABLE_STATUSES:
                    raise BarrierDataUnavailableError(last_reason) from exc
            except requests.RequestException as exc:
                last_reason = f"error de red ({type(exc).__name__})"
            else:
                try:
                    barriers = parse_barriers(response.content, kind)
                    stamp = parse_timestamp(response.content)
                except OverpassResponseError as exc:
                    raise BarrierDataUnavailableError(f"caché no válida ({exc})") from exc
                provenance = Provenance(
                    source=OSM_SOURCE,
                    url=response.url,
                    retrieved_at=response.retrieved_at,
                    license=OSM_LICENSE,
                    redistribution=Redistribution.INTERNAL_ONLY,
                )
                return BarrierDownload(
                    kind=kind,
                    bbox=padded_bbox(bbox),
                    barriers=barriers,
                    provenance=provenance,
                    data_timestamp=stamp,
                )
        raise BarrierDataUnavailableError(f"{last_reason} tras {MAX_ATTEMPTS} intentos")
