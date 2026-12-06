from collections.abc import Callable
from datetime import UTC, date
from datetime import datetime as _datetime
from urllib.parse import urlencode

from parcel_intel.adapters.idem.client import WFS_URL, HttpGetter, default_http_getter
from parcel_intel.adapters.idem.planning_parsing import (
    RawPlanningPolygon,
    parse_number_matched,
    parse_wfs_planning_polygons,
)
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.planning_polygon import (
    PLANNING_LICENSE,
    PlanningPolygon,
    classify_planning,
    redistribution_for_license,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.ports.errors import IncompleteWfsResponseError

LAYER_NAME = "VPLA_V_CLASIFICACION"
"""Capa base elegida en #388 (REGISTRY.md): la única que devuelve Colmenar de Oreja y la que
trae instrumento y fechas en los 7 municipios."""

_SRID = 25830


class PlanningDataError(ValueError):
    """La respuesta de IDEM no es coherente con lo pedido (municipio distinto, id repetido)."""


def _today() -> date:
    return _datetime.now(tz=UTC).date()


def _parse_and_check(body: bytes, url: str) -> list[RawPlanningPolygon]:
    raw_polygons = parse_wfs_planning_polygons(body)
    matched = parse_number_matched(body)
    if matched is not None and matched != len(raw_polygons):
        raise IncompleteWfsResponseError(url, matched, len(raw_polygons))
    return raw_polygons


class PlanningPolygonAdapter:
    """Implementa `PlanningPolygonPort` contra el WFS `UsoDelSuelo` de IDEM, con
    `CQL_FILTER=CD_MUNICIPIO='<3 dígitos>'` (todo el municipio, sin bbox).

    Con un `CachedRawFetcher` la respuesta cruda se cachea de forma inmutable. Una respuesta
    truncada lanza `IncompleteWfsResponseError` y no entra en la caché. `license_text` es la
    licencia leída (REGISTRY.md): solo `CC BY 4.0 Comunidad de Madrid` deja la capa
    publicable; con otra, queda `solo_uso_interno`."""

    def __init__(
        self,
        http_get: HttpGetter = default_http_getter,
        fetcher: CachedRawFetcher | None = None,
        today: Callable[[], date] = _today,
        license_text: str = PLANNING_LICENSE,
    ) -> None:
        self._http_get = http_get
        self._fetcher = fetcher
        self._today = today
        self._license = license_text

    def get_municipality_planning_polygons(self, municipality_code: str) -> list[PlanningPolygon]:
        local_code = municipality_code[2:]
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typenames": f"UsoDelSuelo:{LAYER_NAME}",
            "CQL_FILTER": f"CD_MUNICIPIO='{local_code}'",
        }
        if self._fetcher is not None:
            canonical_url = f"{WFS_URL}?{urlencode(sorted(params.items()))}"

            def validate(content: bytes) -> None:
                _parse_and_check(content, canonical_url)

            response = self._fetcher.fetch(WFS_URL, params, validate=validate)
            body, url, retrieved_at = response.content, response.url, response.retrieved_at
        else:
            body = self._http_get(WFS_URL, params)
            url = f"{WFS_URL}?{urlencode(sorted(params.items()))}"
            retrieved_at = self._today()
        raw_polygons = _parse_and_check(body, url)

        provenance = Provenance(
            source="idem",
            url=url,
            retrieved_at=retrieved_at,
            license=self._license,
            redistribution=redistribution_for_license(self._license),
        )
        seen: set[str] = set()
        polygons: list[PlanningPolygon] = []
        for raw in raw_polygons:
            if raw["municipality_code"] != local_code:
                raise PlanningDataError(
                    f"IDEM devolvió un polígono de otro municipio al pedir {municipality_code}"
                )
            if not raw["record_id"] or raw["record_id"] in seen:
                raise PlanningDataError(
                    f"identificador de polígono ausente o repetido en {municipality_code}"
                )
            seen.add(raw["record_id"])
            if not raw["parts"]:
                raise PlanningDataError(f"polígono sin geometría en {municipality_code}")
            polygons.append(
                PlanningPolygon(
                    record_id=raw["record_id"],
                    category=classify_planning(
                        raw["general_classification"], raw["detailed_classification"]
                    ),
                    general_classification=raw["general_classification"],
                    detailed_classification=raw["detailed_classification"],
                    instrument=raw["instrument"],
                    approval_date=raw["approval_date"],
                    bocm_date=raw["bocm_date"],
                    parts=tuple(PolygonPart(ext, holes) for ext, holes in raw["parts"]),
                    srid=_SRID,
                    provenance=provenance,
                )
            )
        return polygons
