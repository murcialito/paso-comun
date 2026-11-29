"""Dominio del encaje de las hojas de renovación (historia #308): entidades, semejanza, rejilla,
descarte, veredicto, comprobación y huella. Solo stdlib y datos inventados."""

import math
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    CheckResult,
    CrossMeasurement,
    CrossSet,
    DatumOperation,
    DeclaredCross,
    DetectionParams,
    GridCross,
    GridNode,
    InvalidAnchorsError,
    InvalidApprovalError,
    InvalidCheckPointError,
    InvalidSheetSpecError,
    PixelPoint,
    SheetApproval,
    SheetSpec,
    UndeclaredCrsError,
    approval_state,
    axes_of,
    check_anchors,
    check_residuals,
    check_sheet_acceptable,
    discard_threshold_m,
    fit_and_discard,
    grid_nodes,
    nominal_m_per_px,
    other_crs,
    pixel_of,
    preferred_hypothesis,
    refit,
    rotation_deg,
    sheet_fingerprint,
    similarity_from_anchors,
)

SECRET = "valor-secreto-rechazado"
DATUM = DatumOperation("identidad (EPSG:25830)", 0.0)
# Hoja recta de la fixture de #307: E = 466612,3 + 0,6363·col; N = 4437890,7 − 0,6350·fila.
TRUTH = AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, -0.635)


def _spec(**changes: object) -> SheetSpec:
    base = SheetSpec(
        unit_id="99999-2R-RECTA",
        municipality_code="99999",
        product="2R",
        polygon=1,
        sheet_label="RECTA",
        pdf="hoja_recta.pdf",
        pdf_sha256="a" * 64,
        image_sha256="b" * 64,
        image_width_px=3200,
        image_height_px=2400,
        provenance_file="sintetica.procedencia.json",
        accessed_at=date(2026, 11, 29),
        scale_denominator=5000,
        declared_crs="EPSG:23030",
        grid_step_m=500,
        detection=DetectionParams(),
        fitted_by="fixture-sintetica",
        fitted_at=datetime(2026, 11, 29, 10, tzinfo=UTC),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _pixel(e: float, n: float) -> PixelPoint:
    return pixel_of(TRUTH, e, n)


def _anchor(
    cross_id: str, e: float, n: float, dc: float = 15.0, dr: float = -10.0
) -> DeclaredCross:
    p = _pixel(e, n)
    return DeclaredCross(cross_id, "ancla", PixelPoint(p.col + dc, p.row + dr), (e, n))


ANCHORS = (_anchor("C01", 467000, 4436500), _anchor("C02", 468500, 4437500, -12, 20))


def _grid_crosses(
    noise: dict[tuple[int, int], tuple[float, float]] | None = None,
) -> list[GridCross]:
    crosses = []
    for i in range(4):
        for j in range(3):
            e, n = 467000 + 500 * i, 4436500 + 500 * j
            p = _pixel(e, n)
            dc, dr = (noise or {}).get((i, j), (0.0, 0.0))
            # Un ruido pequeño determinista para que los LOO no sean cero.
            dc += 0.1 * ((i + 2 * j) % 3 - 1)
            dr += 0.1 * ((2 * i + j) % 3 - 1)
            source = "ancla" if (i, j) in ((0, 0), (3, 2)) else "detectado"
            cross_id = {(0, 0): "C01", (3, 2): "C02"}.get((i, j))
            crosses.append(
                GridCross(
                    GridNode(i, j, (e, n)),
                    source,  # type: ignore[arg-type]
                    cross_id,
                    CrossMeasurement(PixelPoint(p.col + dc, p.row + dr), 0.9),
                    "retenido",
                )
            )
    return sorted(crosses, key=lambda c: (max(abs(c.node.i), abs(c.node.j)), c.node.i, c.node.j))


def _targets(crosses: list[GridCross]) -> dict[tuple[int, int], tuple[float, float]]:
    return {(c.node.i, c.node.j): c.node.declared for c in crosses}


# --- entidades ------------------------------------------------------------------------------


def test_sin_crs_declarado_admitido_falla_con_el_texto_fijo() -> None:
    with pytest.raises(UndeclaredCrsError, match="el sistema no asume ningún sistema"):
        _spec(declared_crs="EPSG:4326")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("unit_id", f"99999-2R-{SECRET}"),
        ("polygon", 0),
        ("scale_denominator", 50_000),
        ("grid_step_m", 50),
        ("pdf", f"../{SECRET}"),
        ("provenance_file", f"/{SECRET}"),
        ("pdf_sha256", SECRET),
        ("fitted_by", f"{SECRET}!"),
        ("fitted_at", datetime(2026, 11, 29)),
        ("sheet_label", f"{SECRET}/x"),
    ],
)
def test_hoja_no_valida_sin_repetir_el_valor(field: str, value: object) -> None:
    with pytest.raises(InvalidSheetSpecError) as error:
        _spec(**{field: value})
    assert SECRET not in str(error.value)


