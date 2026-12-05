"""Informe agregado de la descarga Shapefile de Catastro (historia #299, ADR 0075).

Sin red, sin LLM y sin escribir nada: el CLI formatea el informe por stdout. Las referencias
catastrales solo viven en variables locales de `_compare` (para casar con INSPIRE) y nunca salen
en el informe ni en un motivo.
"""

from collections.abc import Sequence
from dataclasses import replace

from parcel_intel.domain.cadastral_road import CADASTRAL_SRID, parse_rural_reference
from parcel_intel.domain.cadastral_shapefile import (
    ARTIFICE_PARCEL_NUMBER,
    GEOMETRY_DIFFERENCE_THRESHOLD_M2,
    CadastralShapefileReport,
    ComparisonUnavailable,
    MunicipalityShapefileRecords,
    MunicipalityShapefileReport,
    SeriesComparison,
    ShapefileParcelRecord,
    is_series_9000,
    summarize_labels,
    summarize_lines,
    summarize_parcels,
)
from parcel_intel.domain.cadastre_codes import cadastre_municipality, ine_for_cadastre_code
from parcel_intel.domain.geometry import (
    EmptyGeometryError,
    Geometry,
    municipality_tiles,
    polygon_area,
    shape_bbox,
)
from parcel_intel.ports.cadastral_parcels import ParcelsInAreaPort
from parcel_intel.ports.cadastral_shapefile import (
    CadastralShapefileInventoryPort,
    CadastralShapefileRecordsPort,
)
from parcel_intel.ports.errors import (
    AreaQueryLimitExceededError,
    CadastralServiceError,
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
    ShapefileAmbiguousMunicipalityError,
    ShapefileFormatError,
    ShapefileMunicipalityNotFoundError,
    TruncatedAreaQueryError,
)
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.polygon_difference import PolygonDifferencePort

TILE_UNAVAILABLE = (CadastralServiceError, AreaQueryLimitExceededError, TruncatedAreaQueryError)


