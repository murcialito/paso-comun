"""Manifiesto interno y copias de trabajo de los fotogramas de un municipio (historia #626,
ADR de #621 §3 y §5).

`<directorio>/<ine>/manifiesto.json` (`fotogramas_candidatos@2`, claves ordenadas, UTF-8, sin
fecha de generación: la de cada recorte es la de su descarga) y
`<directorio>/<ine>/trabajo/<candidate_id>-<vuelo>.png`. Uso interno: el constructor se niega
a escribir bajo `site/` o `curated/`. Antes de escribir nada se comprueban los topes (recorte
25.000.000 bytes, manifiesto 3.000.000), que cada copia case con su sha256 y que ningún texto
tenga forma de referencia catastral ni de localizador de parcela; si algo falla no se escribe
nada. Reproducible byte a byte.
"""

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

from parcel_intel.domain.historic_frame import (
    FRAME_ATTRIBUTION,
    FRAME_FLIGHT_ORDER,
    FRAME_FLIGHTS,
    FRAME_LICENSE,
    FRAME_METHOD,
    MAX_CROP_BYTES,
    MAX_MANIFEST_BYTES,
    CandidateFrames,
    FrameResult,
    HistoricFrameManifest,
    crop_key,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.ports.errors import HistoricFrameFileError

FORBIDDEN_ROOTS = (Path("site"), Path("curated"))
WORK_DIRECTORY = "trabajo"
MANIFEST_NAME = "manifiesto.json"


def forbidden_root(path: Path) -> Path | None:
    """`site/` o `curated/` (resueltas) si `path` es una de ellas o está dentro."""
    resolved = path.resolve()
    for root in FORBIDDEN_ROOTS:
        base = root.resolve()
        if resolved == base or base in resolved.parents:
            return root
    return None


def work_file_name(candidate_id: str, flight_id: str) -> str:
    return f"{candidate_id}-{flight_id}.png"


def _result(candidate_id: str, result: FrameResult) -> dict[str, object]:
    crop = result.crop
    if crop is None:
        return {"vuelo": result.flight_id, "estado": "sin_fotograma", "motivo": result.skip_reason}
    frame = crop.frame
    provenance = crop.provenance
    return {
        "vuelo": result.flight_id,
        "estado": "con_recorte",
        "fotograma": {
            "codigo": frame.frame_code,
            "fecha": frame.date_text,
            "ano": frame.year,
            "descarga": frame.download_url,
        },
        "archivo": f"{WORK_DIRECTORY}/{work_file_name(candidate_id, result.flight_id)}",
        "sha256": crop.sha256,
        "bytes": crop.byte_size,
        "procedencia": {
            "fuente": provenance.source,
            "url": provenance.url,
            "fecha_descarga": provenance.retrieved_at.isoformat(),
            "licencia": provenance.license,
            "redistribucion": provenance.redistribution.value,
        },
    }


def _candidate(candidate: CandidateFrames) -> dict[str, object]:
    window = candidate.window
    return {
        "id": candidate.candidate_id,
        "ventana": None
        if window is None
        else {
            "bbox": [window.min_x, window.min_y, window.max_x, window.max_y],
            "srid": window.srid,
            "ancho_px": window.width_px,
            "alto_px": window.height_px,
        },
        "vuelos": [_result(candidate.candidate_id, r) for r in candidate.results],
    }


def manifest_text(manifest: HistoricFrameManifest) -> str:
    document = {
        "formato": FRAME_METHOD,
        "municipio": manifest.municipality_code,
        "atribucion": FRAME_ATTRIBUTION,
        "licencia": FRAME_LICENSE,
        "uso": "interno: fotogramas sin ortorrectificar; nunca se publica",
        "vuelos": [
            {
                "vuelo": fid,
                "codigo": FRAME_FLIGHTS[fid].code,
                "etiqueta": FRAME_FLIGHTS[fid].label,
                "periodo": FRAME_FLIGHTS[fid].period,
                "metadato_iso": FRAME_FLIGHTS[fid].metadata_id,
            }
            for fid in FRAME_FLIGHT_ORDER
        ],
        "candidatos": [
            _candidate(c) for c in sorted(manifest.candidates, key=lambda c: c.candidate_id)
        ],
    }
    return json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def _write_atomic(directory: Path, filename: str, data: bytes) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
        os.replace(tmp_name, directory / filename)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


class HistoricFrameFilesSink:
    """Implementa `HistoricFrameManifestSink`."""

    def __init__(self, directory: Path) -> None:
        root = forbidden_root(directory)
        if root is not None:
            raise HistoricFrameFileError(f"los fotogramas son internos: no se escribe bajo {root}/")
        self._directory = directory

    def write(self, manifest: HistoricFrameManifest, crops: Mapping[str, bytes]) -> Path:
        expected = self._check(manifest, crops)
        text = manifest_text(manifest)
        data = text.encode("utf-8")
        if len(data) > MAX_MANIFEST_BYTES:
            raise HistoricFrameFileError(
                f"el manifiesto pesa {len(data)} bytes (tope {MAX_MANIFEST_BYTES})"
            )
        if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
            raise HistoricFrameFileError("el manifiesto lleva una forma de referencia catastral")
        target = self._directory / manifest.municipality_code
        work = target / WORK_DIRECTORY
        for key, content in crops.items():
            _write_atomic(work, f"{key}.png", content)
        _write_atomic(target, MANIFEST_NAME, data)
        if work.is_dir():
            for stale in work.glob("*.png"):
                if stale.stem not in expected:
                    stale.unlink()
        return target / MANIFEST_NAME

    @staticmethod
    def _check(manifest: HistoricFrameManifest, crops: Mapping[str, bytes]) -> set[str]:
        expected: dict[str, str] = {}
        for candidate in manifest.candidates:
            for result in candidate.results:
                if result.crop is not None:
                    expected[crop_key(candidate.candidate_id, result.flight_id)] = (
                        result.crop.sha256
                    )
        if set(crops) != set(expected):
            raise HistoricFrameFileError("los recortes no casan con el manifiesto")
        for key, content in crops.items():
            if len(content) > MAX_CROP_BYTES:
                raise HistoricFrameFileError(f"un recorte pasa del tope de {MAX_CROP_BYTES} bytes")
            if hashlib.sha256(content).hexdigest() != expected[key]:
                raise HistoricFrameFileError("un recorte no casa con su sha256")
        return set(expected)
