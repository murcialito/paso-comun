"""Montaje SINTÉTICO del encaje de fotogramas (historia #627): manifiesto de #626 con recortes,
puntos de control sobre una rejilla 3×3, comprobación y `curated/fotogramas/` en un directorio
temporal. Nada es real; ningún test escribe en `curated/` del repositorio."""

import hashlib
import io
import json
import shutil
from datetime import date
from pathlib import Path

from PIL import Image

from parcel_intel.adapters.historic_frame_files.manifest_writer import HistoricFrameFilesSink
from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHT_ORDER,
    FRAME_FLIGHTS,
    CandidateFrames,
    FrameCropRecord,
    FrameFootprint,
    FrameResult,
    HistoricFrameManifest,
    crop_key,
    frame_window,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
CANDIDATE = generar.candidates()["aprobado"]
CANDIDATE_ID = CANDIDATE.candidate_id
_WINDOW = frame_window(CANDIDATE.stretch)
assert _WINDOW is not None
WINDOW = _WINDOW
SIDE_PX = WINDOW.width_px
CODES = {"interministerial": "A-0004_0606_00D_0005", "nacional": "A-0005_0606_00K_0002"}
DATES = {"interministerial": ("07/1977", 1977), "nacional": ("29/06/1984", 1984)}
SHIFT = (4.0, -3.0)  # lo que el CNIG se aparta de PNOA: el encaje lo recupera
FITTED_BY = "revisora-sintetica"
FITTED_AT = "2026-12-06T10:00:00+01:00"

# Rejilla 3×3 de control y tres de comprobación (todos a más de 5 m de los de control).
_CONTROL_FRACTIONS = [(fx, fy) for fy in (0.1, 0.5, 0.9) for fx in (0.1, 0.5, 0.9)]
_CHECK_FRACTIONS = [(0.3, 0.3), (0.7, 0.3), (0.3, 0.7)]

CONTROL_HEADER = "punto_id,col,row,x_25830,y_25830,fuente_coordenada,detalle,estado,motivo_descarte"
CHECK_HEADER = "punto_id,col,row,x_25830,y_25830,fuente_coordenada"


def png_bytes(size: int = SIDE_PX) -> bytes:
    gradient = Image.linear_gradient("L").resize((size, size)).convert("RGBA")
    buffer = io.BytesIO()
    gradient.save(buffer, format="PNG")
    return buffer.getvalue()


def world(col: float, row: float, shift: tuple[float, float] = SHIFT) -> tuple[float, float]:
    """Coordenada EPSG:25830 «verdadera» de un píxel del recorte (la ventana 0,5 m/px más un
    desplazamiento)."""
    step = (WINDOW.max_x - WINDOW.min_x) / WINDOW.width_px
    return (
        WINDOW.min_x + col * step + shift[0],
        WINDOW.max_y - row * step + shift[1],
    )


def control_rows(count: int = 9, noise: dict[str, tuple[float, float]] | None = None) -> list[str]:
    rows: list[str] = []
    for index, (fx, fy) in enumerate(_CONTROL_FRACTIONS[:count], start=1):
        col, row = fx * SIDE_PX, fy * SIDE_PX
        x, y = world(col, row)
        pid = f"P{index:02d}"
        dx, dy = (noise or {}).get(pid, (0.0, 0.0))
        rows.append(
            f"{pid},{col},{row},{x + dx:.3f},{y + dy:.3f},PNOA 2023,cruce_caminos,retenido,"
        )
    return rows


def check_rows(noise: dict[str, tuple[float, float]] | None = None) -> list[str]:
    rows: list[str] = []
    for index, (fx, fy) in enumerate(_CHECK_FRACTIONS, start=1):
        col, row = fx * SIDE_PX, fy * SIDE_PX
        x, y = world(col, row)
        kid = f"K{index:02d}"
        dx, dy = (noise or {}).get(kid, (0.0, 0.0))
        rows.append(f"{kid},{col},{row},{x + dx:.3f},{y + dy:.3f},PNOA 2023")
    return rows


