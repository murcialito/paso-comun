"""Dominio del encaje por puntos de control sobre PNOA (historia #384): entidades, reparto,
independencia, margen, envolvente, veredicto y huella. Sin PDF ni pyproj."""

import math
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    DatumOperation,
    DeclaredCrs,
    DetectionParams,
    InvalidCheckPointError,
    InvalidSheetSpecError,
    PixelPoint,
    SheetSpec,
    UndeclaredCrsError,
)
from parcel_intel.domain.renovation_sheet_points import (
    InvalidControlPointError,
    InvalidMarginReadingError,
    MarginCheck,
    MarginReading,
    PointCheck,
    PointSheetSpec,
    SheetControlPoint,
    check_independence,
    check_point_residuals,
    check_point_sheet_acceptable,
    classify_margin,
    convex_hull,
    fit_control_points,
    margin_query_points,
    point_sheet_fingerprint,
    spread_ratio,
)

TRUTH = AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, -0.635)
WIDTH, HEIGHT = 3200, 2400
PIXELS = [
    (400.0, 350.0),
    (1600.0, 300.0),
    (2850.0, 420.0),
    (300.0, 1250.0),
    (1650.0, 1150.0),
    (2950.0, 1300.0),
    (450.0, 2100.0),
    (1500.0, 2150.0),
]
OPERATION = DatumOperation("op", 1.5)


def _spec(**changes: object) -> PointSheetSpec:
    spec = PointSheetSpec(
        unit_id="99999-2R-A",
        municipality_code="99999",
        product="2R",
        polygon=1,
        sheet_label="A",
        pdf="h.pdf",
        pdf_sha256="a" * 64,
        image_sha256="b" * 64,
        image_width_px=WIDTH,
        image_height_px=HEIGHT,
        provenance_file="p.json",
        accessed_at=date(2026, 11, 29),
        scale_denominator=5000,
        declared_crs="EPSG:23030",
        fitted_by="persona",
        fitted_at=datetime(2026, 11, 29, tzinfo=UTC),
    )
    return replace(spec, **changes)  # type: ignore[arg-type]


def _points(
    pixels: list[tuple[float, float]] = PIXELS, transform: AffineTransform = TRUTH
) -> tuple[SheetControlPoint, ...]:
    return tuple(
        SheetControlPoint(
            point_id=f"P{k:02d}",
            pixel=PixelPoint(col, row),
            target_25830=transform.apply(col, row),
            coordinate_source="PNOA 2009",
            detail="cruce_caminos",
            status="retenido",
            discard_reason=None,
        )
        for k, (col, row) in enumerate(pixels, start=1)
    )


def _checks(offset: float = 0.0) -> tuple[CheckPoint, ...]:
    out = []
    for k, (col, row) in enumerate([(1000.0, 800.0), (2300.0, 1700.0), (900.0, 1750.0)], 1):
        x, y = TRUTH.apply(col, row)
        out.append(CheckPoint(f"K{k:02d}", PixelPoint(col, row), (x + offset, y), "PNOA 2023"))
    return tuple(out)


def _no_margin() -> MarginCheck:
    return classify_margin(TRUTH, (), {}, "EPSG:23030", 5000)


# --- entidades ------------------------------------------------------------------------------


def test_la_cabecera_comun_conserva_los_mensajes_de_308() -> None:
    with pytest.raises(UndeclaredCrsError):
        _spec(declared_crs="EPSG:4326")
    with pytest.raises(InvalidSheetSpecError, match="unit_id debe ser"):
        _spec(unit_id="99999-2R-B")
    with pytest.raises(InvalidSheetSpecError, match="escala debe ser un entero de 1000 a 10000"):
        _spec(scale_denominator=50)
    with pytest.raises(InvalidSheetSpecError, match="encajado_por"):
        _spec(fitted_by="no válido")
    # SheetSpec (cuadrícula) sigue validando lo suyo detrás de la cabecera común.
    spec = _spec()
    with pytest.raises(InvalidSheetSpecError, match="paso_rejilla_m"):
        SheetSpec(
            unit_id=spec.unit_id,
            municipality_code=spec.municipality_code,
            product=spec.product,
            polygon=spec.polygon,
            sheet_label=spec.sheet_label,
            pdf=spec.pdf,
            pdf_sha256=spec.pdf_sha256,
            image_sha256=spec.image_sha256,
            image_width_px=spec.image_width_px,
            image_height_px=spec.image_height_px,
            provenance_file=spec.provenance_file,
            accessed_at=spec.accessed_at,
            scale_denominator=spec.scale_denominator,
            declared_crs=spec.declared_crs,
            grid_step_m=5,
            detection=DetectionParams(),
            fitted_by=spec.fitted_by,
            fitted_at=spec.fitted_at,
        )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"point_id": "X01"}, "punto_id"),
        ({"pixel": PixelPoint(-1.0, 3.0)}, "col y row"),
        ({"target_25830": (4437000.0, 467000.0)}, "fuera del rango"),
        ({"coordinate_source": "Catastro 2005"}, "fuente_coordenada"),
        ({"detail": "texto libre"}, "detalle"),
        ({"status": "otro"}, "estado"),
        ({"status": "descartado"}, "motivo_descarte obligatorio"),
        ({"discard_reason": "dudoso_en_hoja"}, "motivo_descarte debe ir vacío"),
    ],
)
def test_punto_de_control_no_valido(changes: dict[str, object], message: str) -> None:
    [point] = _points(PIXELS[:1])
    with pytest.raises(InvalidControlPointError, match=message):
        replace(point, **changes)  # type: ignore[arg-type]


