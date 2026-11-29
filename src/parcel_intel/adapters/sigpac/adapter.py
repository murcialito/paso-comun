"""Adapter de recintos SIGPAC de la Comunidad de Madrid (historia #239, ADR 0069).

Feed de servicio → feed del municipio → ZIP, los tres por la caché cruda común
(`CachedRawFetcher`: inmutable, sha256 y fecha). Con la caché en modo sin red, una entrada
que falta se informa con `SigpacSourceUnavailableError` diciendo qué recurso y su URL.
"""

import hashlib
import re
from collections.abc import Callable

from parcel_intel.adapters.raw_cache import CachedRawFetcher, RawCacheMissError, RawResponse
from parcel_intel.adapters.sigpac.client import SERVICE_FEED_URL
from parcel_intel.adapters.sigpac.feeds import (
    check_atom_feed,
    parse_dataset_feed,
    parse_service_entry,
)
from parcel_intel.adapters.sigpac.geometry import build_enclosure_geometry
from parcel_intel.adapters.sigpac.shapefile import check_recinto_zip, read_recinto_zip
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sigpac_enclosure import (
    SIGPAC_LICENSE,
    SIGPAC_SOURCE,
    SIGPAC_SRID,
    MunicipalSigpacEnclosures,
    SigpacDiscard,
    SigpacDiscardReason,
    SigpacEnclosure,
)
from parcel_intel.ports.errors import SigpacSourceUnavailableError

_INE_RE = re.compile(r"^\d{5}$")


class SigpacEnclosureAdapter:
    """Implementa `SigpacEnclosurePort`. La procedencia se marca `INTERNAL_ONLY`
    **explícitamente** (aunque sea el valor por defecto) para que nadie la cambie sin verlo:
    la licencia es `asumido` y la capa no se publica (#200, #216)."""

    def __init__(self, fetcher: CachedRawFetcher) -> None:
        self._fetcher = fetcher

    def _fetch(
        self, ine_code: str, resource: str, url: str, check: Callable[[bytes], None]
    ) -> RawResponse:
        try:
            return self._fetcher.fetch(url, {}, validate=check)
        except RawCacheMissError as error:
            raise SigpacSourceUnavailableError(ine_code, resource, url) from error

    def get_municipal_enclosures(self, ine_code: str) -> MunicipalSigpacEnclosures:
        if not _INE_RE.match(ine_code):
            raise ValueError("el código INE debe tener 5 dígitos")
        service = self._fetch(ine_code, "feed de servicio", SERVICE_FEED_URL, check_atom_feed)
        dataset_feed_url, name = parse_service_entry(service.content, ine_code)
        dataset = self._fetch(ine_code, "feed del municipio", dataset_feed_url, check_atom_feed)
        zip_url, updated = parse_dataset_feed(dataset.content, ine_code)

        def check_zip(content: bytes) -> None:
            check_recinto_zip(content, ine_code)

        archive = self._fetch(ine_code, "ZIP", zip_url, check_zip)
        records = read_recinto_zip(archive.content, ine_code)

        enclosures: list[SigpacEnclosure] = []
        discarded: list[SigpacDiscard] = []
        for record in records:
            if record.deleted:
                discarded.append(
                    SigpacDiscard(record.record_number, SigpacDiscardReason.DELETED_RECORD)
                )
                continue
            if not record.rings:
                discarded.append(
                    SigpacDiscard(record.record_number, SigpacDiscardReason.NULL_SHAPE)
                )
                continue
            geometry = build_enclosure_geometry(record.rings)
            if not geometry.parts:
                discarded.append(
                    SigpacDiscard(record.record_number, SigpacDiscardReason.UNREPAIRABLE)
                )
                continue
            enclosures.append(
                SigpacEnclosure(
                    record_number=record.record_number,
                    use_code=record.use_code,
                    parts=geometry.parts,
                    srid=SIGPAC_SRID,
                    repaired=geometry.repaired,
                )
            )

        provenance = Provenance(
            source=SIGPAC_SOURCE,
            url=archive.url,
            retrieved_at=archive.retrieved_at,
            license=SIGPAC_LICENSE,
            redistribution=Redistribution.INTERNAL_ONLY,
        )
        return MunicipalSigpacEnclosures(
            ine_code=ine_code,
            name=name,
            enclosures=tuple(enclosures),
            discarded=tuple(discarded),
            provenance=provenance,
            source_sha256=hashlib.sha256(archive.content).hexdigest(),
            data_date=updated,
        )
