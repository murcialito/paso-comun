"""Vistas de los elementos para el traslado de revisiones — historia #847, ADR 0148.

Aparte de `review_transfer` para que la revisión de candidatos y de indicios puedan importar
aquel sin ciclo. Solo stdlib y `domain`.
"""

from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.indicio_package import ReviewableIndicio, indicio_fingerprint
from parcel_intel.domain.review_transfer import TransferElement
from parcel_intel.domain.strip_axis import axis_key


def _previous_ids(item: ReviewableIndicio) -> tuple[str, ...]:
    raw = item.feature.properties.get("ids_anteriores")
    if not isinstance(raw, list):
        return ()
    return tuple(value for value in raw if isinstance(value, str))


def indicio_element(item: ReviewableIndicio) -> TransferElement:
    stretch = item.stretch
    route = stretch.get("via")
    axis_number = stretch.get("eje_n")
    if isinstance(route, str) and isinstance(axis_number, int | float):
        route = axis_key(route, int(axis_number))  # la clave de vía incluye el eje (ADR 0160 §7)
    interval: tuple[float, float] | None = None
    length: float | None = None
    if stretch.get("estado") == "con_eje":
        # `longitud_m` no entra en `item.stretch` (que alimenta la huella): se lee del bloque
        # publicado de la feature (ADR 0149).
        block = item.feature.properties.get("tramo")
        raw_length = block.get("longitud_m") if isinstance(block, dict) else None
        if isinstance(raw_length, int | float) and not isinstance(raw_length, bool):
            length = float(raw_length)
        start, end = stretch.get("km_inicio"), stretch.get("km_fin")
        if isinstance(start, int | float) and isinstance(end, int | float):
            interval = (float(min(start, end)), float(max(start, end)))
    return TransferElement(
        element_id=item.tramo_id,
        indicio=item.indicio,
        previous_ids=_previous_ids(item),
        kind=item.kind,
        route=route if isinstance(route, str) else None,
        interval_km=interval,
        lines=(),
        fingerprint=indicio_fingerprint(item),
        length_m=length,
    )


def candidate_element(candidate: CutCandidate, fingerprint: str) -> TransferElement:
    source = candidate.subject.source
    return TransferElement(
        element_id=candidate.candidate_id,
        indicio=None,
        previous_ids=(),
        kind=f"{source.kind}|{candidate.subject.trail_id}",
        route=None,
        interval_km=None,
        lines=tuple(candidate.stretch.lines),
        fingerprint=fingerprint,
    )
