"""Sink de los paquetes de evidencia: `<salida>/<ine>/<candidate_id>.json` e `indice.json`
(historia #393, ADR 0080).

Serializa `paquete@2` e `indice_paquetes@1` reproyectando a EPSG:4326 (`shape_to_geojson`,
`[lon, lat]` a 6 decimales) y con `dump_compact` (claves ordenadas, separadores compactos, `\\n`
final): dos ejecuciones sobre las mismas entradas dan los mismos bytes. Reutiliza los
serializadores de lo publicado (`convergence_document`, `images_document`,
`measurement_document`, `disappearance_document`).

Última barrera antes de escribir nada: `package_document_problems` sobre cada documento y el tope
`PACKAGE_MAX_BYTES`. Escritura todo o nada: todo se escribe en `<salida>/.preparacion/<ine>/` y
solo si todo se escribió se sustituye el directorio del municipio entero; si algo falla, el
anterior queda intacto byte a byte. Nunca bajo `site/`: el constructor se niega.
"""

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.adapters.published_layers.candidate_sink import (
    disappearance_document,
    images_document,
    measurement_document,
)
from parcel_intel.adapters.published_layers.convergence import convergence_document
from parcel_intel.adapters.published_layers.geojson_sink import dump_compact
from parcel_intel.adapters.published_layers.geometry import shape_to_geojson
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.evidence_package import (
    CATASTRO_NOTICE,
    CATASTRO_WMS_CITATION,
    EVIDENCE_INDEX_SCHEMA,
    EVIDENCE_PACKAGE_SCHEMA,
    INDEX_ORDER_TEXT,
    PACKAGE_MAX_BYTES,
    PACKAGE_NOTICE,
    EvidenceIndexEntry,
    EvidencePackage,
    MunicipalEvidencePackages,
    NoData,
    PackageLayer,
    PackageProvenance,
    PackageStripParcels,
    package_document_problems,
)
from parcel_intel.domain.geometry import TrailShape
from parcel_intel.domain.package_marker import MARKER_DECIMALS, marker_point
from parcel_intel.domain.review_note_proposal import (
    NOTE_PROPOSAL_KEY,
    NOTE_PROPOSAL_METHOD,
    NoteProposal,
)
from parcel_intel.domain.strip_parcel_sources import SourceReading
from parcel_intel.ports.errors import EvidencePackageRejectedError, EvidencePackageWriteError
from parcel_intel.ports.evidence_package_sink import WrittenPackages

INDEX_FILENAME = "indice.json"
STAGING_DIRECTORY = ".preparacion"
SITE_DIRECTORY = Path("site")


def is_under_site(path: Path) -> bool:
    """¿Es `path` (resuelta) `site/` o algo dentro? Defensa de CA6 y CA13."""
    site = SITE_DIRECTORY.resolve()
    resolved = path.resolve()
    return resolved == site or site in resolved.parents


def _method(package: EvidencePackage | MunicipalEvidencePackages) -> str:
    return f"{package.method.identifier}@{package.method.version}"


def _no_data(block: NoData) -> dict[str, object]:
    return {"estado": "sin_datos", "motivo": block.reason}


def _provenance(item: PackageProvenance) -> dict[str, object]:
    provenance = item.provenance
    document: dict[str, object] = {
        "fuente": provenance.source,
        "url": provenance.url,
        "fecha_descarga": provenance.retrieved_at.isoformat(),
        "licencia": provenance.license,
        "redistribucion": provenance.redistribution.value,
    }
    if item.citation is not None:
        document["cita"] = item.citation
        document["aviso"] = CATASTRO_NOTICE
    return document


def _measure(measurement: Measurement) -> dict[str, object]:
    return {"nombre": measurement.name, "valor": measurement.value, "unidad": measurement.unit}


def _geometry(shape: TrailShape, label: str) -> dict[str, object]:
    return shape_to_geojson(shape, label)


def _layer(block: PackageLayer | NoData, label: str) -> dict[str, object]:
    if isinstance(block, NoData):
        return _no_data(block)
    elements: list[dict[str, object]] = []
    for position, element in enumerate(block.elements):
        document: dict[str, object] = {
            "geometria": _geometry(element.shape, f"{label}[{position}]"),
            "papel": element.role,
            "nombre": element.name,
            "tipo": element.trail_type,
        }
        width = element.legal_width
        if isinstance(width, NoData):
            document["anchura_legal"] = _no_data(width)
        elif width is not None:
            document["anchura_legal"] = {
                "estado": "con_datos",
                "resultado": width.outcome,
                "texto": width.text,
                "motivo": width.reason,
            }
        elements.append(document)
    return {
        "estado": "con_datos",
        "procedencia": _provenance(block.provenance),
        "elementos": elements,
    }


_FRACTION_DECIMALS = 4


def _reading(reading: SourceReading, fraction_key: str) -> dict[str, object]:
    fraction = None if reading.fraction is None else round(reading.fraction, _FRACTION_DECIMALS)
    return {
        "valor": reading.value,
        "confianza": reading.confidence,
        fraction_key: fraction,
        "motivo": reading.reason,
    }


