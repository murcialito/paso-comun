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
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.parcel_strip import PARCEL_STRIP_METHOD
from parcel_intel.domain.parcel_strip_calibration import CalibrationFile, CalibrationPiece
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


def _ring(coordinates: object) -> tuple[tuple[float, float], ...]:
    if not isinstance(coordinates, list) or len(coordinates) < 3:
        raise ValueError("anillo no válido")
    ring: list[tuple[float, float]] = []
    for position in coordinates:
        if not isinstance(position, list) or len(position) < 2:
            raise ValueError("posición no válida")
        ring.append((float(position[0]), float(position[1])))
    return tuple(ring)


def _piece_geometry(geometry: dict[str, object]) -> Geometry:
    """Pieza de la IDEM (Polygon o MultiPolygon, EPSG:25830): solo anillos exteriores."""
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    if kind == "Polygon" and isinstance(coordinates, list) and coordinates:
        return Geometry(rings=(_ring(coordinates[0]),), srid=25830)
    if kind == "MultiPolygon" and isinstance(coordinates, list) and coordinates:
        return Geometry(
            rings=tuple(_ring(polygon[0]) for polygon in coordinates if polygon), srid=25830
        )
    raise ValueError("geometría de pieza no válida")


class GeoJsonParcelStripCalibrationReader:
    """Implementa `ParcelStripCalibrationSource` sobre `<directory>/<ine>.geojson` (#444)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self, municipality_code: str) -> CalibrationFile:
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
                        CalibrationPiece(
                            piece_id=f.id,
                            outcome=f.properties.resultado,
                            confidence=f.properties.confianza,
                            road_fraction=f.properties.fraccion_camino,
                            non_road_fraction=f.properties.fraccion_no_camino,
                            other_fraction=f.properties.fraccion_parcela_otra,
                            unparcelled_fraction=f.properties.fraccion_sin_parcela,
                            core_fraction=f.properties.fraccion_nucleo_no_camino,
                            geometry=_piece_geometry(f.geometry),
                        )
                        for f in model.features
                    ),
                    key=lambda piece: piece.piece_id,
                )
            )
            ids = [p.piece_id for p in pieces]
            if len(set(ids)) != len(ids):
                raise StripSignalFileError
            return CalibrationFile(
                municipality_code=municipality_code,
                method=properties.metodo,
                indicio_threshold=properties.umbrales.indicio,
                pieces=pieces,
            )
        except StripSignalFileError:
            raise
        except (OSError, UnicodeDecodeError, ValueError, ValidationError, TypeError) as error:
            raise StripSignalFileError from error
