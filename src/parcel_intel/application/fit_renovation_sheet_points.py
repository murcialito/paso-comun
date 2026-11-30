"""Encaje de las hojas de renovación sin cuadrícula por puntos de control sobre PNOA (historia
#384, ADR 0079). Uso interno: nada se publica.

Por unidad, y todo se valida antes de escribir:
1. entrada curada (hoja, puntos de control, comprobación, margen, aprobación) y procedencia;
2. imagen (sha256 y dimensiones declaradas; nunca se buscan cruces) y cada punto y lectura
   dentro de ella;
3. independencia de la comprobación;
4. ajuste afín de los retenidos, directamente a EPSG:25830 (una sola afín);
5. residuos de la comprobación;
6. margen: las lecturas, bajo las dos hipótesis de datum, frente al ajuste (nunca lo alimentan);
7. envolvente, veredicto, huella y aprobación.
"""

from dataclasses import dataclass

from parcel_intel.domain.renovation_sheet import (
    DeclaredCrs,
    DetectionParams,
    InvalidCheckPointError,
    InvalidSheetSpecError,
    approval_state,
    other_crs,
)
from parcel_intel.domain.renovation_sheet_points import (
    InvalidControlPointError,
    InvalidMarginReadingError,
    MarginCheck,
    PointFitReport,
    check_independence,
    check_point_residuals,
    check_point_sheet_acceptable,
    classify_margin,
    convex_hull,
    fit_control_points,
    margin_query_points,
    point_sheet_fingerprint,
    retained_points,
)
from parcel_intel.ports.errors import CuratedSheetFormatError
from parcel_intel.ports.renovation_sheet import (
    DatumTransformPort,
    RenovationFitSinkPort,
    RenovationSheetInputPort,
    SheetRasterPort,
)

# El método por puntos nunca busca cruces: la imagen se abre solo para comprobar sus sha256 y
# leer sus dimensiones, con la puntuación por defecto de `DetectionParams`.
_UNUSED_MIN_SCORE = DetectionParams().min_score


@dataclass(frozen=True)
class FitRenovationSheetByPoints:
    curated: RenovationSheetInputPort
    rasters: SheetRasterPort
    datum: DatumTransformPort
    sink: RenovationFitSinkPort

    def assess(self, unit_id: str) -> PointFitReport:
        """Pasos 1-7: el informe, sin escribir nada."""
        spec = self.curated.read_point_sheet(unit_id)
        points = self.curated.read_control_points(unit_id)
        checks = self.curated.read_check_points(unit_id)
        readings = self.curated.read_margin_readings(unit_id)
        approval = self.curated.read_approval(unit_id)
        self.curated.check_provenance(spec)
        if approval is not None and approval.unit_id != unit_id:
            raise CuratedSheetFormatError("aprobacion.json", "unit_id no es el de la unidad")

        raster = self.rasters.open(spec.pdf, spec.pdf_sha256, spec.image_sha256, _UNUSED_MIN_SCORE)
        info = raster.info
        if info.width_px != spec.image_width_px:
            raise InvalidSheetSpecError("hoja.json: imagen_ancho_px no coincide con la imagen")
        if info.height_px != spec.image_height_px:
            raise InvalidSheetSpecError("hoja.json: imagen_alto_px no coincide con la imagen")
        width, height = info.width_px, info.height_px
        for point in points:
            if point.pixel.col > width or point.pixel.row > height:
                raise InvalidControlPointError(f"{point.point_id}: cae fuera de la imagen")
        for check_point in checks:
            if check_point.pixel.col > width or check_point.pixel.row > height:
                raise InvalidCheckPointError(f"{check_point.point_id}: cae fuera de la imagen")
        for reading in readings:
            if reading.pixel.col > width or reading.pixel.row > height:
                raise InvalidMarginReadingError(f"{reading.reading_id}: cae fuera de la imagen")

        check_independence(points, checks, spec.scale_denominator)
        fit, fit_issue = fit_control_points(points, width, height)
        check = check_point_residuals(fit, checks)

        declared: DeclaredCrs = spec.declared_crs
        margin: MarginCheck
        if fit is not None and readings:
            query = margin_query_points(fit.transform, readings)
            query_25830 = {
                crs: self.datum.to_etrs89(query, crs) for crs in (declared, other_crs(declared))
            }
            margin = classify_margin(
                fit.transform, readings, query_25830, declared, spec.scale_denominator
            )
        else:
            margin = classify_margin(
                fit.transform if fit is not None else None,
                readings,
                {},
                declared,
                spec.scale_denominator,
            )

        hull = convex_hull([p.pixel for p in retained_points(points)])
        verdict = check_point_sheet_acceptable(spec, points, fit, fit_issue, check, margin)
        operation = self.datum.operation(declared)
        fingerprint = point_sheet_fingerprint(spec, points, checks, readings, operation)
        return PointFitReport(
            spec=spec,
            control_points=points,
            check_points=checks,
            margin_readings=readings,
            fit=fit,
            fit_issue=fit_issue,
            check=check,
            margin=margin,
            hull_px=hull,
            verdict=verdict,
            fingerprint=fingerprint,
            approval=approval_state(approval, fingerprint),
            approved_fingerprint=approval.fingerprint_sha256 if approval is not None else None,
            image=info,
            datum=operation,
        )

    def write(self, report: PointFitReport) -> str:
        return self.sink.write_points(report)