def test_deteccion_fuera_de_rango() -> None:
    with pytest.raises(InvalidSheetSpecError, match="min_score"):
        DetectionParams(min_score=0.0)
    with pytest.raises(InvalidSheetSpecError, match="arm_px"):
        DetectionParams(arm_px=0.0)


def test_cruce_declarado_y_punto_de_comprobacion() -> None:
    with pytest.raises(InvalidAnchorsError, match="cruce_id"):
        DeclaredCross("X1", "ancla", PixelPoint(1, 1), (0, 0))
    with pytest.raises(InvalidAnchorsError, match="col y row"):
        DeclaredCross("C01", "ancla", PixelPoint(-1, 1), (0, 0))
    CheckPoint("K01", PixelPoint(1, 1), (467000.0, 4437000.0), "PNOA AMS 1956-1957")
    with pytest.raises(InvalidCheckPointError, match="fuente_coordenada"):
        CheckPoint("K01", PixelPoint(1, 1), (467000.0, 4437000.0), "Catastro")
    with pytest.raises(InvalidCheckPointError, match="rango"):
        CheckPoint("K01", PixelPoint(1, 1), (-3.7, 40.1), "PNOA 2023")


def test_aprobacion_y_su_nota() -> None:
    at = datetime(2026, 11, 29, 12, tzinfo=UTC)
    SheetApproval("99999-2R-RECTA", "aprobado", "a" * 64, "persona", at)
    with pytest.raises(InvalidApprovalError, match="nota obligatoria"):
        SheetApproval("99999-2R-RECTA", "rechazado", "a" * 64, "persona", at)
    with pytest.raises(InvalidApprovalError, match="referencia catastral"):
        SheetApproval("u", "rechazado", "a" * 64, "persona", at, "ver 28043A00900001")
    with pytest.raises(InvalidApprovalError, match="200"):
        SheetApproval("u", "rechazado", "a" * 64, "persona", at, "x" * 201)
    with pytest.raises(InvalidApprovalError, match="revisado_por"):
        SheetApproval("u", "aprobado", "a" * 64, f"{SECRET}@", at)
    assert "nota" not in repr(SheetApproval("u", "rechazado", "a" * 64, "p", at, SECRET))


# --- semejanza, ejes y rejilla --------------------------------------------------------------


def test_semejanza_de_la_hoja_recta_y_sus_ejes() -> None:
    a, b = ANCHORS
    s = similarity_from_anchors(
        (_pixel(*a.coordinate), a.coordinate), (_pixel(*b.coordinate), b.coordinate)
    )
    assert s.b == pytest.approx(0.636, abs=0.002)
    assert s.f == pytest.approx(-0.636, abs=0.002)
    assert s.b * s.f - s.c * s.e < 0  # sin reflexión
    axes = axes_of(s)
    assert axes.east == pytest.approx((1.0, 0.0), abs=0.01)
    assert axes.north == pytest.approx((0.0, -1.0), abs=0.01)


