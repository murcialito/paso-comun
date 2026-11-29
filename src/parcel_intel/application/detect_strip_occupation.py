"""Ocupación de la franja de las vías pecuarias por recintos SIGPAC agrícolas (historia #241,
ADR 0071).

Por municipio: lee las piezas de vía pecuaria (#36), los recintos SIGPAC del término (#239),
mide con el port qué parte de cada franja cae bajo cada uso y aplica `assess_occupation`.
Devuelve **indicios a verificar**, nunca dictámenes. Sin LLM, sin reloj, sin titularidad ni
identificadores de recinto en la salida.
"""

import logging

from parcel_intel.domain.geometry import BBox, shape_bbox
from parcel_intel.domain.livestock_trail import livestock_trail_role
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sigpac_enclosure import SigpacEnclosure
from parcel_intel.domain.spatial_index import GridIndex
from parcel_intel.domain.strip_occupation import (
    OCCUPATION_METHOD,
    MunicipalOccupationReport,
    PieceOccupationResult,
    SigpacVersion,
    assess_occupation,
)
from parcel_intel.domain.width_signal import piece_ids
from parcel_intel.ports.errors import SigpacSourceUnavailableError
from parcel_intel.ports.sigpac_enclosure import SigpacEnclosurePort
from parcel_intel.ports.strip_occupation import EnclosureCoverPort, StripOccupationSink
from parcel_intel.ports.width_signal import MunicipalLivestockTrailLayerPort

logger = logging.getLogger(__name__)


def _enclosure_bbox(enclosure: SigpacEnclosure) -> BBox:
    points = [point for part in enclosure.parts for point in part.exterior]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


class DetectStripOccupationUseCase:
    """Sin vías pecuarias: `sin_vias`, no lee SIGPAC ni escribe. Sin SIGPAC en caché
    (`SigpacSourceUnavailableError`): `sin_datos` con su motivo, no escribe. Cualquier otro
    error se propaga (fallo del municipio)."""

    def __init__(
        self,
        layers: MunicipalLivestockTrailLayerPort,
        enclosures: SigpacEnclosurePort,
        cover: EnclosureCoverPort,
        sink: StripOccupationSink,
    ) -> None:
        self._layers = layers
        self._enclosures = enclosures
        self._cover = cover
        self._sink = sink

    def execute(self, municipality_code: str) -> MunicipalOccupationReport:
        layer = self._layers.get_layer(municipality_code)
        pieces = [
            p
            for p in layer.trails
            if livestock_trail_role(p.source.trail_type, p.source.trail_code) == "via"
        ]
        if not pieces:
            logger.info("municipio %s sin vías pecuarias", municipality_code)
            return MunicipalOccupationReport(
                municipality_code, "sin_vias", OCCUPATION_METHOD, (), None, ()
            )
        trail_provenance = _sorted({p.provenance for p in pieces})
        try:
            sigpac = self._enclosures.get_municipal_enclosures(municipality_code)
        except SigpacSourceUnavailableError as error:
            return MunicipalOccupationReport(
                municipality_code,
                "sin_datos",
                OCCUPATION_METHOD,
                trail_provenance,
                None,
                (),
                reason=str(error),
            )
        if sigpac.ine_code != municipality_code:
            raise ValueError(
                f"SIGPAC devolvió el municipio {sigpac.ine_code} en vez de {municipality_code}"
            )
        if sigpac.provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise ValueError("la capa SIGPAC debe ser de uso interno (licencia asumida)")

        ordered = sorted(sigpac.enclosures, key=lambda e: e.record_number)
        index = GridIndex.build([(_enclosure_bbox(e), e) for e in ordered])
        results: list[PieceOccupationResult] = []
        ids = piece_ids([p.source.trail_code for p in pieces])
        for piece, piece_id in zip(pieces, ids, strict=True):
            candidates = index.query(shape_bbox(piece.geometry)) if piece.geometry.rings else ()
            cover = self._cover.cover(piece.geometry, candidates)
            results.append(
                PieceOccupationResult(
                    piece_id,
                    piece.source.trail_code,
                    piece.source.name,
                    piece.geometry,
                    assess_occupation(cover),
                )
            )
        report = MunicipalOccupationReport(
            municipality_code=municipality_code,
            outcome="evaluado",
            method=OCCUPATION_METHOD,
            trail_provenance=trail_provenance,
            sigpac=SigpacVersion(sigpac.provenance, sigpac.data_date, sigpac.source_sha256),
            pieces=tuple(results),
        )
        self._sink.write(report)
        return report


def _sorted(items: set[Provenance]) -> tuple[Provenance, ...]:
    return tuple(sorted(items, key=lambda p: (p.source, p.url, p.retrieved_at, p.license or "")))
