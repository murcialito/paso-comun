"""Adapter del Callejero de la Comunidad de Madrid (historia #624, ADR 0114).

Feed de servicio → feed del dataset → `Callejero_CM.zip`, los tres por la caché cruda común
(`CachedRawFetcher`: inmutable, sha256 y fecha). Con la caché en modo sin red, una entrada que
falta se informa con `StreetDirectorySourceUnavailableError` diciendo qué recurso y su URL.
"""

import hashlib
import re
from collections.abc import Callable, Sequence

from parcel_intel.adapters.callejero_madrid.client import SERVICE_FEED_URL
from parcel_intel.adapters.callejero_madrid.feeds import (
    check_atom_feed,
    parse_dataset_feed,
    parse_service_entry,
)
from parcel_intel.adapters.callejero_madrid.shapefile import (
    check_callejero_zip,
    read_callejero_zip,
)
from parcel_intel.adapters.raw_cache import CachedRawFetcher, RawCacheMissError, RawResponse
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.street_directory import (
    STREET_DIRECTORY_SOURCE,
    STREET_DIRECTORY_SRID,
    StreetDirectoryRoad,
    StreetDirectorySnapshot,
)
from parcel_intel.ports.errors import StreetDirectorySourceUnavailableError

_INE_RE = re.compile(r"^\d{5}$")


class CallejeroMadridAdapter:
    """Implementa `StreetDirectoryPort`. La procedencia se marca `INTERNAL_ONLY`
    **explícitamente**: la licencia (CC BY 4.0) permitiría publicar, pero la decisión de #584
    es una capa interna; publicarla exige otra historia con su ADR."""

    def __init__(self, fetcher: CachedRawFetcher) -> None:
        self._fetcher = fetcher

    def _fetch(self, resource: str, url: str, check: Callable[[bytes], None]) -> RawResponse:
        try:
            return self._fetcher.fetch(url, {}, validate=check)
        except RawCacheMissError as error:
            raise StreetDirectorySourceUnavailableError(resource, url) from error

    def get_street_roads(self, ine_codes: Sequence[str]) -> StreetDirectorySnapshot:
        for code in ine_codes:
            if not _INE_RE.match(code):
                raise ValueError("el código INE debe tener 5 dígitos")
        service = self._fetch("feed de servicio", SERVICE_FEED_URL, check_atom_feed)
        dataset_url = parse_service_entry(service.content)
        dataset = self._fetch("feed del dataset", dataset_url, check_atom_feed)
        zip_url, updated, rights = parse_dataset_feed(dataset.content)
        archive = self._fetch("ZIP", zip_url, check_callejero_zip)
        raw = read_callejero_zip(archive.content, ine_codes)
        roads = tuple(
            StreetDirectoryRoad(
                cdvial=street.cdvial,
                type_code=street.type_code,
                name=street.name,
                ine_code=street.ine_code,
                geometry=MultiLineGeometry(lines=street.parts, srid=STREET_DIRECTORY_SRID),
            )
            for street in raw.streets
        )
        provenance = Provenance(
            source=STREET_DIRECTORY_SOURCE,
            url=archive.url,
            retrieved_at=archive.retrieved_at,
            license=rights,
            redistribution=Redistribution.INTERNAL_ONLY,
        )
        return StreetDirectorySnapshot(
            roads=roads,
            provenance=provenance,
            source_sha256=hashlib.sha256(archive.content).hexdigest(),
            data_date=updated,
            deleted_records=raw.deleted_records,
            omitted_by_ine=raw.omitted_by_ine,
        )