def test_lectura_del_margen_no_valida() -> None:
    good = MarginReading("M01", "E", PixelPoint(600.0, 0.0), 467000.0)
    with pytest.raises(InvalidMarginReadingError, match="lectura_id"):
        replace(good, reading_id="K01")
    with pytest.raises(InvalidMarginReadingError, match="eje"):
        replace(good, axis="X")  # type: ignore[arg-type]
    with pytest.raises(InvalidMarginReadingError, match="valor fuera de rango para el eje E"):
        replace(good, value=4437000.0)
    with pytest.raises(InvalidMarginReadingError, match="valor fuera de rango para el eje N"):
        replace(good, axis="N")
    with pytest.raises(InvalidMarginReadingError, match="col y row"):
        replace(good, pixel=PixelPoint(math.nan, 0.0))


# --- reparto y ajuste -----------------------------------------------------------------------


def test_reparto() -> None:
    assert spread_ratio([PixelPoint(c, r) for c, r in PIXELS]) == pytest.approx(0.67, abs=0.05)
    line = [PixelPoint(c, 0.75 * c) for c in (0.0, 100.0, 300.0)]
    assert spread_ratio(line) == pytest.approx(0.0, abs=1e-6)
    assert spread_ratio([PixelPoint(1, 1)] * 4) == 0.0
    assert spread_ratio([PixelPoint(1, 1)]) == 0.0
    square = [PixelPoint(0, 0), PixelPoint(10, 0), PixelPoint(0, 10), PixelPoint(10, 10)]
    assert spread_ratio(square) == pytest.approx(1.0)


def test_ajuste_exacto_sin_descarte_automatico() -> None:
    points = _points()
    outlier = replace(
        points[0], target_25830=(points[0].target_25830[0] + 30, points[0].target_25830[1])
    )
    fit, issue = fit_control_points((outlier, *points[1:]), WIDTH, HEIGHT)
    assert issue is None and fit is not None
    assert fit.n_retained == 8  # nadie descarta al atípico: lo hace una persona
    fit, issue = fit_control_points(points, WIDTH, HEIGHT)
    assert issue is None and fit is not None
    assert fit.rmse_m == pytest.approx(0.0, abs=1e-6)
    assert fit.quadrants == 4 and fit.rotation_deg == pytest.approx(0.0, abs=1e-9)
    assert [r.point_id for r in fit.residuals] == [f"P{k:02d}" for k in range(1, 9)]


def test_descartados_no_entran_en_el_ajuste() -> None:
    points = list(_points())
    points[0] = replace(
        points[0],
        target_25830=(points[0].target_25830[0] + 50, points[0].target_25830[1]),
        status="descartado",
        discard_reason="detalle_cambiado",
    )
    fit, _ = fit_control_points(points, WIDTH, HEIGHT)
    assert fit is not None and fit.n_retained == 7 and fit.rmse_m < 1e-6


def test_degeneracion_sin_excepcion() -> None:
    fit, issue = fit_control_points(_points(PIXELS[:5]), WIDTH, HEIGHT)
    assert fit is None and issue == "sin ajuste: menos de 6 puntos retenidos: 5"


# --- independencia y comprobación -----------------------------------------------------------


def test_independencia_contra_retenidos_y_descartados() -> None:
    points = _points()
    near = CheckPoint(
        "K02",
        points[4].pixel,
        (points[4].target_25830[0] + 4.9, points[4].target_25830[1]),
        "PNOA 2023",
    )
    with pytest.raises(InvalidCheckPointError) as error:
        check_independence(points, (near,), 5000)
    assert str(error.value) == "K02: no es independiente de P05 (a menos de 1 mm de papel)"
    discarded = replace(points[4], status="descartado", discard_reason="dudoso_en_pnoa")
    with pytest.raises(InvalidCheckPointError, match="P05"):
        check_independence((discarded,), (near,), 5000)
    far = replace(near, target_25830=(points[4].target_25830[0] + 5.0, points[4].target_25830[1]))
    check_independence(points, (far,), 5000)  # a 5 m justos ya no está «a menos de»
    check_independence(points, (near,), 1000)  # a 1:1000 el límite es 1 m


