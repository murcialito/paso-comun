from collections.abc import Callable
from datetime import UTC, date
from datetime import datetime as _datetime
from urllib.parse import parse_qsl, urlsplit

import requests
from pyproj import Transformer

from parcel_intel.adapters.nomenclator_ign.client import (
    NAMED_PLACE_URL,
    HttpGetter,
    default_http_getter,
)
from parcel_intel.adapters.nomenclator_ign.parsing import (
    NamedPlacePageError,
    RawNamedPlace,
    parse_named_places,
    parse_next_href,
    parse_number_matched,
)
from parcel_intel.adapters.raw_cache import (
    CachedRawFetcher,
    RawCacheCorruptError,
    RawCacheMissError,
    canonical_url,
)
from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.named_place import (
    NAMED_PLACE_LICENSE,
    NAMED_PLACE_SOURCE,
    NamedPlaceDownload,
    NamedPlaceRecord,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import NamedPlaceDownloadError

PAGE_LIMIT = 1000
MAX_PAGES = 50
"""Tope de páginas por descarga: salvaguarda ante un servicio que no avance."""
BBOX_MARGIN_DEG = 0.001
"""Ampliación del bbox en grados, como en la verificación de #586."""

_METRIC_SRID = 25830
_GEOGRAPHIC_SRID = 4326


def _today() -> date:
    return _datetime.now(tz=UTC).date()


def _validate_page(body: bytes) -> None:
    """Una respuesta ilegible no entra en la caché inmutable."""
    try:
        parse_named_places(body)
        parse_next_href(body)
    except NamedPlacePageError as exc:
        raise NamedPlaceDownloadError("página ilegible") from exc


def _next_params(href: str) -> dict[str, str]:
    """Parámetros de la página siguiente; rechaza un enlace que no apunte a la colección."""
    parts = urlsplit(href)
    if f"{parts.scheme}://{parts.netloc}{parts.path}" != NAMED_PLACE_URL:
        raise NamedPlaceDownloadError("enlace next ajeno a la colección")
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    params["f"] = "json"
    return params


class NgbeNamedPlaceAdapter:
    """Implementa `NamedPlaceBboxPort` contra la API Features del NGBE del IGN (REGISTRY.md,
    historia #586). Descarga el bbox completo siguiendo `rel=next` hasta que no haya enlace o
    la página venga vacía (el servicio anuncia más `numberMatched` de lo que entrega), sin
    duplicar por `id`, y cachea cada página de forma inmutable con un `CachedRawFetcher`."""

    def __init__(
        self,
        http_get: HttpGetter = default_http_getter,
        fetcher: CachedRawFetcher | None = None,
        today: Callable[[], date] = _today,
    ) -> None:
        self._http_get = http_get
        self._fetcher = fetcher
        self._today = today

    def _page(self, params: dict[str, str]) -> tuple[bytes, date]:
        if self._fetcher is not None:
            response = self._fetcher.fetch(NAMED_PLACE_URL, params, validate=_validate_page)
            return response.content, response.retrieved_at
        return self._http_get(NAMED_PLACE_URL, params), self._today()

    def get_named_places_in_bbox(self, bbox: BBox, srid: int) -> NamedPlaceDownload:
        if srid != _METRIC_SRID:
            raise NamedPlaceDownloadError(f"CRS no admitido: EPSG:{srid}")
        to_geographic = Transformer.from_crs(_METRIC_SRID, _GEOGRAPHIC_SRID, always_xy=True)
        minx, miny, maxx, maxy = bbox
        corners = [
            to_geographic.transform(x, y)
            for x, y in ((minx, miny), (minx, maxy), (maxx, miny), (maxx, maxy))
        ]
        lons = [lon for lon, _ in corners]
        lats = [lat for _, lat in corners]
        bbox_text = ",".join(
            f"{value:.6f}"
            for value in (
                min(lons) - BBOX_MARGIN_DEG,
                min(lats) - BBOX_MARGIN_DEG,
                max(lons) + BBOX_MARGIN_DEG,
                max(lats) + BBOX_MARGIN_DEG,
            )
        )
        params: dict[str, str] = {"f": "json", "bbox": bbox_text, "limit": str(PAGE_LIMIT)}
        first_url = canonical_url(NAMED_PLACE_URL, params)
        retrieved_at = self._today()
        number_matched: int | None = None
        seen: dict[str, RawNamedPlace] = {}
        try:
            for page_number in range(MAX_PAGES):
                body, page_date = self._page(params)
                if page_number == 0:
                    retrieved_at = page_date
                    number_matched = parse_number_matched(body)
                raws = parse_named_places(body)
                if not raws:
                    break
                for raw in raws:
                    previous = seen.get(raw["identifier"])
                    if previous is None:
                        seen[raw["identifier"]] = raw
                    elif previous != raw:
                        raise NamedPlaceDownloadError("id repetido con otro contenido")
                next_href = parse_next_href(body)
                if next_href is None:
                    break
                params = _next_params(next_href)
            else:
                raise NamedPlaceDownloadError(f"más de {MAX_PAGES} páginas en una descarga")
        except RawCacheMissError as exc:
            raise NamedPlaceDownloadError("página no cacheada y sin red") from exc
        except RawCacheCorruptError as exc:
            raise NamedPlaceDownloadError("caché corrupta") from exc
        except requests.RequestException as exc:
            raise NamedPlaceDownloadError(f"error de red ({type(exc).__name__})") from exc
        except NamedPlacePageError as exc:
            raise NamedPlaceDownloadError("página ilegible") from exc

        to_metric = Transformer.from_crs(_GEOGRAPHIC_SRID, _METRIC_SRID, always_xy=True)
        records = []
        for raw in seen.values():
            x, y = to_metric.transform(raw["lon"], raw["lat"])
            records.append(
                NamedPlaceRecord(
                    identifier=raw["identifier"],
                    class_code=raw["class_code"],
                    class_name=raw["class_name"],
                    label=raw["label"],
                    source_tag=raw["source_tag"],
                    record_date=raw["record_date"],
                    point=(float(x), float(y)),
                )
            )
        provenance = Provenance(
            source=NAMED_PLACE_SOURCE,
            url=first_url,
            retrieved_at=retrieved_at,
            license=NAMED_PLACE_LICENSE,
            redistribution=Redistribution.PUBLIC,
        )
        return NamedPlaceDownload(
            records=tuple(records), provenance=provenance, number_matched=number_matched
        )