def test_semejanza_girada_180_grados() -> None:
    w, h = 3200, 2400
    a, b = ANCHORS
    pa, pb = _pixel(*a.coordinate), _pixel(*b.coordinate)
    s = similarity_from_anchors(
        (PixelPoint(w - pa.col, h - pa.row), a.coordinate),
        (PixelPoint(w - pb.col, h - pb.row), b.coordinate),
    )
    assert abs(abs(rotation_deg(s)) - 180) < 0.2


def test_rotacion_menos_180_pasa_a_180() -> None:
    assert rotation_deg(AffineTransform(0, -1, 0, 0, -0.0, 1)) == 180.0


def test_rejilla_da_los_12_nodos_de_la_fixture_en_orden_canonico() -> None:
    nodes = grid_nodes(ANCHORS[0], 500, TRUTH, 3200, 2400, 49)
    assert sorted(nodes) == [(i, j) for i in range(4) for j in range(3)]
    rings = [max(abs(i), abs(j)) for i, j in nodes]
    assert rings == sorted(rings) and nodes[0] == (0, 0)


def test_rejilla_demasiado_densa() -> None:
    dense = AffineTransform(0, 100.0, 0, 4_400_000, 0, -100.0)
    with pytest.raises(InvalidSheetSpecError, match="demasiado densa"):
        grid_nodes(
            DeclaredCross("C01", "ancla", PixelPoint(0, 0), (0, 4_400_000)),
            100,
            dense,
            3200,
            2400,
            0,
        )


def test_pixel_of_es_la_inversa() -> None:
    p = pixel_of(TRUTH, *TRUTH.apply(1234.5, 678.9))
    assert (p.col, p.row) == pytest.approx((1234.5, 678.9))


# --- anclas ---------------------------------------------------------------------------------


def test_anclas_validas_y_ordenadas() -> None:
    first, second = check_anchors(_spec(), [ANCHORS[1], ANCHORS[0]], (200.0, 200.0))
    assert (first.cross_id, second.cross_id) == ("C01", "C02")
    assert nominal_m_per_px(_spec(), None) == pytest.approx(0.635)


@pytest.mark.parametrize(
    ("anchors", "message"),
    [
        ([ANCHORS[0]], "exactamente dos anclas"),
        ([ANCHORS[0], replace(ANCHORS[1], approx=ANCHORS[0].approx)], "mismo píxel"),
        ([ANCHORS[0], replace(ANCHORS[1], coordinate=ANCHORS[0].coordinate)], "misma coordenada"),
        ([ANCHORS[0], replace(ANCHORS[1], coordinate=(468501.0, 4437500.0))], "múltiplo"),
        ([ANCHORS[0], replace(ANCHORS[1], approx=PixelPoint(700, 2100))], "escala implícita"),
    ],
    ids=["una", "pixel", "coordenada", "multiplo", "escala"],
)
def test_anclas_no_validas(anchors: list[DeclaredCross], message: str) -> None:
    with pytest.raises(InvalidAnchorsError, match=message):
        check_anchors(_spec(), anchors, None)


def test_anclas_separadas_menos_de_un_paso() -> None:
    near = DeclaredCross("C02", "ancla", PixelPoint(700, 2100), (467000.0, 4436500.0 + 500))
    spec = _spec(grid_step_m=1000)
    with pytest.raises(InvalidAnchorsError, match="múltiplo|un paso"):
        check_anchors(spec, [ANCHORS[0], near], None)


# --- descarte y veredicto -------------------------------------------------------------------


def test_umbral_de_descarte() -> None:
    assert discard_threshold_m([0.1, 0.2, 0.3], 5000) == pytest.approx(1.5)
    assert discard_threshold_m([1.0, 2.0, 3.0], 5000) == pytest.approx(6.0)
    assert discard_threshold_m([], 1000) == pytest.approx(0.3)