class BuildCadastralShapefileReportUseCase:
    def __init__(
        self,
        inventory: CadastralShapefileInventoryPort,
        records: CadastralShapefileRecordsPort,
        difference: PolygonDifferencePort,
        parcels: ParcelsInAreaPort | None = None,
        boundaries: MunicipalBoundaryPort | None = None,
        tile_side_m: float = 900.0,
    ) -> None:
        self._inventory = inventory
        self._records = records
        self._difference = difference
        self._parcels = parcels
        self._boundaries = boundaries
        self._tile_side_m = tile_side_m

    def execute(self, municipality_codes: Sequence[str], compare: bool) -> CadastralShapefileReport:
        """`ShapefileInputError` sale tal cual (CA7). Un municipio que falla queda con su
        problema y no frena a los demás."""
        inventory = self._inventory.inventory()
        reports = tuple(self._municipality(code, compare) for code in municipality_codes)
        return CadastralShapefileReport(inventory=inventory, municipalities=reports)

    def _municipality(self, code: str, compare: bool) -> MunicipalityShapefileReport:
        try:
            records = self._records.read_municipality(code)
        except (
            ShapefileMunicipalityNotFoundError,
            ShapefileAmbiguousMunicipalityError,
            ShapefileFormatError,
        ) as error:
            return MunicipalityShapefileReport(
                municipality_code=code,
                parcels=None,
                parcels_crs=None,
                lines=None,
                lines_crs=None,
                labels=None,
                comparison=(
                    ComparisonUnavailable("no se pudieron leer los registros del municipio")
                    if compare
                    else None
                ),
                problems=(str(error),),
            )
        return MunicipalityShapefileReport(
            municipality_code=code,
            parcels=summarize_parcels(records.parcels) if records.parcels is not None else None,
            parcels_crs=records.parcels_crs,
            lines=summarize_lines(records.lines) if records.lines is not None else None,
            lines_crs=records.lines_crs,
            labels=(
                summarize_labels(records.labels, records.undecodable_labels)
                if records.labels is not None
                else None
            ),
            comparison=self._compare(records) if compare else None,
            problems=(),
        )

    def _compare(
        self, records: MunicipalityShapefileRecords
    ) -> SeriesComparison | ComparisonUnavailable:
        """Historia #511: el límite del IGN se busca por el INE que da la tabla de códigos de
        Catastro del ámbito; un código fuera de la tabla no es comparable (sin leer el límite).
        El filtro de referencias sigue por el código de Catastro."""
        ine = ine_for_cadastre_code(records.municipality_code)
        if ine is None:
            return ComparisonUnavailable("código de Catastro fuera de la tabla del ámbito")
        status = cadastre_municipality(ine).status.value
        return replace(self._compare_series(records, ine), ine_code=ine, code_status=status)

    def _compare_series(
        self, records: MunicipalityShapefileRecords, ine: str
    ) -> SeriesComparison | ComparisonUnavailable:
        code = records.municipality_code
        if self._parcels is None or self._boundaries is None:
            return ComparisonUnavailable("sin caché de #37 ni límite del IGN")
        if records.parcels is None:
            return ComparisonUnavailable("no hay capa PARCELA en la descarga")
        if records.parcels_epsg != CADASTRAL_SRID:
            epsg = records.parcels_epsg
            return ComparisonUnavailable(
                f"PARCELA no está en EPSG:{CADASTRAL_SRID} "
                f"({'EPSG no reconocido' if epsg is None else f'EPSG:{epsg}'}): "
                "no se reproyecta en este informe"
            )
        try:
            boundary = self._boundaries.get_municipal_boundaries([ine])[0]
            tiles = municipality_tiles(shape_bbox(boundary.geometry), self._tile_side_m)
        except (MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError, EmptyGeometryError):
            return ComparisonUnavailable(f"no hay límite del IGN del municipio {ine} en la caché")
        inspire: dict[str, Geometry] = {}
        inspire_artifice: set[str] = set()
        missing = 0
        for tile in tiles:
            try:
                found = self._parcels.get_parcels_in_bbox(tile)
            except TILE_UNAVAILABLE:
                missing += 1
                continue
            for parcel in found:
                reference = parse_rural_reference(parcel.cadastral_reference)
                if reference is None or reference.municipality_code != code:
                    continue
                key = parcel.cadastral_reference
                if reference.parcel == ARTIFICE_PARCEL_NUMBER:
                    inspire_artifice.add(key)
                elif reference.parcel > ARTIFICE_PARCEL_NUMBER:
                    inspire.setdefault(key, parcel.geometry)  # gana la primera tesela (#37)
        if missing:
            return ComparisonUnavailable(
                f"faltan {missing} de {len(tiles)} teselas en la caché de #37; "
                "ejecuta catastro-caminos"
            )
        shapefile: dict[str, ShapefileParcelRecord] = {}
        for record in records.parcels:
            if is_series_9000(record):
                shapefile.setdefault(record.reference, record)
        matched = sorted(shapefile.keys() & inspire.keys())
        differences = [
            self._difference.symmetric_difference_area(shapefile[key].exterior, inspire[key])
            for key in matched
        ]
        return SeriesComparison(
            tiles=len(tiles),
            inspire_series_9000=len(inspire),
            inspire_artifice_9000=len(inspire_artifice),
            shapefile_series_9000=len(shapefile),
            matched=len(matched),
            only_shapefile=len(shapefile.keys() - inspire.keys()),
            only_inspire=len(inspire.keys() - shapefile.keys()),
            geometry_differences=sum(
                1 for value in differences if value > GEOMETRY_DIFFERENCE_THRESHOLD_M2
            ),
            symmetric_difference_total_m2=sum(differences),
            symmetric_difference_max_m2=max(differences, default=0.0),
            shapefile_area_m2=sum(polygon_area(r.exterior) for r in shapefile.values()),
            inspire_area_m2=sum(polygon_area(g) for g in inspire.values()),
        )
