"""Lector del fichero interno de ocupación de la franja (historia #467, ADR 0071).

Lee `<directorio>/<ine>.geojson` con `parse_occupation_file` y devuelve solo resultado
(siempre `indicio`: el fichero solo lleva indicios), confianza, fracción agrícola y
procedencia de SIGPAC. **Nunca lee `usos`**, ni la geometría, ni `version` o `sha256` de la
procedencia. Sin fichero: `StripSignalUnavailableError`; no válido, otro municipio o método:
`StripSignalFileError`. Sin red.
"""

import re
from pathlib import Path

from pydantic import ValidationError

from parcel_intel.adapters.strip_occupation_files.models import (
    SigpacProvenanceModel,
    parse_occupation_file,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.strip_occupation import OCCUPATION_METHOD
from parcel_intel.domain.strip_parcel_sources import PieceSignal, StripSignalFile
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


def _provenance(model: SigpacProvenanceModel) -> Provenance:
    return Provenance(
        source=model.fuente,
        url=model.url,
        retrieved_at=model.fecha_descarga,
        license=model.licencia,
        redistribution=Redistribution(model.redistribucion),
    )


class GeoJsonStripOccupationReader:
    """Implementa `StripSignalSource` sobre `<directory>/<ine>.geojson`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> StripSignalFile:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.geojson"
        if not path.is_file():
            raise StripSignalUnavailableError
        try:
            model = parse_occupation_file(path.read_text(encoding="utf-8"))
            properties = model.properties
            if properties.municipio != municipality_code or properties.metodo != OCCUPATION_METHOD:
                raise StripSignalFileError
            pieces = tuple(
                sorted(
                    (
                        PieceSignal(
                            piece_id=feature.id,
                            trail_code=feature.properties.codigo_via,
                            name=feature.properties.nombre,
                            outcome="indicio",
                            confidence=feature.properties.confianza,
                            fraction=feature.properties.fraccion_agricola,
                        )
                        for feature in model.features
                    ),
                    key=lambda piece: piece.piece_id,
                )
            )
            return StripSignalFile(
                signal="ocupacion_franja_sigpac",
                municipality_code=municipality_code,
                method=properties.metodo,
                lists_all_pieces=False,
                pieces=pieces,
                provenance=(_provenance(properties.procedencia_sigpac),),
            )
        except StripSignalFileError:
            raise
        except (OSError, UnicodeDecodeError, ValueError, ValidationError) as error:
            raise StripSignalFileError from error
