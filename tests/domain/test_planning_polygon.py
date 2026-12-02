import pytest

from parcel_intel.domain.planning_polygon import (
    PLANNING_LICENSE,
    PlanningCategory,
    UnknownPlanningClassificationError,
    classify_planning,
    redistribution_for_license,
)
from parcel_intel.domain.provenance import Redistribution


@pytest.mark.parametrize(
    ("general", "expected"),
    [
        ("Suelo Urbano", PlanningCategory.URBANO),
        ("Suelo Urbano No Consolidado (INCORPORADO)", PlanningCategory.URBANO),
        ("Suelo Urbano (APLAZADO)", PlanningCategory.URBANO),
        ("Suelo Urbanizable", PlanningCategory.URBANIZABLE),
        ("Suelo Urbanizable No Programado", PlanningCategory.URBANIZABLE),
        ("Suelo Apto Para Urbanizar", PlanningCategory.URBANIZABLE),
        ("Suelo No Urbanizable Común", PlanningCategory.NO_URBANIZABLE),
        ("Suelo No Urbanizable Protegido", PlanningCategory.NO_URBANIZABLE),
    ],
)
def test_clasificacion_general(general: str, expected: PlanningCategory) -> None:
    assert classify_planning(general, "") is expected


def test_parcelacion_catalogada_gana_a_la_clasificacion_general() -> None:
    detail = "No urbanizable incluido en Catalogo de parcelaciones ilegales"
    assert (
        classify_planning("Suelo No Urbanizable Común", detail)
        is PlanningCategory.PARCELACION_CATALOGADA
    )
    # con tilde también (el servicio podría corregirlo)
    assert (
        classify_planning("Suelo No Urbanizable Común", detail.replace("Catalogo", "Catálogo"))
        is PlanningCategory.PARCELACION_CATALOGADA
    )


def test_valor_desconocido_falla_en_vez_de_adivinar() -> None:
    with pytest.raises(UnknownPlanningClassificationError):
        classify_planning("Sistema General", "")
    with pytest.raises(UnknownPlanningClassificationError):
        classify_planning("", "")


def test_solo_la_licencia_leida_es_redistribuible() -> None:
    assert redistribution_for_license(PLANNING_LICENSE) is Redistribution.PUBLIC
    assert redistribution_for_license(None) is Redistribution.INTERNAL_ONLY
    assert redistribution_for_license("CC BY-NC 4.0") is Redistribution.INTERNAL_ONLY
