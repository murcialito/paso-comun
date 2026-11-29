"""Tests unitarios de la ficha de inventario del dossier (historia #289), con datos sintéticos."""

import math
from decimal import ROUND_HALF_UP, Decimal

import pytest

from parcel_intel.domain.dossier_inventory import (
    COORDINATES_TEXT,
    INVENTORY_TEXTS,
    MAX_INVENTORY_CONNECTIONS,
    STRETCH_X_RANGE_M,
    STRETCH_Y_RANGE_M,
    InventoryConnection,
    InventorySheet,
    InventoryWidth,
    InventoryWidthEntry,
    InventoryWidthValue,
    compute_inventory_text_hash,
    coordinates_text,
    format_coordinate_m,
    format_length_m,
    inventory_text_fingerprint,
    length_text,
    parts_text,
    round_half_up,
    start_end_points,
    stretch_length_m,
)
from parcel_intel.domain.dossier_validation import InvalidDossierError
from tests.fixtures.dossier.sintetico import TRAZADO_TRES_PARTES, inventario_completo

UNA_PARTE = (((450000.0, 4435000.0), (450100.0, 4435000.0)),)


def test_longitud_de_tres_partes_sin_huecos() -> None:
    assert stretch_length_m(TRAZADO_TRES_PARTES) == 1713.0
    assert length_text(TRAZADO_TRES_PARTES) == "1.713,0 m, medida sobre el trazado del tramo"


def test_longitud_de_una_parte_de_dos_puntos_y_diagonal() -> None:
    assert stretch_length_m(UNA_PARTE) == 100.0
    diagonal = (((450000.0, 4435000.0), (450003.0, 4435004.0), (450006.0, 4435008.0)),)
    assert stretch_length_m(diagonal) == 10.0


def test_inicio_y_fin_en_el_orden_de_entrada() -> None:
    start, end = start_end_points(TRAZADO_TRES_PARTES)
    assert start == (450000.0, 4435000.0)
    assert end == (451012.0, 4436005.0)
    reversed_parts = tuple(reversed(TRAZADO_TRES_PARTES))
    assert start_end_points(reversed_parts) == ((451000.0, 4436000.0), (450300.0, 4435400.0))


@pytest.mark.parametrize(
    ("value", "expected"),
    [(450000.5, 450001), (4435000.49, 4435000), (0.5, 1), (-0.5, 0), (2.4999, 2), (7.0, 7)],
)
def test_redondeo_de_la_mitad_hacia_arriba(value: float, expected: int) -> None:
    assert round_half_up(value) == expected
    assert format_coordinate_m(value) == str(expected)


def test_coordenadas_sin_separador_de_miles() -> None:
    assert coordinates_text((450000.5, 4435000.49)) == "X: 450001 m · Y: 4435000 m"
    assert COORDINATES_TEXT == "X: {x} m · Y: {y} m"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.04, "0,0"),
        (0.05, "0,1"),
        (1234.5, "1.234,5"),
        (1713.0, "1.713,0"),
        (999.96, "1.000,0"),
        (1234567.25, "1.234.567,3"),
        (12.0, "12,0"),
    ],
)
def test_formato_de_longitud(value: float, expected: str) -> None:
    assert format_length_m(value) == expected


def test_formato_de_longitud_redondea_sobre_el_float() -> None:
    """La fe de erratas de la issue decía que 12,35 da «12,3»; en coma flotante
    `12.35 * 10` es exactamente 123,5 y da «12,4» (lo que decía el diseño original). Se
    comprueba contra `Decimal` para todos los valores de dos decimales acabados en 5 hasta
    1.000 m, y un valor calculado justo por debajo de la mitad baja."""
    assert 12.35 * 10 == 123.5
    assert format_length_m(12.35) == "12,4"
    for hundredths in range(5, 100_000, 10):
        text = f"{hundredths // 100}.{hundredths % 100:02d}"
        expected = Decimal(text).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        whole, _, decimal = str(expected).partition(".")
        assert format_length_m(float(text)) == f"{int(whole):,}".replace(",", ".") + f",{decimal}"
    below = 1.005 * 10
    assert below < 10.05
    assert format_length_m(below) == "10,0"


def test_numero_de_partes() -> None:
    assert parts_text(UNA_PARTE) == "1 parte"
    assert parts_text(TRAZADO_TRES_PARTES) == "3 partes"