def test_descarta_el_cruce_desplazado_y_para_en_4() -> None:
    crosses = _grid_crosses({(2, 1): (20.0, 0.0)})
    fit, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    assert fit is not None and fit.n_retained == 11 and fit.quadrants == 4
    [discarded] = [c for c in cross_set.crosses if c.status == "descartado"]
    assert (discarded.node.i, discarded.node.j) == (2, 1)
    assert discarded.discard_reason is not None
    assert discarded.discard_reason.startswith("inconsistente con la rejilla: residuo LOO ")
    assert all(c.residual_m is not None for c in cross_set.retained)
    assert fit.resolution_m_px == pytest.approx((0.6363, 0.635), abs=1e-3)


def test_un_ancla_inconsistente_para_y_se_anota() -> None:
    crosses = _grid_crosses({(3, 2): (20.0, 0.0)})
    fit, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    assert fit is not None and fit.n_retained == 12
    assert cross_set.anchor_issue == "ancla C02 inconsistente con la rejilla"


def test_con_menos_de_4_retenidos_no_hay_ajuste() -> None:
    crosses = _grid_crosses()[:3]
    fit, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    assert fit is None and len(cross_set.retained) == 3
    assert refit(cross_set, _targets(crosses), DATUM, 3200, 2400) is None


def test_con_4_retenidos_no_descarta_mas() -> None:
    crosses = [c for c in _grid_crosses({(1, 1): (30.0, 0.0)}) if c.node.i <= 1 and c.node.j <= 1]
    assert len(crosses) == 4
    fit, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    assert fit is not None and cross_set.count("descartado") == 0


def test_veredicto_acumula_todos_los_motivos_en_orden() -> None:
    crosses = _grid_crosses()
    spec = _spec()
    few = CrossSet(
        crosses=tuple(crosses[:2])
        + tuple(replace(c, status="descartado", discard_reason="x") for c in crosses[2:4]),
        anchor_issue="ancla C02 inconsistente con la rejilla",
    )
    checks = (
        CheckResult("EPSG:23030", True, 3, 230.0, 231.0),
        CheckResult("EPSG:25830", False, 3, 0.4, 0.5),
    )
    verdict = check_sheet_acceptable(None, few, spec, checks, "EPSG:25830")
    assert verdict.reasons == (
        "sin ajuste (menos de 4 cruces)",
        "retenidos 2 < 4",
        "cuadrantes ocupados 1 < mínimo 3",
        "descartados 50.00 % > umbral 25.00 %",
        "ancla C02 inconsistente con la rejilla",
        "la comprobación prefiere EPSG:25830: rmse 0.40 m frente a 230.00 m del declarado",
    )


def test_veredicto_con_metricas_por_encima_del_umbral() -> None:
    crosses = _grid_crosses()
    fit, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    assert fit is not None
    bad = replace(fit, loo_rmse_m=3.5, max_residual_m=7.5)
    verdict = check_sheet_acceptable(bad, cross_set, _spec(), (), None)
    assert verdict.reasons == (
        "rmse_loo 3.50 m > umbral 3.00 m (1:5000)",
        "residuo_max 7.50 m > umbral 7.00 m (1:5000)",
    )
    assert check_sheet_acceptable(fit, cross_set, _spec(), (), None).ok


# --- comprobación ---------------------------------------------------------------------------


