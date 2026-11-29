"""Encaje de las hojas de renovación del Catastro por la cuadrícula UTM impresa (historia #308,
ADR 0074). Uso interno: nada se publica.

Desde #384 (ADR 0079) cada unidad se encaja por su método, que fija el `formato` de `hoja.json`:
las de puntos de control sobre PNOA se delegan en `FitRenovationSheetByPoints`, con los mismos
ports, estados y fallos. `assess` sigue siendo solo cuadrícula.

Por unidad, y todo se valida antes de escribir:
1. entrada curada y procedencia;
2. imagen (sha256 y dimensiones declaradas);
3. anclas: semejanza provisional con los píxeles aproximados, localización de las dos anclas
   con sus ejes y semejanza definitiva con los píxeles medidos, en el CRS declarado;
4. propagación por anillos de Chebyshev desde el ancla 1, en el CRS declarado;
5. cruces de control casados con su nodo;
6. las dos hipótesis de datum (declarada y alternativa) con los mismos cruces;
7. comprobación, veredicto, huella y aprobación;
8. `rechazado`, `caducado` o `escrito`.

Cualquier error de dominio o de port de la lista da `fallo` para esa unidad y el lote sigue.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from parcel_intel.application.fit_renovation_sheet_points import FitRenovationSheetByPoints
from parcel_intel.domain.affine_fit import DegenerateAffineError, PixelTarget, solve_affine
from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.renovation_sheet import (
    CrossMeasurement,
    DeclaredCross,
    DeclaredCrs,
    GridCross,
    GridNode,
    InvalidAnchorsError,
    InvalidCheckPointError,
    InvalidSheetSpecError,
    SheetFit,
    SheetFitReport,
    SheetSpec,
    approval_state,
    axes_of,
    canonical_key,
    check_anchors,
    check_residuals,
    check_sheet_acceptable,
    fit_and_discard,
    grid_nodes,
    node_coordinate,
    node_index,
    other_crs,
    pixel_of,
    preferred_hypothesis,
    refit,
    ring,
    sheet_fingerprint,
    similarity_from_anchors,
)
from parcel_intel.domain.renovation_sheet_points import PointFitReport
from parcel_intel.ports.errors import (
    CuratedSheetFormatError,
    CuratedSheetNotFoundError,
    RawImageMismatchError,
    SheetFitSinkError,
    SheetPdfFormatError,
    SheetSourceUnavailableError,
)
from parcel_intel.ports.renovation_sheet import (
    DatumTransformPort,
    RenovationFitSinkPort,
    RenovationSheetInputPort,
    SheetRaster,
    SheetRasterPort,
)

SheetOutcomeStatus = Literal["escrito", "rechazado", "caducado", "fallo"]

# Errores que hacen fallar una unidad sin parar el lote. Los de dominio son `ValueError`.
UNIT_FAILURES: tuple[type[Exception], ...] = (
    CuratedSheetNotFoundError,
    CuratedSheetFormatError,
    SheetPdfFormatError,
    SheetSourceUnavailableError,
    RawImageMismatchError,
    SheetFitSinkError,
    ValueError,
)


@dataclass(frozen=True)
class SheetOutcome:
    unit_id: str
    status: SheetOutcomeStatus
    report: SheetFitReport | PointFitReport | None
    message: str | None
    written: str | None


@dataclass(frozen=True)
class FitRenovationSheets:
    curated: RenovationSheetInputPort
    rasters: SheetRasterPort
    datum: DatumTransformPort
    sink: RenovationFitSinkPort

    def run(self, unit_ids: Sequence[str]) -> tuple[SheetOutcome, ...]:
        outcomes: list[SheetOutcome] = []
        for unit_id in unit_ids:
            try:
                outcomes.append(self._one(unit_id))
            except UNIT_FAILURES as error:
                outcomes.append(
                    SheetOutcome(
                        unit_id=unit_id,
                        status="fallo",
                        report=None,
                        message=str(error),
                        written=None,
                    )
                )
        return tuple(outcomes)

    def assess(self, unit_id: str) -> SheetFitReport:
        """Pasos 1-7: el informe, sin escribir nada."""
        spec = self.curated.read_sheet(unit_id)
        declared = self.curated.read_declared_crosses(unit_id)
        checks = self.curated.read_check_points(unit_id)
        approval = self.curated.read_approval(unit_id)
        self.curated.check_provenance(spec)
        if approval is not None and approval.unit_id != unit_id:
            raise CuratedSheetFormatError("aprobacion.json", "unit_id no es el de la unidad")

        raster = self.rasters.open(
            spec.pdf, spec.pdf_sha256, spec.image_sha256, spec.detection.min_score
        )
        info = raster.info
        if info.width_px != spec.image_width_px:
            raise InvalidSheetSpecError("hoja.json: imagen_ancho_px no coincide con la imagen")
        if info.height_px != spec.image_height_px:
            raise InvalidSheetSpecError("hoja.json: imagen_alto_px no coincide con la imagen")
        for point in checks:
            if point.pixel.col > info.width_px or point.pixel.row > info.height_px:
                raise InvalidCheckPointError(f"{point.point_id}: cae fuera de la imagen")

        crosses, predicted = _propagate(spec, declared, raster)
        nodes = sorted(
            {(c.node.i, c.node.j): c.node for c in crosses}.values(),
            key=lambda n: canonical_key((n.i, n.j)),
        )
        coordinates = [n.declared for n in nodes]
        declared_crs = spec.declared_crs
        alternative_crs = other_crs(declared_crs)
        targets = {
            crs: dict(
                zip(
                    [(n.i, n.j) for n in nodes],
                    self.datum.to_etrs89(coordinates, crs),
                    strict=True,
                )
            )
            for crs in (declared_crs, alternative_crs)
        }
        width, height = info.width_px, info.height_px
        fit, cross_set = fit_and_discard(
            crosses,
            targets[declared_crs],
            self.datum.operation(declared_crs),
            width,
            height,
            spec.scale_denominator,
        )
        alternative_fit = refit(
            cross_set,
            targets[alternative_crs],
            self.datum.operation(alternative_crs),
            width,
            height,
        )
        fits: dict[DeclaredCrs, SheetFit | None] = {
            declared_crs: fit,
            alternative_crs: alternative_fit,
        }
        results = check_residuals(fits, declared_crs, checks)
        preferred = preferred_hypothesis(results)
        verdict = check_sheet_acceptable(fit, cross_set, spec, results, preferred)
        fingerprint = sheet_fingerprint(
            spec, declared, cross_set, self.datum.operation(declared_crs)
        )
        return SheetFitReport(
            spec=spec,
            cross_set=cross_set,
            fit=fit,
            alternative_fit=alternative_fit,
            verdict=verdict,
            checks=results,
            preferred=preferred,
            fingerprint=fingerprint,
            approval=approval_state(approval, fingerprint),
            approved_fingerprint=approval.fingerprint_sha256 if approval is not None else None,
            predicted=predicted,
            image=info,
        )

    def _by_points(self) -> FitRenovationSheetByPoints:
        return FitRenovationSheetByPoints(self.curated, self.rasters, self.datum, self.sink)

    def assess_any(self, unit_id: str) -> SheetFitReport | PointFitReport:
        """El informe de una unidad por su método (#384), sin escribir nada; para #306."""
        if self.curated.read_method(unit_id) == "puntos_control_pnoa":
            return self._by_points().assess(unit_id)
        return self.assess(unit_id)

    def _one(self, unit_id: str) -> SheetOutcome:
        report = self.assess_any(unit_id)
        if not report.verdict.ok:
            return SheetOutcome(unit_id, "rechazado", report, "veredicto no aceptable", None)
        if report.approval == "caducada":
            return SheetOutcome(unit_id, "caducado", report, "aprobación caducada", None)
        if isinstance(report, PointFitReport):
            written = self.sink.write_points(report)
        else:
            written = self.sink.write(report)
        return SheetOutcome(unit_id, "escrito", report, None, written)


def _distance(a: CrossMeasurement, col: float, row: float) -> float:
    return math.hypot(a.position.col - col, a.position.row - row)


def _locate_anchor(
    raster: SheetRaster, anchor: DeclaredCross, spec: SheetSpec, transform: AffineTransform
) -> CrossMeasurement:
    found = raster.locate_cross(
        anchor.approx,
        spec.detection.anchor_radius_px,
        spec.detection.arm_px,
        axes_of(transform),
    )
    if found is None:
        raise InvalidAnchorsError(f"ancla {anchor.cross_id} no encontrada")
    return found


def _current_fit(
    accepted: dict[tuple[int, int], CrossMeasurement],
    coordinates: dict[tuple[int, int], tuple[float, float]],
    similarity: AffineTransform,
) -> AffineTransform:
    """Semejanza hasta tener 3 cruces aceptados no colineales; después, la afín de todos."""
    if len(accepted) < 3:
        return similarity
    points = [
        PixelTarget(
            point_id=str(index),
            col=measurement.position.col,
            row=measurement.position.row,
            target=coordinates[node],
        )
        for index, (node, measurement) in enumerate(
            sorted(accepted.items(), key=lambda item: canonical_key(item[0]))
        )
    ]
    try:
        return solve_affine(points)
    except DegenerateAffineError:
        return similarity


def _propagate(
    spec: SheetSpec, declared: Sequence[DeclaredCross], raster: SheetRaster
) -> tuple[tuple[GridCross, ...], int]:
    """Pasos 3-5: anclas, propagación por anillos y controles, en el CRS declarado.
    Devuelve los cruces en orden canónico (controles descartados al final) y los nodos
    previstos."""
    info = raster.info
    detection = spec.detection
    step = spec.grid_step_m
    first, second = check_anchors(spec, declared, info.jpeg_dpi)
    provisional = similarity_from_anchors(
        (first.approx, first.coordinate), (second.approx, second.coordinate)
    )
    measured = {
        first.cross_id: _locate_anchor(raster, first, spec, provisional),
        second.cross_id: _locate_anchor(raster, second, spec, provisional),
    }
    similarity = similarity_from_anchors(
        (measured[first.cross_id].position, first.coordinate),
        (measured[second.cross_id].position, second.coordinate),
    )
    anchor_nodes: dict[tuple[int, int], DeclaredCross] = {}
    for anchor in (first, second):
        index = node_index(first, step, anchor.coordinate)
        if index is None:  # check_anchors ya exige múltiplos del paso
            raise InvalidAnchorsError(f"ancla {anchor.cross_id} fuera de la rejilla")
        anchor_nodes[index] = anchor

    margin = detection.arm_px + detection.search_radius_px
    nodes = set(grid_nodes(first, step, similarity, info.width_px, info.height_px, margin)) | set(
        anchor_nodes
    )
    ordered = sorted(nodes, key=canonical_key)
    coordinates = {node: node_coordinate(first, step, node) for node in ordered}

    accepted: dict[tuple[int, int], CrossMeasurement] = {
        node: measured[anchor.cross_id] for node, anchor in anchor_nodes.items()
    }
    current = _current_fit(accepted, coordinates, similarity)
    for current_ring in sorted({ring(node) for node in ordered}):
        axes = axes_of(current)
        for node in ordered:
            if ring(node) != current_ring or node in anchor_nodes:
                continue
            predicted = pixel_of(current, *coordinates[node])
            found = raster.locate_cross(
                predicted, detection.search_radius_px, detection.arm_px, axes
            )
            if found is not None:
                accepted[node] = found
        current = _current_fit(accepted, coordinates, similarity)

    crosses: dict[tuple[int, int], GridCross] = {}
    for node in ordered:
        grid_node = GridNode(i=node[0], j=node[1], declared=coordinates[node])
        anchor_here = anchor_nodes.get(node)
        measurement = accepted.get(node)
        if anchor_here is not None:
            crosses[node] = GridCross(
                grid_node, "ancla", anchor_here.cross_id, measurement, "retenido"
            )
        elif measurement is not None:
            crosses[node] = GridCross(grid_node, "detectado", None, measurement, "retenido")
        else:
            crosses[node] = GridCross(grid_node, "detectado", None, None, "no_encontrado")

    discarded_controls: list[GridCross] = []
    claimed: set[tuple[int, int]] = set(anchor_nodes)
    controls = sorted((c for c in declared if c.kind == "control"), key=lambda c: c.cross_id)
    for control in controls:
        index = node_index(first, step, control.coordinate)
        if index is None:
            raise CuratedSheetFormatError(
                "cruces.csv", f"{control.cross_id}: x, y no es un nodo de la rejilla"
            )
        if index in claimed:
            raise CuratedSheetFormatError(
                "cruces.csv", f"{control.cross_id}: repite el nodo de otro cruce declarado"
            )
        claimed.add(index)
        reason: str | None = None
        cross = crosses.get(index)
        if cross is None:
            reason = "el nodo cae fuera de la imagen"
        elif cross.measurement is None:
            reason = "no se encontró cruce en el nodo"
        else:
            distance = _distance(cross.measurement, control.approx.col, control.approx.row)
            if distance > detection.search_radius_px:
                reason = f"el cruce del nodo está a {distance:.2f} px del píxel declarado"
        if reason is None:
            assert cross is not None
            crosses[index] = replace(cross, source="control", cross_id=control.cross_id)
            continue
        discarded_controls.append(
            GridCross(
                node=GridNode(
                    i=index[0],
                    j=index[1],
                    declared=node_coordinate(first, step, index),
                ),
                source="control",
                cross_id=control.cross_id,
                measurement=None,
                status="descartado",
                discard_reason=f"coordenada declarada inconsistente con la rejilla: {reason}",
            )
        )
    result = tuple(crosses[node] for node in ordered) + tuple(discarded_controls)
    return result, len(ordered)
