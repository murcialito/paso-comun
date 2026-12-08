"""Huellas de candidatos desde el fichero interno (historia #708, ADR 0127): el modo por
defecto de los importadores, idéntico al de antes."""

from parcel_intel.adapters.cut_candidate_files.geojson_reader import GeoJsonCutCandidateReader
from parcel_intel.domain.candidate_review import (
    CandidateFingerprints,
    InvalidCandidateReviewError,
    fingerprints_of,
)
from parcel_intel.ports.errors import CandidateFingerprintFileError, CutCandidateFileError


class InternalCandidateFingerprints:
    """Implementa `CandidateFingerprintSource` sobre `GeoJsonCutCandidateReader`."""

    def __init__(self, reader: GeoJsonCutCandidateReader) -> None:
        self._reader = reader

    def fingerprints(self, municipality_code: str) -> CandidateFingerprints | None:
        try:
            report = self._reader.get_report(municipality_code)
        except CutCandidateFileError as error:
            raise CandidateFingerprintFileError(error.path, error.detail) from error
        if report is None:
            return None
        try:
            return fingerprints_of(report)
        except InvalidCandidateReviewError as error:
            raise CandidateFingerprintFileError(
                f"{municipality_code}.geojson", "candidatos: id o huella no válidos"
            ) from error