def test_comprobacion_y_preferencia() -> None:
    crosses = _grid_crosses()
    fit, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    assert fit is not None
    shifted = {k: (v[0] - 109.44, v[1] - 207.56) for k, v in _targets(crosses).items()}
    alternative = refit(cross_set, shifted, DATUM, 3200, 2400)
    assert alternative is not None
    checks = [
        CheckPoint(f"K0{k}", PixelPoint(c, r), TRUTH.apply(c, r), "PNOA 2023")
        for k, (c, r) in enumerate([(500, 500), (2500, 700), (1500, 2000)], start=1)
    ]
    results = check_residuals({"EPSG:23030": fit, "EPSG:25830": alternative}, "EPSG:23030", checks)
    assert [r.crs for r in results] == ["EPSG:23030", "EPSG:25830"]
    assert results[0].declared and not results[1].declared
    assert results[0].rmse_m is not None and results[0].rmse_m < 0.5
    assert results[1].rmse_m == pytest.approx(math.hypot(109.44, 207.56), abs=0.5)
    assert preferred_hypothesis(results) == "EPSG:23030"
    two = check_residuals({"EPSG:23030": fit, "EPSG:25830": alternative}, "EPSG:23030", checks[:2])
    assert preferred_hypothesis(two) is None
    none = check_residuals({"EPSG:23030": fit, "EPSG:25830": None}, "EPSG:23030", ())
    assert all(r.rmse_m is None and r.n == 0 for r in none)
    tie = (
        CheckResult("EPSG:23030", True, 3, 1.000, 1.0),
        CheckResult("EPSG:25830", False, 3, 1.005, 1.0),
    )
    assert preferred_hypothesis(tie) is None
    assert other_crs("EPSG:23030") == "EPSG:25830" and other_crs("EPSG:25830") == "EPSG:23030"


# --- huella y aprobación --------------------------------------------------------------------


def test_huella_estable_y_sensible_a_lo_que_se_vio() -> None:
    crosses = _grid_crosses()
    _, cross_set = fit_and_discard(crosses, _targets(crosses), DATUM, 3200, 2400, 5000)
    base = sheet_fingerprint(_spec(), ANCHORS, cross_set, DATUM)
    assert base == sheet_fingerprint(_spec(), tuple(reversed(ANCHORS)), cross_set, DATUM)
    assert base == sheet_fingerprint(
        _spec(fitted_by="otra", fitted_at=datetime(2027, 1, 1, tzinfo=UTC)),
        ANCHORS,
        cross_set,
        DATUM,
    )
    second = cross_set.crosses[1]
    assert second.measurement is not None
    position = second.measurement.position
    nudged = replace(
        second,
        measurement=CrossMeasurement(PixelPoint(position.col + 0.01, position.row), 0.9),
    )
    moved = replace(cross_set, crosses=cross_set.crosses[:1] + (nudged,) + cross_set.crosses[2:])
    changes = [
        sheet_fingerprint(_spec(declared_crs="EPSG:25830"), ANCHORS, cross_set, DATUM),
        sheet_fingerprint(_spec(grid_step_m=250), ANCHORS, cross_set, DATUM),
        sheet_fingerprint(_spec(scale_denominator=4000), ANCHORS, cross_set, DATUM),
        sheet_fingerprint(
            _spec(detection=DetectionParams(min_score=0.6)), ANCHORS, cross_set, DATUM
        ),
        sheet_fingerprint(
            _spec(), (replace(ANCHORS[0], approx=PixelPoint(1, 1)), ANCHORS[1]), cross_set, DATUM
        ),
        sheet_fingerprint(_spec(), ANCHORS, moved, DATUM),
        sheet_fingerprint(_spec(), ANCHORS, cross_set, DatumOperation("otra", 1.0)),
    ]
    assert base not in changes and len(set(changes)) == len(changes)


def test_estado_de_la_aprobacion() -> None:
    at = datetime(2026, 11, 29, 12, tzinfo=UTC)
    approved = SheetApproval("u", "aprobado", "a" * 64, "persona", at)
    rejected = SheetApproval("u", "rechazado", "a" * 64, "persona", at, "no encaja")
    assert approval_state(None, "a" * 64) == "pendiente"
    assert approval_state(approved, "a" * 64) == "aprobada"
    assert approval_state(rejected, "a" * 64) == "rechazada"
    assert approval_state(approved, "b" * 64) == "caducada"