def test_residuos_de_la_comprobacion() -> None:
    fit, _ = fit_control_points(_points(), WIDTH, HEIGHT)
    check = check_point_residuals(fit, _checks(offset=2.0))
    assert check.n == 3 and check.rmse_m == pytest.approx(2.0) and check.max_m == pytest.approx(2.0)
    assert [r.point_id for r in check.residuals] == ["K01", "K02", "K03"]
    assert check_point_residuals(None, _checks()) == PointCheck(3, None, None, ())
    assert check_point_residuals(fit, ()) == PointCheck(0, None, None, ())


# --- margen ---------------------------------------------------------------------------------


def _readings() -> tuple[MarginReading, ...]:
    return (
        MarginReading("M01", "E", PixelPoint(600.0, 0.0), TRUTH.apply(600.0, 0.0)[0]),
        MarginReading("M02", "N", PixelPoint(0.0, 600.0), TRUTH.apply(0.0, 600.0)[1]),
    )


def _shift(
    points: tuple[tuple[float, float], ...], dx: float, dy: float
) -> tuple[tuple[float, float], ...]:
    return tuple((x + dx, y + dy) for x, y in points)


def test_puntos_del_rotulo() -> None:
    readings = _readings()
    q = margin_query_points(TRUTH, readings)
    assert q[0] == (readings[0].value, TRUTH.apply(600.0, 0.0)[1])
    assert q[1] == (TRUTH.apply(0.0, 600.0)[0], readings[1].value)


@pytest.mark.parametrize(
    ("declared_shift", "alternative_shift", "state"),
    [
        ((0.0, 0.0), (-109.4, -207.6), "confirmada"),
        ((109.4, 207.6), (0.0, 0.0), "contradicha"),
        ((300.0, 0.0), (190.6, -207.6), "incompatible"),
        ((10.0, 10.0), (-20.0, -20.0), "incompatible"),
    ],
)
def test_estados_del_margen(
    declared_shift: tuple[float, float], alternative_shift: tuple[float, float], state: str
) -> None:
    readings = _readings()
    q = margin_query_points(TRUTH, readings)
    query: dict[DeclaredCrs, tuple[tuple[float, float], ...]] = {
        "EPSG:23030": _shift(q, *declared_shift),
        "EPSG:25830": _shift(q, *alternative_shift),
    }
    margin = classify_margin(TRUTH, readings, query, "EPSG:23030", 5000)
    assert margin.state == state and margin.tolerance_m == 50.0
    by_id = {r.reading_id: r for r in margin.residuals}
    assert by_id["M01"].declared_m == pytest.approx(-declared_shift[0])
    assert by_id["M02"].alternative_m == pytest.approx(-alternative_shift[1])


def test_margen_incompatible_nombra_las_lecturas_y_el_caso_de_las_dos() -> None:
    readings = _readings()
    q = margin_query_points(TRUTH, readings)
    query: dict[DeclaredCrs, tuple[tuple[float, float], ...]] = {
        "EPSG:23030": _shift(q, 300.0, 0.0),
        "EPSG:25830": _shift(q, 190.6, -207.6),
    }
    margin = classify_margin(TRUTH, readings, query, "EPSG:23030", 5000)
    assert margin.outside == ("M01",) and margin.reason == "fuera de tolerancia: M01"
    both = classify_margin(TRUTH, readings, {"EPSG:23030": q, "EPSG:25830": q}, "EPSG:23030", 5000)
    assert both.state == "incompatible" and both.reason == "compatible con las dos hipótesis"
    verdict = check_point_sheet_acceptable(
        _spec(),
        _points(),
        *fit_control_points(_points(), WIDTH, HEIGHT),
        check_point_residuals(fit_control_points(_points(), WIDTH, HEIGHT)[0], _checks()),
        both,
    )
    assert verdict.reasons == (
        "las lecturas del margen no distinguen las hipótesis (tolerancia 50.00 m): "
        "compatible con las dos",
    )


def test_margen_no_comprobado() -> None:
    readings = _readings()
    assert classify_margin(None, readings, {}, "EPSG:23030", 5000).reason == "sin ajuste"
    assert classify_margin(TRUTH, (), {}, "EPSG:23030", 5000).reason == "sin lecturas del margen"
    q = margin_query_points(TRUTH, readings[1:])
    only_n = classify_margin(
        TRUTH, readings[1:], {"EPSG:23030": q, "EPSG:25830": q}, "EPSG:23030", 5000
    )
    assert only_n.state == "no_comprobada" and only_n.reason == "falta una lectura del eje E"
    assert len(only_n.residuals) == 1


