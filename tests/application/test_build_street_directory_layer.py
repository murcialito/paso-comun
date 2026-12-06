from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.build_street_directory_layer import (
    BuildStreetDirectoryRoadLayersUseCase,
)
from parcel_intel.domain.geometry import Geometry, Line, LineGeometry, MultiLineGeometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.road_name import RoadCriterion
from parcel_intel.domain.street_directory import StreetDirectoryRoad, StreetDirectorySnapshot
from parcel_intel.ports.errors import MunicipalityOutsideScopeError, StreetDirectoryFormatError

PROV = Provenance(
    source="callejero_madrid",
    url="https://idem.comunidad.madrid/x.zip",
    retrieved_at=date(2026, 12, 5),
    license="CC BY 4.0 Comunidad de Madrid",
    redistribution=Redistribution.INTERNAL_ONLY,
)
SQUARE = Geometry(rings=(((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)),), srid=25830)


class FakeBoundaries:
    def __init__(self) -> None:
        self.calls = 0

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        self.calls += 1
        return [MunicipalBoundary(code, f"M{code}", SQUARE, PROV) for code in ine_codes]


class FakeDirectory:
    def __init__(self, roads: tuple[StreetDirectoryRoad, ...]) -> None:
        self.roads = roads
        self.calls: list[list[str]] = []

    def get_street_roads(self, ine_codes: Sequence[str]) -> StreetDirectorySnapshot:
        self.calls.append(list(ine_codes))
        return StreetDirectorySnapshot(
            roads=self.roads,
            provenance=PROV,
            source_sha256="a" * 64,
            data_date="2026-01-28T15:00:00Z",
            deleted_records=0,
        )


class SquareClipper:
    """Recorte a la franja x <= 100 por puntos (doble suficiente: líneas horizontales)."""

    def clip(self, subject: LineGeometry, boundary: Geometry) -> MultiLineGeometry:
        inside = tuple((min(x, 100.0), y) for x, y in subject.points if 0 <= y <= 100 and x >= 0)
        inside = tuple(dict.fromkeys(inside))
        lines: tuple[Line, ...] = (inside,) if len(inside) >= 2 else ()
        return MultiLineGeometry(lines=lines, srid=subject.srid)


def road(
    cdvial: str, type_code: str, name: str, *parts: Line, ine: str = "28043"
) -> StreetDirectoryRoad:
    return StreetDirectoryRoad(
        cdvial=cdvial,
        type_code=type_code,
        name=name,
        ine_code=ine,
        geometry=MultiLineGeometry(lines=parts, srid=25830),
    )


INSIDE: Line = ((10.0, 10.0), (50.0, 10.0))
OUTSIDE: Line = ((10.0, 500.0), (50.0, 500.0))
TINY: Line = ((99.995, 20.0), (300.0, 20.0))  # tras recortar, 5 mm: degenerada


def use_case(
    roads: tuple[StreetDirectoryRoad, ...],
) -> tuple[BuildStreetDirectoryRoadLayersUseCase, FakeBoundaries, FakeDirectory]:
    boundaries, directory = FakeBoundaries(), FakeDirectory(roads)
    return (
        BuildStreetDirectoryRoadLayersUseCase(boundaries, directory, SquareClipper()),
        boundaries,
        directory,
    )


def test_clasifica_recorta_y_ordena() -> None:
    roads = (
        road("04300003", "Calle", "Camino del Pozo", INSIDE),
        road("04300001", "Cmno", "Huerta", INSIDE, OUTSIDE),
        road("04300002", "Calle", "Mayor", INSIDE),
        road("043A0004", "Cmno", "Fuera", OUTSIDE),
        road("04300005", "Cñada", "Cañada Real", INSIDE, TINY),
        road("05200001", "Cmno", "Vecino", INSIDE, ine="28052"),
    )
    uc, _, directory = use_case(roads)
    (layer,) = uc.execute(["28043"])
    assert directory.calls == [["28043"]]
    assert [r.source.cdvial for r in layer.roads] == ["04300001", "04300003", "04300005"]
    by_id = {r.source.cdvial: r for r in layer.roads}
    assert by_id["04300001"].criterion is RoadCriterion.TYPE
    assert by_id["04300001"].geometry.lines == (INSIDE,)
    assert by_id["04300001"].length_m == pytest.approx(40.0)
    assert by_id["04300003"].criterion is RoadCriterion.NAME
    assert by_id["04300005"].criterion is RoadCriterion.TYPE_AND_NAME
    assert layer.municipality_road_count == 5
    assert layer.discarded_outside == 1
    assert layer.degenerate_parts == 1
    assert layer.provenance is PROV


def test_municipio_sin_caminos_da_capa_vacia() -> None:
    uc, _, _ = use_case((road("17000001", "Calle", "Mayor", INSIDE, ine="28170"),))
    (layer,) = uc.execute(["28170"])
    assert layer.roads == () and layer.municipality_road_count == 1


def test_municipio_fuera_del_ambito_falla_antes_de_pedir_nada() -> None:
    uc, boundaries, directory = use_case(())
    with pytest.raises(MunicipalityOutsideScopeError, match="28079"):
        uc.execute(["28043", "28079"])
    assert boundaries.calls == 0 and directory.calls == []


def test_municipio_sin_viales_falla() -> None:
    uc, _, _ = use_case((road("04300001", "Cmno", "X", INSIDE),))
    with pytest.raises(StreetDirectoryFormatError, match="ningún vial de 28013"):
        uc.execute(["28043", "28013"])


def test_cdvial_repetido_falla_sin_repetir_el_valor() -> None:
    uc, _, _ = use_case(
        (road("04300001", "Cmno", "X", INSIDE), road("04300001", "Calle", "Y", INSIDE))
    )
    with pytest.raises(StreetDirectoryFormatError) as error:
        uc.execute(["28043"])
    assert "04300001" not in str(error.value)
    assert "1 CDVIAL repetidos" in str(error.value)
