from datetime import date

import pytest

from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import (
    CDVIAL_RE,
    STREET_DIRECTORY_NOTICE,
    MunicipalStreetRoadLayer,
    StreetDirectoryRoad,
    StreetRoad,
)

PROV = Provenance(source="callejero_madrid", url="https://x", retrieved_at=date(2026, 12, 5))
LINE = MultiLineGeometry(lines=(((0.0, 0.0), (10.0, 0.0)),), srid=25830)
BOUNDARY = MunicipalBoundary(
    ine_code="28043",
    name="Colmenar de Oreja",
    geometry=Geometry(rings=(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)),), srid=25830),
    provenance=PROV,
)


def road(
    cdvial: str, ine: str = "28043", geometry: MultiLineGeometry = LINE
) -> StreetDirectoryRoad:
    return StreetDirectoryRoad(
        cdvial=cdvial, type_code="Cmno", name="X", ine_code=ine, geometry=geometry
    )


def street_road(cdvial: str, criterion: RoadCriterion = RoadCriterion.TYPE) -> StreetRoad:
    return StreetRoad(source=road(cdvial), criterion=criterion, geometry=LINE, length_m=10.0)


def layer(*roads: StreetRoad) -> MunicipalStreetRoadLayer:
    return MunicipalStreetRoadLayer(
        municipality=BOUNDARY,
        roads=roads,
        provenance=PROV,
        source_sha256="0" * 64,
        data_date="2026-01-28T15:00:00Z",
        municipality_road_count=5,
        discarded_outside=0,
        degenerate_parts=0,
    )


def test_cdvial_con_letra_en_cuarto_lugar() -> None:
    assert CDVIAL_RE.match("043A0044")
    assert CDVIAL_RE.match("04300705")
    assert not CDVIAL_RE.match("0430070")
    assert not CDVIAL_RE.match("04a00705")


def test_vial_valida_cdvial_ine_y_geometria() -> None:
    with pytest.raises(ValueError, match="CDVIAL"):
        road("x")
    with pytest.raises(ValueError, match="INE"):
        road("04300001", ine="043")
    with pytest.raises(ValueError, match="EPSG"):
        road("04300001", geometry=MultiLineGeometry(lines=LINE.lines, srid=4258))
    with pytest.raises(ValueError, match="sin partes"):
        road("04300001", geometry=MultiLineGeometry(lines=(), srid=25830))


def test_capa_exige_orden_sin_repetir_y_del_municipio() -> None:
    with pytest.raises(ValueError, match="ordenados"):
        layer(street_road("04300002"), street_road("04300001"))
    with pytest.raises(ValueError, match="repetido"):
        layer(street_road("04300001"), street_road("04300001"))
    other = StreetRoad(
        source=road("05200001", ine="28052"),
        criterion=RoadCriterion.TYPE,
        geometry=LINE,
        length_m=10.0,
    )
    with pytest.raises(ValueError, match="otro municipio"):
        layer(other)


def test_recuentos_por_criterio_con_las_tres_claves() -> None:
    empty = layer()
    assert empty.criterion_counts == {"tipo": 0, "nombre": 0, "tipo_y_nombre": 0}
    assert list(empty.criterion_counts) == ["tipo", "nombre", "tipo_y_nombre"]
    assert empty.total_length_m == 0
    assert empty.notice == STREET_DIRECTORY_NOTICE
    full = layer(street_road("04300001"), street_road("04300002", RoadCriterion.NAME))
    assert full.criterion_counts == {"tipo": 1, "nombre": 1, "tipo_y_nombre": 0}
    assert full.total_length_m == pytest.approx(20.0)
