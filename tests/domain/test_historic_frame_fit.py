"""`domain/historic_frame_fit.py` (historia #627): invariantes, independencia, inversa, huella."""

from datetime import UTC, datetime

import pytest

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.georeferencing import AffineTransform
from parcel_intel.domain.historic_frame_fit import (
    FrameApproval,
    FrameFitSpec,
    InvalidFrameFitSpecError,
    check_frame_independence,
    frame_approval_state,
    frame_fingerprint,
    stretch_to_frame_pixels,
)
from parcel_intel.domain.renovation_sheet import (
    CheckPoint,
    InvalidApprovalError,
    InvalidCheckPointError,
    InvalidSheetSpecError,
    PixelPoint,
)
from parcel_intel.domain.renovation_sheet_points import SheetControlPoint
from tests.fixtures.fotogramas_encaje import montaje as m

AT = datetime(2026, 12, 6, tzinfo=UTC)
SHA = "a" * 64


def _spec(**changes: object) -> FrameFitSpec:
    values: dict[str, object] = {
        "municipality_code": "28043",
        "candidate_id": "0123456789abcdef",
        "flight_id": "nacional",
        "frame_code": "A-0005_0606_00K_0002",
        "image_sha256": SHA,
        "fitted_by": "revisora",
        "fitted_at": AT,
    }
    values.update(changes)
    return FrameFitSpec(**values)  # type: ignore[arg-type]


def test_spec_valida_y_clave_de_unidad() -> None:
    assert _spec().unit_key == "0123456789abcdef-nacional"


@pytest.mark.parametrize(
    "change",
    [
        {"municipality_code": "2804"},
        {"candidate_id": "XYZ"},
        {"flight_id": "otro"},
        {"frame_code": "A-0005"},
        {"image_sha256": "abc"},
        {"fitted_by": "no es usuario!"},
        {"fitted_at": datetime(2026, 12, 6)},
    ],
)
def test_spec_invalida(change: dict[str, object]) -> None:
    with pytest.raises(InvalidFrameFitSpecError):
        _spec(**change)


def test_aprobacion_invariantes() -> None:
    FrameApproval("aprobado", SHA, "revisora", AT)
    with pytest.raises(InvalidApprovalError, match="nota obligatoria"):
        FrameApproval("rechazado", SHA, "revisora", AT)
    with pytest.raises(InvalidApprovalError, match="huella"):
        FrameApproval("aprobado", "x", "revisora", AT)
    with pytest.raises(InvalidApprovalError, match="referencia catastral"):
        FrameApproval("aprobado", SHA, "revisora", AT, "0000000AB0000A0001XX")


def test_estado_de_la_aprobacion() -> None:
    approval = FrameApproval("aprobado", SHA, "revisora", AT)
    assert frame_approval_state(None, SHA) == "pendiente"
    assert frame_approval_state(approval, "b" * 64) == "caducada"
    assert frame_approval_state(approval, SHA) == "aprobada"
    rejected = FrameApproval("rechazado", SHA, "revisora", AT, "No casa.")
    assert frame_approval_state(rejected, SHA) == "rechazada"


def _control(pid: str, x: float, y: float) -> SheetControlPoint:
    return SheetControlPoint(
        pid, PixelPoint(1, 1), (x, y), "PNOA 2023", "cruce_caminos", "retenido", None
    )


def test_independencia_a_menos_de_5_m() -> None:
    controls = [_control("P01", 460000.0, 4436000.0)]
    far = CheckPoint("K01", PixelPoint(2, 2), (460010.0, 4436000.0), "PNOA 2023")
    near = CheckPoint("K02", PixelPoint(3, 3), (460004.9, 4436000.0), "PNOA 2023")
    check_frame_independence(controls, [far])
    with pytest.raises(InvalidCheckPointError, match="K02: no es independiente de P01"):
        check_frame_independence(controls, [far, near])


def test_inversa_de_la_afin_y_afin_degenerada() -> None:
    t = AffineTransform(a=1000.0, b=0.5, c=0.1, d=2000.0, e=0.1, f=-0.5)
    stretch = MultiLineGeometry(((t.apply(10, 20), t.apply(300, 40)),), 25830)
    (line,) = stretch_to_frame_pixels(t, stretch)
    assert line[0] == pytest.approx((10, 20)) and line[1] == pytest.approx((300, 40))
    flat = AffineTransform(a=0, b=1.0, c=2.0, d=0, e=2.0, f=4.0)
    with pytest.raises(InvalidSheetSpecError, match="invertible"):
        stretch_to_frame_pixels(flat, stretch)


def test_huella_depende_de_los_puntos_y_no_de_quien_encaja() -> None:
    spec = _spec()
    points = tuple(_control(f"P0{i}", 460000.0 + 20 * i, 4436000.0) for i in range(1, 4))
    base = frame_fingerprint(spec, m.WINDOW, SHA, points, ())
    assert len(base) == 64
    assert frame_fingerprint(spec, m.WINDOW, SHA, points, ()) == base
    moved = (_control("P01", 460000.5, 4436000.0), *points[1:])
    assert frame_fingerprint(spec, m.WINDOW, SHA, moved, ()) != base
    assert frame_fingerprint(spec, m.WINDOW, "c" * 64, points, ()) != base
    other = _spec(fitted_by="otra", fitted_at=datetime(2027, 1, 1, tzinfo=UTC))
    assert frame_fingerprint(other, m.WINDOW, SHA, points, ()) == base
