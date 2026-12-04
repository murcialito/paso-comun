"""Lector del fichero interno de estrechamiento de vías pecuarias (historia #534, ADR de #534).

Lee `<directorio>/<ine>.geojson` (#243) con `parse_width_file` y lo devuelve como
`StripSignalFile` de la señal `estrechamiento_via_pecuaria`. Antes de validar busca en el
texto entero una referencia catastral o un localizador de parcela. **No lee** las anchuras
en metros (están mal escaladas: ver #535), el número de parcelas ni la geometría. Sin
fichero: `StripSignalUnavailableError`; no válido, otro municipio u otro método:
`StripSignalFileError` (mensaje fijo, sin valores). Sin red.
"""

import re
from pathlib import Path

from pydantic import ValidationError

from parcel_intel.adapters.width_signal_files.models import (
    PieceModel,
    ProvenanceModel,
    parse_width_file,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import confidence_level
from parcel_intel.domain.strip_parcel_sources import PieceSignal, SignalOutcome, StripSignalFile
from parcel_intel.domain.width_signal import WIDTH_METHOD
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")


def _provenance(model: ProvenanceModel) -> Provenance:
    return Provenance(
        source=model.fuente,
        url=model.url,
        retrieved_at=model.fecha_descarga,
        license=model.licencia,
        redistribution=Redistribution(model.redistribucion),
    )


def _piece_signal(feature: PieceModel) -> PieceSignal:
    """Tabla del diseño de #534: `sin_parcela_camino` cuenta como `sin_indicio` sin
    fracción; la banda sale de la confianza numérica con `confidence_level`."""
    properties = feature.properties
    if properties.resultado == "indicio":
        if properties.confianza is None or properties.ratio is None:
            raise ValueError("indicio sin confianza o sin ratio")
        return PieceSignal(
            piece_id=feature.id,
            trail_code=properties.codigo_via,
            name=properties.nombre,
            outcome="indicio",
            confidence=confidence_level(properties.confianza),
            fraction=properties.ratio,
        )
    outcome: SignalOutcome
    fraction: float | None = None
    if properties.resultado == "sin_indicio":
        outcome = "sin_indicio"
        # Una parcela de camino más ancha que la franja da un cociente > 1: sigue siendo
        # «sin indicio»; la fracción se acota a [0, 1].
        fraction = None if properties.ratio is None else min(properties.ratio, 1.0)
    elif properties.resultado == "sin_parcela_camino":
        outcome = "sin_indicio"
    else:
        outcome = "sin_datos"
    return PieceSignal(
        piece_id=feature.id,
        trail_code=properties.codigo_via,
        name=properties.nombre,
        outcome=outcome,
        confidence=None,
        fraction=fraction,
    )


class GeoJsonWidthSignalReader:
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
            text = path.read_text(encoding="utf-8")
            if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
                raise StripSignalFileError
            model = parse_width_file(text)
            properties = model.properties
            if properties.municipio != municipality_code or properties.metodo != WIDTH_METHOD:
                raise StripSignalFileError
            pieces = tuple(
                sorted((_piece_signal(f) for f in model.features), key=lambda p: p.piece_id)
            )
            return StripSignalFile(
                signal="estrechamiento_via_pecuaria",
                municipality_code=municipality_code,
                method=properties.metodo,
                lists_all_pieces=True,
                pieces=pieces,
                provenance=tuple(_provenance(p) for p in properties.procedencia_catastro),
            )
        except StripSignalFileError:
            raise
        except (OSError, UnicodeDecodeError, ValueError, ValidationError) as error:
            raise StripSignalFileError from error