def _strip_parcels(block: PackageStripParcels) -> dict[str, object]:
    return {
        "estado": "con_datos",
        "titulo": block.title,
        "coincidencia": "convergente" if block.convergent else "no_convergente",
        "piezas": [
            {
                "via": piece.name,
                "codigo_via": piece.trail_code,
                "coincidencia": piece.coincidence,
                "catastro": _reading(piece.catastro, "fraccion_nucleo"),
                "sigpac": _reading(piece.sigpac, "fraccion_agricola"),
            }
            for piece in block.pieces
        ],
        "metodo": block.method,
        "metodo_catastro": block.catastro_method,
        "metodo_sigpac": block.sigpac_method,
        "procedencia_catastro": [_provenance(p) for p in block.catastro_provenance],
        "procedencia_sigpac": [_provenance(p) for p in block.sigpac_provenance],
        "aviso": block.notice,
    }


def _with_data(block: Mapping[str, object]) -> dict[str, object]:
    return {"estado": "con_datos", **block}


def package_document(package: EvidencePackage) -> dict[str, object]:
    """El documento `paquete@2` de un candidato (claves de la lista blanca)."""
    label = f"paquete {package.candidate_id}"
    discrepancies: dict[str, object]
    if isinstance(package.discrepancies, NoData):
        discrepancies = _no_data(package.discrepancies)
    else:
        discrepancies = {
            "estado": "con_datos",
            "registros": [
                {
                    "tipo": item.kind,
                    "descripcion": item.description,
                    "confianza": item.confidence,
                    "evidencia": [_measure(m) for m in item.evidence],
                    "contraparte": {
                        "fuente": item.counterpart_label,
                        "fecha_dato": (
                            item.counterpart_date.isoformat()
                            if item.counterpart_date is not None
                            else None
                        ),
                    },
                    "zona": (
                        _geometry(item.zone, f"{label}: zona {position}")
                        if item.zone is not None
                        else None
                    ),
                    "zona_omitida": item.zone_omitted,
                }
                for position, item in enumerate(package.discrepancies)
            ],
        }
    priority: dict[str, object]
    if isinstance(package.priority, NoData):
        priority = _no_data(package.priority)
    else:
        priority = {
            "estado": "con_datos",
            "resultado": package.priority.outcome,
            "puntuacion": package.priority.score,
            "pesos": [
                {"clave": w.key, "peso": w.weight, "veces": w.count}
                for w in package.priority.weights
            ],
            "descripcion": package.priority.description,
        }
    connections: dict[str, object]
    if isinstance(package.connections, NoData):
        connections = _no_data(package.connections)
    else:
        connections = {
            "estado": "con_datos",
            "elementos": [
                {"tipo": c.kind, "descripcion": c.description} for c in package.connections
            ],
        }
    document: dict[str, object] = {
        "esquema": EVIDENCE_PACKAGE_SCHEMA,
        "aviso": PACKAGE_NOTICE,
        "municipio": package.municipality_code,
        "candidate_id": package.candidate_id,
        "candidate_sha256": package.candidate_sha256,
        "metodo": _method(package),
        "tramo": {
            "geometria": _geometry(package.stretch, f"{label}: tramo"),
            "fuente": package.subject_label,
            "fecha_dato": (
                package.subject_date.isoformat() if package.subject_date is not None else None
            ),
            "procedencia": _provenance(package.subject_provenance),
        },
        "condiciones": list(package.conditions),
        "confianza": package.confidence,
        "evidencia": [_measure(m) for m in package.evidence],
        "senales": [
            {
                "senal": s.identifier,
                "version": s.version,
                "apoya": s.target,
                "fraccion_apoyo": s.support_fraction,
                "fraccion_sin_dato": s.no_data_fraction,
                "procedencia": [_provenance(p) for p in s.provenance],
            }
            for s in package.signals
        ],
        "discrepancias": discrepancies,
        "capas": {
            key: _layer(block, f"{label}: capa {key}") for key, block in package.layers.items()
        },
        "parcelas_camino": {
            "wms": [
                {
                    "fecha": link.on_date.isoformat() if link.on_date is not None else None,
                    "url": link.url,
                }
                for link in package.catastro_wms
            ],
            "cita": CATASTRO_WMS_CITATION,
            "aviso": CATASTRO_NOTICE,
            "historia": _no_data(package.road_parcel_history),
        },
        "imagenes": (
            _no_data(package.images)
            if isinstance(package.images, NoData)
            else {"estado": "con_datos", "ventanas": images_document(package.images)}
        ),
        "medicion": (
            _no_data(package.measurement)
            if isinstance(package.measurement, NoData)
            else _with_data(measurement_document(package.measurement))
        ),
        "convergencia": (
            _no_data(package.convergence)
            if isinstance(package.convergence, NoData)
            else _with_data(convergence_document(package.convergence))
        ),
        "parcelas_franja": (
            _no_data(package.strip_parcels)
            if isinstance(package.strip_parcels, NoData)
            else _strip_parcels(package.strip_parcels)
        ),
        "prioridad": priority,
        "desaparicion": (
            _no_data(package.disappearance)
            if isinstance(package.disappearance, NoData)
            else _with_data(disappearance_document(package.disappearance))
        ),
        "conexiones": connections,
        "hojas_renovacion": _no_data(package.renovation_sheets),
    }
    # #840, ADR 0158: clave opcional, solo si el paquete trae texto propuesto.
    if package.note_proposal is not None:
        document[NOTE_PROPOSAL_KEY] = _note_proposal(package.note_proposal)
    return document