def crop_content(flight: str) -> bytes:
    base = png_bytes()
    if flight == "interministerial":
        return base
    image = Image.open(io.BytesIO(base)).convert("RGBA")
    pixels = image.load()
    assert pixels is not None
    pixels[0, 0] = (255, 255, 255, 255)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def write_manifest(derived: Path, *, only: tuple[str, ...] = FRAME_FLIGHT_ORDER) -> dict[str, str]:
    """Escribe el manifiesto de #626 con `HistoricFrameFilesSink`; devuelve el sha256 de cada
    vuelo con recorte. Los vuelos que no están en `only` salen `sin_fotograma`."""
    results: list[FrameResult] = []
    crops: dict[str, bytes] = {}
    shas: dict[str, str] = {}
    for flight_id in FRAME_FLIGHT_ORDER:
        if flight_id not in only:
            results.append(FrameResult(flight_id, skip_reason="sin_huella_que_contenga_el_tramo"))
            continue
        flight = FRAME_FLIGHTS[flight_id]
        content = crop_content(flight_id)
        sha = hashlib.sha256(content).hexdigest()
        date_text, year = DATES[flight_id]
        code = CODES[flight_id]
        url = f"http://ftpcdd.cnig.es{flight.ftp_prefix}{code}{flight.file_suffix}"
        footprint = FrameFootprint(
            code,
            flight.code,
            date_text,
            year,
            url,
            (WINDOW.min_x - 5000, WINDOW.min_y - 5000, WINDOW.max_x + 5000, WINDOW.max_y + 5000),
        )
        provenance = Provenance(
            "fototeca-cnig",
            "https://wms-fototeca.idee.es/fototeca?REQUEST=GetMap",
            date(2026, 12, 6),
            "CC BY 4.0 scne.es",
            Redistribution.INTERNAL_ONLY,
        )
        results.append(
            FrameResult(flight_id, crop=FrameCropRecord(footprint, sha, len(content), provenance))
        )
        crops[crop_key(CANDIDATE_ID, flight_id)] = content
        shas[flight_id] = sha
    manifest = HistoricFrameManifest(INE, (CandidateFrames(CANDIDATE_ID, WINDOW, tuple(results)),))
    HistoricFrameFilesSink(derived).write(manifest, crops)
    return shas


def spec_text(flight: str, sha: str, **overrides: object) -> str:
    document: dict[str, object] = {
        "formato": "fotograma_puntos@1",
        "municipio_ine": INE,
        "candidato": CANDIDATE_ID,
        "vuelo": flight,
        "fotograma": CODES[flight],
        "imagen_sha256": sha,
        "encajado_por": FITTED_BY,
        "encajado_en": FITTED_AT,
    }
    document.update(overrides)
    return json.dumps(document, ensure_ascii=False, indent=1)


def write_unit(
    curated: Path,
    flight: str,
    sha: str,
    *,
    controls: list[str] | None = None,
    checks: list[str] | None = None,
    approval: dict[str, object] | None = None,
    spec: str | None = None,
    candidate_dir: str | None = None,
) -> Path:
    directory = curated / INE / (candidate_dir or CANDIDATE_ID) / flight
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "fotograma.json").write_text(spec or spec_text(flight, sha), encoding="utf-8")
    body = controls if controls is not None else control_rows()
    (directory / "puntos_control.csv").write_text(
        CONTROL_HEADER + "\n" + "\n".join(body) + "\n", encoding="utf-8"
    )
    body = checks if checks is not None else check_rows()
    (directory / "comprobacion.csv").write_text(
        CHECK_HEADER + "\n" + "\n".join(body) + "\n", encoding="utf-8"
    )
    if approval is not None:
        (directory / "aprobacion.json").write_text(json.dumps(approval), encoding="utf-8")
    return directory


def approval_document(fingerprint: str, status: str = "aprobado") -> dict[str, object]:
    document: dict[str, object] = {
        "formato": "aprobacion_encaje_fotograma@1",
        "estado": status,
        "huella_sha256": fingerprint,
        "revisado_por": "otra-revisora",
        "revisado_en": "2026-12-06T12:00:00+01:00",
    }
    if status == "rechazado":
        document["nota"] = "No casa."
    else:
        document["nota"] = "Una nota que nunca sale."
    return document


def candidate_inputs(base: Path) -> tuple[Path, Path]:
    """Copia las fixtures de #168 (candidatos y revisiones) a `base`."""
    entrada, curated = base / "candidatos", base / "curated"
    shutil.copytree(generar.DIRECTORY / "candidatos", entrada)
    shutil.copytree(generar.DIRECTORY / "curated", curated)
    return entrada, curated