# --- envolvente -----------------------------------------------------------------------------


def test_envolvente_convexa() -> None:
    square = [PixelPoint(0, 0), PixelPoint(10, 0), PixelPoint(10, 10), PixelPoint(0, 10)]
    inner = [PixelPoint(5, 5), PixelPoint(5, 0), PixelPoint(0, 0)]  # interior, lado y repetido
    hull = convex_hull(square + inner)
    assert hull == (PixelPoint(0, 0), PixelPoint(10, 0), PixelPoint(10, 10), PixelPoint(0, 10))
    assert convex_hull([PixelPoint(1, 1), PixelPoint(1, 1)]) == (PixelPoint(1, 1),)
    assert len(convex_hull([PixelPoint(c, r) for c, r in PIXELS])) == 7


# --- veredicto ------------------------------------------------------------------------------


def test_veredicto_aceptable_y_orden_de_los_motivos() -> None:
    points = _points()
    fit, issue = fit_control_points(points, WIDTH, HEIGHT)
    good = check_point_sheet_acceptable(
        _spec(), points, fit, issue, check_point_residuals(fit, _checks()), _no_margin()
    )
    assert good.ok and good.reasons == ()

    # Tres retenidos en una banda y dos descartados: todos los motivos, en orden.
    few = list(_points([(100.0, 100.0), (200.0, 110.0), (300.0, 100.0)]))
    few += [
        replace(p, point_id=f"P{k:02d}", status="descartado", discard_reason="dudoso_en_hoja")
        for k, p in enumerate(_points(PIXELS[:2]), start=4)
    ]
    fit, issue = fit_control_points(few, WIDTH, HEIGHT)
    verdict = check_point_sheet_acceptable(
        _spec(), few, fit, issue, check_point_residuals(fit, _checks()[:1]), _no_margin()
    )
    assert verdict.reasons == (
        "sin ajuste: menos de 6 puntos retenidos: 3",
        "retenidos 3 < 8",  # mínimo del perfil `aproximada` (#437); el ajuste sigue con 6
        "cuadrantes ocupados 1 < mínimo 3",
        "puntos casi alineados: reparto 0.06 < mínimo 0.20",  # sqrt(22,2 / 6666,7)
        "descartados 40.00 % > umbral 25.00 %",
        "comprobación insuficiente: 1 puntos < 3",
    )


def test_veredicto_con_ajuste_malo_y_reflejado() -> None:
    noisy = list(_points())
    for k in (0, 3, 6):
        x, y = noisy[k].target_25830
        noisy[k] = replace(noisy[k], target_25830=(x + 12.0 * (-1) ** k, y - 9.0))
    fit, issue = fit_control_points(noisy, WIDTH, HEIGHT)
    verdict = check_point_sheet_acceptable(
        _spec(), noisy, fit, issue, check_point_residuals(fit, _checks()), _no_margin()
    )
    assert any(
        r.startswith("rmse_loo ") and r.endswith("> umbral 6.00 m (encaje aproximado)")
        for r in verdict.reasons
    )
    assert any(r.startswith("residuo_max ") for r in verdict.reasons)

    mirrored = AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, 0.635)
    points = _points(transform=mirrored)
    fit, issue = fit_control_points(points, WIDTH, HEIGHT)
    verdict = check_point_sheet_acceptable(
        _spec(), points, fit, issue, PointCheck(3, 0.1, 0.1, ()), _no_margin()
    )
    assert verdict.reasons == ("hoja reflejada: revisa los puntos",)


# --- huella ---------------------------------------------------------------------------------


def test_huella_canonica() -> None:
    points, checks, readings = _points(), _checks(), _readings()
    base = point_sheet_fingerprint(_spec(), points, checks, readings, OPERATION)
    assert base == point_sheet_fingerprint(
        _spec(),
        tuple(reversed(points)),
        tuple(reversed(checks)),
        tuple(reversed(readings)),
        OPERATION,
    )
    # No entran quién ni cuándo encajó.
    assert base == point_sheet_fingerprint(
        _spec(fitted_by="otra", fitted_at=datetime(2027, 1, 1, tzinfo=UTC)),
        points,
        checks,
        readings,
        OPERATION,
    )
    changed = [
        point_sheet_fingerprint(
            _spec(declared_crs="EPSG:25830"), points, checks, readings, OPERATION
        ),
        point_sheet_fingerprint(_spec(), points[1:], checks, readings, OPERATION),
        point_sheet_fingerprint(_spec(), points, checks[1:], readings, OPERATION),
        point_sheet_fingerprint(_spec(), points, checks, readings[1:], OPERATION),
        point_sheet_fingerprint(_spec(), points, checks, readings, DatumOperation("otra", 1.5)),
    ]
    assert len({base, *changed}) == 6
