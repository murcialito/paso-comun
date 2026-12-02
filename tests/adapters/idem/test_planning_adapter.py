from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.idem.planning_adapter import PlanningDataError, PlanningPolygonAdapter
from parcel_intel.adapters.idem.planning_parsing import (
    ALLOWED_FIELDS,
    parse_wfs_planning_polygons,
)
from parcel_intel.domain.planning_polygon import PlanningCategory
from parcel_intel.ports.errors import IncompleteWfsResponseError
from tests.municipal_planning_fixtures import EMPTY_WFS, planning_fixture_for

D1 = date(2026, 12, 2)


def test_parsing_lee_solo_la_lista_blanca() -> None:
    raw = parse_wfs_planning_polygons(planning_fixture_for("28043").read_bytes())
    assert len(raw) == 23
    assert all(set(r) >= {"record_id", "rings", "instrument"} for r in raw)
    assert all(r["rings"] for r in raw)
    assert {r["municipality_code"] for r in raw} == {"043"}
    assert "NM_AREA" not in ALLOWED_FIELDS and "DS_NOTAS" not in ALLOWED_FIELDS


def test_adapter_clasifica_y_pide_por_cd_municipio() -> None:
    seen: list[dict[str, str]] = []

    def get(url: str, params: dict[str, str]) -> bytes:
        seen.append(params)
        return planning_fixture_for("28043").read_bytes()

    polygons = PlanningPolygonAdapter(
        http_get=get, today=lambda: D1
    ).get_municipality_planning_polygons("28043")
    assert seen[0]["CQL_FILTER"] == "CD_MUNICIPIO='043'"
    assert len(polygons) == 23
    assert sum(p.category is PlanningCategory.PARCELACION_CATALOGADA for p in polygons) == 3
    assert polygons[0].approval_date == date(1985, 1, 30)


def test_adapter_municipio_sin_poligonos_da_lista_vacia() -> None:
    adapter = PlanningPolygonAdapter(http_get=lambda u, p: EMPTY_WFS, today=lambda: D1)
    assert adapter.get_municipality_planning_polygons("28170") == []


def test_adapter_rechaza_un_municipio_distinto() -> None:
    adapter = PlanningPolygonAdapter(
        http_get=lambda u, p: planning_fixture_for("28052").read_bytes(), today=lambda: D1
    )
    with pytest.raises(PlanningDataError):
        adapter.get_municipality_planning_polygons("28043")


def test_adapter_rechaza_respuesta_truncada() -> None:
    body = (
        planning_fixture_for("28043")
        .read_text("utf-8")
        .replace('numberMatched="23"', 'numberMatched="99"')
    )
    adapter = PlanningPolygonAdapter(http_get=lambda u, p: body.encode(), today=lambda: D1)
    with pytest.raises(IncompleteWfsResponseError):
        adapter.get_municipality_planning_polygons("28043")


def test_fixture_existe() -> None:
    assert Path(planning_fixture_for("28157")).exists()
