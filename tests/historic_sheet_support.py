"""Soporte de los tests de #306: hojas encajadas, candidatos y anotaciones sintéticos.

Hoja de 1000 × 800 px a 1 m/px: `x = 450000 + col`, `y = 4440800 - row` (EPSG:25830).
Sin datos reales de Catastro: la imagen es un JPEG sintético."""

import hashlib
import io
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image

from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.cut_candidate import (
    CutCandidate,
    MunicipalCutCandidateReport,
    SignalRef,
    SignalSupport,
)
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import SourceRef, TrailRef
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.historic_sheet_annotation import SheetImageRef
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.renovation_sheet import (
    SOURCE_NAME,
    FittedSheet,
    PixelPoint,
)
from parcel_intel.ports.errors import FittedSheetNotFoundError

INE = "28043"
WIDTH, HEIGHT = 1000, 800
TRANSFORM = AffineTransform(450000.0, 1.0, 0.0, 4440800.0, 0.0, -1.0)
HULL = (PixelPoint(50, 50), PixelPoint(950, 50), PixelPoint(950, 750), PixelPoint(50, 750))
SHEET_FP = "1" * 64
ACCESS = date(2026, 11, 28)

_SOURCE = SourceRef(
    "via_pecuaria_oficial", Provenance("vp", "https://example.invalid", date(2026, 11, 26)), None
)
_SIGNAL = SignalRef("parcela_no_camino", 1, "dentro_de_cierre")

# Tramos en EPSG:25830 (en píxeles: (100,200)-(400,300) dentro de la hoja).
INSIDE = ((450100.0, 4440600.0), (450400.0, 4440500.0))
OUTSIDE_HULL = ((450010.0, 4440780.0), (450300.0, 4440500.0))  # sale de la envolvente
FAR_AWAY = ((460000.0, 4430000.0), (460300.0, 4430100.0))


def sheet(
    unit_id: str = "28043-3R-POL12",
    *,
    product: str = "3R",
    accuracy: str = "precisa",
    loo: float = 0.8,
    fingerprint: str = SHEET_FP,
    hull: bool = False,
) -> FittedSheet:
    aproximada = accuracy == "aproximada"
    return FittedSheet(
        unit_id=unit_id,
        municipality_code=INE,
        product=product,  # type: ignore[arg-type]
        polygon=int(unit_id.rsplit("POL", 1)[1]),
        sheet_label="A",
        period=(1994, 2005) if product == "2R" else (2005, 2006),
        method="puntos_control_pnoa" if aproximada else "cuadricula",
        accuracy=accuracy,  # type: ignore[arg-type]
        loo_rmse_m=loo,
        transform=TRANSFORM,
        hull_px=HULL if (hull or aproximada) else (),
        fingerprint=fingerprint,
        approved_fingerprint=None,
        approval="pendiente",
    )


def image_ref(unit_id: str = "28043-3R-POL12", sha: str | None = None) -> SheetImageRef:
    return SheetImageRef(
        unit_id=unit_id,
        image_sha256=sha or hashlib.sha256(jpeg_bytes()).hexdigest(),
        width_px=WIDTH,
        height_px=HEIGHT,
        scale_denominator=5000,
        access_date=ACCESS,
    )


def jpeg_bytes() -> bytes:
    image = Image.new("RGB", (WIDTH, HEIGHT), (200, 190, 170))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def write_working_image(derived: Path) -> str:
    data = jpeg_bytes()
    sha = hashlib.sha256(data).hexdigest()
    target = derived / INE / "trabajo" / f"{sha}.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return sha


def candidate(candidate_id: str = "a" * 16, line: Any = INSIDE) -> CutCandidate:
    return CutCandidate(
        candidate_id=candidate_id,
        municipality_code=INE,
        subject=TrailRef("VP-1", _SOURCE),
        discrepancy_ids=("r1",),
        stretch=MultiLineGeometry(lines=(tuple(line),), srid=25830),
        conditions=("dentro_de_cierre",),
        signals=(SignalSupport(_SIGNAL, 1.0, 0.0, ()),),
        confidence=0.4,
        evidence=(),
        method=CUT_METHOD,
    )


def report(*candidates: CutCandidate) -> MunicipalCutCandidateReport:
    return MunicipalCutCandidateReport(
        municipality_code=INE,
        method=CUT_METHOD,
        discrepancy_criterion_id="discrepancia_trazados@4",
        base_record_ids=("r1",),
        signals=(),
        candidates=tuple(candidates),
    )


def fingerprint_of(candidate_: CutCandidate) -> str:
    return candidate_fingerprint(candidate_)


def annotation_entry(
    candidate_: CutCandidate,
    *,
    unit_id: str = "28043-3R-POL12",
    result: str = "no_consta",
    sheet_date: str = "2005-11",
    sheet_fp: str = SHEET_FP,
    **extra: Any,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "candidate_id": candidate_.candidate_id,
        "hoja": unit_id,
        "resultado": result,
        "fecha_hoja": sheet_date,
        "fecha_acceso": ACCESS.isoformat(),
        "reviewed_by": "revisora-1",
        "reviewed_at": "2026-11-28T10:00:00+01:00",
        "huella_hoja": sheet_fp,
        "huella_candidato": fingerprint_of(candidate_),
    }
    entry.update(extra)
    return entry


def annotations_text(*entries: dict[str, Any], municipality: str = INE) -> str:
    return json.dumps(
        {"municipio": municipality, "procedencia": SOURCE_NAME, "anotaciones": list(entries)},
        ensure_ascii=False,
    )


class FakeCandidates:
    def __init__(self, rep: MunicipalCutCandidateReport | None) -> None:
        self._report = rep

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        return self._report


class FakeSheets:
    def __init__(self, *sheets: FittedSheet) -> None:
        self._sheets = {s.unit_id: s for s in sheets}

    def list_units(self, municipality_code: str) -> tuple[str, ...]:
        return tuple(sorted(self._sheets))

    def read(self, municipality_code: str, unit_id: str) -> FittedSheet:
        try:
            return self._sheets[unit_id]
        except KeyError:
            raise FittedSheetNotFoundError(unit_id) from None


class FakeImages:
    def __init__(self, sha: str | None = None) -> None:
        self._sha = sha

    def describe(self, unit_id: str) -> SheetImageRef:
        return replace(image_ref(unit_id, self._sha))


class FakeAnnotations:
    def __init__(self, *annotations: Any) -> None:
        self._annotations = annotations

    def annotations(self, municipality_code: str) -> tuple[Any, ...]:
        return tuple(self._annotations)
