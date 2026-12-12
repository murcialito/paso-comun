"""Sink de los paquetes de franjas: `<salida>/<ine>/indice.json` y `<senal>/<pieza>.json`
(historia #771, ADR A de #769).

Mismo patrón que `indicio_json_sink.py`: reproyecta la pieza con `shape_to_geojson`, planifica
el cuadro de imágenes de revisión con el adapter inyectado (sin red: solo construye URL),
serializa con `dump_compact` (claves ordenadas: mismos bytes en dos ejecuciones), pasa la última
barrera `strip_package_problems` al documento serializado y el tope de bytes ANTES de escribir
nada, y escribe todo o nada con zona de preparación y vuelta atrás. Nunca bajo `site/`.
"""

import json
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

from parcel_intel.adapters.evidence_packages.json_sink import STAGING_DIRECTORY, is_under_site
from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.adapters.published_layers.geometry import shape_to_geojson
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_package import review_imagery_document
from parcel_intel.domain.package_marker import marker_point
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.review_imagery import REVIEW_IMAGERY_KEY
from parcel_intel.domain.strip_package import (
    CONFIDENCE_WORDS,
    STRIP_INDEX_FILE_NAME,
    STRIP_INDEX_SCHEMA,
    STRIP_ITEM_ID_RE,
    STRIP_PACKAGE_MAX_BYTES,
    STRIP_PACKAGE_SCHEMA,
    WITHDRAWN_STRIP_PACKAGE_SCHEMA,
    StripIndex,
    StripPackage,
    WithdrawnStripPackage,
    index_strip_package_problems,
    strip_package_problems,
)
from parcel_intel.ports.errors import StripPackageRejectedError, StripPackageWriteError
from parcel_intel.ports.evidence_package_sink import WrittenPackages
from parcel_intel.ports.review_imagery import ReviewImageryPlanner

_Line = list[tuple[float, float]]
_Polygon = list[list[tuple[float, float]]]
_INVALID_GEOMETRY: Final = "geometría de la pieza no válida"


def _provenance_document(provenance: Provenance) -> dict[str, object]:
    return {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }


def _points(value: object) -> _Line:
    assert isinstance(value, list)
    return [(float(p[0]), float(p[1])) for p in value]


def _lines_and_polygons(geometry: Mapping[str, object]) -> tuple[list[_Line], list[_Polygon]]:
    """Líneas y polígonos de un GeoJSON de `shape_to_geojson`, en `(lon, lat)`."""
    kind, coordinates = geometry["type"], geometry["coordinates"]
    assert isinstance(coordinates, list)
    if kind == "LineString":
        return [_points(coordinates)], []
    if kind == "MultiLineString":
        return [_points(line) for line in coordinates], []
    if kind == "Polygon":
        return [], [[_points(ring) for ring in coordinates]]
    return [], [[_points(ring) for ring in polygon] for polygon in coordinates]


def package_document(
    package: StripPackage, imagery: ReviewImageryPlanner | None
) -> tuple[dict[str, object], tuple[float, float] | None]:
    """El `paquete_franja@1` y el centro `(lon, lat)` de su geometría."""
    geometry = shape_to_geojson(package.geometry, "pieza")
    lines, polygons = _lines_and_polygons(geometry)
    document: dict[str, object] = {
        "esquema": STRIP_PACKAGE_SCHEMA,
        "municipio": package.municipality_code,
        "franja_id": package.franja_id,
        "senal": package.signal,
        "pieza": package.piece_id,
        "nombre": package.name,
        "tipo": package.trail_type,
        "metodo": package.method,
        "estado_revision": package.status,
        "confianza": package.confidence,
        "confianza_texto": CONFIDENCE_WORDS[package.confidence],
        "fraccion": package.fraction,
        "fraccion_afectada": package.affected_fraction,
        "evidencia": package.evidence,
        "franja_sha256": package.fingerprint,
        "procedencia": {
            "senal": [_provenance_document(p) for p in package.signal_provenance],
            "capa": _provenance_document(package.layer_provenance),
        },
        "geometria": geometry,
    }
    if imagery is not None:
        plan = imagery.plan(lines, polygons)
        if plan is not None:
            document[REVIEW_IMAGERY_KEY] = review_imagery_document(plan)
    return document, marker_point(lines, polygons, lonlat=True)


def _line_geojson(line: Sequence[tuple[float, float]]) -> dict[str, object]:
    return shape_to_geojson(MultiLineGeometry((tuple(line),), 25830), "trozo")


def withdrawn_package_document(
    package: WithdrawnStripPackage, imagery: ReviewImageryPlanner | None
) -> tuple[dict[str, object], tuple[float, float] | None]:
    """El `paquete_trozo_retirado@1` (pieza y trozo en EPSG:4326, cuadro de imágenes planificado
    sobre el trozo) y el centro `(lon, lat)` a mitad de longitud del trozo (ADR 0138 §5)."""
    geometry = shape_to_geojson(package.piece_geometry, "pieza")
    line_geometry = _line_geojson(package.line)
    lines, _ = _lines_and_polygons(line_geometry)
    document: dict[str, object] = {
        "esquema": WITHDRAWN_STRIP_PACKAGE_SCHEMA,
        "municipio": package.municipality_code,
        "franja_id": package.franja_id,
        "pieza": package.piece_id,
        "trozo": package.ordinal,
        "nombre": package.name,
        "tipo": package.trail_type,
        "motivo": package.reason,
        "motivo_texto": package.reason_text,
        "longitud_m": package.length_m,
        "km": [[a, b] for a, b in package.km],
        "senales": [
            {
                "senal": s.signal,
                "metodo": s.method,
                "confianza": s.confidence,
                "confianza_texto": CONFIDENCE_WORDS[s.confidence],
                "fraccion": s.fraction,
                "fraccion_afectada": s.affected_fraction,
                "evidencia": s.evidence,
            }
            for s in package.signals
        ],
        "estado_revision": package.status,
        "franja_sha256": package.fingerprint,
        "procedencia": {
            "senal": [_provenance_document(p) for s in package.signals for p in s.provenance],
            "capa": _provenance_document(package.layer_provenance),
            "retirada": {
                "metodo": package.withdrawal_method,
                "huella_publicacion": package.withdrawal_fingerprint,
            },
        },
        "geometria": geometry,
        "geometria_trozo": line_geometry,
    }
    if imagery is not None:
        plan = imagery.plan(lines, [])
        if plan is not None:
            document[REVIEW_IMAGERY_KEY] = review_imagery_document(plan)
    return document, marker_point(lines, [], lonlat=True)


