"""Dominio del informe del Shapefile de Catastro (historia #299). Todo sintético."""

from dataclasses import fields

import pytest

from parcel_intel.domain.cadastral_shapefile import (
    CURRENT_END_DATE,
    LABEL_EXAMPLE_LIMIT,
    LINE_CODE_DESCRIPTIONS,
    CadastralShapefileReport,
    ComparisonUnavailable,
    LabelSummary,
    LineCodeSummary,
    MunicipalityShapefileReport,
    ParcelSeriesSummary,
    SeriesComparison,
    ShapefileInventory,
    ShapefileLabelRecord,
    ShapefileLineRecord,
    ShapefileParcelRecord,
    is_current,
    is_pending,
    label_example_allowed,
    normalize_label,
    select_label_examples,
    summarize_labels,
    summarize_lines,
    summarize_parcels,
)
from parcel_intel.domain.geometry import Geometry

EMPTY = Geometry(rings=(), srid=25830)


def parcel(
    number: int | None,
    kind: str = "R",
    area: float = 10.0,
    start: int = 20200101,
    end: int = CURRENT_END_DATE,
    holes: int = 0,
    parts: int = 1,
) -> ShapefileParcelRecord:
    return ShapefileParcelRecord(
        reference="99001A99109001",
        parcel_number=number,
        kind=kind,
        declared_area_m2=area + 1,
        exterior=EMPTY,
        geometry_area_m2=area,
        hole_count=holes,
        part_count=parts,
        start_date=start,
        end_date=end,
    )


def test_vigencia_y_expediente_abierto() -> None:
    assert is_current(99999999) and not is_current(20200101)
    assert is_pending(30251010) and is_pending(30000000) and not is_pending(29991231)


def test_normalize_label_quita_tildes_y_colapsa_espacios() -> None:
    assert normalize_label("  Cañada   Real  ") == "CANADA REAL"


@pytest.mark.parametrize(
    ("text", "allowed"),
    [
        ("Camino de la Fuente", True),
        ("CAÑADA REAL", True),
        ("vereda del monte", True),
        ("Paraje El Ensayo", True),
        ("Calle Mayor", False),
        ("Camino 9012", False),
        ("Arroyo del Pol. 3", False),
        ("Casa de Camino", False),
        ("", False),
        ("Camino � raro", False),
    ],
)
def test_label_example_allowed(text: str, allowed: bool) -> None:
    assert label_example_allowed(text) is allowed


def test_select_label_examples_tope_orden_y_repetidos() -> None:
    texts = [f"Camino {chr(ord('Z') - i)}" for i in range(25)] + ["Camino Z", "Calle X"]
    examples, not_printed = select_label_examples(texts)
    assert len(examples) == LABEL_EXAMPLE_LIMIT
    assert list(examples) == sorted(examples, key=normalize_label)
    assert examples[0] == "Camino B"
    # 26 admitidos (uno repetido), 20 impresos.
    assert not_printed == 6


def test_summarize_parcels_bajas_artificio_serie_y_fechas() -> None:
    summary = summarize_parcels(
        [
            parcel(1, start=20250601),
            parcel(9001, area=9800, holes=1),
            parcel(9002, area=1300, parts=2),
            parcel(9003, area=1600, end=20200101, start=20260101),
            parcel(9004, area=600, start=30251010),
            parcel(9000, kind="X", area=99),
            parcel(9005, kind="U", area=7),
            parcel(None, area=5),
        ]
    )
    assert summary == ParcelSeriesSummary(
        records=8,
        not_current=1,
        current_by_kind=(("R", 5), ("U", 1), ("X", 1)),
        pending=1,
        artifice_9000=1,
        series_9000=3,
        series_9000_declared_area_m2=9801 + 1301 + 601,
        series_9000_geometry_area_m2=9800 + 1300 + 600,
        series_9000_with_holes=1,
        series_9000_multipart=1,
        latest_start_date=20250601,
    )


def test_summarize_parcels_vacio() -> None:
    summary = summarize_parcels([])
    assert summary.records == 0 and summary.latest_start_date is None


def test_summarize_lines_solo_vigentes_y_descripcion() -> None:
    lines = summarize_lines(
        [
            ShapefileLineRecord("060402", 100.0, CURRENT_END_DATE),
            ShapefileLineRecord("060402", 50.0, CURRENT_END_DATE),
            ShapefileLineRecord("060402", 1000.0, 20200101),
            ShapefileLineRecord("999999", 7.0, CURRENT_END_DATE),
        ]
    )
    assert lines == (
        LineCodeSummary("060402", "Margen de Camino, vía pecuaria", 2, 150.0),
        LineCodeSummary("999999", None, 1, 7.0),
    )


def test_tabla_de_codigos_de_linea_completa() -> None:
    assert len(LINE_CODE_DESCRIPTIONS) == 54
    assert LINE_CODE_DESCRIPTIONS["060404"] == "Eje de Camino, vía pecuaria"


def test_summarize_labels_cuenta_lo_no_impreso() -> None:
    summary = summarize_labels(
        [
            ShapefileLabelRecord("189803", "Camino Uno", CURRENT_END_DATE),
            ShapefileLabelRecord("189401", "Camino 12", CURRENT_END_DATE),
            ShapefileLabelRecord("189301", "Calle Mayor", CURRENT_END_DATE),
            ShapefileLabelRecord("189803", "Camino Borrado", 20200101),
        ],
        undecodable=2,
    )
    assert summary == LabelSummary(
        total=3,
        by_code=(
            ("189301", "Texto de vías públicas", 1),
            ("189401", "Texto de número de policía parcela", 1),
            ("189803", "Texto de camino", 1),
        ),
        examples=("Camino Uno",),
        allowed_not_printed=0,
        not_printed=2,
        undecodable=2,
    )


def test_registros_no_muestran_identificadores_en_repr() -> None:
    record = parcel(9001)
    assert "99001A99109001" not in repr(record) and "9001" not in repr(record)
    label = ShapefileLabelRecord("189803", "Camino Secreto", CURRENT_END_DATE)
    assert "Secreto" not in repr(label)


def test_informe_sin_campos_para_identificadores() -> None:
    """Por construcción: ninguna entidad del informe tiene un campo de referencia o rótulo libre."""
    forbidden = {"reference", "refcat", "parcel_number", "text", "owner", "nif"}
    for cls in (
        ParcelSeriesSummary,
        LineCodeSummary,
        LabelSummary,
        SeriesComparison,
        ComparisonUnavailable,
        MunicipalityShapefileReport,
    ):
        assert not {f.name for f in fields(cls)} & forbidden, cls


def _municipality(
    comparison: SeriesComparison | ComparisonUnavailable | None, problems: tuple[str, ...] = ()
) -> MunicipalityShapefileReport:
    return MunicipalityShapefileReport("99001", None, None, None, None, None, comparison, problems)


def test_has_problems() -> None:
    inventory = ShapefileInventory("x", (), ())
    assert not CadastralShapefileReport(inventory, (_municipality(None),)).has_problems
    assert CadastralShapefileReport(
        inventory, (_municipality(ComparisonUnavailable("motivo")),)
    ).has_problems
    assert CadastralShapefileReport(inventory, (_municipality(None, ("p",)),)).has_problems
    assert CadastralShapefileReport(ShapefileInventory("x", (), ("p",)), ()).has_problems
