"""Ayudantes de los tests de la historia #393: rutas de la fixture SINTÉTICA, ejecución del
comando `paquete-evidencia` con TODAS sus opciones apuntando a la fixture o a `tmp_path`
(lección de #315: nada pasa por accidente con las rutas por defecto bajo `data/`) y el caso
de uso con dobles."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.adapters.curated_candidates import CuratedYearObservationFiles
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.evidence_packages import JsonEvidencePackageSink
from parcel_intel.adapters.network_priority_files import JsonNetworkPriorityReader
from parcel_intel.adapters.parcel_strip_files import GeoJsonParcelStripReader
from parcel_intel.adapters.published_layers import JsonMeasurementReportReader
from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.adapters.shapely_geometry.clipping import (
    ShapelyLineClipper,
    ShapelyPolygonClipper,
)
from parcel_intel.adapters.strip_occupation_files import GeoJsonStripOccupationReader
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
    GeoJsonLivestockTrailPiecesReader,
)
from parcel_intel.application.associate_legal_widths import (
    AssociateLegalWidthsUseCase,
    MunicipalLegalWidthFailure,
)
from parcel_intel.application.build_convergence_tables import BuildConvergenceTablesUseCase
from parcel_intel.application.build_evidence_packages import BuildEvidencePackagesUseCase
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.application.read_strip_parcel_sources import ReadStripParcelSourcesUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain.legal_width import (
    LegalWidthMatch,
    LegalWidthUnitRef,
    MunicipalLegalWidthReport,
)
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from tests.fixtures.backoffice.generar import DIRECTORY, INE, MEASUREMENT

FIXTURE = DIRECTORY
REPO = DIRECTORY.parents[2]
CURATED_WIDTHS = REPO / "curated" / "vias_pecuarias"


def options(tmp_path: Path, **overrides: Path) -> dict[str, Path]:
    """Cada opción del comando con una ruta de la fixture o de `tmp_path`."""
    missing = tmp_path / "no_existe"
    values = {
        "--entrada": FIXTURE / "candidatos",
        "--discrepancias": FIXTURE / "discrepancias" / "interno",
        "--capas": FIXTURE / "capas",
        "--comparacion": FIXTURE / "comparacion",
        "--medicion": MEASUREMENT,
        "--prioridad": FIXTURE / "prioridad",
        "--curated": tmp_path / "curated",
        "--curated-anchuras": missing,
        "--curated-historico": missing,
        "--cache-historico": missing,
        "--cache": missing,
        "--publicado": FIXTURE / "publicado",
        "--parcela-franja": FIXTURE / "parcela_franja",
        "--ocupacion": FIXTURE / "ocupacion",
        "--salida": tmp_path / "paquetes",
    }
    for key, value in overrides.items():
        values["--" + key.replace("_", "-")] = value
    return values


def run(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *extra: str,
    **overrides: Path,
) -> tuple[int, str, str]:
    argv = ["paquete-evidencia", "--municipio", INE]
    for option, value in options(tmp_path, **overrides).items():
        argv += [option, str(value)]
    args = cli._build_parser().parse_args([*argv, *extra])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def package_files(directory: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(directory.glob("*.json"))}


def digests(directory: Path) -> dict[str, str]:
    return {
        name: hashlib.sha256(data).hexdigest() for name, data in package_files(directory).items()
    }


def load(path: Path) -> dict[str, object]:
    document = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def legal_width_match(trail_code: str) -> LegalWidthMatch:
    """Una asociación `casada` con una orden y una anchura reales del dato curado de Chinchón
    (28052, #283), puesta sobre el `CD_VP` sintético `trail_code`."""
    catalog = CuratedLegalWidthCatalog(CURATED_WIDTHS).get_catalog("28052")
    assert catalog is not None
    trail = next(t for t in catalog.trails if t.widths and t.widths[0].metres is not None)
    width = trail.widths[0]
    return LegalWidthMatch(
        trail_code=trail_code,
        idem_name=trail.name,
        trail_type="Vereda",
        section=None,
        outcome="casada",
        unit=LegalWidthUnitRef(trail.order.identifier, trail.name, None),
        width=width,
        order=trail.order,
    )


class FakeLegalWidths(AssociateLegalWidthsUseCase):
    """Devuelve un informe fijo de anchura legal (con orden curada) para 28043."""

    def __init__(self, matches: Sequence[LegalWidthMatch]) -> None:
        self._matches = tuple(matches)

    def execute(
        self,
        layers: Sequence[MunicipalLivestockTrailLayer],
        municipality_codes: Sequence[str],
    ) -> tuple[MunicipalLegalWidthReport | MunicipalLegalWidthFailure, ...]:
        return tuple(
            MunicipalLegalWidthReport(
                municipality_code=code,
                municipality_name="Colmenar de Oreja",
                has_catalog=True,
                matches=self._matches,
                orphans=(),
                other_municipality_trails=0,
            )
            for code in municipality_codes
        )


def use_case(
    tmp_path: Path, legal_widths: AssociateLegalWidthsUseCase | None = None, **overrides: Path
) -> BuildEvidencePackagesUseCase:
    """El caso de uso con los adapters de la composición, sobre la fixture."""
    paths = options(tmp_path, **overrides)
    comparisons = JsonComparisonManifestReader(paths["--comparacion"])
    layers = cli._trail_layer_reader(paths["--capas"])
    historic = cli.build_historic_coverage_source(
        paths["--curated-historico"], paths["--cache-historico"]
    )
    return BuildEvidencePackagesUseCase(
        candidates=GeoJsonCutCandidateReader(paths["--entrada"]),
        discrepancies=GeoJsonDiscrepancyReportReader(paths["--discrepancias"]),
        layers=layers,
        line_clipping=ShapelyLineClipper(),
        polygon_clipping=ShapelyPolygonClipper(),
        comparisons=comparisons,
        measurement=JsonMeasurementReportReader(paths["--medicion"]),
        priorities=JsonNetworkPriorityReader(paths["--prioridad"]),
        observations=CuratedYearObservationFiles(paths["--curated"]),
        convergence=BuildConvergenceTablesUseCase(
            layers=layers,
            historic=historic,
            comparisons=comparisons,
            without_images_if_too_long=True,
        ),
        connections=ComputeInventoryConnectionsUseCase(
            PublishedTrailGeometrySource(paths["--publicado"])
        ),
        legal_widths=legal_widths
        or AssociateLegalWidthsUseCase(CuratedLegalWidthCatalog(paths["--curated-anchuras"])),
        strip_sources=ReadStripParcelSourcesUseCase(
            GeoJsonLivestockTrailPiecesReader(paths["--capas"] / "vias_pecuarias"),
            GeoJsonParcelStripReader(paths["--parcela-franja"]),
            GeoJsonStripOccupationReader(paths["--ocupacion"]),
        ),
        sink=JsonEvidencePackageSink(paths["--salida"]),
    )
