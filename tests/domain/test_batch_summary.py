"""Entidades y formato del resumen de tanda (historia #965, ADR 0166)."""

import json
from datetime import date

import pytest

from parcel_intel.domain.batch_summary import (
    BatchSummary,
    MunicipalityLoad,
    SourceCheck,
    declared_review_hours,
    render_summary_json,
    render_summary_markdown,
    review_hours,
)


def _load(indicios: int | None, stretches: int | None) -> MunicipalityLoad:
    return MunicipalityLoad("28040", "Ciempozuelos", 5, indicios, stretches, 2)


def test_horas_por_tramo_redondeadas_a_la_media_hora() -> None:
    assert review_hours(_load(10, 50), 3.0) == 2.5
    assert review_hours(_load(10, 46), 3.0) == 2.5  # 2,3 h -> 2,5
    assert review_hours(_load(10, 40), 3.0) == 2.0


def test_sin_tramos_se_usan_los_indicios_y_sin_nada_no_hay_dato() -> None:
    assert review_hours(_load(60, None), 2.0) == 2.0
    assert review_hours(_load(None, None), 2.0) is None
    assert review_hours(_load(None, 0), 2.0) == 0.0


def test_horas_con_el_ritmo_declarado() -> None:
    assert declared_review_hours(_load(250, None), 100.0) == 2.5
    assert declared_review_hours(_load(None, 10), 100.0) is None


def test_un_ritmo_exige_su_fuente() -> None:
    with pytest.raises(ValueError, match="fuente"):
        BatchSummary("t", (), (), 2.0, None)
    with pytest.raises(ValueError, match="positivos"):
        BatchSummary("t", (), (), 0.0, "x")


def test_estado_de_fuente_cerrado() -> None:
    with pytest.raises(ValueError, match="desconocido"):
        SourceCheck("s", "28040", "quiza", None, None, "x")  # type: ignore[arg-type]


def test_render_estable_y_sin_dato_explicito() -> None:
    summary = BatchSummary(
        "lote-1",
        (
            SourceCheck("idem_vias_pecuarias", "28040", "cubre", date(2026, 12, 24), "u", "9 vías"),
            SourceCheck("vuelo:1975", "28040", "no_legible", None, None, "sin manifiesto | de"),
        ),
        (_load(None, None), _load(8, 4)),
        3.0,
        "cita",
        100.0,
    )
    markdown = render_summary_markdown(summary)
    assert markdown == render_summary_markdown(summary)
    assert "| 28040 | idem_vias_pecuarias | cubre | 2026-12-24 | u | 9 vías |" in markdown
    assert "sin manifiesto / de" in markdown
    assert "sin dato" in markdown
    assert "Ritmo declarado por el fundador (no medido)" in markdown
    document = json.loads(render_summary_json(summary))
    assert document["carga"][0]["horas_con_ritmo_por_tramo"] is None
    assert document["carga"][1]["indicios"] == 8
    assert render_summary_json(summary).endswith("}\n")
