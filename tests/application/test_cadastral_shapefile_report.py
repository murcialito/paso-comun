"""Caso de uso del informe del Shapefile de Catastro (historia #299) con dobles. Sintético."""

from collections.abc import Sequence

import pytest

from parcel_intel.application.cadastral_shapefile_report import (
    BuildCadastralShapefileReportUseCase,
)
from parcel_intel.domain.cadastral_shapefile import (
    CURRENT_END_DATE,
    ComparisonUnavailable,
    LayerCrs,
    MunicipalityShapefileRecords,
    SeriesComparison,
    ShapefileInventory,
    ShapefileParcelRecord,
)
from parcel_intel.domain.geometry import BBox, Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.parcel import Parcel
from parcel_intel.ports.errors import (
    CadastralServiceError,
    MunicipalBoundaryNotFoundError,
    ShapefileFormatError,
    ShapefileInputError,
)
from tests.cut_signal_support import CADASTRE, Boundaries, rect

UTM = LayerCrs("ETRS_1989_UTM_Zone_30N", 25830, True)


class Inventory:
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error

    def inventory(self) -> ShapefileInventory:
        if self._error is not None:
            raise self._error
        return ShapefileInventory("raiz", (), ())


class Records:
    def __init__(self, records: dict[str, MunicipalityShapefileRecords]) -> None:
        self._records = records

    def read_municipality(self, municipality_code: str) -> MunicipalityShapefileRecords:
        if municipality_code not in self._records:
            raise ShapefileFormatError(f"{municipality_code}/PARCELA.shp: DBF corrupto")
        return self._records[municipality_code]


class Difference:
    def __init__(self) -> None:
        self.calls = 0

    def symmetric_difference_area(self, a: Geometry, b: Geometry) -> float:
        self.calls += 1
        return abs(
            sum(abs(x) for r in a.rings for x, _ in r) - sum(abs(x) for r in b.rings for x, _ in r)
        )


class Tiles:
    def __init__(self, parcels: Sequence[Parcel], fail_first: bool = False) -> None:
        self._parcels = list(parcels)
        self._fail_first = fail_first
        self.calls: list[BBox] = []

    def get_parcels_in_bbox(self, bbox: BBox) -> list[Parcel]:
        self.calls.append(bbox)
        if self._fail_first and len(self.calls) == 1:
            raise CadastralServiceError("sin caché")
        return list(self._parcels)


class NoBoundaries:
    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        raise MunicipalBoundaryNotFoundError(ine_codes)


def shp(
    reference: str, number: int, geometry: Geometry, end: int = CURRENT_END_DATE
) -> ShapefileParcelRecord:
    return ShapefileParcelRecord(reference, number, "R", 1.0, geometry, 1.0, 0, 1, 20200101, end)


def records(*parcels: ShapefileParcelRecord, crs: LayerCrs = UTM) -> MunicipalityShapefileRecords:
    return MunicipalityShapefileRecords("28043", parcels, crs, None, None, None, 0)


SHAPEFILE = records(
    shp("28043A99109101", 9101, rect(0, 0, 10, 10)),
    shp("28043A99109103", 9103, rect(0, 0, 5, 5)),
    shp("28043A99109104", 9104, rect(0, 0, 5, 5), end=20200101),
)
INSPIRE = [
    Parcel("28043A99109101", "x", rect(0, 0, 10, 10), 100.0, CADASTRE),
    Parcel("28043A99109102", "x", rect(0, 0, 2, 2), 4.0, CADASTRE),
    Parcel("28043A99109000", "x", rect(0, 0, 1, 1), 1.0, CADASTRE),
    Parcel("28052A99109101", "x", rect(0, 0, 1, 1), 1.0, CADASTRE),  # otro municipio
    Parcel("28043A99100001", "x", rect(0, 0, 1, 1), 1.0, CADASTRE),  # < 9000
]


def use_case(
    tiles: Tiles | None, boundaries: object = None, recs: MunicipalityShapefileRecords = SHAPEFILE
) -> BuildCadastralShapefileReportUseCase:
    return BuildCadastralShapefileReportUseCase(
        inventory=Inventory(),
        records=Records({"28043": recs}),
        difference=Difference(),
        parcels=tiles,
        boundaries=boundaries or Boundaries((0.0, 0.0, 1800.0, 900.0)),  # type: ignore[arg-type]
    )


def test_compara_la_serie_9000() -> None:
    tiles = Tiles(INSPIRE)
    report = use_case(tiles).execute(["28043"], compare=True)
    comparison = report.municipalities[0].comparison
    assert isinstance(comparison, SeriesComparison)
    assert len(tiles.calls) == 2
    assert (comparison.tiles, comparison.inspire_series_9000, comparison.inspire_artifice_9000) == (
        2,
        2,
        1,
    )
    assert (comparison.matched, comparison.only_shapefile, comparison.only_inspire) == (1, 1, 1)
    assert comparison.geometry_differences == 0
    assert comparison.shapefile_area_m2 == pytest.approx(125.0)
    assert comparison.inspire_area_m2 == pytest.approx(104.0)
    assert not report.has_problems


def test_tesela_que_falta_no_da_cifras_parciales() -> None:
    report = use_case(Tiles(INSPIRE, fail_first=True)).execute(["28043"], compare=True)
    comparison = report.municipalities[0].comparison
    assert comparison == ComparisonUnavailable(
        "faltan 1 de 2 teselas en la caché de #37; ejecuta catastro-caminos"
    )
    assert report.has_problems


def test_crs_que_no_es_25830() -> None:
    geo = LayerCrs("GCS_ETRS_1989", 4258, False)
    tiles = Tiles(INSPIRE)
    report = use_case(tiles, recs=records(crs=geo)).execute(["28043"], compare=True)
    comparison = report.municipalities[0].comparison
    assert isinstance(comparison, ComparisonUnavailable)
    assert "EPSG:4258" in comparison.reason
    assert tiles.calls == []


def test_sin_limite_del_ign() -> None:
    tiles = Tiles(INSPIRE)
    report = use_case(tiles, boundaries=NoBoundaries()).execute(["28043"], compare=True)
    assert report.municipalities[0].comparison == ComparisonUnavailable(
        "no hay límite del IGN del municipio 28043 en la caché"
    )
    assert tiles.calls == []


def test_sin_comparar_no_toca_la_cache() -> None:
    tiles = Tiles(INSPIRE)
    report = use_case(tiles).execute(["28043"], compare=False)
    assert report.municipalities[0].comparison is None and tiles.calls == []


def test_un_municipio_que_falla_no_frena_a_los_demas() -> None:
    report = use_case(Tiles(INSPIRE)).execute(["99999", "28043"], compare=False)
    assert report.municipalities[0].problems == ("99999/PARCELA.shp: DBF corrupto",)
    assert report.municipalities[1].parcels is not None


def test_entrada_inexistente_sale_tal_cual() -> None:
    uc = BuildCadastralShapefileReportUseCase(
        Inventory(ShapefileInputError("no existe")), Records({}), Difference()
    )
    with pytest.raises(ShapefileInputError):
        uc.execute([], compare=False)
