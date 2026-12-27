"""Dominio de la importación de comprobaciones de campo (historia #658)."""

from datetime import UTC, datetime, timedelta

import pytest

from parcel_intel.domain.field_check_import import (
    FIELD_NOT_EXPORTED_REASONS,
    ExportedFieldRecord,
    FieldCheckExport,
    FieldExportSummary,
    InvalidFieldExportError,
    merge_field_check_file,
    to_field_check,
)

AT = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
ID = "a1b2c3d4e5f60718"
INDICIO = "aa00bb11cc22dd33"


def record(**changes: object) -> ExportedFieldRecord:
    values: dict[str, object] = {
        "collection": "indicios",
        "element_id": ID,
        "fingerprint": "a" * 64,
        "result": "comprobado_en_campo",
        "month": "2026-12",
        "reviewer": "ana",
        "registered_at": AT,
        "record_id": "0123456789abcdef",
        "indicio": INDICIO,
    }
    values.update(changes)
    return ExportedFieldRecord(**values)  # type: ignore[arg-type]


def summary(read: int = 1, exported: int = 1) -> FieldExportSummary:
    return FieldExportSummary(read, exported, tuple((r, 0) for r in FIELD_NOT_EXPORTED_REASONS), 0)


@pytest.mark.parametrize(
    "changes",
    [
        {"collection": "otra"},
        {"element_id": "XYZ"},
        {"result": "dudoso"},
        {"month": "2026-13"},
        {"registered_at": AT.replace(microsecond=5)},
        {"registered_at": datetime(2026, 12, 3, 10, 0, 0)},
        {"indicio": "no-es-un-id"},  # sin `indicio` solo vale en una raíz de tanda (#1081)
        {"collection": "candidatos", "element_id": "0123456789abcdef"},  # con `indicio`
    ],
)
def test_un_registro_invalido_se_rechaza(changes: dict[str, object]) -> None:
    with pytest.raises(InvalidFieldExportError):
        record(**changes)


def test_una_raiz_de_tanda_de_indicios_puede_no_llevar_indicio() -> None:
    assert record(indicio=None).indicio is None


def test_el_conjunto_valida_repetidos_instante_y_resumen() -> None:
    export = FieldCheckExport("28043", AT + timedelta(seconds=1), (record(),), summary())
    assert export.records[0].key == ("indicios", ID)
    with pytest.raises(InvalidFieldExportError, match="repetido"):
        FieldCheckExport("28043", AT, (record(), record(reviewer="ANA")), summary(2, 2))
    with pytest.raises(InvalidFieldExportError, match="posterior"):
        FieldCheckExport("28043", AT - timedelta(seconds=1), (record(),), summary())
    with pytest.raises(InvalidFieldExportError, match="no cuadra"):
        FieldCheckExport("28043", AT, (record(),), summary(1, 2))


def test_la_fusion_distingue_los_cuatro_resultados_y_el_empate() -> None:
    current = to_field_check(record(), INDICIO)
    assert current.registered_at.isoformat() == "2026-12-03T10:00:00+00:00"
    later = to_field_check(
        record(registered_at=AT + timedelta(seconds=5), month="2027-01"), INDICIO
    )
    other = to_field_check(record(element_id="b1b2c3d4e5f60718"), INDICIO)

    def outcomes(existing: list, imported: list) -> list[str]:  # type: ignore[type-arg]
        merged = merge_field_check_file("ana", existing, imported)
        return [o for _, o in merged.outcomes]

    assert outcomes([], [current]) == ["nueva"]
    assert outcomes([current], [current]) == ["sin_cambios"]
    assert outcomes([current], [later]) == ["actualizada"]
    assert outcomes([later], [current]) == ["conservada"]
    kept = merge_field_check_file("ana", [other], [current])
    assert [c.element_id for c in kept.file.checks] == sorted([ID, other.element_id])
    clash = to_field_check(record(month="2027-02"), INDICIO)
    with pytest.raises(InvalidFieldExportError, match="campo/"):
        merge_field_check_file("ana", [current], [clash])
