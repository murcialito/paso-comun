"""Ayudantes SINTÉTICOS para el traslado de revisiones (historia #847, ADR 0148).

Construyen colecciones publicadas de indicios «antes» (`discrepancia_trazados v4`) y «después»
(`v5`) con la forma de la fixture de #563 (`tests/fixtures/backoffice_indicios`), y candidatos
con `tests/fixtures/candidatos_revision`. Nada es real: ids, alias y fechas están inventados.
"""

import copy
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.indicio_package import ReviewableIndicio, indicio_fingerprint
from parcel_intel.domain.indicio_review import IndicioReview
from tests.fixtures.backoffice_indicios import generar as bo
from tests.fixtures.candidatos_revision import generar as cand
from tests.fixtures.indicios_revision import reviewables

INE = bo.INE
OLD_CRITERION = "discrepancia_trazados v4"
NEW_CRITERION = "discrepancia_trazados v5"
VIA = "vp-2804301"
OTHER_VIA = "vp-2804302"
WHEN = "2026-12-03T10:00:00+01:00"


@dataclass(frozen=True)
class Spec:
    """Un tramo sintético: id, indicio, km (None = sin eje), tipo, vía e ids anteriores."""

    tramo: str
    indicio: str
    km: tuple[float, float] | None = (0.0, 1.0)
    kind: str = "solape_parcial"
    via: str | None = VIA
    previous: tuple[str, ...] = ()


def document(specs: list[Spec], criterion: str) -> dict[str, Any]:
    """Colección publicada con un tramo por `Spec`, en orden."""
    base: dict[str, Any] = bo.discrepancias_document()
    template = base["features"][0]
    features = []
    for spec in specs:
        feature = copy.deepcopy(template)
        feature["id"] = spec.tramo
        # Geometría estable por id: la misma feature casa entre lo publicado y lo revisable.
        feature["geometry"] = bo._line(0.01 * (int(spec.tramo[-4:], 16) % 64))
        props = feature["properties"]
        props.pop("estado_juridico", None)
        props["indicio"] = spec.indicio
        props["ids_anteriores"] = list(spec.previous)
        props["tipo"] = spec.kind
        props["criterio"] = criterion
        if spec.km is None:
            props["tramo"] = {
                "estado": "sin_eje",
                "via": None,
                "motivo": "sin_eje_via_no_pecuaria",
                "detalle": None,
            }
        else:
            stretch = bo._with_axis(spec.km[0], spec.km[1], False)
            stretch["via"] = spec.via
            props["tramo"] = stretch
        features.append(feature)
    base["features"] = features
    base["properties"]["criterio"] = criterion
    return base


def items(specs: list[Spec], criterion: str = OLD_CRITERION) -> tuple[ReviewableIndicio, ...]:
    return reviewables(document(specs, criterion))


def review(
    item: ReviewableIndicio,
    by: str = "revisora-uno",
    status: str = "approved",
    at: str = WHEN,
    sha: str | None = "auto",
    note: str | None = None,
    qualifiers: tuple[str, ...] = (),
) -> IndicioReview:
    if sha == "auto":
        sha = indicio_fingerprint(item) if status == "approved" else None
    if status == "rejected" and note is None:
        note = "No se ve el corte en la ortofoto."
    return IndicioReview(
        tramo_id=item.tramo_id,
        indicio=item.indicio,
        status=status,  # type: ignore[arg-type]
        reviewed_by=by,
        reviewed_at=datetime.fromisoformat(at),
        indicio_sha256=sha,
        review_note=note,
        qualifiers=qualifiers,  # type: ignore[arg-type]
    )


def candidate(trail: str, x: float, y: float, length: float) -> CutCandidate:
    """Candidato sintético de vía pecuaria con un tramo recto."""
    line = ((cand.X0 + x, cand.Y0 + y), (cand.X0 + x + length, cand.Y0 + y))
    return cand.make_candidate("via_pecuaria_oficial", trail, (line,), 0.8, 0.5)
