"""Cita del callejero oficial (historia #625): coincidencia, fila, marca y excepción exacta."""

import dataclasses
from datetime import date

import pytest

from parcel_intel.domain import street_directory_citation as module
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_NOTICE,
    STREET_CITATION_TEXT,
    STREET_CITATION_THRESHOLDS,
    CitableStreetRoad,
    LineProximity,
    StreetCitationNotPublishableError,
    StreetCitationThresholds,
    check_published_street_citation,
    match_street_road,
    publish_street_citation,
    street_citation_notes,
    street_citation_texts_approved,
    without_approved_street_citation,
)
from tests.convergence_support import empty_street_layer

LINE = MultiLineGeometry((((0.0, 0.0), (1.0, 0.0)),), 25830)


def _road(cdvial: str, name: str) -> CitableStreetRoad:
    return CitableStreetRoad(cdvial, name, RoadCriterion.TYPE, LINE)


def test_umbrales_y_validacion() -> None:
    assert STREET_CITATION_THRESHOLDS == StreetCitationThresholds(10.0, 0.5, 50.0)
    with pytest.raises(ValueError):
        StreetCitationThresholds(distance_m=0.0)
    with pytest.raises(ValueError):
        StreetCitationThresholds(min_fraction=1.5)


def test_coincidencia_en_el_umbral_exacto() -> None:
    roads = [_road("04300001", "A")]
    assert match_street_road(100.0, roads, LineProximity((50.0,), 50.0)) is not None
    assert match_street_road(100.0, roads, LineProximity((49.99,), 49.99)) is None
    assert match_street_road(101.0, roads, LineProximity((50.0,), 50.0)) is None  # < 0,5
    assert match_street_road(0.0, (), LineProximity((), 0.0)) is None


def test_exceso_de_redondeo_se_recorta_y_por_encima_falla() -> None:
    roads = [_road("04300001", "A")]
    match = match_street_road(100.0, roads, LineProximity((100.004,), 100.004))
    assert match is not None and match.union_covered_m == 100.0 and match.fraction == 1.0
    with pytest.raises(ValueError):
        match_street_road(100.0, roads, LineProximity((100.5,), 100.5))
    with pytest.raises(ValueError):
        match_street_road(100.0, roads, LineProximity((), 80.0))


def test_desempate_por_cubierto_nombre_y_cdvial() -> None:
    roads = [_road("04300003", "B"), _road("04300002", "A"), _road("04300001", "A")]
    match = match_street_road(100.0, roads, LineProximity((60.0, 60.0, 60.0), 60.0))
    assert match is not None and match.road_name == "A"
    longer = match_street_road(100.0, roads, LineProximity((70.0, 60.0, 0.0), 70.0))
    assert longer is not None and longer.road_name == "B"


def test_fila_publicable_y_barrera() -> None:
    citation = publish_street_citation(empty_street_layer())
    assert citation.year == "2026" and citation.consulted_on == date(2026, 12, 5)
    assert citation.attributions[1] == STREET_CITATION_NOTICE
    assert STREET_CITATION_NOTICE.startswith("Los datos") and STREET_CITATION_NOTICE.endswith(".")
    check_published_street_citation(citation)
    for change in ({"label": "Otro"}, {"value": "no_consta"}, {"attributions": ()}):
        with pytest.raises(StreetCitationNotPublishableError, match="no es el aprobado"):
            check_published_street_citation(dataclasses.replace(citation, **change))
    with pytest.raises(StreetCitationNotPublishableError, match="año"):
        publish_street_citation(dataclasses.replace(empty_street_layer(), data_date="sin fecha"))


def test_marca_y_excepcion_exacta(monkeypatch: pytest.MonkeyPatch) -> None:
    assert street_citation_texts_approved()
    other = TextValidation(date(2026, 12, 5), "https://example.invalid", "0" * 64)
    assert not street_citation_texts_approved(other)
    text = f"x {STREET_CITATION_TEXT} y"
    assert banned_words_in(without_approved_street_citation(text)) == ()
    assert banned_words_in(without_approved_street_citation(text + " titular")) == ("titular",)
    monkeypatch.setattr(module, "STREET_CITATION_TEXT_VALIDATION", None)
    assert not street_citation_texts_approved()
    assert without_approved_street_citation(text) == text
    with pytest.raises(StreetCitationNotPublishableError, match="visto bueno"):
        publish_street_citation(empty_street_layer())
    with pytest.raises(StreetCitationNotPublishableError, match="visto bueno"):
        street_citation_notes(empty_street_layer(), 0, 1)


def test_capa_ordenada_y_sin_repetir() -> None:
    with pytest.raises(ValueError):
        dataclasses.replace(
            empty_street_layer(), roads=(_road("04300002", "A"), _road("04300001", "B"))
        )
    with pytest.raises(ValueError):
        CitableStreetRoad("04300001", "A", RoadCriterion.TYPE, MultiLineGeometry((), 4326))
