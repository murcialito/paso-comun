"""Clase de exactitud y perfiles de umbrales de las hojas de renovación (historia #437, enmienda
del ADR 0074): `accuracy_profile`, `ACCURACY_BY_METHOD` y las invariantes de `FittedSheet`.
El veredicto con las cifras exactas de la issue está en `tests/acceptance/test_historia_437.py`."""

from dataclasses import replace

import pytest

from parcel_intel.domain.georeferencing import AffineTransform, thresholds_m
from parcel_intel.domain.renovation_sheet import (
    ACCURACY_BY_METHOD,
    ACCURACY_CLASSES,
    FittedSheet,
    InvalidFittedSheetError,
    PixelPoint,
    accuracy_profile,
)

SENTINEL = "valor-secreto-rechazado"


def _sheet(**changes: object) -> FittedSheet:
    sheet = FittedSheet(
        unit_id="99999-2R-A",
        municipality_code="99999",
        product="2R",
        polygon=12,
        sheet_label="A",
        period=(1994, 2005),
        method="puntos_control_pnoa",
        accuracy="aproximada",
        loo_rmse_m=5.01,
        transform=AffineTransform(466612.3, 0.6363, 0.0, 4437890.7, 0.0, -0.635),
        hull_px=(PixelPoint(0, 0), PixelPoint(10, 0), PixelPoint(10, 10)),
        fingerprint="a" * 64,
        approved_fingerprint=None,
        approval="pendiente",
    )
    return replace(sheet, **changes)  # type: ignore[arg-type]


def test_perfiles_de_las_dos_clases() -> None:
    precise = accuracy_profile("precisa", 5000)
    assert (precise.loo_m, precise.max_residual_m) == (3.0, 7.0) == thresholds_m(5000)
    assert (precise.check_rmse_m, precise.check_max_m) == (None, None)
    assert (precise.min_retained, precise.min_quadrants) == (4, 3)
    assert (precise.profile_id, precise.label) == ("precisa@1", "1:5000")

    approximate = accuracy_profile("aproximada", 5000)
    assert (
        approximate.loo_m,
        approximate.max_residual_m,
        approximate.check_rmse_m,
        approximate.check_max_m,
        approximate.min_retained,
        approximate.min_quadrants,
    ) == (6.0, 9.0, 6.5, 9.0, 8, 3)
    assert (approximate.profile_id, approximate.label) == ("aproximada@1", "encaje aproximado")


def test_los_umbrales_aproximados_son_absolutos_y_los_precisos_escalan() -> None:
    assert accuracy_profile("aproximada", 25000) == accuracy_profile("aproximada", 1000)
    assert accuracy_profile("precisa", 25000).loo_m == thresholds_m(25000)[0] == 15.0
    assert accuracy_profile("precisa", 25000).label == "1:25000"


def test_clase_fuera_del_conjunto() -> None:
    with pytest.raises(ValueError, match="clase de exactitud no admitida") as error:
        accuracy_profile(SENTINEL, 5000)  # type: ignore[arg-type]
    assert SENTINEL not in str(error.value)


def test_la_clase_la_fija_el_metodo() -> None:
    assert ACCURACY_CLASSES == ("precisa", "aproximada")
    assert dict(ACCURACY_BY_METHOD) == {
        "cuadricula": "precisa",
        "puntos_control_pnoa": "aproximada",
    }


def test_fitted_sheet_valida() -> None:
    sheet = _sheet()
    assert sheet.accuracy == "aproximada" and sheet.loo_rmse_m == 5.01
    grid = _sheet(method="cuadricula", accuracy="precisa", hull_px=())
    assert grid.accuracy == "precisa"
    approved = _sheet(approval="aprobado", approved_fingerprint="a" * 64)
    assert approved.approval == "aprobado"
    assert _sheet(loo_rmse_m=0.0).loo_rmse_m == 0.0


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"accuracy": SENTINEL}, "exactitud.clase falta o no es precisa ni aproximada"),
        ({"accuracy": "precisa"}, "exactitud.clase no corresponde al método"),
        ({"method": "cuadricula"}, "exactitud.clase no corresponde al método"),
        ({"method": SENTINEL}, "metodo no admitido"),
        ({"loo_rmse_m": -0.1}, "exactitud.rmse_loo_m debe ser un número finito >= 0"),
        ({"loo_rmse_m": float("nan")}, "exactitud.rmse_loo_m"),
        ({"loo_rmse_m": float("inf")}, "exactitud.rmse_loo_m"),
        ({"loo_rmse_m": True}, "exactitud.rmse_loo_m"),
        ({"product": SENTINEL}, "producto no admitido"),
        ({"approval": "rechazado"}, "aprobacion debe ser aprobado o pendiente"),
        ({"fingerprint": SENTINEL}, "huella debe ser 64 hexadecimales"),
        ({"approved_fingerprint": SENTINEL}, "huella_aprobada debe ser 64 hexadecimales"),
        ({"approval": "aprobado"}, "huella_aprobada no coincide con huella"),
        (
            {"approval": "aprobado", "approved_fingerprint": "b" * 64},
            "huella_aprobada no coincide con huella",
        ),
        (
            {"transform": AffineTransform(float("nan"), 1, 0, 0, 0, -1)},
            "transformacion debe llevar a..f finitos",
        ),
        ({"hull_px": (PixelPoint(float("inf"), 0),)}, "envolvente_px debe llevar pares finitos"),
    ],
)
def test_fitted_sheet_rechaza_sin_repetir_el_valor(
    changes: dict[str, object], message: str
) -> None:
    with pytest.raises(InvalidFittedSheetError, match=message) as error:
        _sheet(**changes)
    assert SENTINEL not in str(error.value)