def _note_proposal(proposal: NoteProposal) -> dict[str, object]:
    return {
        "metodo": NOTE_PROPOSAL_METHOD,
        "aprobado": proposal.approved,
        "rechazado": proposal.rejected,
        "dudoso": proposal.doubtful,
    }


def _centre(package: EvidencePackage) -> list[float] | None:
    """`centro` del índice (#760, ADR 0134 §2): punto a mitad de longitud del tramo, medido en
    EPSG:25830 y pasado a WGS84 con `MARKER_DECIMALS` decimales. Solo un marcador."""
    point = marker_point(package.stretch.lines, lonlat=False)
    if point is None:
        return None
    lon, lat = to_lonlat((point,))[0]
    return [round(lon, MARKER_DECIMALS), round(lat, MARKER_DECIMALS)]


def _index_entry(entry: EvidenceIndexEntry, centre: list[float] | None) -> dict[str, object]:
    document: dict[str, object] = {
        "candidate_id": entry.candidate_id,
        "candidate_sha256": entry.candidate_sha256,
        "fichero": f"{entry.candidate_id}.json",
        "puntuacion": entry.score,
        "sin_prioridad": entry.no_priority_reason,
        "confianza": entry.confidence,
        "longitud_m": entry.length_m,
        "condiciones": list(entry.conditions),
    }
    if centre is not None:
        document["centro"] = centre
    return document


def index_document(packages: MunicipalEvidencePackages) -> dict[str, object]:
    """El documento `indice_paquetes@1`, en el orden de la cola. Cada entrada lleva `centro`
    del paquete con su mismo `candidate_id` (#760)."""
    centres = {package.candidate_id: _centre(package) for package in packages.packages}
    return {
        "esquema": EVIDENCE_INDEX_SCHEMA,
        "aviso": PACKAGE_NOTICE,
        "municipio": packages.municipality_code,
        "metodo": _method(packages),
        "orden": INDEX_ORDER_TEXT,
        "candidatos": [
            _index_entry(entry, centres.get(entry.candidate_id)) for entry in packages.index
        ],
    }


def serialize(packages: MunicipalEvidencePackages) -> dict[str, str]:
    """Texto de cada fichero del municipio, por nombre, o `EvidencePackageRejectedError` con
    todos los problemas (sin valores) si alguno no pasa la barrera."""
    code = packages.municipality_code
    texts: dict[str, str] = {}
    problems: list[str] = []
    for package in packages.packages:
        try:
            document = package_document(package)
        except PublishedLayerError:
            problems.append(f"{package.candidate_id}: geometría vacía")
            continue
        found = package_document_problems(document, "paquete")
        problems += [f"{package.candidate_id}: {problem}" for problem in found]
        text = dump_compact(document)
        size = len(text.encode("utf-8"))
        if size > PACKAGE_MAX_BYTES:
            problems.append(
                f"{package.candidate_id}: pesa {size} bytes, por encima del tope de "
                f"{PACKAGE_MAX_BYTES}"
            )
        texts[f"{package.candidate_id}.json"] = text
    index = index_document(packages)
    problems += [
        f"{INDEX_FILENAME}: {problem}" for problem in package_document_problems(index, "indice")
    ]
    texts[INDEX_FILENAME] = dump_compact(index)
    if problems:
        raise EvidencePackageRejectedError(code, tuple(problems))
    return texts


class JsonEvidencePackageSink:
    """Implementa `EvidencePackageSink` sobre `output_dir` (por defecto
    `data/derived/backoffice/paquetes`). Nunca bajo `site/`."""

    def __init__(self, output_dir: Path) -> None:
        if is_under_site(output_dir):
            raise ValueError("los paquetes de evidencia son internos; nunca bajo site/")
        self._output = output_dir

    def write(self, packages: MunicipalEvidencePackages) -> WrittenPackages:
        code = packages.municipality_code
        texts = serialize(packages)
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
                (staging / name).write_bytes(texts[name].encode("utf-8"))
            if target.exists():
                os.replace(target, previous)
            os.replace(staging, target)
            if previous.exists():
                shutil.rmtree(previous)
        except OSError as error:
            if previous.exists() and not target.exists():
                os.replace(previous, target)
            raise EvidencePackageWriteError(code, type(error).__name__) from error
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)
        return WrittenPackages(
            directory=code,
            files=len(texts),
            size_bytes=sum(len(text.encode("utf-8")) for text in texts.values()),
        )
