"""Prioridades sintéticas para la cola de revisión (historia #215). Sin red."""

from pathlib import Path

from parcel_intel.adapters.network_priority_files import report_to_json_text
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.discrepancy_criterion import SourceKind
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_METHOD,
    AppliedWeight,
    IsolatedPart,
    MunicipalNetworkPriorityReport,
    NetworkLayerSummary,
    NetworkPriority,
    NetworkTrailRef,
)
from tests.trail_factories import make_provenance

_NAMES = (
    "distancia_bloqueo_m",
    "pieza_m",
    "parte_minima_m",
    "longitud_tramo_m",
    "longitud_aislada_m",
)
VIA: SourceKind = "via_pecuaria_oficial"
IGN: SourceKind = "ign_red_transporte"
NO_DATA_REASON = "falta una capa de la red"


def _evidence() -> tuple[Measurement, ...]:
    return tuple(Measurement(name, 5.0, "m") for name in _NAMES)


def no_data_priority(candidate_id: str, municipality: str) -> NetworkPriority:
    return NetworkPriority(
        candidate_id=candidate_id,
        municipality_code=municipality,
        method=NETWORK_PRIORITY_METHOD,
        status="sin_datos",
        outcome=None,
        score=None,
        weights=(),
        main_part_length_m=None,
        isolated_parts=(),
        discarded_parts=0,
        evidence=(),
        reason=NO_DATA_REASON,
    )


def priority(candidate_id: str, municipality: str, kind: str) -> NetworkPriority:
    """kind: `dead` (score 3), `joins` (2), `alt` (0), `nodata`."""
    if kind == "nodata":
        return no_data_priority(candidate_id, municipality)
    if kind == "alt":
        return NetworkPriority(
            candidate_id=candidate_id,
            municipality_code=municipality,
            method=NETWORK_PRIORITY_METHOD,
            status="calculada",
            outcome="alternativa",
            score=0,
            weights=(),
            main_part_length_m=None,
            isolated_parts=(),
            discarded_parts=0,
            evidence=_evidence(),
            reason=None,
        )
    dead = kind == "dead"
    part = IsolatedPart(100.0, not dead, dead, (NetworkTrailRef(IGN, "E"),), ((1.0, 2.0),))
    weights = (AppliedWeight("une_partes", 2, 1),) + (
        (AppliedWeight("fondo_de_saco", 1, 1),) if dead else ()
    )
    return NetworkPriority(
        candidate_id=candidate_id,
        municipality_code=municipality,
        method=NETWORK_PRIORITY_METHOD,
        status="calculada",
        outcome="une_partes",
        score=3 if dead else 2,
        weights=weights,
        main_part_length_m=500.0,
        isolated_parts=(part,),
        discarded_parts=0,
        evidence=_evidence(),
        reason=None,
    )


def report(municipality: str, kinds: dict[str, str]) -> MunicipalNetworkPriorityReport:
    items = tuple(priority(cid, municipality, kind) for cid, kind in sorted(kinds.items()))
    return MunicipalNetworkPriorityReport(
        municipality_code=municipality,
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=CUT_METHOD,
        status="calculada",
        reason=None,
        layers=(
            NetworkLayerSummary(IGN, 2, make_provenance(IGN)),
            NetworkLayerSummary(VIA, 1, make_provenance(VIA)),
        ),
        boundary_provenance=make_provenance(IGN),
        priorities=items,
    )


def report_without_data(
    municipality: str, candidate_ids: list[str]
) -> MunicipalNetworkPriorityReport:
    return MunicipalNetworkPriorityReport(
        municipality_code=municipality,
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=CUT_METHOD,
        status="sin_datos",
        reason=NO_DATA_REASON,
        layers=(),
        boundary_provenance=None,
        priorities=tuple(no_data_priority(c, municipality) for c in sorted(candidate_ids)),
    )


def write(directory: Path, rep: MunicipalNetworkPriorityReport) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{rep.municipality_code}.json").write_text(
        report_to_json_text(rep), encoding="utf-8"
    )