def serialize(
    municipality_code: str,
    packages: Sequence[StripPackage | WithdrawnStripPackage],
    index: StripIndex,
    imagery: ReviewImageryPlanner | None,
) -> dict[str, str]:
    """Texto de cada fichero por nombre (`indice.json`, `<senal>/<pieza>.json`), o
    `StripPackageRejectedError` con todos los problemas (sin valores)."""
    documents: dict[str, dict[str, object]] = {}
    centres: dict[str, tuple[float, float] | None] = {}
    problems: list[str] = []
    for package in packages:
        name = f"{package.franja_id}.json"
        try:
            if isinstance(package, WithdrawnStripPackage):
                documents[name], centres[package.franja_id] = withdrawn_package_document(
                    package, imagery
                )
            else:
                documents[name], centres[package.franja_id] = package_document(package, imagery)
        except PublishedLayerError:
            problems.append(f"{name}: {_INVALID_GEOMETRY}")
    entries: list[dict[str, object]] = []
    for entry in index.entries:
        item: dict[str, object] = {
            "franja_id": entry.franja_id,
            "senal": entry.signal,
            "pieza": entry.piece_id,
            "nombre": entry.name,
            "confianza": entry.confidence,
            "fraccion_afectada": entry.affected_fraction,
            "franja_sha256": entry.fingerprint,
            "fichero": entry.file_name,
        }
        if entry.origin == "retirado":
            item["origen"] = entry.origin
            item["motivo"] = entry.reason_text
        centre = centres.get(entry.franja_id)
        if centre is not None:
            item["centro"] = [centre[0], centre[1]]
        entries.append(item)
    index_document: dict[str, object] = {
        "esquema": STRIP_INDEX_SCHEMA,
        "municipio": index.municipality_code,
        "franjas": entries,
    }
    texts: dict[str, str] = {}
    for name in sorted(documents):
        stem = name.removesuffix(".json")
        if STRIP_ITEM_ID_RE.fullmatch(stem) is None:
            problems.append(f"{name}: nombre de fichero no válido")
            continue
        texts[name] = _checked(name, documents[name], "paquete", problems)
    texts[STRIP_INDEX_FILE_NAME] = _checked(
        STRIP_INDEX_FILE_NAME, index_document, "indice", problems
    )
    # Casa el índice con los paquetes sobre lo serializado (lo que se escribirá).
    reread = {
        name: json.loads(text) for name, text in texts.items() if name != STRIP_INDEX_FILE_NAME
    }
    problems += index_strip_package_problems(json.loads(texts[STRIP_INDEX_FILE_NAME]), reread)
    if problems:
        raise StripPackageRejectedError(municipality_code, tuple(dict.fromkeys(problems)))
    return texts


def _checked(name: str, document: Mapping[str, object], kind: str, problems: list[str]) -> str:
    found = strip_package_problems(document, "paquete" if kind == "paquete" else "indice")
    problems += [f"{name}: {p}" for p in found]
    text = dump_compact(dict(document))
    size = len(text.encode("utf-8"))
    if size > STRIP_PACKAGE_MAX_BYTES:
        problems.append(
            f"{name}: pesa {size} bytes, por encima del tope de {STRIP_PACKAGE_MAX_BYTES}"
        )
    return text


class JsonStripPackageSink:
    """Implementa `StripPackageSink` sobre `output_dir` (por defecto
    `data/derived/backoffice/paquetes_franjas`). Nunca bajo `site/`."""

    def __init__(self, output_dir: Path, imagery: ReviewImageryPlanner | None = None) -> None:
        if is_under_site(output_dir):
            raise ValueError("los paquetes de franjas son internos; nunca bajo site/")
        self._output = output_dir
        self._imagery = imagery

    def write(
        self,
        municipality_code: str,
        packages: Sequence[StripPackage | WithdrawnStripPackage],
        index: StripIndex,
    ) -> WrittenPackages:
        code = municipality_code
        texts = serialize(code, packages, index, self._imagery)
        staging_root = self._output / STAGING_DIRECTORY
        staging = staging_root / code
        previous = staging_root / f"{code}.anterior"
        target = self._output / code
        try:
            for leftover in (staging, previous):
                if leftover.exists():
                    shutil.rmtree(leftover)
            staging.mkdir(parents=True)
            for name in sorted(texts):
                path = staging / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(texts[name].encode("utf-8"))
            if target.exists():
                os.replace(target, previous)
            os.replace(staging, target)
            if previous.exists():
                shutil.rmtree(previous)
        except OSError as error:
            if previous.exists() and not target.exists():
                os.replace(previous, target)
            raise StripPackageWriteError(code, type(error).__name__) from error
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)
        return WrittenPackages(
            directory=code,
            files=len(texts),
            size_bytes=sum(len(text.encode("utf-8")) for text in texts.values()),
        )
