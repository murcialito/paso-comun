import hashlib
from collections.abc import Callable

import requests

from parcel_intel.adapters.osm.adapter import MAX_ATTEMPTS, RETRY_PAUSE_S, RETRYABLE_STATUSES
from parcel_intel.adapters.osm.client import OVERPASS_URL, OverpassHttpStatusError
from parcel_intel.adapters.osm.parsing import (
    OverpassResponseError,
    parse_roads,
    parse_timestamp,
    validate_roads_response,
)
from parcel_intel.adapters.osm.query import build_road_query, padded_bbox
from parcel_intel.adapters.raw_cache import (
    CachedRawFetcher,
    RawCacheCorruptError,
    RawCacheMissError,
)
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.osm_road import OsmRoadClass, OsmRoadDownload
from parcel_intel.domain.physical_barrier import OSM_LICENSE, OSM_SOURCE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.osm_road import OsmRoadDataUnavailableError

OFFLINE_REASON = "sin caché de viales de OSM; ejecuta osm-viales-municipios en local"


def _validate(body: bytes) -> None:
    validate_roads_response(body)


class OverpassRoadAdapter:
    """Implementa `OsmRoadPort` contra Overpass (historia #1028, ADR 0121 ampliado). Mismos
    reintentos que `OverpassBarrierAdapter`; el `fetcher` lleva la caché cruda inmutable propia
    (`osm_viales/`), la pausa mínima y el modo sin red. Una respuesta que no valida por su
    contenido cuenta como intento fallido y no se cachea."""

    def __init__(self, fetcher: CachedRawFetcher, sleep: Callable[[float], None]) -> None:
        self._fetcher = fetcher
        self._sleep = sleep

    def get_roads_in_bbox(self, bbox: BBox, road_class: OsmRoadClass) -> OsmRoadDownload:
        params = {"data": build_road_query(bbox, road_class)}
        last_reason = "sin intentos"
        for attempt in range(MAX_ATTEMPTS):
            if attempt:
                self._sleep(RETRY_PAUSE_S)
            try:
                response = self._fetcher.fetch(OVERPASS_URL, params, validate=_validate)
            except RawCacheMissError as exc:
                raise OsmRoadDataUnavailableError(OFFLINE_REASON) from exc
            except RawCacheCorruptError as exc:
                raise OsmRoadDataUnavailableError("caché de viales de OSM corrupta") from exc
            except OverpassResponseError as exc:
                last_reason = f"respuesta no válida ({exc})"
            except OverpassHttpStatusError as exc:
                last_reason = f"HTTP {exc.status}"
                if exc.status not in RETRYABLE_STATUSES:
                    raise OsmRoadDataUnavailableError(last_reason) from exc
            except requests.RequestException as exc:
                last_reason = f"error de red ({type(exc).__name__})"
            else:
                try:
                    roads = parse_roads(response.content, road_class)
                    stamp = parse_timestamp(response.content)
                except OverpassResponseError as exc:
                    raise OsmRoadDataUnavailableError(f"caché no válida ({exc})") from exc
                provenance = Provenance(
                    source=OSM_SOURCE,
                    url=response.url,
                    retrieved_at=response.retrieved_at,
                    license=OSM_LICENSE,
                    redistribution=Redistribution.INTERNAL_ONLY,
                )
                return OsmRoadDownload(
                    road_class=road_class,
                    bbox=padded_bbox(bbox),
                    roads=roads,
                    provenance=provenance,
                    data_timestamp=stamp,
                    content_sha256=hashlib.sha256(response.content).hexdigest(),
                )
        raise OsmRoadDataUnavailableError(f"{last_reason} tras {MAX_ATTEMPTS} intentos")