@pytest.mark.parametrize(
    "stretch",
    [
        (),
        ((),),
        (((450000.0, 4435000.0),),),
        (((450000.0, 4435000.0), (450100.0, 4435000.0)), ((450100.0, 4435000.0),)),
        (((math.nan, 4435000.0), (450100.0, 4435000.0)),),
        (((450000.0, -math.inf), (450100.0, 4435000.0)),),
        (((False, 4435000.0), (450100.0, 4435000.0)),),
        (((450000.0, 4435000.0, 0.0), (450100.0, 4435000.0)),),
    ],
)
def test_trazados_invalidos(stretch: object) -> None:
    with pytest.raises(InvalidDossierError) as caught:
        InventorySheet(stretch_m=stretch)  # type: ignore[arg-type]
    assert caught.value.field.startswith("inventario: trazado")


def test_guarda_de_rango_inclusiva() -> None:
    corners = (
        (STRETCH_X_RANGE_M[0], STRETCH_Y_RANGE_M[0]),
        (STRETCH_X_RANGE_M[1], STRETCH_Y_RANGE_M[1]),
    )
    assert InventorySheet(stretch_m=(corners,))
    for bad in (
        (STRETCH_X_RANGE_M[0] - 1, 4435000.0),
        (STRETCH_X_RANGE_M[1] + 1, 4435000.0),
        (450000.0, STRETCH_Y_RANGE_M[0] - 1),
        (450000.0, STRETCH_Y_RANGE_M[1] + 1),
    ):
        with pytest.raises(InvalidDossierError) as caught:
            InventorySheet(stretch_m=(((450000.0, 4435000.0), bad),))
        assert caught.value.field == "inventario: trazado, parte 1, punto 2"
        assert caught.value.reason == "fuera del rango de EPSG:25830"


def test_codigo_vacio_o_no_texto() -> None:
    for code in ("", "   ", 7):
        with pytest.raises(InvalidDossierError, match="inventario: código"):
            InventorySheet(UNA_PARTE, inventory_code=code)  # type: ignore[arg-type]


def test_conexiones() -> None:
    assert InventorySheet(
        UNA_PARTE,
        connections=tuple(
            InventoryConnection("red_ign", f"C {k}") for k in range(MAX_INVENTORY_CONNECTIONS)
        ),
    )
    with pytest.raises(InvalidDossierError, match="no es un InventoryConnection"):
        InventorySheet(UNA_PARTE, connections=("texto",))  # type: ignore[arg-type]
    with pytest.raises(InvalidDossierError, match="debe ser una tupla"):
        InventorySheet(UNA_PARTE, connections=[])  # type: ignore[arg-type]
    with pytest.raises(InvalidDossierError, match="pasa de 200"):
        InventoryConnection("via_pecuaria", "x" * 201)
    with pytest.raises(InvalidDossierError, match="localizador|referencia"):
        InventoryConnection("via_pecuaria", "Ver https://example.invalid/?parcela=3")


def test_anchura_oficial() -> None:
    """Forma de #290 (ADR 0077); los casos finos están en `test_inventory_official_width.py`."""
    texto = "10 m según la orden BOE-A-9999-1"
    with pytest.raises(InvalidDossierError, match="atribución, línea 2"):
        InventoryWidthValue("orden", texto, None, ("Fuente", " "))
    with pytest.raises(InvalidDossierError, match="anchura oficial"):
        InventoryWidthValue("orden", "", None, ("Fuente",))
    with pytest.raises(InvalidDossierError, match="no es un InventoryWidth"):
        InventorySheet(UNA_PARTE, official_width="10 m")  # type: ignore[arg-type]
    # La cita literal de la ley no pasa el filtro de palabras vetadas: es un literal.
    assert InventoryWidthValue("ley", "Máximo de la ley", "literal con ilegal citado", ("F",))
    value = InventoryWidthValue("orden", texto, None, ("Fuente",))
    assert InventoryWidth((InventoryWidthEntry(None, None, None, (value,)),))


def test_ficha_completa_es_valida() -> None:
    sheet = inventario_completo()
    assert len(sheet.connections) == 2
    assert {c.kind for c in sheet.connections} == {"via_pecuaria", "red_ign"}


def test_huella_de_los_textos() -> None:
    fingerprint = inventory_text_fingerprint()
    lines = fingerprint.split("\n")
    assert len(lines) == len(INVENTORY_TEXTS)
    assert lines == sorted(lines)
    assert all("|" in line for line in lines)
    assert len(compute_inventory_text_hash()) == 64
    assert compute_inventory_text_hash() == compute_inventory_text_hash()
