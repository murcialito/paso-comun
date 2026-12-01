"""Lector del fichero interno «parcela en la franja» (historia #467, ADR 0087).

Lee `<directorio>/<ine>.geojson` con `parse_parcel_strip_file` y devuelve solo lo que
necesita la lectura por tramo: resultado, confianza, fracción de núcleo y procedencia de
Catastro. Ignora la geometría. Sin fichero: `StripSignalUnavailableError`; JSON o esquema no
válidos, otro municipio, otro método o ids repetidos: `StripSignalFileError`. Sin red.
"""

import re
from pathlib import Path

from pydantic import ValidationError

from parcel_intel.adapters.parcel_strip_files.models import (
    CadastralProvenanceModel,
    parse_parcel_strip_file,
)
from parcel_intel.domain.parcel_strip import PARCEL_STRIP_METHOD
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.strip_parcel_sources import PieceSignal, StripSignalFile
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


def _provenance(model: CadastralProvenanceModel) -> Provenance:
    return Provenance(
        source=model.fuente,
        url=model.url,
        retrieved_at=model.fecha_descarga,
        license=model.licencia,
        redistribution=Redistribution(model.redistribucion),
    )


class GeoJsonParcelStripReader:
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
            model = parse_parcel_strip_file(path.read_text(encoding="utf-8"))
            properties = model.properties
            if (
                properties.municipio != municipality_code
                or properties.metodo != PARCEL_STRIP_METHOD
            ):
                raise StripSignalFileError
            pieces = tuple(
                sorted(
                    (
                        PieceSignal(
                            piece_id=feature.id,
                            trail_code=feature.properties.codigo_via,
                            name=feature.properties.nombre,
                            outcome=feature.properties.resultado,
                            confidence=feature.properties.confianza,
                            fraction=feature.properties.fraccion_nucleo_no_camino,
                        )
                        for feature in model.features
                    ),
                    key=lambda piece: piece.piece_id,
                )
            )
            return StripSignalFile(
                signal="parcela_en_franja",
                municipality_code=municipality_code,
                method=properties.metodo,
                lists_all_pieces=True,
                pieces=pieces,
                provenance=tuple(_provenance(p) for p in properties.procedencia_catastro),
            )
        except StripSignalFileError:
            raise
        except (OSError, UnicodeDecodeError, ValueError, ValidationError) as error:
            # ValueError cubre json.JSONDecodeError y los contratos del dominio.
            raise StripSignalFileError from error
