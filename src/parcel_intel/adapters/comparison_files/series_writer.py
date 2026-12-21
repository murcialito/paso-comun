"""Escritor del manifiesto interno v3 (serie completa de vuelos) de un municipio
(historia #860, ADR 0152).

`<directorio>/<ine>.json`: JSON con claves ordenadas y UTF-8, sin fecha de generación (la de
cada imagen es la del sidecar de la caché), escrito de forma atómica y con el mismo tope de
tamaño que el v2. Solo lleva el INE, ids opacos de tramo y datos de vuelo."""

import json
from pathlib import Path

from parcel_intel.adapters.comparison_files.manifest_writer import (
    MAX_MANIFEST_BYTES,
    ManifestTooLargeError,
)
from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain.comparison_image import DeclaredGap
from parcel_intel.domain.comparison_series import (
    ExcludedFlight,
    SeriesFlight,
    SeriesManifest,
    SeriesWindow,
)


def _flight(flight: SeriesFlight) -> dict[str, object]:
    entry: dict[str, object] = {
        "vuelo": flight.vintage,
        "periodo": flight.period,
        "resolucion_m": flight.resolution_m,
        "atribucion": flight.attribution,
    }
    image = flight.image
    if image is None:
        entry.update(estado="sin_cobertura", imagen=None)
        return entry
    provenance = image.provenance
    entry.update(
        estado="imagen",
        imagen={
            "sha256": image.sha256,
            "bytes": image.byte_size,
            "procedencia": {
                "fuente": provenance.source,
                "url": provenance.url,
                "fecha_descarga": provenance.retrieved_at.isoformat(),
                "licencia": provenance.license,
                "redistribucion": provenance.redistribution.value,
            },
        },
    )
    return entry


def _window(window: SeriesWindow) -> dict[str, object]:
    box = window.window
    return {
        "bbox": [box.min_x, box.min_y, box.max_x, box.max_y],
        "srid": box.srid,
        "ancho_px": box.width_px,
        "alto_px": box.height_px,
        "trazo_px": [[[x, y] for x, y in part] for part in window.stretch_px],
        "vuelos": [_flight(flight) for flight in window.flights],
    }


def _excluded(flight: ExcludedFlight) -> dict[str, object]:
    return {
        "vuelo": flight.vintage,
        "motivo": flight.reason,
        "ventanas_probadas": flight.windows_probed,
    }


def _gap(gap: DeclaredGap) -> dict[str, object]:
    return {"desde": gap.from_year, "hasta": gap.to_year, "motivo": gap.reason}


def series_text(manifest: SeriesManifest) -> str:
    document = {
        "municipio": manifest.municipality_code,
        "politica": {"id": manifest.policy.identifier, "version": manifest.policy.version},
        "serie": {
            "vuelos": list(manifest.series.flights),
            "excluidos": [_excluded(flight) for flight in manifest.series.excluded],
        },
        "huecos": [_gap(gap) for gap in manifest.gaps],
        "tramos": [
            {
                "id": stretch.stretch_id,
                "estado": stretch.status,
                "ventanas": [_window(window) for window in stretch.windows],
            }
            for stretch in manifest.stretches
        ],
    }
    return json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


class JsonComparisonSeriesWriter:
    """Implementa `ComparisonSeriesSink`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, manifest: SeriesManifest) -> None:
        text = series_text(manifest)
        size = len(text.encode("utf-8"))
        if size > MAX_MANIFEST_BYTES:
            raise ManifestTooLargeError(size)
        write_atomic(self._directory, f"{manifest.municipality_code}.json", text)
