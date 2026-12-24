"""Lo común de importar decisiones del backoffice (historia #566, CA8)."""

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from parcel_intel.domain.review_import import (
    InvalidReviewImportError,
    check_export_mode,
    is_count,
    is_utc_second,
    merge_by_instant,
)

T9 = datetime(2026, 12, 1, 9, tzinfo=UTC)
T10 = datetime(2026, 12, 1, 10, tzinfo=UTC)
T11 = datetime(2026, 12, 1, 11, tzinfo=UTC)


@dataclass(frozen=True)
class _Decision:
    decision: str
    reviewer: str
    decided_at: datetime
    mode: str


def test_utilidades_de_instante_y_conteo() -> None:
    assert is_utc_second(T9)
    assert not is_utc_second(datetime(2026, 12, 1, 9))
    assert not is_utc_second(T9.replace(microsecond=1))
    assert not is_utc_second("2026-12-01")
    assert is_count(0) and not is_count(-1) and not is_count(True) and not is_count("1")


def test_modo_simple() -> None:
    check_export_mode("x", [_Decision("aprobado", "a", T9, "simple")], "transicion")
    with pytest.raises(InvalidReviewImportError, match="x: simple con régimen doble"):
        check_export_mode("x", [_Decision("aprobado", "a", T9, "simple")], "doble")
    two = [_Decision("aprobado", "a", T9, "simple"), _Decision("aprobado", "b", T10, "simple")]
    with pytest.raises(InvalidReviewImportError, match="x: simple con más de una decisión"):
        check_export_mode("x", two, "transicion")


def test_modo_doble() -> None:
    good = [_Decision("aprobado", "a", T9, "doble"), _Decision("aprobado", "b", T10, "doble")]
    check_export_mode("x", good, "doble")
    with pytest.raises(InvalidReviewImportError, match="doble sin exactamente dos"):
        check_export_mode("x", good[:1], "doble")
    mixed = [_Decision("aprobado", "a", T9, "doble"), _Decision("rechazado", "b", T10, "doble")]
    with pytest.raises(InvalidReviewImportError, match="doble con decisiones distintas"):
        check_export_mode("x", mixed, "doble")


def test_modo_desempate_y_el_sustantivo_del_mensaje() -> None:
    group = [
        _Decision("aprobado", "a", T9, "desempate"),
        _Decision("rechazado", "b", T10, "desempate"),
        _Decision("aprobado", "murcialito", T11, "desempate"),
    ]
    check_export_mode("x", group, "doble")
    with pytest.raises(InvalidReviewImportError, match="fuera de la lista de desempate"):
        check_export_mode(
            "x", [*group[:2], _Decision("aprobado", "otra", T11, "desempate")], "doble"
        )
    with pytest.raises(InvalidReviewImportError, match="posterior a las dos"):
        check_export_mode(
            "x", [*group[:2], _Decision("aprobado", "murcialito", T10, "desempate")], "doble"
        )
    with pytest.raises(InvalidReviewImportError, match="sin disputa previa"):
        check_export_mode(
            "x",
            [
                _Decision("aprobado", "a", T9, "desempate"),
                _Decision("aprobado", "b", T10, "desempate"),
                group[2],
            ],
            "doble",
        )
    mixed = [_Decision("aprobado", "a", T9, "doble"), _Decision("aprobado", "b", T10, "simple")]
    with pytest.raises(InvalidReviewImportError, match="x: las decisiones del candidato tienen"):
        check_export_mode("x", mixed, "doble")
    with pytest.raises(InvalidReviewImportError, match="x: las decisiones del tramo tienen"):
        check_export_mode("x", mixed, "doble", noun="tramo")


@dataclass(frozen=True)
class _Entry:
    key: str
    value: str
    at: datetime


def _merge(
    existing: list[_Entry], imported: list[_Entry]
) -> tuple[list[str], list[tuple[str, str]]]:
    merged, outcomes = merge_by_instant(
        existing,
        imported,
        key=lambda e: e.key,
        instant=lambda e: e.at,
        same=lambda a, b: (a.value, a.at) == (b.value, b.at),
    )
    return [f"{e.key}={e.value}" for e in merged], list(outcomes)


def test_fusion_por_instante() -> None:
    existing = [
        _Entry("a", "x", T10),
        _Entry("b", "x", T10),
        _Entry("c", "x", T10),
        _Entry("z", "keep", T9),
    ]
    imported = [
        _Entry("d", "new", T10),
        _Entry("c", "later", T11),
        _Entry("b", "earlier", T9),
        _Entry("a", "x", T10),
    ]
    merged, outcomes = _merge(existing, imported)
    assert outcomes == [
        ("a", "sin_cambios"),
        ("b", "conservada"),
        ("c", "actualizada"),
        ("d", "nueva"),
    ]
    assert merged == ["a=x", "b=x", "c=later", "d=new", "z=keep"]


def test_mismo_instante_y_distinta_falla_sin_valores() -> None:
    with pytest.raises(InvalidReviewImportError) as error:
        _merge([_Entry("a", "secreto", T10)], [_Entry("a", "otro", T10)])
    assert str(error.value) == (
        "a: entrada de revisiones/ distinta con el mismo instante que la exportada"
    )


def test_carried_completa_el_grupo_y_por_persona_gana_el_exportado() -> None:
    """#944: la tabla se aplica a la unión de las copias y el grupo; por persona gana el grupo."""
    x = _Decision("aprobado", "ana-r", T9, "doble")
    y = _Decision("aprobado", "luis-r", T10, "doble")
    check_export_mode("a1", [y], "doble", carried=[x])
    with pytest.raises(InvalidReviewImportError, match="doble sin exactamente dos"):
        check_export_mode("a1", [y], "doble")
    with pytest.raises(InvalidReviewImportError, match="doble sin exactamente dos"):
        check_export_mode(
            "a1", [x], "doble", carried=[_Decision("rechazado", "Ana-R", T9, "doble")]
        )
    with pytest.raises(InvalidReviewImportError, match="doble con decisiones distintas"):
        check_export_mode(
            "a1", [y], "doble", carried=[_Decision("rechazado", "ana-r", T9, "doble")]
        )


def test_carried_en_desempate_y_en_simple() -> None:
    x = _Decision("aprobado", "ana-r", T9, "desempate")
    y = _Decision("rechazado", "luis-r", T10, "desempate")
    z = _Decision("rechazado", "murcialito", T11, "desempate")
    check_export_mode("a1", [y, z], "doble", carried=[x])
    with pytest.raises(InvalidReviewImportError, match="desempate sin exactamente tres"):
        check_export_mode("a1", [z], "doble", carried=[x])
    with pytest.raises(InvalidReviewImportError, match="simple con más de una decisión"):
        check_export_mode(
            "a1", [_Decision("aprobado", "luis-r", T10, "simple")], "transicion", carried=[x]
        )
