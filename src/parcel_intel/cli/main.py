import argparse
import functools
import json
import math
import os
import re
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import cast

import requests

from parcel_intel.adapters.ai_settings.json_reader import JsonAiSettingsSource
from parcel_intel.adapters.backoffice_export.field_check_json_file import FieldCheckExportFiles
from parcel_intel.adapters.backoffice_export.import_summary_json import ImportSummaryFiles
from parcel_intel.adapters.backoffice_export.indicio_json_file import IndicioExportFiles
from parcel_intel.adapters.backoffice_export.json_file import BackofficeExportFiles
from parcel_intel.adapters.backoffice_export.strip_json_file import StripExportFiles
from parcel_intel.adapters.backoffice_release.state_file import JsonReleaseStateFile
from parcel_intel.adapters.barrier_signal_files import (
    JsonBarrierMeasurementWriter,
    JsonBarrierSignalReader,
    JsonBarrierSignalWriter,
)
from parcel_intel.adapters.built_zone_files import JsonBuiltZoneWriter
from parcel_intel.adapters.built_zone_files.json_reader import JsonBuiltZoneReader
from parcel_intel.adapters.callejero_madrid import client as callejero_client
from parcel_intel.adapters.callejero_madrid.adapter import CallejeroMadridAdapter
from parcel_intel.adapters.cartografia_historica.working_image import (
    DOCUMENT_OPTIONS,
    parse_page,
    place_page_image,
)
from parcel_intel.adapters.catastro import client as catastro_client
from parcel_intel.adapters.catastro.area_adapter import (
    CATASTRO_INSPIRE_LICENSE,
    CATASTRO_WFS_TILE_SIDE_M,
    CatastroAreaAdapter,
)
from parcel_intel.adapters.catastro.construction_adapter import CatastroConstructionAdapter
from parcel_intel.adapters.catastro.shapefile import CatastroShapefileAdapter
from parcel_intel.adapters.catastro.zoning_adapter import CatastroZoningAdapter
from parcel_intel.adapters.catastro_historico.annotation_files import (
    CuratedSheetAnnotationFiles,
)
from parcel_intel.adapters.catastro_historico.curated import CuratedSheetFiles
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.extract import extract_working_image, is_valid_ine
from parcel_intel.adapters.catastro_historico.fit_files import FittedSheetFiles, SheetFitFiles
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter
from parcel_intel.adapters.catastro_historico.sheet_evidence import (
    SheetEvidenceFiles,
    SheetImageFiles,
)
from parcel_intel.adapters.comparison_files import (
    CachedComparisonImageReader,
    JsonComparisonAvailabilityReader,
    JsonComparisonManifestReader,
    JsonComparisonManifestWriter,
    JsonComparisonSeriesReader,
    JsonComparisonSeriesWriter,
    ManifestTooLargeError,
    StretchFileFormatError,
    read_stretches,
)
from parcel_intel.adapters.comparison_windows.router import FlightRoutedWindowAdapter
from parcel_intel.adapters.curated_archive.files import CuratedArchiveCatalog
from parcel_intel.adapters.curated_candidates import (
    CuratedCandidateInventoryFiles,
    CuratedCandidateReviewFiles,
    CuratedYearObservationFiles,
)
from parcel_intel.adapters.curated_candidates.review_sink import CuratedReviewerFilesWriter
from parcel_intel.adapters.curated_candidates.transfers import CuratedReviewTransferFiles
from parcel_intel.adapters.curated_field_checks import (
    CuratedFieldCheckFiles,
    CuratedFieldCheckFilesWriter,
)
from parcel_intel.adapters.curated_field_checks.sink import is_protected_directory
from parcel_intel.adapters.curated_frames.files import CuratedFrameFiles
from parcel_intel.adapters.curated_historic import CuratedHistoricFiles
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.curated_indicios.review_sink import (
    CuratedIndicioReviewerFilesWriter,
    is_candidates_directory,
)
from parcel_intel.adapters.curated_inventory import CuratedInventoryStatusFile
from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.adapters.curated_recipients import CuratedRecipientCatalog
from parcel_intel.adapters.curated_strips import (
    CuratedStripReviewFiles,
    CuratedWithdrawnStripReviewFiles,
)
from parcel_intel.adapters.curated_strips.review_sink import (
    CuratedStripReviewerFilesWriter,
)
from parcel_intel.adapters.curated_strips.review_sink import (
    is_protected_directory as is_strip_protected_directory,
)
from parcel_intel.adapters.cut_candidate_files import (
    GeoJsonCutCandidateReader,
    GeoJsonCutCandidateWriter,
    InternalCandidateFingerprints,
)
from parcel_intel.adapters.deepseek.adapter import DeepSeekAdapter, MissingDeepSeekApiKeyError
from parcel_intel.adapters.deepseek.client import DeepSeekApiError
from parcel_intel.adapters.discrepancy_files import (
    DiscrepancyFileFormatError,
    GeoJsonDiscrepancyReportReader,
    GeoJsonDiscrepancyWriter,
)
from parcel_intel.adapters.evidence import (
    PngTrailEvidence,
    PnoaPngSource,
    default_png_http_get,
)
from parcel_intel.adapters.evidence.pnoa_png import NotPngResponseError
from parcel_intel.adapters.evidence_packages import (
    EvidenceIndexFingerprints,
    FileBackofficeDeploymentDirectory,
    JsonEvidencePackageSink,
)
from parcel_intel.adapters.evidence_packages.deployment_directory import (
    is_forbidden_output,
    is_forbidden_review_output,
)
from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.evidence_packages.json_sink import is_under_site
from parcel_intel.adapters.evidence_packages.review_imagery import WmsReviewImageryPlanner
from parcel_intel.adapters.evidence_packages.strip_index_fingerprints import StripIndexFingerprints
from parcel_intel.adapters.evidence_packages.strip_json_sink import JsonStripPackageSink
from parcel_intel.adapters.files import FileDossierSink
from parcel_intel.adapters.files.report_sink import FileReportSink
from parcel_intel.adapters.fototeca_cnig import client as fototeca_client
from parcel_intel.adapters.fototeca_cnig.footprints import FototecaFootprintAdapter
from parcel_intel.adapters.fototeca_cnig.window import FototecaFrameWindowAdapter
from parcel_intel.adapters.git import GitHeadError, read_head_commit
from parcel_intel.adapters.git.workspace import SubprocessGitWorkspace
from parcel_intel.adapters.historic_frame_files.evidence_reader import (
    HistoricFrameEvidenceFiles,
)
from parcel_intel.adapters.historic_frame_files.fit_writer import (
    FrameFitFiles,
    PillowFrameEvidenceRenderer,
)
from parcel_intel.adapters.historic_frame_files.manifest_reader import HistoricFrameManifestFiles
from parcel_intel.adapters.historic_frame_files.manifest_writer import HistoricFrameFilesSink
from parcel_intel.adapters.hydrography import client as hydrography_client
from parcel_intel.adapters.hydrography.adapter import HydrographyAdapter
from parcel_intel.adapters.idem import client as planning_client
from parcel_intel.adapters.idem.planning_adapter import PlanningDataError, PlanningPolygonAdapter
from parcel_intel.adapters.idem_vuelos.window import IdemVuelosWindowAdapter
from parcel_intel.adapters.ign_admin_units import IgnAdministrativeUnitsAdapter
from parcel_intel.adapters.ign_admin_units import client as ign_client
from parcel_intel.adapters.ign_historic import HttpGet as HistoricHttpGet
from parcel_intel.adapters.ign_historic import IgnHistoricImageAdapter
from parcel_intel.adapters.ign_historic import default_http_get as historic_default_http_get
from parcel_intel.adapters.image_redaction import PillowPhotoRedactor
from parcel_intel.adapters.indicio_stretch_files.json_reader import (
    JsonIndicioStretchReader,
    JsonRouteAxisLengthReader,
)
from parcel_intel.adapters.indicio_stretch_files.json_writer import JsonIndicioStretchWriter
from parcel_intel.adapters.infrastructure_crossing_files import (
    JsonInfrastructureCrossingReader,
    JsonInfrastructureCrossingSink,
)
from parcel_intel.adapters.inventory_request.files import (
    CuratedLegalReviewFile,
    LegalReviewFileError,
    StaticRequestPage,
)
from parcel_intel.adapters.kit_campo import (
    FileFieldKitSink,
    FileFieldProjectSink,
    PublishedLayerFileReader,
)
from parcel_intel.adapters.livestock_trails import client as livestock_client
from parcel_intel.adapters.livestock_trails.adapter import LivestockTrailAdapter
from parcel_intel.adapters.network_priority_files import (
    JsonNetworkPriorityReader,
    JsonNetworkPriorityWriter,
)
from parcel_intel.adapters.nomenclator_ign import client as ngbe_client
from parcel_intel.adapters.nomenclator_ign.adapter import NgbeNamedPlaceAdapter
from parcel_intel.adapters.notice_files import (
    CuratedModeratorRoster,
    LocalModerationWorkspace,
    SitePublishedTrailIds,
)
from parcel_intel.adapters.notice_store_r2 import MissingR2Settings, R2Config, R2NoticeStore
from parcel_intel.adapters.osm import client as osm_client
from parcel_intel.adapters.osm.adapter import MIN_INTERVAL_S as OSM_MIN_INTERVAL_S
from parcel_intel.adapters.osm.adapter import OverpassBarrierAdapter
from parcel_intel.adapters.osm.roads import OverpassRoadAdapter
from parcel_intel.adapters.osm_road_overlap_files import JsonOsmRoadOverlapWriter
from parcel_intel.adapters.parcel_strip_files import (
    GeoJsonParcelStripCalibrationReader,
    GeoJsonParcelStripReader,
    GeoJsonParcelStripWriter,
)
from parcel_intel.adapters.planning_stretch_files import JsonPlanningStretchWriter
from parcel_intel.adapters.planning_stretch_files.json_reader import JsonPlanningStretchReader
from parcel_intel.adapters.planning_stretch_files.layer_digest import FilePlanningLayerDigest
from parcel_intel.adapters.pnoa import client as pnoa_client
from parcel_intel.adapters.pnoa.provisionales import (
    SondeoProvisionales,
    read_previous_states,
)
from parcel_intel.adapters.pnoa.provisionales import (
    new_coverage as provisionales_new_coverage,
)
from parcel_intel.adapters.pnoa.provisionales import (
    notice_table as provisionales_notice_table,
)
from parcel_intel.adapters.pnoa.provisionales import (
    probe as probe_provisionales,
)
from parcel_intel.adapters.pnoa.provisionales import (
    to_state_json as provisionales_state_json,
)
from parcel_intel.adapters.pnoa.window import PnoaWindowAdapter
from parcel_intel.adapters.postgis.connection import get_connection
from parcel_intel.adapters.postgis.georeference_repository import PostgisGeoreferenceRepository
from parcel_intel.adapters.postgis.rule_repository import PostgisRuleRepository
from parcel_intel.adapters.private_data import GhCliPrivateDataStore, LocalPrivateDataArea
from parcel_intel.adapters.private_data.gh_publisher import GhCliPrivateDataPublisher
from parcel_intel.adapters.private_data.gh_republication import GhCliRepublicationLauncher
from parcel_intel.adapters.private_data.package_archive import ReproducibleTarArchiver
from parcel_intel.adapters.private_data.publication_input_files import LocalPublicationInputFiles
from parcel_intel.adapters.private_data.raw_source_directory import LocalRawSourceDirectory
from parcel_intel.adapters.public_utility_forests import client as forest_client
from parcel_intel.adapters.public_utility_forests.adapter import PublicUtilityForestAdapter
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_indicios.revisable_reader import RevisableIndicioFileReader
from parcel_intel.adapters.published_layers import (
    GeoJsonCoverageSink,
    GeoJsonPublishedCandidateSink,
    GeoJsonPublishedDiscrepancySink,
    GeoJsonPublishedLayerSink,
    JsonMeasurementReportReader,
    PublishedLayerError,
)
from parcel_intel.adapters.published_layers.axis_sink import JsonLivestockTrailAxisSink
from parcel_intel.adapters.published_layers.inventory_sink import InventoryStatusJsonSink
from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.adapters.published_layers.revisable_writer import GeoJsonRevisableIndicioWriter
from parcel_intel.adapters.published_layers.route_sink import JsonLivestockTrailRouteSink
from parcel_intel.adapters.published_layers.strip_sink import GeoJsonPublishedStripSink
from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.adapters.published_layers.watercourse_zones import PublishedWatercourseZoneReader
from parcel_intel.adapters.raw_cache import (
    CachedRawFetcher,
    HttpGet,
    RawCacheCorruptError,
    RawCacheMissError,
)
from parcel_intel.adapters.road_crossing_files.json_reader import JsonRoadCrossingReader
from parcel_intel.adapters.road_crossing_files.json_writer import JsonRoadCrossingWriter
from parcel_intel.adapters.road_layer_files import (
    GeoJsonLivestockTrailLayerWriter,
    GeoJsonPublicUtilityForestLayerWriter,
    GeoJsonRoadLayerWriter,
    LivestockTrailLayerFileError,
    PublicUtilityForestLayerFileError,
)
from parcel_intel.adapters.road_layer_files.named_place_writer import (
    GeoJsonNamedPlaceLayerWriter,
    NamedPlaceFileError,
)
from parcel_intel.adapters.road_layer_files.named_place_writer import (
    layer_to_geojson_text as named_place_layer_to_geojson_text,
)
from parcel_intel.adapters.road_layer_files.paved_road_reader import GeoJsonPavedRoadReader
from parcel_intel.adapters.road_layer_files.planning_reader import GeoJsonPlanningLayerReader
from parcel_intel.adapters.road_layer_files.planning_writer import (
    GeoJsonPlanningLayerWriter,
    PlanningLayerFileError,
)
from parcel_intel.adapters.road_layer_files.planning_writer import (
    layer_to_geojson_text as planning_layer_to_geojson_text,
)
from parcel_intel.adapters.road_layer_files.public_utility_forest_writer import (
    layer_to_geojson_text as forest_layer_to_geojson_text,
)
from parcel_intel.adapters.road_layer_files.sigpac_writer import (
    GeoJsonSigpacLayerWriter,
    SigpacLayerFileError,
)
from parcel_intel.adapters.road_layer_files.street_directory_reader import (
    GeoJsonStreetRoadLayerReader,
)
from parcel_intel.adapters.road_layer_files.street_directory_writer import (
    GeoJsonStreetRoadLayerWriter,
    StreetRoadLayerFileError,
    street_road_layer_to_geojson_text,
)
from parcel_intel.adapters.road_layer_files.watercourse_easement_writer import (
    GeoJsonWatercourseEasementLayerWriter,
    WatercourseEasementFileError,
)
from parcel_intel.adapters.road_layer_files.watercourse_easement_writer import (
    layer_to_geojson_text as easement_layer_to_geojson_text,
)
from parcel_intel.adapters.road_network import client as roadlink_client
from parcel_intel.adapters.road_network.adapter import RoadNetworkAdapter
from parcel_intel.adapters.sentinel2.campaign_cache import CampaignCache
from parcel_intel.adapters.sentinel2.campaign_download import CampaignDownloader
from parcel_intel.adapters.sentinel2.client import (
    ContentLengthGetter,
    JsonPoster,
    RangedHttpGetter,
    default_content_length_getter,
    default_json_poster,
    default_ranged_http_getter,
)
from parcel_intel.adapters.sentinel2.scenes_reader import CachedSentinelNdviScenes
from parcel_intel.adapters.sentinel_ndvi_files import JsonSentinelNdviSignalWriter
from parcel_intel.adapters.shapely_geometry import (
    ShapelyCorridorSubtractor,
    ShapelyEnclosureCover,
    ShapelyHolePartitioningClipper,
    ShapelyLineBuffer,
    ShapelyLineClipper,
    ShapelyParcelStripCover,
    ShapelyPolygonClipper,
    ShapelyPolygonPartClipper,
)
from parcel_intel.adapters.shapely_geometry.difference import ShapelyPolygonDifference
from parcel_intel.adapters.shapely_geometry.enclosed_faces import ShapelyEnclosedFaces
from parcel_intel.adapters.shapely_geometry.line_area_length import ShapelyLineAreaLength
from parcel_intel.adapters.shapely_geometry.line_area_traversal import ShapelyLineAreaTraversal
from parcel_intel.adapters.shapely_geometry.line_proximity_cover import (
    ShapelyLineProximityCover,
)
from parcel_intel.adapters.shapely_geometry.line_zone_cover import (
    ShapelyLineZoneCover,
    ShapelyLineZoneIntervals,
)
from parcel_intel.adapters.shapely_geometry.stretch_footprint import ShapelyStretchFootprint
from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.adapters.sigpac import client as sigpac_client
from parcel_intel.adapters.sigpac.adapter import SigpacEnclosureAdapter
from parcel_intel.adapters.strip_occupation_files import (
    GeoJsonStripOccupationReader,
    GeoJsonStripOccupationWriter,
)
from parcel_intel.adapters.tanda_transfer_files import FileTandaTransferSink, PreviousIndexFiles
from parcel_intel.adapters.trail_layers import (
    GeoJsonCadastralRoadWriter,
    GeoJsonNamedPlaceLayerReader,
    GeoJsonPlanningZoneReader,
    GeoJsonPublicUtilityForestLayerReader,
    GeoJsonTrailLayerReader,
    GeoJsonWatercourseEasementLayerReader,
    NamedPlaceLayerFormatError,
    PlanningLayerFormatError,
    PublicUtilityForestLayerFormatError,
    TrailLayerFormatError,
    WatercourseEasementLayerFormatError,
)
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
    GeoJsonLivestockTrailPiecesReader,
)
from parcel_intel.adapters.validation_cases.casos_campo_json import CasosCampoFiles
from parcel_intel.adapters.validation_cases.casos_json import (
    apply_curated_lines,
    parse_validation_cases,
)
from parcel_intel.adapters.validation_cases.congelacion import (
    PARTES,
    Congelado,
    ErrorCongelacion,
    OrigenPartes,
    calcular_huella,
    cargar_casos,
    congelar,
    etiqueta_de,
    nombre_fichero,
    partes_cambiadas,
    versiones,
)
from parcel_intel.adapters.validation_cases.geometrias_curadas import (
    cargar_geometrias_curadas,
)
from parcel_intel.adapters.watercourse_crossing_files import JsonWatercourseCrossingWriter
from parcel_intel.adapters.width_signal_files import GeoJsonWidthSignalWriter
from parcel_intel.adapters.width_signal_files.geojson_reader import GeoJsonWidthSignalReader
from parcel_intel.adapters.withdrawn_pieces_files import (
    JsonWithdrawnPiecesReader,
    JsonWithdrawnPiecesSink,
)
from parcel_intel.application.annotate_historic_sheets import (
    AnnotateHistoricSheetsUseCase,
    MunicipalSheetListing,
)
from parcel_intel.application.archive_catalog import ReadArchiveCatalogsUseCase
from parcel_intel.application.assemble_backoffice_deployment import (
    AssembleBackofficeDeploymentUseCase,
    AssembleResult,
    BackofficeTransferSources,
    indicio_package_set_problems,
    strip_package_set_problems,
)
from parcel_intel.application.assess_built_zones import AssessBuiltZonesUseCase
from parcel_intel.application.assess_indicio_containment import AssessIndicioContainmentUseCase
from parcel_intel.application.assess_osm_road_overlaps import (
    AssessOsmRoadOverlapsUseCase,
    MunicipalRoadOverlapOutcome,
    RecordOsmRoadOverlapsUseCase,
)
from parcel_intel.application.assess_planning_stretches import AssessPlanningStretchesUseCase
from parcel_intel.application.assess_road_crossings import AssessRoadCrossingsUseCase
from parcel_intel.application.assess_watercourse_crossings import (
    NO_LAYER_WARNING,
    AssessWatercourseCrossingsUseCase,
    MunicipalWatercourseCrossingOutcome,
    RecordWatercourseCrossingsUseCase,
)
from parcel_intel.application.associate_legal_statuses import (
    AssociateLegalStatusesUseCase,
    MunicipalLegalStatusFailure,
)
from parcel_intel.application.associate_legal_widths import (
    AssociateLegalWidthsUseCase,
    MunicipalLegalWidthFailure,
)
from parcel_intel.application.author_rule_proposal import AuthorRuleProposalUseCase
from parcel_intel.application.barrier_signal import ComputeBarrierSignalUseCase
from parcel_intel.application.build_cadastral_road_layer import BuildCadastralRoadLayerUseCase
from parcel_intel.application.build_comparison_images import BuildComparisonImagesUseCase
from parcel_intel.application.build_comparison_series import (
    BuildComparisonSeriesUseCase,
    SeriesFailuresError,
    SeriesRequestLimitError,
)
from parcel_intel.application.build_convergence_tables import BuildConvergenceTablesUseCase
from parcel_intel.application.build_evidence_packages import BuildEvidencePackagesUseCase
from parcel_intel.application.build_indicio_comparison_series import (
    BuildIndicioComparisonSeriesUseCase,
)
from parcel_intel.application.build_indicio_comparisons import BuildIndicioComparisonsUseCase
from parcel_intel.application.build_indicio_legal_statuses import (
    BuildIndicioLegalStatusesUseCase,
)
from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase
from parcel_intel.application.build_indicio_planning_contexts import (
    BuildIndicioPlanningContextsUseCase,
)
from parcel_intel.application.build_inventory_request_page import (
    BuildInventoryRequestPageUseCase,
    InventoryRequestTextInvalidError,
)
from parcel_intel.application.build_municipal_comparisons import (
    BuildMunicipalComparisonsUseCase,
    ComparisonFailuresError,
    MunicipalWindowLimitError,
)
from parcel_intel.application.build_municipal_livestock_trail_layers import (
    BuildMunicipalLivestockTrailLayersUseCase,
)
from parcel_intel.application.build_municipal_named_place_layers import (
    BuildMunicipalNamedPlaceLayersUseCase,
)
from parcel_intel.application.build_municipal_planning_layers import (
    BuildMunicipalPlanningLayersUseCase,
)
from parcel_intel.application.build_municipal_public_utility_forest_layers import (
    BuildMunicipalPublicUtilityForestLayersUseCase,
)
from parcel_intel.application.build_municipal_report import BuildMunicipalReportUseCase
from parcel_intel.application.build_municipal_road_layers import BuildMunicipalRoadLayersUseCase
from parcel_intel.application.build_municipal_sigpac_layers import (
    BuildMunicipalSigpacLayersUseCase,
)
from parcel_intel.application.build_municipal_watercourse_easement_layers import (
    BuildMunicipalWatercourseEasementLayersUseCase,
)
from parcel_intel.application.build_street_citations import BuildStreetCitationsUseCase
from parcel_intel.application.build_street_directory_layer import (
    BuildStreetDirectoryRoadLayersUseCase,
)
from parcel_intel.application.build_strip_packages import (
    BuildStripPackagesUseCase,
    WithdrawnStripCounts,
)
from parcel_intel.application.build_trail_evidence import BuildTrailEvidenceUseCase
from parcel_intel.application.cadastral_shapefile_report import (
    BuildCadastralShapefileReportUseCase,
)
from parcel_intel.application.calibrate_parcel_in_strip import (
    CalibrateParcelInStripUseCase,
    ParcelStripMeasurement,
)
from parcel_intel.application.check_raw_source import CheckRawSourceUseCase
from parcel_intel.application.close_tanda import CloseTandaResult, CloseTandaUseCase
from parcel_intel.application.compute_indicio_stretches import ComputeIndicioStretchesUseCase
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.application.compute_inventory_official_width import (
    ComputeInventoryOfficialWidthUseCase,
)
from parcel_intel.application.cut_signals import (
    CadastralParcelSignalProvider,
    CadastralZoningSignalProvider,
    CutSignalProvider,
)
from parcel_intel.application.decide_piece_withdrawals import DecidePieceWithdrawalsUseCase
from parcel_intel.application.derive_field_cases import (
    DeriveFieldCasesUseCase,
    MunicipalFieldCaseOutcome,
)
from parcel_intel.application.detect_cut_candidates import DetectCutCandidatesUseCase
from parcel_intel.application.detect_discrepancies import DetectDiscrepanciesUseCase
from parcel_intel.application.detect_parcel_in_strip import DetectParcelInStripUseCase
from parcel_intel.application.detect_strip_occupation import DetectStripOccupationUseCase
from parcel_intel.application.detect_width_narrowing import DetectWidthNarrowingUseCase
from parcel_intel.application.download_osm_roads import DownloadOsmRoadsUseCase
from parcel_intel.application.evaluate_candidates import EvaluateCandidatesUseCase
from parcel_intel.application.expire_notices import ExpireNoticesUseCase, ExpiryResult
from parcel_intel.application.fit_historic_frames import (
    FitHistoricFramesUseCase,
    FrameFitOutcome,
    HistoricFrameFitError,
)
from parcel_intel.application.fit_renovation_sheet import FitRenovationSheets, SheetOutcome
from parcel_intel.application.generate_dossier import GenerateDossierUseCase
from parcel_intel.application.generate_municipal_report import (
    GenerateMunicipalReportUseCase,
    ReportGenerationResult,
)
from parcel_intel.application.historic_coverage import CuratedHistoricCoverageSource
from parcel_intel.application.import_backoffice_decisions import (
    ImportBackofficeDecisionsUseCase,
    ImportCounts,
    ImportResult,
)
from parcel_intel.application.import_field_checks import FieldImportResult, ImportFieldChecksUseCase
from parcel_intel.application.import_indicio_decisions import ImportIndicioDecisionsUseCase
from parcel_intel.application.import_strip_decisions import (
    ImportStripDecisionsUseCase,
    ListedStripFingerprints,
    ListedWithdrawnStripFingerprints,
)
from parcel_intel.application.kit_campo import PublishFieldKitUseCase, PublishFieldProjectUseCase
from parcel_intel.application.list_candidate_reviews import (
    ListCandidateReviewsUseCase,
    MunicipalReviewListing,
    ReviewPriority,
)
from parcel_intel.application.list_field_checks import (
    ListFieldChecksUseCase,
    MunicipalFieldCheckListing,
)
from parcel_intel.application.list_indicio_reviews import (
    ListIndicioReviewsUseCase,
    MunicipalIndicioReviewListing,
)
from parcel_intel.application.list_pending_downloads import (
    list_pending_downloads,
    render_markdown,
)
from parcel_intel.application.list_strip_reviews import (
    ListStripReviewsUseCase,
    MunicipalStripReviewListing,
)
from parcel_intel.application.list_year_observations import (
    ListYearObservationsUseCase,
    MunicipalObservationListing,
)
from parcel_intel.application.load_historic_trails import HistoricUnitUseCase
from parcel_intel.application.measure_barrier_signal import (
    BarrierSignalMismatchError,
    MeasureBarrierSignalUseCase,
)
from parcel_intel.application.measure_field_precision import (
    FieldPrecisionMeasurement,
    MeasureFieldPrecisionUseCase,
)
from parcel_intel.application.moderate_notices import ModerateNoticesUseCase, ModerationResult
from parcel_intel.application.prepare_backoffice_release import (
    PreparationResult,
    PrepareBackofficeReleaseUseCase,
)
from parcel_intel.application.prepare_batch_review import PrepareBatchReviewUseCase
from parcel_intel.application.prepare_historic_frames import (
    HistoricFramePrepareError,
    PrepareHistoricFramesUseCase,
)
from parcel_intel.application.prioritize_candidates import PrioritizeCandidatesUseCase
from parcel_intel.application.publication_pass import PublicationPassUseCase
from parcel_intel.application.publish_candidates import PublishCandidatesUseCase
from parcel_intel.application.publish_coverage import PublishCoverageUseCase
from parcel_intel.application.publish_discrepancies import PublishDiscrepanciesUseCase
from parcel_intel.application.publish_inventory_status import PublishInventoryStatusUseCase
from parcel_intel.application.publish_layers import (
    DEFAULT_LAYERS,
    PublishLayersUseCase,
)
from parcel_intel.application.publish_livestock_trail_routes import (
    PublishLivestockTrailRoutesUseCase,
)
from parcel_intel.application.publish_strip_indicios import (
    PublishStripIndiciosUseCase,
    StripPublicationResult,
)
from parcel_intel.application.read_cadastral_zoning import ReadCadastralZoningUseCase
from parcel_intel.application.read_strip_parcel_sources import ReadStripParcelSourcesUseCase
from parcel_intel.application.sentinel_ndvi_signal import ComputeSentinelNdviSignalUseCase
from parcel_intel.application.summarize_batch import SummarizeBatchUseCase
from parcel_intel.application.sync_private_data import SyncPrivateDataUseCase
from parcel_intel.application.transfer_reviews import MunicipalTransferResult, TransferReviews
from parcel_intel.application.transfer_tanda import (
    TandaTransferOutcome,
    TransferTandaReviewsUseCase,
)
from parcel_intel.application.upload_evidence_packages import (
    MunicipalUpload,
    UploadEvidencePackagesUseCase,
)
from parcel_intel.application.upload_infrastructure_crossings import (
    UploadInfrastructureCrossingsUseCase,
)
from parcel_intel.application.upload_publication_inputs import (
    HISTORIC_LABEL,
    UploadPublicationInputsUseCase,
)
from parcel_intel.cli import (
    bocm_historico,
    metadatos_sitio,
    reglas_candidatas,
    relatos,
    vias_pagina,
)
from parcel_intel.domain import dossier_frames, field_case_texts
from parcel_intel.domain import field_case as field_case_domain
from parcel_intel.domain import indicio_planning_context as planning_context_module
from parcel_intel.domain import inventory_status as inventory_status_module
from parcel_intel.domain import report_document as report_document_module
from parcel_intel.domain import report_letter as report_letter_module
from parcel_intel.domain.ai_settings import AiOff
from parcel_intel.domain.archive_citation import (
    ARCHIVE_FUNDS,
    ArchiveCatalog,
    format_archive_citation,
)
from parcel_intel.domain.backoffice_export import MUNICIPALITY_RE
from parcel_intel.domain.backoffice_release import render_preparation_summary
from parcel_intel.domain.barrier_measurement import BarrierMeasurementReport
from parcel_intel.domain.barrier_signal import BARRIER_SIGNAL_ACTIVE, BarrierReading
from parcel_intel.domain.batch_summary import render_summary_json, render_summary_markdown
from parcel_intel.domain.built_zone import ConstructionsInArea, MunicipalBuiltZoneReport
from parcel_intel.domain.cadastral_road import CadastralRoadLayer
from parcel_intel.domain.cadastral_shapefile import (
    NO_DESCRIPTION,
    CadastralShapefileReport,
    ComparisonUnavailable,
    LayerCrs,
    MunicipalityShapefileReport,
    ShapefileLayerSummary,
)
from parcel_intel.domain.cadastral_zoning import CadastralZone, CadastralZoningLayer
from parcel_intel.domain.cadastre_codes import (
    CADASTRE_CODE_UNVERIFIED_WARNING,
    CadastreCodeStatus,
    CadastreCodeUnknownError,
    CadastreMunicipality,
    CadastreMunicipalityNotFoundError,
    cadastre_code_for,
    cadastre_municipality,
)
from parcel_intel.domain.candidate_evaluation import (
    MATCH_CRITERION_V1,
    CandidateEvaluationInputError,
    EvaluableCandidate,
    EvaluationResult,
    MatchCriterion,
    ValidationCase,
)
from parcel_intel.domain.candidate_inventory import CandidateInventoryState
from parcel_intel.domain.candidate_review import (
    CANDIDATE_QUALIFIERS,
    CandidateQualifier,
    ReviewedCandidate,
)
from parcel_intel.domain.comparison_image import DegenerateStretchError, StretchComparison
from parcel_intel.domain.comparison_series import SeriesManifest
from parcel_intel.domain.convergence import (
    APPEARS_MIN_FRACTION,
    InvalidConvergenceStretchError,
    check_appears_min_fraction,
)
from parcel_intel.domain.decision_pr_body import InvalidDecisionPrBodyError, decision_pr_body
from parcel_intel.domain.digitization import StaleApprovalError
from parcel_intel.domain.disappearance import (
    CandidateSeries,
    DisappearanceInterval,
    Inconclusive,
    NoChange,
    NotObserved,
    vintage_label,
)
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.discrepancy_detection import criterion_label
from parcel_intel.domain.discrepancy_report import CriterionChange, LayerStatus
from parcel_intel.domain.field_case import FIELD_CASE_CIRCULARITY
from parcel_intel.domain.field_precision import (
    NO_FIELD_CASES,
    NOT_ENOUGH_FIELD_CASES,
    FieldPrecision,
)
from parcel_intel.domain.geometry import BBox, bbox_with_margin, outward_integer_bbox, shape_bbox
from parcel_intel.domain.georeferencing import (
    ControlPointSet,
    GeoreferenceFit,
    GeoreferenceRejectedError,
    UnitSpec,
    Verdict,
    WorkingImage,
    occupied_quadrants,
    thresholds_m,
    unit_thresholds,
)
from parcel_intel.domain.historic_frame import InvalidFrameFootprintError, InvalidFrameUrlError
from parcel_intel.domain.historic_frame_fit import (
    FRAME_CHECK_MAX_M,
    FRAME_CHECK_RMSE_M,
    FRAME_FIT_PROFILE,
    FRAME_LOO_M,
    FRAME_MAX_RESIDUAL_M,
    FRAME_MIN_QUADRANTS,
    FRAME_MIN_RETAINED,
    FRAME_MIN_SPREAD,
)
from parcel_intel.domain.import_summary import (
    Importer,
    ImportSummary,
    InvalidImportSummaryError,
    MunicipalSummary,
)
from parcel_intel.domain.indicio_planning_context import (
    PlanningContextNotes,
    compute_planning_context_text_hash,
)
from parcel_intel.domain.indicio_public_marks import IndicioReviewNotes
from parcel_intel.domain.indicio_review import INDICIO_QUALIFIERS, IndicioQualifier
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.indicio_union_texts import compute_union_text_hash
from parcel_intel.domain.indicio_union_types import UnionNotes
from parcel_intel.domain.inventory_request_template import TextModifiedAfterReviewError
from parcel_intel.domain.legal_status import (
    TRAIL_LEGAL_STATES,
    LegalStatusMatch,
    LegalStatusUnitRef,
    MunicipalLegalStatusReport,
    cite_legal_act,
    describe_legal_status,
)
from parcel_intel.domain.legal_width import (
    LegalWidthMatch,
    LegalWidthUnitRef,
    MunicipalLegalWidthReport,
    describe_legal_width,
)
from parcel_intel.domain.livestock_trail_route import (
    RouteBuildError,
    RouteConsistencyError,
    RouteLegalStatusError,
    RouteLegalWidthError,
    RouteSet,
    RouteTypeTextError,
)
from parcel_intel.domain.manual_download import (
    MANUAL_SOURCES,
    SCOPE_MUNICIPALITIES,
    Scope,
)
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.municipal_planning import MunicipalPlanningLayer
from parcel_intel.domain.municipal_public_utility_forests import MunicipalPublicUtilityForestLayer
from parcel_intel.domain.municipal_road_layer import MunicipalRoadLayerBatch
from parcel_intel.domain.municipality import (
    HITO_MUNICIPALITY_CODES,
    SCOPE_MUNICIPALITY_CODES,
    MunicipalBoundary,
)
from parcel_intel.domain.named_place import (
    DISCARD_REASONS,
    NAMED_PLACE_NOTICE,
    MunicipalNamedPlaceLayer,
    NamedPlaceClassError,
)
from parcel_intel.domain.network_priority import describe_priority
from parcel_intel.domain.notice import RejectionReason
from parcel_intel.domain.notice_moderation import new_notice_public_id, new_photo_name
from parcel_intel.domain.package_upload import REVIEW_PACKAGES, STRIP_PACKAGES
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.parcel_strip import (
    HIGH_CONFIDENCE_FRACTION,
    MEDIUM_CONFIDENCE_FRACTION,
    MIN_PIECE_AREA_M2,
    PARCEL_STRIP_THRESHOLD,
    PARCEL_STRIP_TOLERANCE_M,
    MunicipalParcelStripReport,
)
from parcel_intel.domain.parcel_strip_calibration import MunicipalCalibration
from parcel_intel.domain.physical_barrier import BARRIER_KINDS, BarrierDownload
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_REASONS, WithdrawalNotes
from parcel_intel.domain.planning_polygon import UnknownPlanningClassificationError
from parcel_intel.domain.planning_stretch import (
    CATEGORY_ORDER,
    UNCLASSIFIABLE_REASON,
    MunicipalPlanningStretchReport,
    PlanningCoverInconsistentError,
)
from parcel_intel.domain.private_catalog import SOURCE_RE, PrivateCatalogError, SyncSummary
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.publication import NotRedistributableError
from parcel_intel.domain.published_axis import (
    NO_PUBLISHED_AXIS_REASONS,
    PublishedAxisError,
    RecordedAxes,
    RouteAxisMismatchError,
)
from parcel_intel.domain.published_discrepancy import OmittedByLicense
from parcel_intel.domain.published_layers import (
    PUBLISHABLE_LAYER_IDS,
    AreaLayerId,
    PublishableLayerId,
    is_area_layer,
    is_point_layer,
)
from parcel_intel.domain.published_legal_width import PUBLISHED_WIDTH_OUTCOMES
from parcel_intel.domain.published_type_text import TYPE_TEXT_CLASSES
from parcel_intel.domain.raw_source import LOT_NAME_RE, RAW_SOURCES, LotMode, LotVerdict
from parcel_intel.domain.renovation_sheet import accuracy_profile, other_crs
from parcel_intel.domain.renovation_sheet_points import PointFitReport
from parcel_intel.domain.report_document import ReportTextsNotApprovedError
from parcel_intel.domain.review_agreement import NO_PAIRS, MunicipalAgreement
from parcel_intel.domain.review_import import StalePolicy
from parcel_intel.domain.road_crossing import MunicipalRoadCrossingReport
from parcel_intel.domain.road_segment import ROAD_SURFACES, RoadSurface
from parcel_intel.domain.rule import Rule, WithinDistanceCondition
from parcel_intel.domain.scope import (
    ScopeStage,
    UnknownScopeBatchError,
    batch_codes,
    published_codes,
    review_batch_codes,
    review_batch_ids,
    scope_batch,
    unpublished_codes,
)
from parcel_intel.domain.sentinel_ndvi_signal import Campaign
from parcel_intel.domain.sigpac_enclosure import MunicipalSigpacEnclosures, SigpacLayerBatch
from parcel_intel.domain.street_directory import MunicipalStreetRoadLayer
from parcel_intel.domain.strip_axis import StripAxis
from parcel_intel.domain.strip_occupation import MunicipalOccupationReport
from parcel_intel.domain.strip_package import queue_signals
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_review import ReviewedStripIndicio
from parcel_intel.domain.watercourse_easement import MunicipalWatercourseEasementLayer
from parcel_intel.domain.width_signal import MunicipalWidthReport
from parcel_intel.domain.withdrawn_context import (
    WithdrawnContextNotes,
    compute_withdrawn_context_text_hash,
)
from parcel_intel.ports.backoffice_deployment import MunicipalPackageFiles
from parcel_intel.ports.candidate_fingerprint_source import CandidateFingerprintSource
from parcel_intel.ports.comparison_series import ComparisonSeriesSource
from parcel_intel.ports.errors import (
    AreaQueryLimitExceededError,
    BackofficeDeploymentMissingIndicioPackagesError,
    BackofficeDeploymentMissingPackagesError,
    BackofficeDeploymentMissingStripPackagesError,
    BackofficeDeploymentRejectedError,
    BarrierSignalFileError,
    CadastralServiceError,
    ClippedGeometryHasHolesError,
    CuratedUnitNotFoundError,
    CutCandidateFileError,
    DiscrepancyReportUnavailableError,
    EvidenceImageFormatError,
    FrameFootprintResponseError,
    HistoricFrameFileError,
    HistoricFrameManifestError,
    ImportSummaryFileError,
    IncompleteWfsResponseError,
    IndicioStretchFileUnreadableError,
    InternalReportRequiredError,
    InvalidLlmProposalError,
    InvalidRuleLayerError,
    LivestockTrailCacheUnavailableError,
    MunicipalBoundaryNotFoundError,
    MunicipalBoundaryUnusableError,
    MunicipalityOutsideScopeError,
    NamedPlaceDownloadError,
    NamedPlaceLicenseMissingError,
    NamedPlaceTextsNotApprovedError,
    OsmRoadOverlapWriteError,
    PavedRoadLayerInvalidError,
    PlanningLayerInvalidError,
    PrivateDataStoreError,
    PrivateDataUnavailable,
    RawImageMismatchError,
    RuleProposalNotFoundError,
    ShapefileInputError,
    SheetPdfFormatError,
    SheetSourceUnavailableError,
    StreetDirectoryFeedError,
    StreetDirectoryFormatError,
    StreetDirectorySourceUnavailableError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
    TruncatedAreaQueryError,
    WatercourseCrossingWriteError,
    WatercourseDownloadError,
    WatercourseLicenseMissingError,
    WorkingImageUnavailableError,
)
from parcel_intel.ports.georeference_repository import GeoreferenceRepositoryPort
from parcel_intel.ports.historic_coverage import HistoricCoverageSource
from parcel_intel.ports.inventory_status import InventoryStatusFileError
from parcel_intel.ports.kit_campo import KitSinkError, PublishedLayerFileError
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from parcel_intel.ports.notice_store import NoticeStore
from parcel_intel.ports.osm_road import OsmRoadPort
from parcel_intel.ports.physical_barrier import BarrierDataUnavailableError, PhysicalBarrierPort
from parcel_intel.ports.private_data_publisher import PrivateDataPublisher
from parcel_intel.ports.publication_pass import GitWorkspace, RepublicationLauncher
from parcel_intel.ports.strip_fingerprint_source import StripFingerprintSource
from parcel_intel.ports.strip_signal_source import StripSignalSource
from parcel_intel.ports.strip_skeleton import StripSkeletonPort
from parcel_intel.ports.width_signal import MunicipalLivestockTrailLayerPort

_LAYER_CHOICES = ["dph_cauce", "via_pecuaria", "red_natura_plan"]

AMBITO_HITO_INE = HITO_MUNICIPALITY_CODES
"""Los municipios de las tandas publicadas del ámbito (hoy el piloto: Colmenar de Oreja,
Aranjuez, Chinchón, Belmonte de Tajo, Villaconejos, Villarejo de Salvanés y Valdelaguna).
La tabla es `domain/scope.py` (ADR 0166; REGISTRY.md, "Ámbito del hito")."""

AMBITO_HITO_BBOX_ETRS89 = (39.98, -3.62, 40.22, -3.15)
"""(lat_min, lon_min, lat_max, lon_max) en EPSG:4258 con el que se pide el WFS del IGN."""

UNPUBLISHED_SCOPE_REFUSED = (
    "municipio {ine} de la tanda {tanda} no publicada: este comando publica o cura y no lo "
    "admite (ADR 0166)"
)

INTERNAL_COMMANDS: frozenset[str] = frozenset(
    {
        "sentinel-ndvi-indicios",
        "cruces-cauce",
        "descargas-pendientes",
        "vias-pecuarias-municipios",
        "sondear-provisionales",
        "montes-utilidad-publica-municipios",
        "planeamiento-municipios",
        "callejero-caminos-municipios",
        "sigpac-municipios",
        "servidumbre-cauces-municipios",
        "nomenclator-ngbe-municipios",
        "osm-barreras-municipios",
        "osm-viales-municipios",
        "viales-osm",
        "sentinel-ndvi-municipios",
        "resumen-tanda",
        "camino-actual-municipios",
        "catastro-caminos",
        "catastro-poligonos",
        "catastro-shapefile-informe",
        "discrepancias",
        "candidatos-corte",
        "prioridad-red",
        "barreras-osm-candidatos",
        "zona-edificada",
        "planeamiento-trozos",
        "red-ign-trozos",
        "tramos-indicio",
        "estrechamiento-via-pecuaria",
        "anchuras-legales",
        "estado-juridico-vias",
        "ocupacion-franja",
        "parcela-en-franja",
        "imagenes-comparacion",
        "imagenes-comparacion-indicios",
        "imagenes-serie",
        "imagenes-serie-indicios",
        "bocm-historico",
        "bocm-historico-estado",
        "bocm-historico-criba",
        "bocm-historico-validar",
        "candidatas-reglas",
    }
)
"""Subcomandos que solo escriben en `data/derived/` (o solo imprimen): admiten `--tanda`."""

PUBLISHING_COMMANDS: frozenset[str] = frozenset(
    {
        "author",
        "review list",
        "review approve",
        "review reject",
        "revision-candidatos",
        "revision-franja",
        "revision-indicios",
        "cierre-piloto",
        "trasladar-revisiones",
        "revision-campo",
        "casos-campo",
        "catalogo-archivo",
        "publicar-franja",
        "observaciones-candidatos",
        "anotaciones-catastro-historico",
        "medir-candidatos",
        "medir-barreras-osm",
        "calibrar-parcela-franja",
        "congelar-validacion",
        "comprobar-validacion",
        "publicar-capas",
        "publicar-vias",
        "publicar-cobertura",
        "publicar-inventario",
        "publicar-relatos",
        "publicar-pagina-vias",
        "publicar-metadatos-sitio",
        "publicar-solicitud-inventario",
        "publicar-discrepancias",
        "publicar-kit-campo",
        "publicar-kit-campo-qfield",
        "publicar-candidatos",
        "paquete-evidencia",
        "paquete-indicios",
        "paquete-franjas",
        "dossier",
        "informe",
        "fotogramas-candidatos preparar",
        "fotogramas-candidatos encaje",
        "historico ajuste",
        "historico cargar",
        "historico evidencia",
        "historico imagen-pdf",
        "catastro-historico extraer",
        "catastro-historico encaje",
        "importar-decisiones",
        "importar-decisiones-indicios",
        "importar-decisiones-franja",
        "republicar-decisiones",
        "cuerpo-pr-republicacion",
        "cuerpo-pr-decisiones",
        "importar-campo",
        "datos-privados sincronizar",
        "datos-privados subir-paquetes",
        "datos-privados comprobar-fuente",
        "datos-privados subir-cruces",
        "datos-privados subir-entrada-publicacion",
        "pasada-publicacion",
        "avisos listar",
        "avisos caducidad",
        "avisos borrar",
        "avisos verificar",
        "avisos revisar",
        "avisos tapar",
        "avisos aprobar",
        "avisos rechazar",
    }
)
"""Subcomandos que publican o curan (escriben en `site/`, `curated/`, el repo privado o leen
`curated/` para validarlo) y en la duda: no tienen `--tanda` y rechazan los municipios de una
tanda no publicada (ADR 0166 y 0168)."""

REVIEW_DEPLOYMENT_COMMANDS: frozenset[str] = frozenset(
    {
        "armar-backoffice",
        "preparar-despliegue-backoffice",
        "revision-tanda",
        "datos-privados subir-paquetes-revision",
        "trasladar-tanda",
    }
)
"""Subcomandos que llevan los paquetes de indicios de una tanda en `revision` al despliegue del
backoffice (historia #988, ADR 0168): `--tanda` solo admite tandas en `revision` (hace falta la
fase en la tabla y además la opción explícita) y mantienen la guarda de `--municipio*`. Nada
de esto escribe en `site/` ni en `curated/`."""

REVIEW_TANDA_MUNICIPALITY_COMMANDS: frozenset[str] = frozenset({"trasladar-tanda"})
"""Los de `REVIEW_DEPLOYMENT_COMMANDS` cuyo `--municipio` acota la tanda en `revision`: su guarda
de `--municipio*` solo rechaza los de una tanda en preparación; el propio comando rechaza (2) los
que no son de la tanda pedida (#1043, ADR 0175)."""

REVIEW_CLOSURE_COMMANDS: frozenset[str] = frozenset({"cerrar-tanda"})
"""Cuarta clase (historia #1081, ADR 0179 §5): los que llevan a `curated/` lo decidido en una
tanda en `revision`. Ninguno tiene `--municipio` (la unidad es la tanda), todos exigen una tanda
en `revision` (salida 2 sin leer nada) y corren solo en local o en el workflow del repo
privado, con la guarda de los importadores (ADR 0127). Excepción de ADR 0166 §7 y 0168 §2:
`curated/` antes de la fase, solo lo que escribe este comando."""

REVIEW_SCOPE_REFUSED = (
    "tanda {tanda} en {estado}: solo una tanda en revisión entra en el despliegue del "
    "backoffice (ADR 0168)"
)


def _reject_not_in_review(batches: Iterable[str]) -> int | None:
    """Salida 2 con `REVIEW_SCOPE_REFUSED` si alguna tanda no está en `revision`."""
    refused = False
    for batch_id in dict.fromkeys(batches):
        stage = scope_batch(batch_id).stage
        if stage is not ScopeStage.REVIEW:
            refused = True
            print(REVIEW_SCOPE_REFUSED.format(tanda=batch_id, estado=stage.value), file=sys.stderr)
    return 2 if refused else None


def _scope_batch_id(value: str) -> str:
    try:
        scope_batch(value)
    except UnknownScopeBatchError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    return value


def _add_scope_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--tanda",
        type=_scope_batch_id,
        action="append",
        default=[],
        help="Municipios de una tanda del ámbito (ADR 0166); repetible",
    )


def _batch_scope_codes(args: argparse.Namespace) -> list[str]:
    """Para los comandos sin `--ambito`: las tandas pedidas o, sin ellas, el ámbito publicado."""
    tandas: list[str] = getattr(args, "tanda", [])
    if not tandas:
        return list(AMBITO_HITO_INE)
    return list(dict.fromkeys(code for tanda in tandas for code in batch_codes(tanda)))


def _layer_scope_codes(codes: Iterable[str]) -> list[str]:
    """El ámbito publicado más los códigos pedidos que están en alguna tanda: los de fuera del
    ámbito no se piden al WFS (siguen fallando donde fallaban)."""
    extra = (code for code in codes if code in SCOPE_MUNICIPALITY_CODES)
    return list(dict.fromkeys([*AMBITO_HITO_INE, *extra]))


def _scope_codes(args: argparse.Namespace) -> list[str]:
    """Municipios de `--ambito` (las tandas publicadas) y de cada `--tanda`, sin repetir."""
    codes: list[str] = list(published_codes()) if args.ambito else []
    for tanda in getattr(args, "tanda", []):
        codes.extend(code for code in batch_codes(tanda) if code not in codes)
    return codes


def _reject_preparation(codes: Iterable[str], *, allow_review: bool = False) -> int | None:
    refused = unpublished_codes(codes)
    if allow_review:
        refused = tuple(
            (ine, tanda)
            for ine, tanda in refused
            if scope_batch(tanda).stage is not ScopeStage.REVIEW
        )
    if not refused:
        return None
    for ine, tanda in refused:
        print(UNPUBLISHED_SCOPE_REFUSED.format(ine=ine, tanda=tanda), file=sys.stderr)
    return 2


def _municipality_dests(leaf: argparse.ArgumentParser) -> tuple[str, ...]:
    """Destinos de todas las opciones de municipio de una hoja (`--municipio*` e `--ine`)."""
    return tuple(
        action.dest
        for action in leaf._actions
        if any(o == "--ine" or o.startswith("--municipio") for o in action.option_strings)
    )


def _municipality_args(args: argparse.Namespace, dests: Iterable[str]) -> list[str]:
    found: list[str] = []
    for dest in dests:
        raw = getattr(args, dest, None)
        if raw is None:
            continue
        found.extend([raw] if isinstance(raw, str) else [str(item) for item in raw])
    return found


def _guard_publishing(
    func: Callable[[argparse.Namespace], int],
    dests: tuple[str, ...],
    *,
    allow_review: bool = False,
) -> Callable[[argparse.Namespace], int]:
    @functools.wraps(func)
    def guarded(args: argparse.Namespace) -> int:
        refused = _reject_preparation(_municipality_args(args, dests), allow_review=allow_review)
        return refused if refused is not None else func(args)

    return guarded


def _leaf_parsers(
    parser: argparse.ArgumentParser, prefix: str = ""
) -> Iterator[tuple[str, argparse.ArgumentParser]]:
    sub = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not sub:
        yield prefix, parser
        return
    for name, child in sub[0].choices.items():
        yield from _leaf_parsers(child, f"{prefix} {name}".strip())


def _add_tanda_to_internal(parser: argparse.ArgumentParser) -> None:
    """`--tanda` en los internos con `--ambito` y en los que ya tienen una lista de municipios
    por defecto (`vias-pecuarias-municipios`, `camino-actual-municipios`)."""
    for name, leaf in _leaf_parsers(parser):
        if name not in INTERNAL_COMMANDS:
            continue
        options = {o for a in leaf._actions for o in a.option_strings}
        if "--ambito" in options or name in _TANDA_WITHOUT_AMBITO:
            _add_scope_arguments(leaf)


_TANDA_WITHOUT_AMBITO = frozenset({"vias-pecuarias-municipios", "camino-actual-municipios"})


def _install_scope_guards(parser: argparse.ArgumentParser) -> None:
    """Envuelve cada subcomando de `PUBLISHING_COMMANDS` con la guarda de tandas no publicadas.
    Un subcomando sin clasificar no se envuelve y lo detecta el test de clasificación."""
    for name, leaf in _leaf_parsers(parser):
        func = leaf.get_default("func")
        if name in PUBLISHING_COMMANDS | REVIEW_DEPLOYMENT_COMMANDS and func is not None:
            leaf.set_defaults(
                func=_guard_publishing(
                    func,
                    _municipality_dests(leaf),
                    allow_review=name in REVIEW_TANDA_MUNICIPALITY_COMMANDS,
                )
            )


REPOSITORY_URL = "https://github.com/murcialito/paso-comun"
"""Procedencia del índice de capas publicadas (historia #84)."""

PUBLISH_SIZE_THRESHOLD_BYTES = 3_000_000
"""Por encima de este peso, `publicar-capas` simplifica la geometría (ADR 0036, umbral de
producto alineado con #86)."""

PRIVATE_DATA_REPO = "murcialito/paso-comun-datos"
"""Repo privado de datos internos (ADR 0055). Solo lo usa `datos-privados sincronizar`,
que se lanza en local (el fundador, o Claude Code si él lo pide); ningún workflow del repo
público (ADR 0055 §5). Excepción (historia #651, ADR de #649): el workflow del propio repo
privado, con `GITHUB_REPOSITORY` igual a este valor."""
PRIVATE_DATA_NO_ACCESS = "sin acceso al repo de datos privados; nada que hacer"
PRIVATE_DATA_REFUSAL = (
    "la sincronización de datos privados solo la lanza el fundador desde su terminal"
)
PRIVATE_DATA_ENV_GUARD = ("CI", "GITHUB_ACTIONS")
"""Si cualquiera está definida (aunque sea vacía), el comando se niega (ADR 0059 §5). Sin
`CLAUDECODE` desde la enmienda del 2026-11-28: en local, Claude Code puede lanzarlo si el
fundador se lo pide."""
PRIVATE_UPLOAD_REFUSAL = "la subida de datos privados solo la lanza el fundador desde su terminal"
PRIVATE_UPLOAD_NO_ACCESS = "sin acceso al repo de datos privados"
PRIVATE_DATA_STORE_FAILURE = "no se pudieron leer los catálogos del repo de datos privados"
IMPORT_DECISIONS_REFUSAL = (
    "la importación de decisiones del backoffice solo la lanza el fundador desde su terminal"
)
"""`importar-decisiones` (historia #418, ADR 0094) se niega con este texto si cualquier variable
de `PRIVATE_DATA_ENV_GUARD` está definida, salvo en el workflow del repo privado
(`GITHUB_REPOSITORY` igual a `PRIVATE_DATA_REPO`; historia #708, ADR 0127)."""
IMPORT_INDICIO_DECISIONS_REFUSAL = (
    "la importación de decisiones de indicios del backoffice solo la lanza el fundador desde "
    "su terminal"
)
"""`importar-decisiones-indicios` (historia #566) se niega con este texto en las mismas
condiciones que `importar-decisiones`."""
IMPORT_STRIP_DECISIONS_REFUSAL = (
    "la importación de decisiones de franjas del backoffice solo la lanza el fundador desde "
    "su terminal"
)
"""`importar-decisiones-franja` (historia #775) se niega con este texto en las mismas condiciones
que `importar-decisiones`."""
STRIP_SOURCES_CLASH = (
    "--paquetes-franjas y los ficheros internos (--capas, --estrechamiento, --ocupacion, "
    "--parcela-franja, --retirados, --publicado) se excluyen: da solo uno"
)
CANDIDATE_SOURCES_CLASH = "--entrada-candidatos y --paquetes-candidatos se excluyen: da solo uno"
IMPORT_FIELD_CHECKS_REFUSAL = (
    "la importación de comprobaciones de campo del backoffice solo la lanza el fundador desde "
    "su terminal"
)
"""`importar-campo` (historia #658, ADR 0123 §6) se niega con este texto en las mismas
condiciones que `importar-decisiones`."""
FIELD_PHOTOS_REVIEW_THRESHOLD = 50
"""Con tantos registros con foto en el registro privado, `importar-campo` avisa de revisar el
almacenamiento de las fotos (ADR de #514 §7)."""


AI_SETTINGS_PATH = Path("config/ia.json")
"""Interruptor único de la capa de IA (ADR 0174). Solo `author` y los comandos de IA lo leen."""
AI_OFF_MESSAGE = "La IA está apagada (config/ia.json): no se ha llamado a ningún modelo."


def _author(args: argparse.Namespace) -> int:
    if isinstance(JsonAiSettingsSource(AI_SETTINGS_PATH).settings(), AiOff):
        print(AI_OFF_MESSAGE, file=sys.stderr)
        return 1
    try:
        article_text = args.text.read_text(encoding="utf-8")
    except OSError as error:
        print(f"No se pudo leer el fichero {args.text}: {error}", file=sys.stderr)
        return 1

    with get_connection() as conn:
        repository = PostgisRuleRepository(conn)
        try:
            llm = DeepSeekAdapter()
        except MissingDeepSeekApiKeyError:
            print("Falta la variable de entorno DEEPSEEK_API_KEY.", file=sys.stderr)
            return 1
        use_case = AuthorRuleProposalUseCase(llm=llm, repository=repository)
        try:
            proposal = use_case.execute(article_text, args.layer)
        except InvalidRuleLayerError as error:
            print(f"Capa no reconocida: {error}", file=sys.stderr)
            return 1
        except InvalidLlmProposalError as error:
            print(f"Respuesta del LLM no válida, no se ha guardado nada: {error}", file=sys.stderr)
            return 1
        except DeepSeekApiError as error:
            print(f"Error llamando a DeepSeek: {error}", file=sys.stderr)
            return 1
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as error:
            print(f"No se pudo conectar con DeepSeek: {error}", file=sys.stderr)
            return 1

    rule = proposal.rule
    print(f"Propuesta creada: {rule.identifier}")
    print(f"  outcome: {rule.outcome}")
    print(f"  authority: {rule.authority}")
    print(f"  explicación: {proposal.explanation}")
    print(
        f"  coste: ${proposal.usage.cost_usd:.6f} "
        f"({proposal.usage.prompt_tokens} + {proposal.usage.completion_tokens} tokens, "
        f"modelo {proposal.usage.model})"
    )
    return 0


def _format_spatial(rule: Rule) -> str:
    spatial = rule.spatial
    if isinstance(spatial, WithinDistanceCondition):
        return f"{spatial.operation} / {spatial.layer} / meters={spatial.meters}"
    return f"{spatial.operation} / {spatial.layer}"


def _review_list(_args: argparse.Namespace) -> int:
    with get_connection() as conn:
        repository = PostgisRuleRepository(conn)
        proposals = repository.list_proposed()
    if not proposals:
        print("No hay propuestas pendientes.")
        return 0
    for proposal in proposals:
        rule = proposal.rule
        print(f"{rule.identifier}")
        print(f"  region: {rule.scope.region}")
        print(f"  soil_classes: {rule.scope.soil_classes}")
        print(f"  spatial: {_format_spatial(rule)}")
        print(f"  building_origin: {rule.attributes.building_origin}")
        print(f"  outcome: {rule.outcome}")
        print(f"  authority: {rule.authority}")
        print(
            f"  cita: {rule.citation.norm.title} — {rule.citation.article} "
            f"(vigente desde {rule.citation.in_force_since}, "
            f"{rule.citation.url or rule.citation.norm.url})"
        )
        print(f"  explicación: {proposal.explanation}")
        print(
            f"  coste: ${proposal.usage.cost_usd:.6f} "
            f"({proposal.usage.prompt_tokens} + {proposal.usage.completion_tokens} tokens, "
            f"modelo {proposal.usage.model})"
        )
        print()
    return 0


def _review_approve(args: argparse.Namespace) -> int:
    with get_connection() as conn:
        repository = PostgisRuleRepository(conn)
        try:
            repository.approve(args.identifier)
        except RuleProposalNotFoundError as error:
            print(str(error), file=sys.stderr)
            return 1
    print(f"Aprobada: {args.identifier}")
    return 0


def _review_reject(args: argparse.Namespace) -> int:
    with get_connection() as conn:
        repository = PostgisRuleRepository(conn)
        try:
            repository.reject(args.identifier)
        except RuleProposalNotFoundError as error:
            print(str(error), file=sys.stderr)
            return 1
    print(f"Rechazada: {args.identifier}")
    return 0


def _today() -> date:
    return datetime.now(tz=UTC).date()


def _format_provenance(provenance: Provenance) -> str:
    return (
        f"fuente={provenance.source} url={provenance.url} "
        f"fecha={provenance.retrieved_at.isoformat()} licencia={provenance.license}"
    )


def _format_layer(layer: MunicipalLivestockTrailLayer) -> str:
    municipality = layer.municipality
    lines = [
        f"{municipality.ine_code} {municipality.name}",
        f"  aviso: {layer.notice}",
        f"  límite: {_format_provenance(municipality.provenance)}",
        f"  piezas: {len(layer.trails)}",
    ]
    for piece in layer.trails:
        source = piece.source
        lines.append(
            f"    trail_code={source.trail_code} trail_type={source.trail_type} "
            f"name={source.name} area_m2={piece.area_m2:.2f} "
            f"share_of_source={piece.share_of_source * 100:.2f}%"
        )
        lines.append(f"      procedencia: {_format_provenance(piece.provenance)}")
    return "\n".join(lines)


def build_municipal_layers(
    cache_dir: Path,
    offline: bool,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
) -> tuple[MunicipalLivestockTrailLayer, ...]:
    """Composition root de la capa de vías pecuarias por municipio (ADR 0032).

    Un `CachedRawFetcher` por fuente sobre el mismo directorio: la clave es la
    URL completa, así que no colisionan. Con `offline=True` nada llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=offline)
    use_case = BuildMunicipalLivestockTrailLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        trails=LivestockTrailAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyHolePartitioningClipper(),
    )
    return use_case.execute(ine_codes)


def _vias_pecuarias_municipios(args: argparse.Namespace) -> int:
    """Una capa por municipio. Un municipio que falla no impide escribir los demás (historia
    #997): se anota `FALLO <ine>: <motivo>` y el comando sale con 1 al final."""
    writer = GeoJsonLivestockTrailLayerWriter(args.salida)
    failed = False
    for code in _batch_scope_codes(args):
        try:
            layers = build_municipal_layers(args.cache, args.sin_red, ine_codes=[code])
        except (
            MunicipalBoundaryNotFoundError,
            MunicipalBoundaryUnusableError,
            IncompleteWfsResponseError,
            ClippedGeometryHasHolesError,
            RawCacheMissError,
            RawCacheCorruptError,
        ) as error:
            print(f"FALLO {code}: {error}", file=sys.stderr)
            failed = True
            continue
        except requests.RequestException as error:
            print(f"FALLO {code}: Error de red: {error}", file=sys.stderr)
            failed = True
            continue
        for layer in layers:
            try:
                path = writer.write(layer)
            except (OSError, LivestockTrailLayerFileError) as error:
                print(
                    f"FALLO {layer.municipality.ine_code} {layer.municipality.name}: {error}",
                    file=sys.stderr,
                )
                failed = True
                continue
            print(_format_layer(layer))
            print(f"  fichero: {path}")
    return 1 if failed else 0


def _format_unit(unit: LegalWidthUnitRef) -> str:
    section = "-" if unit.section is None else str(unit.section)
    return f"{unit.order_id} «{unit.name}» tramo={section}"


def _format_legal_width_match(match: LegalWidthMatch) -> str:
    section = "-" if match.section is None else str(match.section)
    head = (
        f"  tramo CD_VP={match.trail_code} tipo={match.trail_type} «{match.idem_name}» "
        f"tramo={section}: {match.outcome}"
    )
    if match.outcome == "casada":
        assert match.unit is not None and match.width is not None and match.order is not None
        line = (
            f"{head} con {_format_unit(match.unit)}: "
            f"{describe_legal_width(match.width, match.order)}"
        )
        if match.trail_code_discrepancy:
            line += " [discrepancia CD_VP]"
        return line
    if match.outcome == "ambigua":
        return f"{head} entre {'; '.join(_format_unit(u) for u in match.candidates)}"
    return f"{head} ({match.reason})"


def _format_legal_width_report(report: MunicipalLegalWidthReport) -> str:
    lines = [
        f"{report.municipality_code} {report.municipality_name}",
        f"  orden curada: {'sí' if report.has_catalog else 'no'}",
        f"  casada={report.count('casada')} ambigua={report.count('ambigua')} "
        f"sin_casar={report.count('sin_casar')} huerfana={len(report.orphans)} "
        f"otros_municipios={report.other_municipality_trails}",
    ]
    lines.extend(_format_legal_width_match(match) for match in report.matches)
    lines.extend(f"  huerfana {_format_unit(unit)}" for unit in report.orphans)
    return "\n".join(lines)


def _anchuras_legales(args: argparse.Namespace) -> int:
    """Historia #283 (ADR 0073): asocia la anchura legal curada con los tramos de la IDEM
    y solo imprime. No escribe nada (ni en `site/` ni en `data/derived/`); sin LLM."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    try:
        layers = build_municipal_layers(
            args.cache, args.sin_red, ine_codes=_layer_scope_codes(codes)
        )
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    use_case = AssociateLegalWidthsUseCase(CuratedLegalWidthCatalog(args.curated))
    failed = False
    for result in use_case.execute(layers, codes):
        if isinstance(result, MunicipalLegalWidthFailure):
            code = result.municipality_code
            prefix = "FALLO" if code is None else f"FALLO {code}"
            print(f"{prefix}: {result.reason}", file=sys.stderr)
            failed = True
            continue
        print(_format_legal_width_report(result))
    return 1 if failed else 0


def _format_legal_status_unit(unit: LegalStatusUnitRef) -> str:
    section = "-" if unit.section is None else str(unit.section)
    return f"«{unit.name}» tramo={section}"


def _format_legal_status_match(match: LegalStatusMatch) -> list[str]:
    section = "-" if match.section is None else str(match.section)
    head = (
        f"  tramo CD_VP={match.trail_code} tipo={match.trail_type} «{match.idem_name}» "
        f"tramo={section}: {match.outcome}"
    )
    text = describe_legal_status(match.state, match.acts)
    if match.outcome == "casada":
        assert match.unit is not None
        lines = [f"{head} con {_format_legal_status_unit(match.unit)}: {match.state}: {text}"]
        lines.extend(f"    acto {cite_legal_act(act)}" for act in match.acts)
        return lines
    return [f"{head} ({match.reason}): {match.state}: {text}"]


def _format_legal_status_report(report: MunicipalLegalStatusReport) -> str:
    lines = [
        f"{report.municipality_code} {report.municipality_name}",
        f"  fichero: {'sí' if report.has_file else 'no'}",
        "  " + " ".join(f"{state}={report.count_state(state)}" for state in TRAIL_LEGAL_STATES),
        f"  casada={report.count('casada')} ambigua={report.count('ambigua')} "
        f"sin_casar={report.count('sin_casar')} huerfana={len(report.orphans)} "
        f"otros_municipios={report.other_municipality_trails}",
    ]
    for match in report.matches:
        lines.extend(_format_legal_status_match(match))
    lines.extend(f"  huerfana {_format_legal_status_unit(unit)}" for unit in report.orphans)
    return "\n".join(lines)


def _present_downloads(raw: Path) -> dict[tuple[str, str], tuple[date, int]]:
    """Recorre `data/raw/` (solo presencia y fecha de modificación) para `descargas-pendientes`."""

    def scan(folder: Path) -> tuple[date, int] | None:
        if not folder.is_dir():
            return None
        files = [p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")]
        if not files:
            return None
        newest = max(p.stat().st_mtime for p in files)
        return datetime.fromtimestamp(newest).date(), len(files)

    present: dict[tuple[str, str], tuple[date, int]] = {}
    for source in MANUAL_SOURCES:
        if source.scope is Scope.MUNICIPALITY:
            for municipality in SCOPE_MUNICIPALITIES:
                path = source.relative_path.replace("<ine>", municipality.ine_code)
                found = scan(raw / path)
                if found:
                    present[(source.id, municipality.ine_code)] = found
        else:
            found = scan(raw / source.relative_path)
            if found:
                present[(source.id, "")] = found
    return present


def _descargas_pendientes(args: argparse.Namespace) -> int:
    """Historia #962: lista local de descargas manuales. Lee `data/raw/` y escribe un Markdown;
    sin red, sin LLM, nada en `site/`, `curated/` ni git."""
    wanted = {code for code in args.municipios.split(",") if code} if args.municipios else None
    known = {m.ine_code for m in SCOPE_MUNICIPALITIES}
    unknown = (wanted or set()) - known
    if unknown:
        print(f"Municipios fuera del ámbito: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 1
    municipalities = [m for m in SCOPE_MUNICIPALITIES if wanted is None or m.ine_code in wanted]
    statuses = list_pending_downloads(municipalities, _present_downloads(args.raw))
    text = render_markdown(statuses)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(text, encoding="utf-8")
    print(text)
    return 0


def _estado_juridico_vias(args: argparse.Namespace) -> int:
    """Historia #390 (ADR 0082): asocia el estado jurídico curado con los tramos de la IDEM
    y solo imprime. No escribe nada (ni en `site/` ni en `data/derived/`); sin LLM."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    try:
        layers = build_municipal_layers(
            args.cache, args.sin_red, ine_codes=_layer_scope_codes(codes)
        )
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    use_case = AssociateLegalStatusesUseCase(
        CuratedLegalStatusCatalog(args.curated, args.curated.parent / "bocm_historico"),
        CuratedLegalWidthCatalog(args.curated),
    )
    failed = False
    for result in use_case.execute(layers, codes):
        if isinstance(result, MunicipalLegalStatusFailure):
            code = result.municipality_code
            prefix = "FALLO" if code is None else f"FALLO {code}"
            print(f"{prefix}: {result.reason}", file=sys.stderr)
            failed = True
            continue
        print(_format_legal_status_report(result))
    return 1 if failed else 0


def _format_forest_layer(layer: MunicipalPublicUtilityForestLayer) -> str:
    municipality = layer.municipality
    lines = [
        f"{municipality.ine_code} {municipality.name}",
        f"  aviso: {layer.notice}",
        f"  límite: {_format_provenance(municipality.provenance)}",
    ]
    if not layer.forests:
        lines.append("  sin montes")
        return "\n".join(lines)
    lines.append(f"  piezas: {len(layer.forests)}")
    for piece in layer.forests:
        source = piece.source
        lines.append(
            f"    forest_code={source.forest_code} name={source.name} area_m2={piece.area_m2:.2f}"
        )
        lines.append(f"      procedencia: {_format_provenance(piece.provenance)}")
    return "\n".join(lines)


def build_municipal_forest_layers(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = forest_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[MunicipalPublicUtilityForestLayer, ...]:
    """Composition root de la capa de montes de utilidad pública por municipio (historia #220).

    Misma caché cruda inmutable que las demás capas (la clave es la URL completa).
    Con `offline=True` nada llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=offline)
    use_case = BuildMunicipalPublicUtilityForestLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        forests=PublicUtilityForestAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyPolygonClipper(),
    )
    return use_case.execute(ine_codes)


def build_provisionales_probe(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    wms_http_get: HttpGet = pnoa_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> SondeoProvisionales:
    """Composition root de `sondear-provisionales` (historia #950). La caché de las ventanas va
    en una carpeta por día: la caché cruda es inmutable y un sondeo de otro día debe preguntar
    otra vez."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    boundaries = IgnAdministrativeUnitsAdapter(
        AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
    ).get_municipal_boundaries(ine_codes)
    day = today()
    wms_fetcher = CachedRawFetcher(
        wms_http_get,
        cache_dir / "provisionales" / day.isoformat(),
        lambda: day,
        sleep=sleep,
        offline=offline,
    )
    return probe_provisionales(boundaries, wms_fetcher, day)


def _sondear_provisionales(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    try:
        previous = read_previous_states(args.anterior) if args.anterior else {}
        result = build_provisionales_probe(args.cache, args.sin_red, codes)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        RawCacheMissError,
        RawCacheCorruptError,
        OSError,
        ValueError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "estado.json").write_text(provisionales_state_json(result), encoding="utf-8")
    new = provisionales_new_coverage(result, previous)
    notice_path = args.salida / "aviso.md"
    if new:
        notice_path.write_text(provisionales_notice_table(result, new), encoding="utf-8")
    else:
        notice_path.unlink(missing_ok=True)
    for item in result.municipios:
        detail = f" capa={item.capa} fecha={item.fecha}" if item.estado == "con_cobertura" else ""
        detail += f" error={item.error}" if item.error else ""
        print(f"{item.ine_code} {item.name}: {item.estado}{detail}")
    if new:
        print("AVISO: " + ", ".join(f"{m.ine_code} {m.name}" for m in new))
    print(f"estado: {args.salida / 'estado.json'}")
    return 1 if result.hay_errores() else 0


def _montes_utilidad_publica_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    try:
        layers = build_municipal_forest_layers(args.cache, args.sin_red, codes)
        # Todo o nada: se serializan todas las capas antes de escribir ninguna.
        for layer in layers:
            forest_layer_to_geojson_text(layer)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
        RawCacheMissError,
        RawCacheCorruptError,
        PublicUtilityForestLayerFileError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    writer = GeoJsonPublicUtilityForestLayerWriter(args.salida)
    failed = False
    for layer in layers:
        try:
            path = writer.write(layer)
        except OSError as error:
            print(
                f"FALLO {layer.municipality.ine_code} {layer.municipality.name}: {error}",
                file=sys.stderr,
            )
            failed = True
            continue
        print(_format_forest_layer(layer))
        print(f"  fichero: {path}")
    return 1 if failed else 0


def _format_planning_layer(layer: MunicipalPlanningLayer) -> str:
    municipality = layer.municipality
    lines = [
        f"{municipality.ine_code} {municipality.name}",
        f"  aviso: {layer.notice}",
        f"  límite: {_format_provenance(municipality.provenance)}",
    ]
    if not layer.polygons:
        lines.append("  sin planeamiento")
        return "\n".join(lines)
    counts: dict[str, int] = {}
    for piece in layer.polygons:
        key = piece.source.category.value
        counts[key] = counts.get(key, 0) + 1
    lines.append(f"  polígonos: {len(layer.polygons)} ({_format_counts(counts)})")
    with_holes = sum(1 for piece in layer.polygons if piece.hole_count)
    lines.append(f"  con huecos: {with_holes}")
    lines.append(f"  procedencia: {_format_provenance(layer.polygons[0].provenance)}")
    return "\n".join(lines)


def build_municipal_planning_layers(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = planning_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[MunicipalPlanningLayer, ...]:
    """Composition root de la capa de planeamiento por municipio (historia #398).

    Misma caché cruda inmutable que las demás capas. Con `offline=True` nada llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=offline)
    use_case = BuildMunicipalPlanningLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        planning=PlanningPolygonAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyPolygonPartClipper(),
    )
    return use_case.execute(ine_codes)


def _planeamiento_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    try:
        layers = build_municipal_planning_layers(args.cache, args.sin_red, codes)
        # Todo o nada: se serializan todas las capas antes de escribir ninguna.
        for layer in layers:
            planning_layer_to_geojson_text(layer)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
        RawCacheMissError,
        RawCacheCorruptError,
        PlanningLayerFileError,
        PlanningDataError,
        UnknownPlanningClassificationError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    writer = GeoJsonPlanningLayerWriter(args.salida)
    failed = False
    for layer in layers:
        try:
            path = writer.write(layer)
        except OSError as error:
            print(
                f"FALLO {layer.municipality.ine_code} {layer.municipality.name}: {error}",
                file=sys.stderr,
            )
            failed = True
            continue
        print(_format_planning_layer(layer))
        print(f"  fichero: {path}")
    return 1 if failed else 0


def _format_counts(counts: Mapping[str, int]) -> str:
    return " ".join(f"{key}={value}" for key, value in counts.items()) or "ninguno"


def _format_sigpac_layer(layer: MunicipalSigpacEnclosures) -> str:
    """Resumen por stdout (historia #239): solo recuentos, nunca un campo del DBF."""
    provenance = layer.provenance
    lines = [
        f"{layer.ine_code} {layer.name}",
        f"  aviso: {layer.notice}",
        f"  procedencia: {_format_provenance(provenance)} "
        f"redistribucion={provenance.redistribution.value}",
    ]
    if not layer.enclosures:
        lines.append("  sin recintos")
    else:
        lines.append(
            f"  recintos: {len(layer.enclosures)} reparados: {layer.repaired_count} "
            f"con_huecos: {layer.with_holes_count} uso_vacio: {layer.empty_use_count} "
            f"usos_desconocidos: {_format_counts(layer.unknown_use_counts)}"
        )
    discarded = {reason.value: n for reason, n in layer.discarded_counts.items()}
    lines.append(f"  descartados: {_format_counts(discarded)}")
    return "\n".join(lines)


def build_municipal_sigpac_layers(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str],
    http_get: HttpGet = sigpac_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> SigpacLayerBatch:
    """Composition root de la capa interna de recintos SIGPAC por municipio (historia #239).

    Feeds y ZIP por la caché cruda común (inmutable; la clave es la URL). Con `offline=True`
    nada llama a la red."""
    fetcher = CachedRawFetcher(
        http_get, cache_dir, today, sleep=sleep, min_interval_s=1.0, offline=offline
    )
    use_case = BuildMunicipalSigpacLayersUseCase(enclosures=SigpacEnclosureAdapter(fetcher))
    return use_case.execute(ine_codes)


def _sigpac_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <ine> (repetible) o --ambito", file=sys.stderr)
        return 1
    batch = build_municipal_sigpac_layers(args.cache, args.sin_red, codes)
    writer = GeoJsonSigpacLayerWriter(args.salida)
    failed = bool(batch.failures)
    for layer in batch.layers:
        try:
            path = writer.write(layer)
        except (OSError, SigpacLayerFileError) as error:
            print(f"FALLO {layer.ine_code}: {error}", file=sys.stderr)
            failed = True
            continue
        print(_format_sigpac_layer(layer))
        print(f"  fichero: {path}")
    for failure in batch.failures:
        print(f"FALLO {failure.ine_code}: {failure.reason}", file=sys.stderr)
    return 1 if failed else 0


def build_street_directory_road_layers(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str],
    ign_http_get: HttpGet = ign_client.default_http_getter,
    callejero_http_get: HttpGet = callejero_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[MunicipalStreetRoadLayer, ...]:
    """Composition root de la capa interna de caminos del callejero (historia #624, ADR 0114).

    Límites del IGN por la caché cruda común; feeds y ZIP del callejero en
    `<cache>/callejero_madrid/` (inmutable; la clave es la URL). Con `offline=True` nada
    llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    callejero_fetcher = CachedRawFetcher(
        callejero_http_get,
        cache_dir / "callejero_madrid",
        today,
        sleep=sleep,
        min_interval_s=1.0,
        offline=offline,
    )
    use_case = BuildStreetDirectoryRoadLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        directory=CallejeroMadridAdapter(callejero_fetcher),
        clipper=ShapelyLineClipper(),
    )
    return use_case.execute(ine_codes)


OMITTED_CDVIAL_REASON = "CDVIAL sin la forma esperada"
"""Motivo fijo de un registro del callejero omitido (historia #997); nunca el valor."""


def _format_street_road_layer(layer: MunicipalStreetRoadLayer) -> str:
    """Resumen por stdout (historia #624): solo recuentos, nunca un nombre ni un CDVIAL."""
    provenance = layer.provenance
    lines = [
        f"{layer.municipality.ine_code} {layer.municipality.name}",
        f"  aviso: {layer.notice}",
        f"  procedencia: {_format_provenance(provenance)} "
        f"redistribucion={provenance.redistribution.value}",
    ]
    if layer.omitted_records:
        lines.append(
            f"  registros_omitidos: {layer.omitted_records} (motivo: {OMITTED_CDVIAL_REASON})"
        )
    if not layer.roads:
        lines.append("  sin caminos en el callejero")
    else:
        counts = layer.criterion_counts
        km = f"{layer.total_length_m / 1000:.1f}".replace(".", ",")
        lines.append(
            f"  caminos: {len(layer.roads)} (tipo={counts['tipo']} nombre={counts['nombre']} "
            f"tipo_y_nombre={counts['tipo_y_nombre']}) de {layer.municipality_road_count} "
            f"viales, longitud: {km} km, "
            f"descartados_fuera_del_termino: {layer.discarded_outside}"
        )
    return "\n".join(lines)


def _callejero_caminos_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    try:
        layers = build_street_directory_road_layers(args.cache, args.sin_red, codes)
        # Todo o nada: se serializan todas las capas antes de escribir ninguna.
        texts = [(layer, street_road_layer_to_geojson_text(layer)) for layer in layers]
    except (
        MunicipalityOutsideScopeError,
        StreetDirectorySourceUnavailableError,
        StreetDirectoryFeedError,
        StreetDirectoryFormatError,
        StreetRoadLayerFileError,
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    writer = GeoJsonStreetRoadLayerWriter(args.salida)
    failed = False
    for layer, text in texts:
        try:
            path = writer.write_text(layer, text)
        except OSError as error:
            print(f"FALLO {layer.municipality.ine_code}: {error}", file=sys.stderr)
            failed = True
            continue
        print(_format_street_road_layer(layer))
        print(f"  fichero: {path}")
    return 1 if failed else 0


def _format_easement_layer(layer: MunicipalWatercourseEasementLayer) -> str:
    municipality = layer.municipality
    lines = [
        f"{municipality.ine_code} {municipality.name}",
        f"  aviso: {layer.notice}",
        f"  método: {layer.method}",
        f"  límite: {_format_provenance(municipality.provenance)}",
    ]
    if not layer.strips:
        lines.append("  sin cauces")
        return "\n".join(lines)
    lines.append(f"  franjas: {len(layer.strips)}")
    lines.append(f"  procedencia: {_format_provenance(layer.strips[0].provenance)}")
    return "\n".join(lines)


def build_municipal_easement_layers(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    hydrography_http_get: HttpGet = hydrography_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[MunicipalWatercourseEasementLayer, ...]:
    """Composition root de la capa de servidumbre aproximada de cauces (historia #250).

    Misma caché cruda inmutable que las demás capas. Con `offline=True` nada llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    water_fetcher = CachedRawFetcher(
        hydrography_http_get, cache_dir, today, sleep=sleep, offline=offline
    )
    use_case = BuildMunicipalWatercourseEasementLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        watercourses=HydrographyAdapter(fetcher=water_fetcher, today=today),
        buffering=ShapelyLineBuffer(),
        clipper=ShapelyPolygonClipper(),
    )
    return use_case.execute(ine_codes)


def _servidumbre_cauces_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    try:
        layers = build_municipal_easement_layers(args.cache, args.sin_red, codes)
        # Todo o nada: se serializan todas las capas, también las vacías (#251), antes de
        # escribir ninguna.
        for layer in layers:
            easement_layer_to_geojson_text(layer)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
        RawCacheMissError,
        RawCacheCorruptError,
        WatercourseDownloadError,
        WatercourseLicenseMissingError,
        WatercourseEasementFileError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    writer = GeoJsonWatercourseEasementLayerWriter(args.salida)
    failed = False
    for layer in layers:
        print(_format_easement_layer(layer))
        try:
            path = writer.write(layer)
        except OSError as error:
            print(
                f"FALLO {layer.municipality.ine_code} {layer.municipality.name}: {error}",
                file=sys.stderr,
            )
            failed = True
            continue
        print(f"  fichero: {path}")
    return 1 if failed else 0


def _format_named_place_layer(layer: MunicipalNamedPlaceLayer) -> str:
    """Resumen de una capa del NGBE. Nunca imprime una etiqueta ni un id de lugar."""
    municipality = layer.municipality
    matched = "sin dato" if layer.number_matched is None else str(layer.number_matched)
    lines = [
        f"{municipality.ine_code} {municipality.name}",
        f"  aviso: {NAMED_PLACE_NOTICE}",
        f"  método: {layer.method} (umbral {layer.threshold_m:g} m, valor inicial no validado)",
        f"  límite: {_format_provenance(municipality.provenance)}",
        f"  NGBE: {_format_provenance(layer.provenance)}",
        f"  devueltas {layer.returned} (numberMatched {matched})",
        "  descartes: "
        + " ".join(f"{reason}={layer.discards[reason]}" for reason in DISCARD_REASONS),
    ]
    if not layer.points:
        lines.append("  sin puntos")
        return "\n".join(lines)
    counts = Counter(point.subtype for point in layer.points)
    lines.append(
        f"  puntos: {len(layer.points)} ("
        + ", ".join(f"{subtype}={counts[subtype]}" for subtype in sorted(counts))
        + ")"
    )
    return "\n".join(lines)


def build_municipal_named_place_layers(
    cache_dir: Path,
    offline: bool,
    derived_dir: Path,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    ngbe_http_get: HttpGet = ngbe_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[MunicipalNamedPlaceLayer, ...]:
    """Composition root de la capa del NGBE cerca de los trazados (historia #631).

    Misma caché cruda inmutable que las demás capas; las capas de trazados salen de
    `derived_dir`. Con `offline=True` nada llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    ngbe_fetcher = CachedRawFetcher(ngbe_http_get, cache_dir, today, sleep=sleep, offline=offline)
    use_case = BuildMunicipalNamedPlaceLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        named_places=NgbeNamedPlaceAdapter(fetcher=ngbe_fetcher, today=today),
        trails=GeoJsonTrailLayerReader(
            {
                "via_pecuaria_oficial": derived_dir / "vias_pecuarias",
                "ign_red_transporte": derived_dir / "camino_actual",
            }
        ),
    )
    return use_case.execute(ine_codes)


def _nomenclator_ngbe_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    try:
        layers = build_municipal_named_place_layers(args.cache, args.sin_red, args.capas, codes)
        # Todo o nada: se serializan todas las capas, también las vacías, antes de escribir.
        for layer in layers:
            named_place_layer_to_geojson_text(layer)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        RawCacheMissError,
        RawCacheCorruptError,
        NamedPlaceDownloadError,
        NamedPlaceLicenseMissingError,
        NamedPlaceClassError,
        NamedPlaceFileError,
        TrailLayerUnavailableError,
        TrailLayerFileError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {type(error).__name__}", file=sys.stderr)
        return 1
    writer = GeoJsonNamedPlaceLayerWriter(args.salida)
    failed = False
    for layer in layers:
        print(_format_named_place_layer(layer))
        try:
            path = writer.write(layer)
        except OSError as error:
            print(
                f"FALLO {layer.municipality.ine_code} {layer.municipality.name}: {error}",
                file=sys.stderr,
            )
            failed = True
            continue
        print(f"  fichero: {path}")
    return 1 if failed else 0


OSM_BARRIERS_REFUSAL = "la descarga de OSM es solo local; usa --sin-red"
"""`osm-barreras-municipios` (historia #643, ADR 0121) se niega a pedir red si `CI` o
`GITHUB_ACTIONS` están definidas (aunque vacías): Overpass está saturado desde CI."""


def build_osm_barrier_download(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    osm_http_get: HttpGet = osm_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> tuple[list[str], bool]:
    """Composition root de la descarga de barreras de OSM (historia #643): cuatro peticiones por
    municipio, caché cruda inmutable en `<cache_dir>/osm/`. Devuelve las líneas de resumen y si
    algo falló (un tipo que falla no frena los demás ni los otros municipios)."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    boundaries = IgnAdministrativeUnitsAdapter(
        AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
    ).get_municipal_boundaries(ine_codes)
    osm_fetcher = CachedRawFetcher(
        osm_http_get,
        cache_dir / "osm",
        today,
        sleep=sleep,
        monotonic=monotonic,
        min_interval_s=OSM_MIN_INTERVAL_S,
        offline=offline,
    )
    barriers: PhysicalBarrierPort = OverpassBarrierAdapter(osm_fetcher, sleep)
    lines: list[str] = []
    failed = False
    for boundary in boundaries:
        label = f"{boundary.ine_code} {boundary.name}"
        bbox = bbox_with_margin(boundary.geometry, 0.0)
        downloads: list[BarrierDownload] = []
        for kind in BARRIER_KINDS:
            try:
                downloads.append(barriers.get_barriers_in_bbox(bbox, kind))
            except BarrierDataUnavailableError as error:
                print(f"FALLO {boundary.ine_code}: {kind}: {error.reason}", file=sys.stderr)
                failed = True
        if len(downloads) == len(BARRIER_KINDS):
            counts = " ".join(f"{d.kind}={len(d.barriers)}" for d in downloads)
            base = min(d.data_timestamp for d in downloads)
            lines.append(f"{label}: {counts} (base OSM {base})")
    return lines, failed


OSM_ROADS_REFUSAL = "la descarga de OSM es solo local; usa --sin-red"
"""`osm-viales-municipios` (historia #1028, ADR de #1019): la misma guarda que las barreras."""

OSM_ROADS_CACHE_DIR = "osm_viales"
"""Caché cruda propia de los viales: la de barreras (`osm/`) ni se lee ni se toca."""


def build_osm_road_download(
    cache_dir: Path,
    offline: bool,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    osm_http_get: HttpGet = osm_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> tuple[list[str], bool]:
    """Composition root de la descarga de viales de OSM (historia #1028): una petición por
    municipio y clase, caché cruda inmutable en `<cache_dir>/osm_viales/`. Devuelve las líneas de
    resumen y si algo falló (una clase que falla no frena las demás ni los otros municipios)."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    boundaries = IgnAdministrativeUnitsAdapter(
        AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
    )
    osm_fetcher = CachedRawFetcher(
        osm_http_get,
        cache_dir / OSM_ROADS_CACHE_DIR,
        today,
        sleep=sleep,
        monotonic=monotonic,
        min_interval_s=OSM_MIN_INTERVAL_S,
        offline=offline,
    )
    roads: OsmRoadPort = OverpassRoadAdapter(osm_fetcher, sleep)
    lines: list[str] = []
    failed = False
    for result in DownloadOsmRoadsUseCase(roads, boundaries).execute(ine_codes):
        for failure in result.failures:
            print(
                f"FALLO {result.ine_code}: {failure.road_class}: {failure.reason}",
                file=sys.stderr,
            )
            failed = True
        if result.complete:
            counts = " ".join(f"{d.road_class}={len(d.roads)}" for d in result.downloads)
            lines.append(
                f"{result.ine_code} {result.name}: {counts} (base OSM {result.base_timestamp})"
            )
    return lines, failed


def _osm_viales_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    if not args.sin_red and any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD):
        print(OSM_ROADS_REFUSAL, file=sys.stderr)
        return 1
    outside = [code for code in codes if code not in SCOPE_MUNICIPALITY_CODES]
    if outside:
        print(
            f"municipio fuera del ámbito del hito: {', '.join(outside)}; no se ha pedido nada",
            file=sys.stderr,
        )
        return 1
    try:
        lines, failed = build_osm_road_download(args.cache, args.sin_red, codes)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {type(error).__name__}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 1 if failed else 0


def build_osm_road_overlap_use_case(
    published_dir: Path,
    revisables_dir: Path | None,
    output_dir: Path,
    cache_dir: Path,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    osm_http_get: HttpGet = osm_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> RecordOsmRoadOverlapsUseCase:
    """Composition root de `viales-osm` (historia #1029, ADR 0171). Siempre sin red: el límite
    del IGN y los viales de OSM salen de la caché cruda (`osm-viales-municipios` los descargó en
    local). Escribe un fichero INTERNO por municipio; no toca nada publicado."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=True)
    osm_fetcher = CachedRawFetcher(
        osm_http_get, cache_dir / OSM_ROADS_CACHE_DIR, today, sleep=sleep, offline=True
    )
    projection = PyprojMetricProjection()
    return RecordOsmRoadOverlapsUseCase(
        source=build_indicio_source(published_dir, revisables_dir),
        assessor=AssessOsmRoadOverlapsUseCase(
            roads=OverpassRoadAdapter(osm_fetcher, sleep),
            boundaries=_OfflineBoundaries(
                IgnAdministrativeUnitsAdapter(
                    AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
                )
            ),
            projection=projection,
            proximity=ShapelyLineProximityCover(),
        ),
        store=JsonOsmRoadOverlapWriter(output_dir),
        today=today,
    )


def _print_osm_road_overlap_outcome(outcome: MunicipalRoadOverlapOutcome, output_dir: Path) -> None:
    code = outcome.municipality_code
    if outcome.outcome == "fallo":
        print(f"FALLO {code}: {outcome.error}", file=sys.stderr)
        return
    if outcome.assessment is None:
        print(f"{code}: sin indicios publicados; no se escribe fichero")
        return
    counts = outcome.assessment.counts()
    by_class = " ".join(f"{name}={n}" for name, n in counts.by_class.items() if n)
    print(
        f"{code}: vial={counts.vial} (alta={counts.vial_high}) no={counts.no} "
        f"sin_datos={counts.no_data}; por clase: {by_class or 'ninguna'} "
        f"-> {output_dir / f'{code}.json'}"
    )
    if outcome.warning is not None:
        print(f"AVISO {code}: {outcome.warning}", file=sys.stderr)


def _viales_osm(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible), --tanda o --ambito.", file=sys.stderr)
        return 1
    use_case = build_osm_road_overlap_use_case(
        args.publicado, args.revisables, args.salida, args.cache
    )
    try:
        outcomes = use_case.execute(codes)
    except OsmRoadOverlapWriteError as error:
        print(f"FALLO: {error.detail}", file=sys.stderr)
        return 1
    failed = any(outcome.outcome == "fallo" for outcome in outcomes)
    for outcome in outcomes:
        if failed and outcome.outcome == "evaluado":
            continue  # todo o nada: nada se ha escrito
        _print_osm_road_overlap_outcome(outcome, args.salida)
    if failed:
        print("No se ha escrito ningún fichero (todo o nada).", file=sys.stderr)
    return 1 if failed else 0


def _osm_barreras_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    if not args.sin_red and any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD):
        print(OSM_BARRIERS_REFUSAL, file=sys.stderr)
        return 1
    outside = [code for code in codes if code not in SCOPE_MUNICIPALITY_CODES]
    if outside:
        print(
            f"municipio fuera del ámbito del hito: {', '.join(outside)}; no se ha pedido nada",
            file=sys.stderr,
        )
        return 1
    try:
        lines, failed = build_osm_barrier_download(args.cache, args.sin_red, codes)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {type(error).__name__}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 1 if failed else 0


SENTINEL_NDVI_REFUSAL = (
    "la descarga de Sentinel-2 es solo local: CI y GITHUB_ACTIONS no la permiten"
)
"""`sentinel-ndvi-municipios` (historia #953, ADR 0165) se niega a pedir red si `CI` o
`GITHUB_ACTIONS` están definidas (aunque vacías)."""


def build_sentinel_ndvi_download(
    cache_dir: Path,
    ine_codes: Sequence[str],
    campaign: Campaign,
    cap_gb: float,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    json_poster: JsonPoster = default_json_poster,
    ranged_get: RangedHttpGetter = default_ranged_http_getter,
    content_length: ContentLengthGetter = default_content_length_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[str], list[str], bool]:
    """Composition root de la descarga de Sentinel-2 (historia #953): el límite del IGN sale de la
    caché cruda (sin red), las bandas a `<cache_dir>/sentinel2/`. Devuelve las líneas de resumen,
    las de fallo y si hay que salir con código distinto de 0 (tope de disco, fallos de escena o
    todos los municipios sin descarga)."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=True)
    boundaries = IgnAdministrativeUnitsAdapter(
        AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
    ).get_municipal_boundaries(ine_codes)
    downloader = CampaignDownloader(
        json_poster,
        ranged_get,
        content_length,
        CampaignCache(cache_dir / "sentinel2"),
        today,
        cap_bytes=int(cap_gb * 1024**3),
        sleep=sleep,
    )
    cache = CampaignCache(cache_dir / "sentinel2")
    lines: list[str] = []
    errors: list[str] = []
    failed_municipalities = 0
    any_failure = False
    cap_reached = False
    for boundary in boundaries:
        result = downloader.download(
            boundary.ine_code, bbox_with_margin(boundary.geometry, 0.0), campaign
        )
        if result.error is not None:
            failed_municipalities += 1
            errors.append(f"{boundary.ine_code}: {result.error}")
            continue
        lines.append(
            f"{boundary.ine_code} {boundary.name}: {result.searched} escenas buscadas, "
            f"{result.count('descargada')} descargadas, "
            f"{result.count('sin_pixeles_validos')} solo SCL, "
            f"{result.count('ya_cacheada')} ya cacheadas, {result.failures} fallos, "
            f"{result.count('omitida_por_tope')} omitidas por el tope"
        )
        for outcome in result.outcomes:
            if outcome.state == "fallo":
                errors.append(f"FALLO {boundary.ine_code} {outcome.scene_id}: {outcome.detail}")
        for scene_id, reason in result.rejected:
            errors.append(f"FALLO {boundary.ine_code} {scene_id}: item no válido ({reason})")
        any_failure = any_failure or result.failures > 0
        cap_reached = cap_reached or result.cap_reached
    if cap_reached:
        size_gb = cache.size_bytes() / 1024**3
        errors.append(
            f"tope de disco alcanzado: la caché de Sentinel-2 pesa {size_gb:.2f} GB "
            f"(tope {cap_gb:g} GB); no se ha empezado ninguna escena nueva"
        )
    all_failed = bool(boundaries) and failed_municipalities == len(boundaries)
    return lines, errors, cap_reached or any_failure or all_failed


def _sentinel_ndvi_municipios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        codes = list(AMBITO_HITO_INE)
    if any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD):
        print(SENTINEL_NDVI_REFUSAL, file=sys.stderr)
        return 1
    outside = [code for code in codes if code not in SCOPE_MUNICIPALITY_CODES]
    if outside:
        print(
            f"municipio fuera del ámbito del hito: {', '.join(outside)}; no se ha pedido nada",
            file=sys.stderr,
        )
        return 1
    try:
        lines, errors, failed = build_sentinel_ndvi_download(
            args.cache, codes, Campaign(args.campana), args.tope_gb
        )
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {type(error).__name__}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    for error_line in errors:
        print(error_line, file=sys.stderr)
    return 1 if failed else 0


def build_barrier_signal_use_case(
    candidates_dir: Path,
    discrepancies_dir: Path,
    output_dir: Path,
    cache_dir: Path,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    osm_http_get: HttpGet = osm_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> ComputeBarrierSignalUseCase:
    """Composition root de `barreras-osm-candidatos` (historia #644, ADR 0121). Siempre sin red:
    el límite del IGN y las barreras de OSM salen de la caché cruda (`osm-barreras-municipios`
    las descargó en local). Escribe un informe INTERNO aparte; no toca los candidatos."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=True)
    osm_fetcher = CachedRawFetcher(
        osm_http_get, cache_dir / "osm", today, sleep=sleep, offline=True
    )
    return ComputeBarrierSignalUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        discrepancies=GeoJsonDiscrepancyReportReader(discrepancies_dir),
        boundaries=_OfflineBoundaries(
            IgnAdministrativeUnitsAdapter(AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today)
        ),
        barriers=OverpassBarrierAdapter(osm_fetcher, sleep),
        sink=JsonBarrierSignalWriter(output_dir),
    )


class _OfflineLivestockLayers:
    """`MunicipalLivestockTrailLayerPort` sobre las cachés crudas del IGN y de IDEM sin red. Una
    capa que falta en la caché es «sin capa de vías» (`TrailLayerUnavailableError`): la señal
    deja los tramos `sin_datos` en vez de abortar el lote."""

    def __init__(self, inner: MunicipalLivestockTrailLayerPort) -> None:
        self._inner = inner

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        try:
            return self._inner.get_layer(municipality_code)
        except (
            RawCacheMissError,
            MunicipalBoundaryNotFoundError,
            MunicipalBoundaryUnusableError,
        ) as error:
            raise TrailLayerUnavailableError(
                "via_pecuaria_oficial", municipality_code, str(error)
            ) from error


def build_sentinel_ndvi_signal_use_case(
    stretches_dir: Path,
    output_dir: Path,
    cache_dir: Path,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    catastro_http_get: HttpGet = catastro_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> ComputeSentinelNdviSignalUseCase:
    """Composition root de `sentinel-ndvi-indicios` (historia #954, ADR 0165). Siempre sin red:
    las franjas (IGN + IDEM), Catastro y Sentinel-2 salen de la caché cruda
    (`sentinel-ndvi-municipios` descargó esta última en local). Escribe un informe INTERNO."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=True)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=True)
    catastro_fetcher = CachedRawFetcher(
        catastro_http_get, cache_dir / "catastro", today, sleep=sleep, offline=True
    )
    layers = BuildMunicipalLivestockTrailLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        trails=LivestockTrailAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyHolePartitioningClipper(),
    )
    return ComputeSentinelNdviSignalUseCase(
        stretches=JsonIndicioStretchReader(stretches_dir),
        layers=_OfflineLivestockLayers(_LivestockLayers(layers)),
        parcels_for=lambda code: _CachedParcels(
            CatastroAreaAdapter(CUT_CANDIDATES_PROVINCE, code, catastro_fetcher)
        ),
        scenes=CachedSentinelNdviScenes(cache_dir),
        footprints=ShapelyStretchFootprint(),
        sink=JsonSentinelNdviSignalWriter(output_dir),
        tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
    )


def _sentinel_ndvi_indicios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible), --tanda o --ambito.", file=sys.stderr)
        return 1
    use_case = build_sentinel_ndvi_signal_use_case(args.tramos, args.salida, args.cache)
    campaign = Campaign(args.campana)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code, campaign)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin tramos (sin fichero de tramos de indicio); no se escribe fichero")
            continue
        counts = Counter(reading.status for reading in report.readings)
        summary = " ".join(
            f"{key}={counts[key]}"
            for key in ("firma_como_colindantes", "firma_distinta", "no_concluyente", "sin_datos")
        )
        print(
            f"{code}: {len(report.readings)} tramos; {summary}; campaña {campaign.year}, "
            f"{report.scenes_searched} escenas buscadas, {report.scenes_failed} fallidas "
            f"-> {args.salida}"
        )
        reasons = Counter(r.reason for r in report.readings if r.reason is not None)
        if reasons:
            detail = " ".join(f"{reason}={count}" for reason, count in sorted(reasons.items()))
            print(f"{code}: sin_datos por motivo: {detail}")
    return 1 if failed else 0


def _watercourse_assessor(published_dir: Path) -> AssessWatercourseCrossingsUseCase:
    """La señal `cruce_cauce@2` (ADR 0169 y 0170) sobre la capa publicada de `published_dir`."""
    return AssessWatercourseCrossingsUseCase(
        zones=PublishedWatercourseZoneReader(published_dir, PyprojMetricProjection()),
        projection=PyprojMetricProjection(),
        cover=ShapelyLineAreaLength(),
        traversal=ShapelyLineAreaTraversal(),
    )


def build_watercourse_crossings_use_case(
    published_dir: Path,
    revisables_dir: Path | None,
    output_dir: Path,
    today: Callable[[], date] = _today,
) -> RecordWatercourseCrossingsUseCase:
    """Composition root de `cruces-cauce` (historia #1009, ADR 0169). Solo lee ficheros
    publicados y escribe un fichero INTERNO: sin red, base de datos ni LLM."""
    return RecordWatercourseCrossingsUseCase(
        source=build_indicio_source(published_dir, revisables_dir),
        assessor=_watercourse_assessor(published_dir),
        store=JsonWatercourseCrossingWriter(output_dir),
        today=today,
    )


def _print_watercourse_crossing_outcome(
    outcome: MunicipalWatercourseCrossingOutcome, output_dir: Path
) -> None:
    code = outcome.municipality_code
    if outcome.outcome == "fallo":
        print(f"FALLO {code}: {outcome.error}", file=sys.stderr)
        return
    if outcome.assessment is None:
        print(f"{code}: sin indicios publicados; no se escribe fichero")
        return
    counts = outcome.assessment.counts()
    print(
        f"{code}: cruces de cauce: {counts['cruce_cauce']} cruce_cauce, {counts['no']} no, "
        f"{counts['sin_datos']} sin_datos -> {output_dir / f'{code}.json'}"
    )
    if outcome.without_layer:
        print(f"AVISO {code}: {NO_LAYER_WARNING}", file=sys.stderr)


def _cruces_cauce(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible), --tanda o --ambito.", file=sys.stderr)
        return 1
    use_case = build_watercourse_crossings_use_case(args.publicado, args.revisables, args.salida)
    try:
        outcomes = use_case.execute(codes)
    except WatercourseCrossingWriteError as error:
        print(f"FALLO: {error.detail}", file=sys.stderr)
        return 1
    failed = any(outcome.outcome == "fallo" for outcome in outcomes)
    for outcome in outcomes:
        if failed and outcome.outcome == "evaluado":
            continue  # todo o nada: nada se ha escrito
        _print_watercourse_crossing_outcome(outcome, args.salida)
    if failed:
        print("No se ha escrito ningún fichero (todo o nada).", file=sys.stderr)
    return 1 if failed else 0


def _barreras_osm_candidatos(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_barrier_signal_use_case(
        args.entrada, args.discrepancias, args.salida, args.cache
    )
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin candidatos (sin fichero de candidatos); no se escribe fichero")
            continue
        counts = Counter(reading.status for reading in report.readings)
        summary = " ".join(
            f"{key}={counts[key]}" for key in ("con_barrera", "sin_barrera", "sin_datos")
        )
        print(f"{code}: {len(report.readings)} candidatos; {summary} -> {args.salida}")
        reasons = [r.reason for r in report.readings if r.status == "sin_datos" and r.reason]
        if reasons:
            print(f"AVISO {code}: {counts['sin_datos']} sin_datos; {reasons[0]}", file=sys.stderr)
    return 1 if failed else 0


def build_barrier_measurement_use_case(
    candidates_dir: Path, barriers_dir: Path
) -> MeasureBarrierSignalUseCase:
    """Composition root de `medir-barreras-osm` (historia #645, ADR 0121 §11). Solo lee
    ficheros internos: sin red ni LLM."""
    return MeasureBarrierSignalUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        signals=JsonBarrierSignalReader(barriers_dir),
    )


def _medir_barreras_osm(args: argparse.Namespace) -> int:
    """`medir-barreras-osm`: precisión (cota inferior) de todos los candidatos frente a la de
    los que tienen una barrera cerca. Informe propio, solo agregados; nunca pisa
    `medicion.json`."""
    loaded = _load_validation_set(args.casos, args.geometrias, _validation_boundaries(args))
    if loaded is None:
        return 1
    case_codes = {case.municipality_ine for case in loaded.cases if case.municipality_ine}
    codes = sorted(case_codes | set(HITO_MUNICIPALITY_CODES))
    try:
        measurement = build_barrier_measurement_use_case(args.entrada, args.barreras).execute(
            loaded.cases, codes, MATCH_CRITERION_V1
        )
    except CutCandidateFileError as error:
        print(f"ERROR fichero de candidatos {error.path}: {error.detail}", file=sys.stderr)
        print("No se ha escrito el informe.", file=sys.stderr)
        return 1
    except BarrierSignalFileError as error:
        print(f"ERROR fichero de la señal {error.path}: {error.detail}", file=sys.stderr)
        print("No se ha escrito el informe.", file=sys.stderr)
        return 1
    except BarrierSignalMismatchError as error:
        print(f"ERROR {error}; no se ha escrito el informe.", file=sys.stderr)
        return 1
    except CandidateEvaluationInputError as error:
        print(f"ERROR en la evaluación: {error}; no se ha escrito el informe.", file=sys.stderr)
        return 1
    for code in measurement.municipalities_without_file:
        print(
            f"AVISO {code}: sin fichero de la señal; sus candidatos cuentan como sin_datos",
            file=sys.stderr,
        )
    report = BarrierMeasurementReport(
        measurement=measurement,
        label=loaded.label,
        sha256=loaded.sha256,
        frozen=loaded.frozen,
        run_date=_today(),
        total_cases=len(loaded.cases),
        notice=None if loaded.frozen else loaded.notice,
        geometry_counts=loaded.geometry_counts,
    )
    JsonBarrierMeasurementWriter(args.salida).write(report)
    everyone, subset = measurement.everyone, measurement.with_barrier
    states = " ".join(f"{status}={count}" for status, count in measurement.status_counts)
    improves = (
        subset.evaluable_candidates >= 1
        and subset.precision is not None
        and everyone.precision is not None
        and subset.precision > everyone.precision
    )
    print(
        f"Casos: {len(loaded.cases)}; evaluables: {len(everyone.evaluable_case_ids)}\n"
        f"Todos: precisión (cota inferior) {_percent({'valor': everyone.precision})} "
        f"({everyone.hit_candidates}/{everyone.evaluable_candidates} candidatos)\n"
        f"Con barrera: precisión (cota inferior) {_percent({'valor': subset.precision})} "
        f"({subset.hit_candidates}/{subset.evaluable_candidates} candidatos)\n"
        f"Estados: {states}\n"
        f"Mejora: {'sí' if improves else 'no'}\n"
        f"-> {args.salida}"
    )
    return 0


def build_municipal_road_layers(
    cache_dir: Path,
    offline: bool,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    roadlink_http_get: HttpGet = roadlink_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    surface: RoadSurface = "unpaved",
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
) -> MunicipalRoadLayerBatch:
    """Composition root de la capa de camino actual por municipio (historia #27) y,
    con `surface="paved"`, de la red asfaltada que solo sirve de contraparte (#183).

    Misma caché cruda inmutable que las vías pecuarias (la clave es la URL
    completa). Con `offline=True` nada llama a la red."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    road_fetcher = CachedRawFetcher(
        roadlink_http_get, cache_dir, today, sleep=sleep, offline=offline
    )
    use_case = BuildMunicipalRoadLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        roads=RoadNetworkAdapter(fetcher=road_fetcher, today=today),
        clipper=ShapelyLineClipper(),
        surface=surface,
    )
    return use_case.execute(ine_codes)


def _camino_actual_municipios(args: argparse.Namespace) -> int:
    """Dos pasadas (sin asfaltar y asfaltada) con la misma caché. Todo o nada por
    municipio (CA12 de #183): solo se escriben sus dos ficheros si sale en las dos."""
    try:
        batches = {
            surface: build_municipal_road_layers(
                args.cache, args.sin_red, surface=surface, ine_codes=_batch_scope_codes(args)
            )
            for surface in ROAD_SURFACES
        }
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    unpaved, paved = batches["unpaved"], batches["paved"]
    paved_by_ine = {layer.municipality.ine_code: layer for layer in paved.layers}
    failed_ines = {f.ine_code for batch in batches.values() for f in batch.failures}
    writer = GeoJsonRoadLayerWriter(args.salida)
    paved_writer = GeoJsonRoadLayerWriter(args.salida_asfaltado)
    for layer in unpaved.layers:
        ine = layer.municipality.ine_code
        paved_layer = paved_by_ine.get(ine)
        if ine in failed_ines or paved_layer is None:
            continue
        path = writer.write(layer)
        paved_path = paved_writer.write(paved_layer)
        print(f"{ine} {layer.municipality.name}: {len(layer.segments)} tramos -> {path}")
        print(
            f"{ine} {layer.municipality.name}: "
            f"{len(paved_layer.segments)} tramos asfaltados -> {paved_path}"
        )
    for surface, batch in batches.items():
        for failure in batch.failures:
            print(
                f"FALLO {failure.ine_code} {failure.name}: {surface}: {failure.reason}",
                file=sys.stderr,
            )
    return 1 if failed_ines else 0


def build_cadastral_road_layer(
    provincia: str,
    municipio: str,
    municipality_code: str,
    bbox: BBox,
    cache_dir: Path,
    offline: bool,
    http_get: HttpGet = catastro_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> CadastralRoadLayer:
    """Composition root de la capa interna de caminos de Catastro (historia #37, ADR 0028).

    Con `offline=True` nada llama a la red: solo se lee la caché cruda."""
    fetcher = CachedRawFetcher(http_get, cache_dir, today, sleep=sleep, offline=offline)
    adapter = CatastroAreaAdapter(provincia, municipio, fetcher)
    use_case = BuildCadastralRoadLayerUseCase(
        parcels=adapter, land_use=adapter, tile_side_m=CATASTRO_WFS_TILE_SIDE_M
    )
    return use_case.execute(municipality_code, bbox)


def _format_cadastral_road_layer(layer: CadastralRoadLayer, municipio: str) -> str:
    lines = [
        f"{layer.municipality_code} {municipio}",
        f"  teselas: {layer.tiles}",
        f"  parcelas vistas: {layer.parcels_seen}",
        f"  candidatas (número >= 9000): {layer.road_number_candidates}",
        f"  caminos: {len(layer.roads)}",
        f"  excluidas por clase: {len(layer.excluded)}",
        f"  sin clasificar: {len(layer.unclassified)}",
    ]
    for road in layer.roads:
        lines.append(
            f"    {road.cadastral_reference} area_m2={road.area_m2:.1f} "
            f"clases={','.join(road.land_use_classes)}"
        )
    lines.append("Capa de uso interno: no publicable (licencia INSPIRE de Catastro).")
    return "\n".join(lines)


def _bbox_argument(value: str) -> BBox:
    parts = value.split(",")
    try:
        numbers = tuple(float(part) for part in parts)
    except ValueError:
        numbers = ()
    if len(numbers) != 4 or numbers[0] >= numbers[2] or numbers[1] >= numbers[3]:
        raise argparse.ArgumentTypeError(
            f"bbox MINX,MINY,MAXX,MAXY en EPSG:25830 (E,N) esperado: {value!r}"
        )
    return (numbers[0], numbers[1], numbers[2], numbers[3])


def municipality_grid_bbox(
    municipality_code: str,
    cache_dir: Path,
    offline: bool,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> BBox:
    """Bbox de la rejilla de teselas de un municipio (historia #160): el del límite del IGN
    redondeado hacia fuera a metro entero, el mismo que usa `candidatos-corte`."""
    fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    boundaries = IgnAdministrativeUnitsAdapter(
        AMBITO_HITO_BBOX_ETRS89, fetcher=fetcher, today=today
    )
    [boundary] = boundaries.get_municipal_boundaries([municipality_code])
    return outward_integer_bbox(shape_bbox(boundary.geometry))


def cadastral_road_layer_provenance(layer: CadastralRoadLayer) -> Provenance:
    """Procedencia de la capa: la petición WFS más antigua de sus caminos (fecha real de
    descarga); sin caminos, la fuente genérica con la fecha de hoy."""
    if layer.roads:
        first = min(layer.roads, key=lambda road: road.provenance.retrieved_at)
        return first.provenance
    return Provenance(
        source="catastro_wfs_cp",
        url=catastro_client.WFS_PARCEL_URL,
        retrieved_at=_today(),
        license=CATASTRO_INSPIRE_LICENSE,
        redistribution=Redistribution.INTERNAL_ONLY,
    )


def _format_bbox(bbox: BBox) -> str:
    return ",".join(f"{value:.2f}".rstrip("0").rstrip(".") for value in bbox)


def resolve_cadastre_municipality(ine_code: str) -> CadastreMunicipality | None:
    """Historia #511: la entrada de la tabla de códigos de Catastro de un INE del ámbito, o
    `None` tras explicar en stderr por qué no se puede usar (fuera de la tabla o
    `desconocido`). Una entrada `pendiente_local` avisa en stderr y se usa. Sin red ni caché."""
    try:
        entry = cadastre_municipality(ine_code)
        cadastre_code = cadastre_code_for(ine_code)
    except (CadastreMunicipalityNotFoundError, CadastreCodeUnknownError) as error:
        print(str(error), file=sys.stderr)
        return None
    if entry.status is CadastreCodeStatus.PENDING_LOCAL:
        print(
            CADASTRE_CODE_UNVERIFIED_WARNING.format(
                ine=entry.ine_code, nombre=entry.name, codigo=cadastre_code
            ),
            file=sys.stderr,
        )
    return entry


def _catastro_caminos(args: argparse.Namespace) -> int:
    entry = resolve_cadastre_municipality(args.codigo)
    if entry is None or entry.cadastre_code is None:
        return 1
    provincia = args.provincia if args.provincia is not None else CUT_CANDIDATES_PROVINCE
    municipio = args.municipio if args.municipio is not None else entry.cadastre_name or ""
    try:
        if args.bbox is None:
            bbox = municipality_grid_bbox(entry.ine_code, args.cache, args.sin_red)
        else:
            bbox = args.bbox
        layer = build_cadastral_road_layer(
            provincia,
            municipio,
            entry.cadastre_code,
            bbox,
            args.cache_dir,
            args.sin_red,
        )
        # Todo o nada: solo se escribe con la capa completa y validada.
        path = GeoJsonCadastralRoadWriter(args.salida).write(
            layer, cadastral_road_layer_provenance(layer), ine_code=entry.ine_code
        )
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        AreaQueryLimitExceededError,
        TruncatedAreaQueryError,
        CadastralServiceError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Error al escribir la capa: {error}", file=sys.stderr)
        return 1
    print(_format_cadastral_road_layer(layer, municipio))
    print(f"  rejilla: bbox {_format_bbox(bbox)} (teselas de {CATASTRO_WFS_TILE_SIDE_M:g} m)")
    print(f"Capa escrita en {path}")
    return 0


def build_cadastral_zoning_layer(
    bbox: BBox,
    cache_dir: Path,
    offline: bool,
    http_get: HttpGet = catastro_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> CadastralZoningLayer:
    """Composition root de los polígonos catastrales (historia #217): descarga por teselas
    y deja las respuestas en la caché cruda. Con `offline=True` solo se lee la caché."""
    fetcher = CachedRawFetcher(http_get, cache_dir, today, sleep=sleep, offline=offline)
    use_case = ReadCadastralZoningUseCase(
        CatastroZoningAdapter(fetcher), tile_side_m=CATASTRO_WFS_TILE_SIDE_M
    )
    return use_case.execute(bbox)


def _catastro_poligonos(args: argparse.Namespace) -> int:
    try:
        if args.bbox is None:
            bbox = municipality_grid_bbox(args.codigo, args.cache, args.sin_red)
        else:
            bbox = args.bbox
        layer = build_cadastral_zoning_layer(bbox, args.cache_dir, args.sin_red)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        AreaQueryLimitExceededError,
        TruncatedAreaQueryError,
        CadastralServiceError,
        RawCacheMissError,
        RawCacheCorruptError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}", file=sys.stderr)
        return 1
    print(f"{args.codigo} polígonos catastrales")
    print(f"  rejilla: bbox {_format_bbox(bbox)} (teselas de {CATASTRO_WFS_TILE_SIDE_M:g} m)")
    print(f"  teselas: {layer.tiles}")
    print(f"  polígonos (nivel 2ndOrder): {len(layer.zones)}")
    for zone in layer.zones:
        print(f"    {zone.label} anillos={len(zone.geometry.rings)}")
    print("Capa de uso interno: caché cruda, no publicable (licencia INSPIRE de Catastro).")
    return 0


def _trail_layer_reader(derived_dir: Path) -> GeoJsonTrailLayerReader:
    """Las capas derivadas de trazados de `discrepancias` y de la tabla de convergencia
    (#315): vía pecuaria, camino actual (∪ asfaltado) y Catastro, en `derived_dir`."""
    return GeoJsonTrailLayerReader(
        {
            "via_pecuaria_oficial": derived_dir / "vias_pecuarias",
            "ign_red_transporte": derived_dir / "camino_actual",
            "catastro_vt": derived_dir / "catastro_caminos",
        },
        # La red asfaltada cuenta como contraparte del IGN, nunca como sujeto (#183).
        complements={"ign_red_transporte": derived_dir / "camino_asfaltado"},
    )


def build_discrepancy_use_case(derived_dir: Path, output_dir: Path) -> DetectDiscrepanciesUseCase:
    """Composition root de la detección de discrepancias (historia #32).

    Lee las capas derivadas de `derived_dir` y escribe el interno y el publicable
    bajo `output_dir`. Sin red ni LLM. El histórico no tiene ruta todavía: cuenta
    como fuente ausente."""
    return DetectDiscrepanciesUseCase(
        layers=_trail_layer_reader(derived_dir),
        internal_sink=GeoJsonDiscrepancyWriter(output_dir / "interno", publishable=False),
        public_sink=GeoJsonDiscrepancyWriter(output_dir / "publicable", publishable=True),
    )


def _municipality_code(value: str) -> str:
    if not (len(value) == 5 and value.isdigit()):
        raise argparse.ArgumentTypeError(f"código INE de 5 dígitos esperado: {value!r}")
    return value


def _discrepancias(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_discrepancy_use_case(args.entrada, args.salida)
    failed = False
    for code in codes:
        started = time.monotonic()
        try:
            report = use_case.execute(code)
        except TrailLayerFormatError as error:
            print(
                f"FALLO {code}: fuente={error.source} fichero={error.path}: {error.detail}",
                file=sys.stderr,
            )
            failed = True
            continue
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        by_kind = Counter(record.discrepancy.kind for record in report.records)
        summary = ", ".join(f"{kind}={by_kind[kind]}" for kind in sorted(by_kind)) or "ninguna"
        absent = [layer.source for layer in report.layers if layer.status is LayerStatus.AUSENTE]
        slivers = sum(len(layer.sliver_subject_ids) for layer in report.layers)
        without_width = sum(layer.without_source_width for layer in report.layers)
        print(
            f"{code}: {len(report.records)} discrepancias ({summary}); "
            f"capas ausentes: {', '.join(absent) or 'ninguna'}; "
            f"astillas del límite no evaluadas: {slivers}; "
            f"{time.monotonic() - started:.1f} s -> {args.salida}"
        )
        if without_width > 0:
            print(
                f"aviso {code}: {without_width} piezas de vía pecuaria sin anchura de la vía "
                "completa; regenera con vias-pecuarias-municipios --sin-red",
                file=sys.stderr,
            )
        change = report.criterion_change
        if change is not None:
            print("  " + criterion_change_line(change))
    return 1 if failed else 0


def criterion_change_line(change: CriterionChange) -> str:
    """Resumen del bloque `cambio_criterio` (historia #542, ADR 0102), sin ids."""
    unchanged = sum(row.unchanged for row in change.rows)
    changed = sum(
        row.kind_changed + row.zone_changed + row.confidence_changed + row.other_changed
        for row in change.rows
    )
    gone = sum(row.disappeared for row in change.rows)
    gone_m = math.fsum(row.disappeared_m for row in change.rows)
    new = sum(row.count for row in change.appeared)
    new_m = math.fsum(row.metres for row in change.appeared)
    dirt = sum(row.count for row in change.unpaved_inside)
    dirt_m = math.fsum(row.metres for row in change.unpaved_inside)
    road = sum(row.count for row in change.road_covered)
    road_m = math.fsum(row.metres for row in change.road_covered)
    return (
        f"cambio de criterio {change.previous_criterion} → {criterion_label()}: "
        f"{unchanged} sin cambios, {changed} cambian, {gone} desaparecen ({gone_m:.0f} m), "
        f"{new} aparecen ({new_m:.0f} m); {dirt} con camino sin asfaltar dentro de la "
        f"franja ({dirt_m:.0f} m, se mantienen); {road} indicios cubiertos por la red "
        f"asfaltada del IGN frente a Catastro ({road_m:.0f} m)"
    )


class _CachedZones:
    """`CadastralZoningPort` sobre la caché cruda de Catastro (historia #218). Igual que
    `_CachedParcels`: una tesela que falta en la caché (`--sin-red`) es «tesela sin datos»
    y la corroboración queda `sin_datos` con su motivo, sin abortar el lote."""

    def __init__(self, inner: CatastroZoningAdapter) -> None:
        self._inner = inner

    def get_zones_in_bbox(self, bbox: BBox) -> list[CadastralZone]:
        try:
            return self._inner.get_zones_in_bbox(bbox)
        except RawCacheMissError as error:
            raise CadastralServiceError(f"tesela no cacheada y sin red: {error}") from error


class _CachedParcels:
    """`ParcelsInAreaPort` sobre la caché cruda de Catastro. Una tesela que falta
    en la caché (modo `--sin-red`) es «tesela sin datos», no un fallo del lote:
    la señal queda `sin_datos` con su motivo."""

    def __init__(self, inner: CatastroAreaAdapter) -> None:
        self._inner = inner

    def get_parcels_in_bbox(self, bbox: BBox) -> list[Parcel]:
        try:
            return self._inner.get_parcels_in_bbox(bbox)
        except RawCacheMissError as error:
            raise CadastralServiceError(f"tesela no cacheada y sin red: {error}") from error


CUT_CANDIDATES_PROVINCE = "MADRID"


def build_cut_candidate_use_case(
    derived_dir: Path,
    output_dir: Path,
    cache_dir: Path,
    offline: bool,
    catastro_http_get: HttpGet = catastro_client.default_http_getter,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    boundaries: MunicipalBoundaryPort | None = None,
    with_zoning: bool = True,
) -> DetectCutCandidatesUseCase:
    """Composition root de `candidatos-corte` (historia #128, ADR 0039 §8).

    Lee el informe interno de discrepancias de `derived_dir/discrepancias/interno`,
    las parcelas de Catastro (#37, interno) y, con `with_zoning`, los polígonos
    catastrales (#217, interno; la corroboración de #218, ADR 0062) sobre la misma caché,
    y escribe en `output_dir`. Sin LLM. Con `offline=True` nada llama a la red: solo la
    caché cruda."""
    catastro_fetcher = CachedRawFetcher(
        catastro_http_get, cache_dir / "catastro", today, sleep=sleep, offline=offline
    )
    if boundaries is None:
        ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
        boundaries = IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        )
    providers: list[CutSignalProvider] = [
        CadastralParcelSignalProvider(
            parcels_for=lambda code: _CachedParcels(
                CatastroAreaAdapter(CUT_CANDIDATES_PROVINCE, code, catastro_fetcher)
            ),
            boundaries=boundaries,
            tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
        )
    ]
    if with_zoning:
        providers.append(
            CadastralZoningSignalProvider(
                zoning=_CachedZones(CatastroZoningAdapter(catastro_fetcher)),
                boundaries=boundaries,
                tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
            )
        )
    return DetectCutCandidatesUseCase(
        reports=GeoJsonDiscrepancyReportReader(derived_dir / "discrepancias" / "interno"),
        providers=providers,
        sink=GeoJsonCutCandidateWriter(output_dir),
    )


def _candidatos_corte(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_cut_candidate_use_case(args.entrada, args.salida, args.cache, args.sin_red)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        if not report.discrepancy_criterion_id:
            print(f"{code}: sin capas (sin informe de discrepancias); no se escribe fichero")
            continue
        no_data = [s.signal.identifier for s in report.signals if s.status == "sin_datos"]
        print(
            f"{code}: {len(report.candidates)} candidatos; "
            f"señales sin_datos: {', '.join(no_data) or 'ninguna'} -> {args.salida}"
        )
    return 1 if failed else 0


class _OfflineBoundaries:
    """`MunicipalBoundaryPort` sobre la caché cruda del IGN (historia #212). Un límite que
    falta en la caché (`--sin-red`) es «límite no utilizable»: la aplicación no conoce
    `RawCacheMissError` (lecciones #127 y #128) y el municipio sale `sin_datos` con su
    motivo en vez de abortar el lote."""

    def __init__(self, inner: MunicipalBoundaryPort) -> None:
        self._inner = inner

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        try:
            return self._inner.get_municipal_boundaries(ine_codes)
        except RawCacheMissError as error:
            detail = f"límite no cacheado y sin red: {error}"
            raise MunicipalBoundaryUnusableError(detail) from error


SHAPEFILE_REPORT_HEADER = (
    "Informe agregado de la descarga Shapefile de Catastro (uso interno, licencia de descarga "
    "DGC 2011).\n"
    "Sin referencias catastrales, números de parcela ni datos de titularidad. Revisa los rótulos "
    "de ejemplo antes de pegarlos en una issue pública."
)
SHAPEFILE_CODE_NOTE = (
    "El límite del IGN se busca por el INE que da la tabla de códigos de Catastro del ámbito "
    "(CADASTRE_MUNICIPALITIES); un código sin verificar se indica."
)


def build_cadastral_shapefile_report(
    entrada: Path,
    comparar: Path | None,
    cache: Path,
    boundaries: MunicipalBoundaryPort | None = None,
    catastro_http_get: HttpGet = catastro_client.default_http_getter,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    today: Callable[[], date] = _today,
) -> BuildCadastralShapefileReportUseCase:
    """Composition root de `catastro-shapefile-informe` (historia #299, ADR 0075). Sin red:
    `--comparar` lee la caché cruda de #37 y el límite del IGN siempre con `offline=True`."""
    adapter = CatastroShapefileAdapter(entrada)
    parcels: _CachedParcels | None = None
    if comparar is not None:
        catastro_fetcher = CachedRawFetcher(catastro_http_get, comparar, today, offline=True)
        parcels = _CachedParcels(CatastroAreaAdapter(CUT_CANDIDATES_PROVINCE, "", catastro_fetcher))
        if boundaries is None:
            ign_fetcher = CachedRawFetcher(ign_http_get, cache, today, offline=True)
            boundaries = _OfflineBoundaries(
                IgnAdministrativeUnitsAdapter(
                    AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
                )
            )
    return BuildCadastralShapefileReportUseCase(
        inventory=adapter,
        records=adapter,
        difference=ShapelyPolygonDifference(),
        parcels=parcels,
        boundaries=boundaries if comparar is not None else None,
        tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
    )


def _m(value: float) -> str:
    return f"{value:.1f}"


def _crs_label(crs: LayerCrs | None) -> str:
    if crs is None or (crs.name is None and crs.epsg is None):
        return "sin .prj"
    epsg = f"EPSG:{crs.epsg}" if crs.epsg is not None else "EPSG no reconocido"
    return f"{crs.name or 'sin nombre'} ({epsg})"


def _metric_or(crs: LayerCrs | None, value: float, unit: str) -> str:
    if crs is None or not crs.metric:
        return f"no calculada: CRS {_crs_label(crs)}"
    return f"{_m(value)} {unit}"


def _format_layer_summary(layer: ShapefileLayerSummary) -> str:
    records = "sin .dbf" if layer.records is None else f"{layer.records} registros"
    crs = (
        "sin .prj"
        if layer.crs_name is None and layer.epsg is None
        else _crs_label(LayerCrs(layer.crs_name, layer.epsg, False))
    )
    bbox = (
        "sin bbox"
        if layer.bbox is None
        else "bbox " + ", ".join(f"{value:.3f}" for value in layer.bbox)
    )
    file_date = layer.file_date.isoformat() if layer.file_date else "sin fecha"
    missing = ", ".join(layer.missing_parts) or "ninguno"
    return (
        f"  capa {layer.name}: {records}; forma {layer.shape_type}; CRS {crs}; "
        f"fecha de los ficheros {file_date}; codificación {layer.encoding}; "
        f"campos del modelo {layer.model_fields_present}/{layer.model_fields_expected}; "
        f"campos fuera del modelo {layer.extra_fields}; {bbox}; faltan: {missing}"
    )


def _format_municipality_report(item: MunicipalityShapefileReport) -> list[str]:
    lines = [f"Municipio {item.municipality_code}"]
    parcels = item.parcels
    if parcels is None:
        lines.append("  PARCELA: sin capa")
    else:
        kinds = ", ".join(f"{k or '(vacío)'}={n}" for k, n in parcels.current_by_kind) or "ninguna"
        latest = parcels.latest_start_date
        lines += [
            f"  PARCELA (CRS {_crs_label(item.parcels_crs)}):",
            f"    registros: {parcels.records}",
            f"    no vigentes (FECHABAJA distinta de 99999999; fuera del resto): "
            f"{parcels.not_current}",
            f"    vigentes por TIPO: {kinds}",
            f"    expediente abierto (FECHAALTA >= 30000000; vigentes, contadas también arriba): "
            f"{parcels.pending}",
            f"    artificio PARCELA = 09000 (vigentes; excluidas): {parcels.artifice_9000}",
            f"    serie 9000 (vigentes, TIPO R, número > 9000): {parcels.series_9000}",
            f"    serie 9000, superficie declarada (AREA): "
            f"{_metric_or(item.parcels_crs, parcels.series_9000_declared_area_m2, 'm²')}",
            f"    serie 9000, superficie geométrica (exteriores menos huecos): "
            f"{_metric_or(item.parcels_crs, parcels.series_9000_geometry_area_m2, 'm²')}",
            f"    serie 9000 con huecos: {parcels.series_9000_with_holes}",
            f"    serie 9000 multiparte: {parcels.series_9000_multipart}",
            "    FECHAALTA más reciente (vigentes, sin expediente abierto): "
            + (str(latest) if latest is not None else "ninguna"),
        ]
    if item.lines is None:
        lines.append("  ELEMLIN: sin capa")
    else:
        lines.append(f"  ELEMLIN (vigentes, por TTGGSS; CRS {_crs_label(item.lines_crs)}):")
        if not item.lines:
            lines.append("    ninguno")
        for line_code in item.lines:
            lines.append(
                f"    {line_code.code} {line_code.description or NO_DESCRIPTION}: "
                f"{line_code.count} elementos, "
                f"{_metric_or(item.lines_crs, line_code.length_m, 'm')}"
            )
    labels = item.labels
    if labels is None:
        lines.append("  ELEMTEX: sin capa")
    else:
        lines.append(f"  ELEMTEX: {labels.total} rótulos vigentes")
        for code, description, count in labels.by_code:
            lines.append(f"    {code} {description or NO_DESCRIPTION}: {count}")
        lines.append(
            "    ejemplos (hasta 20; empiezan por un prefijo de camino o paraje y no llevan "
            "dígitos):"
        )
        lines += [f"      - {text}" for text in labels.examples] or ["      ninguno"]
        lines += [
            f"    admitidos no impresos (pasan de 20 o repetidos): {labels.allowed_not_printed}",
            f"    no impresos (prefijo fuera de la lista o con dígitos): {labels.not_printed}",
            f"    con bytes no decodificables: {labels.undecodable}",
        ]
    comparison = item.comparison
    if comparison is not None:
        lines += ["  Comparación con la caché de #37 (serie 9000):", f"    {SHAPEFILE_CODE_NOTE}"]
        if comparison.code_status not in (None, CadastreCodeStatus.VERIFIED.value):
            lines.append(
                f"    código de Catastro {item.municipality_code} → INE {comparison.ine_code} "
                f"({comparison.code_status}: sin verificar)"
            )
        if isinstance(comparison, ComparisonUnavailable):
            lines.append(f"    no comparable: {comparison.reason}")
        else:
            lines += [
                f"    teselas: {comparison.tiles}",
                f"    INSPIRE, serie 9000 (número > 9000): {comparison.inspire_series_9000}",
                f"    INSPIRE, número exactamente 9000 (fuera del casamiento): "
                f"{comparison.inspire_artifice_9000}",
                f"    Shapefile, serie 9000: {comparison.shapefile_series_9000}",
                f"    coincidencias (misma referencia): {comparison.matched}",
                f"    solo en el Shapefile: {comparison.only_shapefile}",
                f"    solo en INSPIRE: {comparison.only_inspire}",
                f"    diferencias de geometría > 1 m²: {comparison.geometry_differences}",
                "    diferencia simétrica total: "
                f"{_m(comparison.symmetric_difference_total_m2)} m²",
                f"    diferencia simétrica máxima: {_m(comparison.symmetric_difference_max_m2)} m²",
                f"    superficie Shapefile (serie 9000): {_m(comparison.shapefile_area_m2)} m²",
                f"    superficie INSPIRE (serie 9000): {_m(comparison.inspire_area_m2)} m²",
            ]
    return lines


def format_cadastral_shapefile_report(report: CadastralShapefileReport) -> str:
    """Texto de stdout. Por construcción solo lleva recuentos, superficies, longitudes,
    códigos `TTGGSS`, rutas, fechas y rótulos ya filtrados."""
    inventory = report.inventory
    lines = [
        SHAPEFILE_REPORT_HEADER,
        "",
        f"Entrada: {inventory.root}",
        f"Unidades: {len(inventory.units)}",
    ]
    for unit in inventory.units:
        generated = unit.generation_date.isoformat() if unit.generation_date else "desconocida"
        lines += [
            "",
            f"Unidad {unit.path}",
            f"  municipio: {unit.municipality_code or 'desconocido'}; "
            f"tipo: {unit.kind or 'desconocido'}; fecha de generación: {generated}",
        ]
        lines += [_format_layer_summary(layer) for layer in unit.layers]
    for item in report.municipalities:
        lines += ["", *_format_municipality_report(item)]
    problems = len(inventory.problems) + sum(len(i.problems) for i in report.municipalities)
    lines += ["", f"Problemas: {problems}" + (" (detalle en stderr)" if problems else "")]
    return "\n".join(lines)


def _catastro_shapefile_informe(args: argparse.Namespace) -> int:
    if args.comparar is not None and not args.municipio:
        print("--comparar exige --municipio <código> (repetible).", file=sys.stderr)
        return 1
    codes = list(dict.fromkeys(args.municipio))
    use_case = build_cadastral_shapefile_report(args.entrada, args.comparar, args.cache)
    try:
        report = use_case.execute(codes, compare=args.comparar is not None)
    except ShapefileInputError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(format_cadastral_shapefile_report(report))
    for problem in report.inventory.problems:
        print(f"PROBLEMA: {problem}", file=sys.stderr)
    for item in report.municipalities:
        for problem in item.problems:
            print(f"PROBLEMA {item.municipality_code}: {problem}", file=sys.stderr)
    return 1 if report.has_problems else 0


def build_network_priority_use_case(
    candidates_dir: Path,
    derived_dir: Path,
    output_dir: Path,
    cache_dir: Path,
    offline: bool,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    boundaries: MunicipalBoundaryPort | None = None,
) -> PrioritizeCandidatesUseCase:
    """Composition root de `prioridad-red` (historia #212, ADR 0065).

    Lee los candidatos de `candidates_dir` (#128), las vías pecuarias y la red del IGN
    de `derived_dir` (camino actual ∪ camino asfaltado, como `discrepancias`: ADR 0050) y
    el límite del IGN de la caché cruda, y escribe el informe INTERNO en `output_dir`.
    Sin LLM. Con `offline=True` nada llama a la red."""
    if boundaries is None:
        ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
        boundaries = IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        )
    return PrioritizeCandidatesUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        layers=GeoJsonTrailLayerReader(
            {
                "via_pecuaria_oficial": derived_dir / "vias_pecuarias",
                "ign_red_transporte": derived_dir / "camino_actual",
            },
            # La red asfaltada también es red pública del IGN (#183, ADR 0050).
            complements={"ign_red_transporte": derived_dir / "camino_asfaltado"},
        ),
        boundaries=_OfflineBoundaries(boundaries),
        sink=JsonNetworkPriorityWriter(output_dir),
    )


def _prioridad_red(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_network_priority_use_case(
        args.entrada, args.capas, args.salida, args.cache, args.sin_red
    )
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin candidatos (sin fichero de candidatos); no se escribe fichero")
            continue
        count = len(report.priorities)
        if report.status == "sin_datos":
            print(
                f"{code}: sin datos ({report.reason}); {count} candidatos sin prioridad "
                f"-> {args.salida}"
            )
            continue
        outcomes = Counter(p.outcome or "sin_datos" for p in report.priorities)
        summary = " ".join(
            f"{key}={outcomes[key]}"
            for key in ("une_partes", "alternativa", "sin_conexion", "sin_datos")
        )
        print(f"{code}: {count} candidatos; {summary} -> {args.salida}")
    return 1 if failed else 0


class _CachedConstructions:
    """`ConstructionsInAreaPort` sobre la caché cruda de Catastro (historia #414). Como
    `_CachedParcels`: una tesela que falta en la caché (`--sin-red`) es «tesela sin datos» y
    sus trozos salen `sin_datos` con su motivo, sin abortar el lote."""

    def __init__(self, inner: CatastroConstructionAdapter) -> None:
        self._inner = inner

    def get_constructions_in_bbox(self, bbox: BBox) -> ConstructionsInArea:
        try:
            return self._inner.get_constructions_in_bbox(bbox)
        except RawCacheMissError as error:
            raise CadastralServiceError(f"tesela no cacheada y sin red: {error}") from error


def build_built_zone_use_case(
    entrada: Path,
    salida: Path,
    cache_dir: Path,
    offline: bool,
    catastro_http_get: HttpGet = catastro_client.default_http_getter,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
    boundaries: MunicipalBoundaryPort | None = None,
) -> AssessBuiltZonesUseCase:
    """Composition root de `zona-edificada` (historia #414, ADR 0084).

    Lee el informe INTERNO de discrepancias de `entrada`, las construcciones de Catastro de
    la caché de #37 (`cache_dir/catastro`, la misma rejilla) y el límite del IGN de la caché
    cruda, y escribe el informe INTERNO en `salida`. Sin LLM. Con `offline=True` nada llama a
    la red."""
    catastro_fetcher = CachedRawFetcher(
        catastro_http_get, cache_dir / "catastro", today, sleep=sleep, offline=offline
    )
    if boundaries is None:
        ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
        boundaries = IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        )
    return AssessBuiltZonesUseCase(
        reports=GeoJsonDiscrepancyReportReader(entrada),
        constructions=_CachedConstructions(CatastroConstructionAdapter(catastro_fetcher)),
        boundaries=_OfflineBoundaries(boundaries),
        sink=JsonBuiltZoneWriter(salida),
        tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
    )


def _format_built_zone_report(
    code: str, report: MunicipalBuiltZoneReport, output_dir: Path
) -> tuple[str, str | None]:
    marks = Counter(s.assessment.mark for s in report.stretches)
    line = (
        f"{code}: {len(report.stretches)} trozos (si={marks['si']} no={marks['no']} "
        f"sin_datos={marks['sin_datos']}) -> {output_dir / f'{code}.json'}"
    )
    if not marks["sin_datos"]:
        return line, None
    first = next(s.assessment.reason for s in report.stretches if s.assessment.reason)
    return line, f"aviso {code}: {marks['sin_datos']} trozos sin_datos: {first}"


def _zona_edificada(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_built_zone_use_case(args.entrada, args.salida, args.cache, args.sin_red)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin informe de discrepancias; no se escribe fichero")
            continue
        line, warning = _format_built_zone_report(code, report, args.salida)
        print(line)
        if warning is not None:
            print(warning, file=sys.stderr)
    return 1 if failed else 0


def build_planning_stretch_use_case(
    entrada: Path, capa: Path, salida: Path
) -> AssessPlanningStretchesUseCase:
    """Composition root de `planeamiento-trozos` (historia #415, ADR 0096): lee el informe
    INTERNO de discrepancias de `entrada` y la capa derivada de planeamiento de `capa` (#398)
    y escribe el informe INTERNO en `salida`. Sin red ni LLM: nada se descarga."""
    return AssessPlanningStretchesUseCase(
        reports=GeoJsonDiscrepancyReportReader(entrada),
        layers=GeoJsonPlanningLayerReader(capa),
        cover=ShapelyLineZoneCover(),
        intervals=ShapelyLineZoneIntervals(),
        sink=JsonPlanningStretchWriter(salida),
    )


def _infrastructure_metres(report: MunicipalPlanningStretchReport) -> int:
    total = math.fsum(b - a for s in report.stretches for a, b in s.infrastructure)
    return math.floor(total + 0.5)


def _format_planning_stretch_report(
    code: str, report: MunicipalPlanningStretchReport, output_dir: Path
) -> tuple[str, str | None]:
    predominant = Counter(
        s.predominant.value for s in report.stretches if s.predominant is not None
    )
    without = sum(1 for s in report.stretches if s.status == "sin_datos")
    counts = " ".join(f"{c.value}={predominant[c.value]}" for c in CATEGORY_ORDER)
    line = (
        f"{code}: {report.indicio_count} indicios, {len(report.stretches)} trozos "
        f"({without} sin_datos); predominante: {counts}; infraestructura: "
        f"{sum(1 for s in report.stretches if s.infrastructure)} trozos con cruce, "
        f"{_infrastructure_metres(report)} m -> {output_dir / f'{code}.json'}"
    )
    if report.layer_reason is None:
        if report.layer_unclassifiable_polygon_count:
            return line, (
                f"AVISO {code}: {report.layer_unclassifiable_polygon_count} polígonos "
                f"no clasificables ({UNCLASSIFIABLE_REASON}); sus metros cuentan como "
                "sin_clasificar"
            )
        return line, None
    return line, f"AVISO {code}: {report.layer_reason}"


_PLANNING_STRETCH_KNOWN_ERRORS = (
    PlanningLayerInvalidError,
    UnknownPlanningClassificationError,
    PlanningCoverInconsistentError,
    InternalReportRequiredError,
)


def _planeamiento_trozos(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_planning_stretch_use_case(args.entrada, args.capa, args.salida)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except _PLANNING_STRETCH_KNOWN_ERRORS as error:
            print(f"FALLO {code}: {error}", file=sys.stderr)
            failed = True
            continue
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin informe de discrepancias; no se escribe fichero")
            continue
        line, warning = _format_planning_stretch_report(code, report, args.salida)
        print(line)
        if warning is not None:
            print(warning, file=sys.stderr)
    return 1 if failed else 0


DEFAULT_DISCREPANCY_INTERNAL_DIR = Path("data/derived/discrepancias/interno")
DEFAULT_PAVED_ROAD_LAYER_DIR = Path("data/derived/camino_asfaltado")
DEFAULT_ROAD_CROSSING_DIR = Path("data/derived/red_ign_trozos/interno")


def build_road_crossing_use_case(
    entrada: Path, capa: Path, salida: Path
) -> AssessRoadCrossingsUseCase:
    """Composition root de `red-ign-trozos` (historia #850, ADR 0150): lee el informe INTERNO
    de discrepancias de `entrada` y la capa derivada de red asfaltada de `capa` y escribe el
    informe INTERNO en `salida`. Sin red ni LLM: nada se descarga."""
    return AssessRoadCrossingsUseCase(
        reports=GeoJsonDiscrepancyReportReader(entrada),
        layers=GeoJsonPavedRoadReader(capa),
        faces=ShapelyEnclosedFaces(),
        intervals=ShapelyLineZoneIntervals(),
        sink=JsonRoadCrossingWriter(salida),
    )


def _format_road_crossing_report(
    code: str, report: MunicipalRoadCrossingReport, output_dir: Path
) -> str:
    stretches = report.stretches
    radius = " ".join(f"{label}={n}" for label, n in report.islands_by_radius)
    return (
        f"{code}: {len(stretches)} trozos ({sum(1 for s in stretches if s.status == 'sin_datos')}"
        f" sin_datos); {sum(1 for s in stretches if s.island)} con glorieta, "
        f"{sum(1 for s in stretches if s.short_crossing)} cruce_corto; isletas por radio: "
        f"{radius} -> {output_dir / f'{code}.json'}"
    )


_ROAD_CROSSING_KNOWN_ERRORS = (PavedRoadLayerInvalidError, InternalReportRequiredError)


def _red_ign_trozos(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_road_crossing_use_case(args.entrada, args.capa, args.salida)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except _ROAD_CROSSING_KNOWN_ERRORS as error:
            print(f"FALLO {code}: {error}", file=sys.stderr)
            failed = True
            continue
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin informe de discrepancias; no se escribe fichero")
            continue
        print(_format_road_crossing_report(code, report, args.salida))
    return 1 if failed else 0


class _ScopeLivestockLayers:
    """`MunicipalLivestockTrailLayerPort` de `tramos-indicio` (historia #458): las capas de
    los 7 municipios desde la caché cruda de #36, SIEMPRE sin red, construidas una vez por
    ejecución. Traduce los errores de la caché a `LivestockTrailCacheUnavailableError`."""

    def __init__(
        self,
        cache_dir: Path,
        ign_http_get: HttpGet,
        idem_http_get: HttpGet,
        ine_codes: Sequence[str] = AMBITO_HITO_INE,
    ) -> None:
        self._cache_dir = cache_dir
        self._ign_http_get = ign_http_get
        self._idem_http_get = idem_http_get
        self._ine_codes = tuple(ine_codes)
        self._layers: dict[str, MunicipalLivestockTrailLayer] | None = None

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        if self._layers is None:
            try:
                layers = build_municipal_layers(
                    self._cache_dir,
                    offline=True,
                    ign_http_get=self._ign_http_get,
                    idem_http_get=self._idem_http_get,
                    ine_codes=self._ine_codes,
                )
            except (RawCacheMissError, RawCacheCorruptError) as error:
                raise LivestockTrailCacheUnavailableError(
                    municipality_code, type(error).__name__
                ) from error
            self._layers = {layer.municipality.ine_code: layer for layer in layers}
        layer = self._layers.get(municipality_code)
        if layer is None:
            raise LivestockTrailCacheUnavailableError(
                municipality_code, "municipio fuera del ámbito"
            )
        return layer


def build_indicio_stretches_use_case(
    entrada: Path,
    salida: Path,
    cache_dir: Path,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    ine_codes: Sequence[str] = AMBITO_HITO_INE,
) -> ComputeIndicioStretchesUseCase:
    """Composition root de `tramos-indicio` (historia #458, ADR 0091). Lee el informe INTERNO
    de discrepancias de `entrada` y la caché cruda de vías pecuarias y límites del IGN (#36)
    con `offline=True`, fijo; escribe el informe INTERNO en `salida`. Sin red ni LLM."""
    return ComputeIndicioStretchesUseCase(
        reports=GeoJsonDiscrepancyReportReader(entrada),
        layers=_ScopeLivestockLayers(cache_dir, ign_http_get, idem_http_get, ine_codes),
        skeleton=ShapelyStripSkeleton(),
        sink=JsonIndicioStretchWriter(salida),
        scope=tuple(ine_codes),
    )


STRETCH_LENGTH_BINS: tuple[tuple[str, float, float], ...] = (
    ("<25", 0.0, 25.0),
    ("25-50", 25.0, 50.0),
    ("50-100", 50.0, 100.0),
    ("100-250", 100.0, 250.0),
    ("250-500", 250.0, 500.0),
    ("500-1000", 500.0, 1000.0),
    (">=1000", 1000.0, float("inf")),
)


def _format_indicio_stretch_report(
    code: str, report: MunicipalIndicioStretchReport, output_dir: Path
) -> tuple[str, str, str]:
    without = Counter(str(i.no_axis_reason) for i in report.indicios if i.no_axis_reason)
    unmapped = Counter(str(p.reason) for i in report.indicios for p in i.pieces if p.reason)
    stretches = [s for i in report.indicios for s in i.stretches]
    pieces = sum(len(i.pieces) for i in report.indicios)

    def detail(counts: Counter[str]) -> str:
        if not counts:
            return ""
        return ": " + ", ".join(f"{reason}={n}" for reason, n in sorted(counts.items()))

    without_total = sum(without.values())
    line = (
        f"{code}: {len(report.indicios)} indicios (con eje={len(report.indicios) - without_total}, "
        f"sin eje={without_total}{detail(without)}), "
        f"{len(stretches)} tramos (muy_corto={sum(1 for s in stretches if s.too_short)}), "
        f"trozos={pieces} (sin tramo={sum(unmapped.values())}{detail(unmapped)}), "
        f"fuera del municipio (indicios={without['sin_tramos_en_municipio']}, "
        f"trozos={unmapped['tramo_fuera_del_municipio']}), "
        f"no significativos (indicios={without['sin_tramos_significativos']}, "
        f"tramos={sum(len(i.discarded_km) for i in report.indicios)}, "
        f"trozos={unmapped['tramo_no_significativo']}) "
        f"-> {output_dir / f'{code}.json'}"
    )
    bins = " ".join(
        f"{label}={sum(1 for s in stretches if low <= s.length_m < high)}"
        for label, low, high in STRETCH_LENGTH_BINS
    )
    with_secondary = [a for a in report.axes if isinstance(a, StripAxis) and a.secondary]
    kinds = Counter(x.kind for a in with_secondary for x in a.secondary)
    routes = {a.route_id for a in with_secondary}
    secondary = (
        f"{code}: ejes secundarios (#904): vias={len(with_secondary)}, "
        f"ejes={sum(kinds.values())} (ramal={kinds['ramal']}, parte={kinds['parte']}), "
        f"tramos={sum(1 for s in stretches if s.axis != 0)}, "
        f"indicios={sum(1 for i in report.indicios if i.route_id in routes)} "
        f"(con tramos={sum(1 for i in report.indicios if i.route_id in routes and i.stretches)})"
    )
    return line, f"{code}: longitudes de tramo: {bins}", secondary


def _tramos_indicio(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_indicio_stretches_use_case(
        args.entrada, args.salida, args.cache, ine_codes=_layer_scope_codes(codes)
    )
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        if report is None:
            print(f"{code}: sin informe de discrepancias; no se escribe fichero")
            continue
        for line in _format_indicio_stretch_report(code, report, args.salida):
            print(line)
    return 1 if failed else 0


class _LivestockLayers:
    """`MunicipalLivestockTrailLayerPort` sobre el caso de uso de #83 (IDEM + límites del IGN)."""

    def __init__(self, use_case: BuildMunicipalLivestockTrailLayersUseCase) -> None:
        self._use_case = use_case

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        [layer] = self._use_case.execute([municipality_code])
        return layer


def build_width_narrowing_use_case(
    output_dir: Path,
    cache_dir: Path,
    offline: bool,
    catastro_http_get: HttpGet = catastro_client.default_http_getter,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> DetectWidthNarrowingUseCase:
    """Composition root de `estrechamiento-via-pecuaria` (historia #243). Mismas cachés
    crudas que #83 y #128; con `offline=True` nada llama a la red. Sin LLM."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=offline)
    catastro_fetcher = CachedRawFetcher(
        catastro_http_get, cache_dir / "catastro", today, sleep=sleep, offline=offline
    )
    layers = BuildMunicipalLivestockTrailLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        trails=LivestockTrailAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyHolePartitioningClipper(),
    )
    return DetectWidthNarrowingUseCase(
        layers=_LivestockLayers(layers),
        parcels_for=lambda code: _CachedParcels(
            CatastroAreaAdapter(CUT_CANDIDATES_PROVINCE, code, catastro_fetcher)
        ),
        clipper=ShapelyPolygonClipper(),
        sink=GeoJsonWidthSignalWriter(output_dir),
        tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
    )


def _format_width_report(code: str, report: MunicipalWidthReport, output_dir: Path) -> str:
    if not report.pieces:
        return f"{code}: sin vías pecuarias; no se escribe fichero"
    counts = Counter(piece.assessment.outcome for piece in report.pieces)
    summary = ", ".join(f"{outcome}={counts[outcome]}" for outcome in sorted(counts))
    return f"{code}: {len(report.pieces)} piezas ({summary}) -> {output_dir}"


def _estrechamiento_via_pecuaria(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_width_narrowing_use_case(args.salida, args.cache, args.sin_red)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        print(_format_width_report(code, report, args.salida))
    return 1 if failed else 0


def build_strip_occupation_use_case(
    output_dir: Path,
    cache_dir: Path,
    offline: bool,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    sigpac_http_get: HttpGet = sigpac_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> DetectStripOccupationUseCase:
    """Composition root de `ocupacion-franja` (historia #241, ADR 0071). Mismas cachés crudas
    que #243 (vías pecuarias y límites) y #239 (SIGPAC); con `offline=True` nada llama a la
    red. Sin LLM."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=offline)
    sigpac_fetcher = CachedRawFetcher(
        sigpac_http_get, cache_dir, today, sleep=sleep, min_interval_s=1.0, offline=offline
    )
    layers = BuildMunicipalLivestockTrailLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        trails=LivestockTrailAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyHolePartitioningClipper(),
    )
    return DetectStripOccupationUseCase(
        layers=_LivestockLayers(layers),
        enclosures=SigpacEnclosureAdapter(sigpac_fetcher),
        cover=ShapelyEnclosureCover(),
        sink=GeoJsonStripOccupationWriter(output_dir),
    )


def _format_occupation_report(report: MunicipalOccupationReport, output_dir: Path) -> str:
    """Resumen por stdout: solo recuentos, nunca fracciones por tramo ni datos de recinto."""
    code = report.municipality_code
    if report.outcome == "sin_vias":
        return f"{code}: sin vías pecuarias; no se escribe fichero"
    if report.outcome == "sin_datos":
        return f"{code}: sin datos SIGPAC: {report.reason}; no se escribe fichero"
    histogram = report.histogram
    bins = " ".join(
        f"[{k / 10:g},{(k + 1) / 10:g}{']' if k == 9 else ')'}={histogram[k]}" for k in range(10)
    )
    return (
        f"{code}: {len(report.pieces)} piezas (indicio={report.count('indicio')}, "
        f"sin_indicio={report.count('sin_indicio')}, "
        f"no_evaluable={report.count('no_evaluable')}; "
        f"alta={report.count_confidence('alta')}, media={report.count_confidence('media')}, "
        f"baja={report.count_confidence('baja')}) -> {output_dir}\n"
        f"  histograma: {bins}"
    )


def _ocupacion_franja(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    explicit = set(args.municipio)
    use_case = build_strip_occupation_use_case(args.salida, args.cache, args.sin_red)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        print(_format_occupation_report(report, args.salida))
        if report.outcome == "sin_datos" and code in explicit:
            failed = True
    return 1 if failed else 0


def build_parcel_strip_use_case(
    output_dir: Path,
    cache_dir: Path,
    offline: bool,
    catastro_http_get: HttpGet = catastro_client.default_http_getter,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> DetectParcelInStripUseCase:
    """Composition root de `parcela-en-franja` (historia #443, ADR 0087). Mismas cachés crudas
    que #243 (vías pecuarias, límites del IGN y teselas de Catastro de #37); con `offline=True`
    nada llama a la red. Sin LLM."""
    ign_fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    idem_fetcher = CachedRawFetcher(idem_http_get, cache_dir, today, sleep=sleep, offline=offline)
    catastro_fetcher = CachedRawFetcher(
        catastro_http_get, cache_dir / "catastro", today, sleep=sleep, offline=offline
    )
    layers = BuildMunicipalLivestockTrailLayersUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=ign_fetcher, today=today
        ),
        trails=LivestockTrailAdapter(fetcher=idem_fetcher, today=today),
        clipper=ShapelyHolePartitioningClipper(),
    )
    return DetectParcelInStripUseCase(
        layers=_LivestockLayers(layers),
        parcels_for=lambda code: _CachedParcels(
            CatastroAreaAdapter(CUT_CANDIDATES_PROVINCE, code, catastro_fetcher)
        ),
        cover=ShapelyParcelStripCover(),
        sink=GeoJsonParcelStripWriter(output_dir),
        tile_side_m=CATASTRO_WFS_TILE_SIDE_M,
    )


def _format_parcel_strip_report(
    report: MunicipalParcelStripReport, output_dir: Path
) -> tuple[str, str | None]:
    """Resumen por stdout (solo recuentos) y, si hay piezas sin datos, el aviso para stderr."""
    code = report.municipality_code
    if report.outcome == "sin_vias":
        return f"{code}: sin vías pecuarias; no se escribe fichero", None
    histogram = report.core_histogram
    bins = " ".join(
        f"[{k / 10:g},{(k + 1) / 10:g}{']' if k == 9 else ')'}={histogram[k]}" for k in range(10)
    )
    line = (
        f"{code}: {len(report.pieces)} piezas (indicio={report.count('indicio')}, "
        f"sin_indicio={report.count('sin_indicio')}, "
        f"no_evaluable={report.count('no_evaluable')}, sin_datos={report.count('sin_datos')}; "
        f"alta={report.count_confidence('alta')}, media={report.count_confidence('media')}, "
        f"baja={report.count_confidence('baja')}) -> {output_dir}\n"
        f"  histograma núcleo: {bins}"
    )
    missing = report.count("sin_datos")
    warning = f"AVISO {code}: {missing} piezas sin datos de Catastro" if missing else None
    return line, warning


def _parcela_en_franja(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_parcel_strip_use_case(args.salida, args.cache, args.sin_red)
    failed = False
    for code in codes:
        try:
            report = use_case.execute(code)
        except Exception as error:  # un municipio roto no frena el lote
            print(f"FALLO {code}: {type(error).__name__}: {error}", file=sys.stderr)
            failed = True
            continue
        line, warning = _format_parcel_strip_report(report, args.salida)
        print(line)
        if warning is not None:
            print(warning, file=sys.stderr)
    return 1 if failed else 0


def build_candidate_review_use_case(
    curated_dir: Path,
    candidates_dir: Path,
    comparison_dir: Path,
    priority_dir: Path | None = None,
    barriers_dir: Path | None = None,
) -> ListCandidateReviewsUseCase:
    """Composition root de `revision-candidatos` (historia #168, ADR 0047). Solo
    lectores de ficheros: nada con red, base de datos ni LLM, y nada que escriba."""
    return ListCandidateReviewsUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        reviews=CuratedCandidateReviewFiles(curated_dir),
        images=JsonComparisonAvailabilityReader(comparison_dir),
        inventory=CuratedCandidateInventoryFiles(curated_dir),
        priorities=(JsonNetworkPriorityReader(priority_dir) if priority_dir is not None else None),
        barriers=(JsonBarrierSignalReader(barriers_dir) if barriers_dir is not None else None),
    )


def _barrier_review_dir(args: argparse.Namespace) -> Path | None:
    """Directorio de la señal para `revision-candidatos` (historia #645, ADR 0121 §10): solo con
    `BARRIER_SIGNAL_ACTIVE` encendida. Apagada (por defecto) no se lee nada de ese directorio."""
    barriers: Path = args.barreras
    return barriers if BARRIER_SIGNAL_ACTIVE else None


def _barrier_review_line(listing: MunicipalReviewListing, candidate_id: str) -> str | None:
    """Línea de la señal de un candidato (#645); `None` si la señal no está inyectada. Solo
    estado, confianza de revisión, tipos y distancias: nada de geometría ni de OSM."""
    reading: BarrierReading | None = listing.barrier_review.get(candidate_id)
    if reading is not None and reading.status != "sin_datos":
        near = ",".join(f"{b.kind}@{b.distance_m:g}" for b in reading.barriers) or "ninguna"
        return (
            f"barreras_osm={reading.status} confianza_revision={reading.review_confidence:g} "
            f"barreras={near}"
        )
    if reading is not None:
        return (
            f"barreras_osm=sin_datos confianza_revision={reading.review_confidence:g} "
            f"motivo={reading.reason}"
        )
    reason = listing.barrier_reasons.get(candidate_id)
    if reason is None:
        return None
    candidate = next(
        item.candidate
        for item in (listing.state.candidates if listing.state is not None else ())
        if item.candidate.candidate_id == candidate_id
    )
    return f"barreras_osm=sin_datos confianza_revision={candidate.confidence:g} motivo={reason}"


_REVIEW_LABEL = {
    "proposed": "propuesto",
    "approved": "aprobado",
    "rejected": "rechazado",
    "stale": "caducado",
    "en_disputa": "en_disputa",
}


def _print_review_listing(listing: MunicipalReviewListing) -> None:
    """Salida literal del Diseño de #168. No imprime notas, `trail_id` del sujeto,
    procedencias ni URLs: el sujeto puede ser un camino de Catastro (CA7)."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"municipio {shown}: fallo: {listing.error}", file=sys.stderr)
        return
    if listing.outcome == "sin_candidatos":
        unchecked = listing.unchecked_reviews
        codes = (
            f", {listing.unchecked_codes} códigos sin comprobar" if listing.unchecked_codes else ""
        )
        print(f"municipio {code}: sin candidatos ({unchecked} revisiones sin comprobar{codes})")
        return
    state = listing.state
    assert state is not None  # garantizado con "listado"
    reviewed = sum(1 for item in state.candidates if item.reviews)
    print(
        f"municipio {code}: {len(state.candidates)} candidatos, "
        f"{reviewed + len(state.orphans)} revisiones"
    )
    counts = review_counts(item.status for item in state.candidates)
    without_images = 0
    without_priority = 0
    for item in listing.ranked_candidates:
        candidate_id = item.candidate.candidate_id
        images = listing.images[candidate_id]
        if images != "con_imagenes":
            without_images += 1
        approved = ""
        stale = item.stale_approvals()
        if item.status == "stale" and stale:
            approved = f" aprobada={stale[-1].candidate_sha256}"
        entry = listing.priorities.get(candidate_id)
        shown = _priority_fields(entry) if entry is not None else ""
        if entry is not None and entry.priority is None:
            without_priority += 1
        mode = ""
        if item.status in ("approved", "rejected") and item.mode is not None:
            mode = f" revision={item.mode}"
        elif item.status == "en_disputa":
            mode = " revision=-"
        print(
            f"{candidate_id} {_REVIEW_LABEL[item.status]} huella={item.fingerprint}"
            f"{approved}{mode} imagenes={images}{shown}"
        )
        for line in _review_lines(item):
            print(f"  {line}")
        barrier_line = _barrier_review_line(listing, candidate_id)
        if barrier_line is not None:
            print(f"  {barrier_line}")
        if entry is not None:
            for line in _priority_detail(entry):
                print(f"  {line}")
    listed_ids = {r.candidate_id for r, _ in state.listed_orphans()}
    listed = _listed_field(len(listed_ids), "listadas")
    for orphan in state.orphans:
        if orphan.candidate_id not in listed_ids:
            print(f"huérfana {orphan.candidate_id} {_REVIEW_LABEL[orphan.status]}")
    print(
        f"resumen {code}: propuestos={counts.proposed} aprobados={counts.approved} "
        f"rechazados={counts.rejected} caducados={counts.stale} "
        f"huérfanas={len(state.blocking_orphans())}{listed} "
        f"sin_imagenes={without_images}"
        + (f" sin_prioridad={without_priority}" if listing.priorities else "")
        + f" en_disputa={counts.en_disputa}"
    )
    qualified = [(q, state.count_qualifier(q)) for q in CANDIDATE_QUALIFIERS]
    if any(count for _, count in qualified):  # #839: sin calificativos la salida no cambia
        print(f"calificativos {code}: " + " ".join(f"{q}={count}" for q, count in qualified))
    _print_listed_orphans(code, listing.listed_by_reason, "revisiones huérfanas")
    if without_images:
        print(f"aviso {code}: {without_images} candidatos sin imágenes de comparación")
    _print_agreement(code, listing.agreement)
    _print_inventory(code, listing.inventory)


@dataclass(frozen=True)
class ReviewCounts:
    """Recuento de estados efectivos de una colección revisada (#960). Lo calculan igual las
    líneas `resumen` de `revision-indicios` y `revision-candidatos` y `cierre-piloto`, para
    que sus cifras no puedan divergir."""

    total: int
    proposed: int
    approved: int
    rejected: int
    stale: int
    en_disputa: int

    @property
    def reviewed(self) -> int:
        return self.approved + self.rejected

    @property
    def precision(self) -> str:
        """Aprobados / (aprobados + rechazados) en %; `n/d` si no hay revisados."""
        if self.reviewed == 0:
            return "n/d"
        return f"{self.approved / self.reviewed * 100:.1f} %"


def review_counts(statuses: Iterable[str]) -> ReviewCounts:
    counts = Counter(statuses)
    return ReviewCounts(
        total=sum(counts.values()),
        proposed=counts["proposed"],
        approved=counts["approved"],
        rejected=counts["rejected"],
        stale=counts["stale"],
        en_disputa=counts["en_disputa"],
    )


def _listed_field(count: int, name: str) -> str:
    """` listadas=N` del `resumen` solo si hay huérfanas listadas: sin ellas la salida no cambia."""
    return f" {name}={count}" if count else ""


def _print_listed_orphans(code: str, by_reason: Sequence[tuple[str, int]], what: str) -> None:
    """Línea de las huérfanas listadas en `sin_traslado` (#935): solo recuento por motivo, sin
    ids ni nombres de revisora."""
    if by_reason:
        shown = ", ".join(f"{reason} {n}" for reason, n in by_reason)
        print(f"{code}: {what} listadas en sin_traslado, sin publicar ({shown})")


def _review_lines(item: ReviewedCandidate) -> list[str]:
    """`<usuario> <aprobado|rechazado> <reviewed_at>` por revisión decisiva (#242). Sin
    notas: solo lo que ya es público en git."""
    decisive = [r for r in item.reviews if r.status in ("approved", "rejected")]
    decisive.sort(
        key=lambda r: (r.reviewed_at or datetime.min.replace(tzinfo=UTC), r.reviewed_by or "")
    )
    return [
        f"{r.reviewed_by} {_REVIEW_LABEL[r.status]} "
        f"{r.reviewed_at.isoformat() if r.reviewed_at is not None else '-'}"
        for r in decisive
    ]


def _print_agreement(code: str, agreement: MunicipalAgreement | None) -> None:
    """Concordancia entre revisoras (historia #242): solo listado interno, no se publica."""
    if agreement is None:
        return
    if agreement.percent is None:
        print(f"concordancia {code}: no calculable ({NO_PAIRS})")
        return
    print(
        f"concordancia {code}: pares={agreement.pairs} coinciden={agreement.agreements} "
        f"acuerdo={agreement.percent:.1f}%"
    )
    for pair in agreement.by_pair:
        value = (
            f"{pair.kappa:.3f}"
            if pair.kappa is not None
            else f"no calculable ({pair.kappa_reason})"
        )
        print(
            f"kappa {pair.first}+{pair.second}: pares={pair.pairs} kappa={value} "
            f"a_aprobado={pair.first_approved} a_rechazado={pair.first_rejected} "
            f"b_aprobado={pair.second_approved} b_rechazado={pair.second_rejected}"
        )


def _priority_fields(entry: ReviewPriority) -> str:
    """`prioridad=…` de la línea de un candidato (historia #215). Sin `trail_id`, nodos
    ni procedencias."""
    priority = entry.priority
    if priority is None:
        return f" prioridad=sin prioridad ({entry.reason})"
    weights = ",".join(f"{w.key}*{w.weight * w.count}" for w in priority.weights) or "ninguno"
    return f" prioridad={priority.score} resultado={priority.outcome} pesos={weights}"


def _priority_detail(entry: ReviewPriority) -> list[str]:
    priority = entry.priority
    if priority is None:
        return []
    lines = [describe_priority(priority)]
    lines.extend(f"{m.name}={m.value:g} {m.unit}" for m in priority.evidence)
    return lines


def _print_inventory(code: str, inventory: CandidateInventoryState | None) -> None:
    """Códigos de inventario por tramo aprobado y resumen (historia #288). El código es
    público por diseño; el nombre ya pasó los filtros de `name_problem`."""
    if inventory is None:
        return
    for item in inventory.assigned:
        print(f"codigo {item.candidate_id} {item.code} numero={item.number}")
    for candidate_id in inventory.without_code:
        print(f"codigo {candidate_id} sin código")
    for item in inventory.on_unapproved:
        print(f"código sobre tramo no aprobado {item.candidate_id} {item.code}")
    for item in inventory.orphans:
        print(f"código huérfano {item.candidate_id} {item.code}")
    print(
        f"resumen códigos {code}: asignados={len(inventory.assigned)} "
        f"sin_código={len(inventory.without_code)} "
        f"sobre_no_aprobados={len(inventory.on_unapproved)} "
        f"huérfanos={len(inventory.orphans)}"
    )


def _revision_candidatos(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_candidate_review_use_case(
        args.curated, args.entrada, args.comparacion, args.prioridad, _barrier_review_dir(args)
    )
    listings = use_case.execute(codes)
    for listing in listings:
        if args.calificativo is not None:
            _print_qualifier_listing(listing, args.calificativo)
        else:
            _print_review_listing(listing)
    return 1 if any(listing.failed for listing in listings) else 0


def _print_qualifier_listing(listing: MunicipalReviewListing, qualifier: str) -> None:
    """`revision-candidatos --calificativo` (#839, ADR 0156): los `candidate_id` rechazados
    con ese calificativo en las revisiones que fijan el estado, uno por línea. Solo ids."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        _print_review_listing(listing)
        return
    state = listing.state
    found = state.with_qualifier(cast(CandidateQualifier, qualifier)) if state else ()
    print(f"municipio {code}: {len(found)} con calificativo {qualifier}")
    for candidate_id in found:
        print(f"  {candidate_id}")


def build_strip_review_use_case(
    curated_dir: Path,
    roster_path: Path,
    derived_dir: Path,
    width_dir: Path,
    occupation_dir: Path,
    parcel_strip_dir: Path,
) -> ListStripReviewsUseCase:
    """Composition root de `revision-franja` (historia #534, ADR de #534). Solo lectores de
    ficheros: nada con red, base de datos ni LLM, y nada que escriba."""
    return ListStripReviewsUseCase(
        pieces=GeoJsonLivestockTrailPiecesReader(derived_dir / "vias_pecuarias"),
        layers=_trail_layer_reader(derived_dir),
        signals={
            "estrechamiento_via_pecuaria": GeoJsonWidthSignalReader(width_dir),
            "ocupacion_franja_sigpac": GeoJsonStripOccupationReader(occupation_dir),
            "parcela_en_franja": GeoJsonParcelStripReader(parcel_strip_dir),
        },
        reviews=CuratedStripReviewFiles(curated_dir, roster_path),
    )


def _strip_review_lines(item: ReviewedStripIndicio) -> list[str]:
    """`<usuario> <aprobado|rechazado> <reviewed_at>` por revisión decisiva. Sin notas."""
    decisive = sorted(item.reviews, key=lambda r: (r.reviewed_at, r.reviewed_by))
    return [
        f"{r.reviewed_by} {_REVIEW_LABEL[r.status]} {r.reviewed_at.isoformat()}" for r in decisive
    ]


def _print_strip_review_listing(listing: MunicipalStripReviewListing) -> None:
    """Salida del Diseño de #534. No imprime notas, rutas, referencias catastrales ni
    procedencias: SIGPAC es interno y esta salida es local."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"FALLO {shown}: {listing.error}", file=sys.stderr)
        return
    if listing.outcome == "sin_vias":
        print(f"{code}: sin vías pecuarias ({listing.unchecked_reviews} revisiones sin comprobar)")
        return
    state = listing.state
    assert state is not None  # garantizado con "listado"
    reviewers = len(state.roster.reviewers)
    regime = f"doble ({reviewers} revisoras)" if state.roster.double_required() else "transición"
    print(f"{code}: régimen={regime}")
    for signal in listing.missing_signals:
        print(f"  sin fichero de {signal}")
    for item in state.indicios:
        indicio = item.indicio
        approved = ""
        stale = item.stale_approvals()
        if item.status == "stale" and stale:
            approved = f" aprobada={stale[-1].strip_sha256}"
        mode = item.mode if item.status in ("approved", "rejected") and item.mode else "-"
        print(
            f"  {indicio.signal} {indicio.piece_id} {_REVIEW_LABEL[item.status]} "
            f"huella={item.fingerprint} confianza={indicio.confidence} "
            f"fraccion={indicio.fraction:.3f} revision={mode}{approved}"
        )
        for line in _strip_review_lines(item):
            print(f"    {line}")
    for orphan in state.orphans:
        print(f"  huérfana {orphan.signal} {orphan.piece_id} {orphan.reviewed_by}")
    counts = Counter(item.status for item in state.indicios)
    print(
        f"resumen {code}: indicios={len(state.indicios)} propuestos={counts['proposed']} "
        f"aprobados={counts['approved']} rechazados={counts['rejected']} "
        f"en_disputa={counts['en_disputa']} caducados={counts['stale']} "
        f"huerfanas={len(state.orphans)}"
    )


def _revision_franja(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_strip_review_use_case(
        args.curated,
        args.revisoras,
        args.capas,
        args.estrechamiento,
        args.ocupacion,
        args.parcela_franja,
    )
    listings = use_case.execute(codes)
    for listing in listings:
        _print_strip_review_listing(listing)
    return 1 if any(listing.failed for listing in listings) else 0


def build_indicio_source(
    published_dir: Path, revisables_dir: Path | None = None
) -> PublishedIndicioFileReader | RevisableIndicioFileReader:
    """Lector de los indicios revisables (#870, ADR 0153): lo publicado y, con `revisables_dir`,
    la colección revisable interna que lo completa. Sin ella, solo lo publicado."""
    if revisables_dir is None:
        return PublishedIndicioFileReader(published_dir)
    return RevisableIndicioFileReader(published_dir, revisables_dir)


def build_indicio_review_use_case(
    curated_dir: Path,
    roster_path: Path,
    published_dir: Path,
    revisables_dir: Path | None = None,
) -> ListIndicioReviewsUseCase:
    """Composition root de `revision-indicios` (historia #565, ADR de #513). Solo lectores de
    ficheros: nada con red, base de datos ni LLM, y nada que escriba."""
    return ListIndicioReviewsUseCase(
        source=build_indicio_source(published_dir, revisables_dir),
        reviews=CuratedIndicioReviewFiles(curated_dir, roster_path),
    )


def _print_indicio_review_listing(listing: MunicipalIndicioReviewListing) -> None:
    """Salida del Diseño de #565. No imprime notas, rutas ni referencias."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"FALLO {shown}: {listing.error}", file=sys.stderr)
        return
    state = listing.state
    assert state is not None  # garantizado con "listado" y "sin_indicios"
    if listing.outcome == "sin_indicios":
        print(f"{code}: sin indicios publicados")
    else:
        reviewers = len(state.roster.reviewers)
        regime = (
            f"doble ({reviewers} revisoras)" if state.roster.double_required() else "transición"
        )
        print(f"{code}: régimen={regime}")
    for item in state.by_priority():  # #820: los informativos al final
        approved = ""
        stale = item.stale_approvals()
        if item.status == "stale" and stale:
            approved = f" aprobada={stale[-1].indicio_sha256}"
        mode = item.mode if item.status in ("approved", "rejected") and item.mode else "-"
        print(
            f"  {item.tramo_id} {_REVIEW_LABEL[item.status]} revision={mode} "
            f"huella={item.fingerprint}{approved} {item.label}"
        )
        for review in sorted(item.reviews, key=lambda r: (r.reviewed_at, r.reviewed_by)):
            # Rechazo heredado de un tramo de origen de una feature unida (#759, ADR 0133 §6).
            heir = (
                f" heredada de {review.tramo_id}"
                if any(review is h for h in item.inherited)
                else ""
            )
            print(
                f"    {review.reviewed_by} {_REVIEW_LABEL[review.status]} "
                f"{review.reviewed_at.isoformat()}{heir}"
            )
        if item.origin_conflict:
            print(
                "    aviso: otro tramo de origen tiene una aprobación con su huella de origen; "
                "el tramo unido no lleva marca pública"
            )
    for orphan in state.blocking_orphans():
        related = f" actuales={','.join(orphan.related)}" if orphan.related else ""
        print(
            f"  huérfana {orphan.review.tramo_id} {orphan.review.reviewed_by} "
            f"motivo={orphan.reason}{related}"
        )
    _print_listed_orphans(code, listing.listed_by_reason, "revisiones huérfanas")
    counts = review_counts(item.status for item in state.indicios)
    listed = _listed_field(len(state.listed_orphans()), "listadas")
    print(
        f"resumen {code}: tramos={counts.total} propuestos={counts.proposed} "
        f"aprobados={counts.approved} rechazados={counts.rejected} "
        f"en_disputa={counts.en_disputa} caducados={counts.stale} "
        f"huerfanas={len(state.blocking_orphans())}{listed}"
    )
    for qualifier in INDICIO_QUALIFIERS:  # #760, ADR 0134 §7: interno, no se publica
        print(f"  {QUALIFIER_LABELS[qualifier]}: {state.count_qualifier(qualifier)}")


QUALIFIER_LABELS: Mapping[str, str] = {
    "estrechamiento_requiere_deslinde": "estrechamiento de la franja",
    "desplazado_transitable": "trazado desplazado, transitable",
    "acceso_dificil_sin_ocupacion": "acceso difícil, sin ocupación",
    "desdibujado_sin_ocupacion": "camino desdibujado, sin ocupación",
}
"""Rótulo de cada calificativo en la salida de `revision-indicios` (#760)."""


def _print_qualified_indicios(
    listing: MunicipalIndicioReviewListing, qualifier: IndicioQualifier
) -> None:
    """`revision-indicios --calificativo`: solo los tramos aprobados con ese calificativo
    vigente, en el orden publicado (id de tramo, rótulo y vía/km). No imprime notas."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        _print_indicio_review_listing(listing)
        return
    state = listing.state
    assert state is not None
    found = state.with_qualifier(qualifier)
    print(f"{code}: {QUALIFIER_LABELS[qualifier]}: {len(found)}")
    for item in found:
        block = item.item.feature.properties.get("tramo")
        stretch = block if isinstance(block, dict) else {}
        via = stretch.get("via") or "-"
        start, end = stretch.get("km_inicio"), stretch.get("km_fin")
        km = f"{start}–{end}" if start is not None and end is not None else "-"
        print(f"  {item.tramo_id} via={via} km={km} {item.label}")


def _revision_indicios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_indicio_review_use_case(
        args.curated, args.revisoras, args.publicado, args.revisables
    )
    listings = use_case.execute(codes)
    for listing in listings:
        if args.calificativo is not None:
            _print_qualified_indicios(listing, args.calificativo)
        else:
            _print_indicio_review_listing(listing)
    return 1 if any(listing.failed for listing in listings) else 0


def _closing_validation_block(casos: Path, medicion: Path) -> list[str]:
    """Bloque del conjunto de validación vigente de `cierre-piloto` (#960), leído del informe de
    `medir-candidatos`: etiqueta, casos totales, evaluables, fuera de ámbito, sin trazado y
    aciertos. Solo agregados. Avisa si el informe no existe, no se lee o es de otro conjunto."""
    try:
        current = versiones(casos.parent)
    except (ErrorCongelacion, OSError):
        current = []
    expected = current[-1].etiqueta if current else None
    try:
        report = json.loads(medicion.read_text(encoding="utf-8"))
        reasons = report["no_evaluables"]["por_motivo"]
        figures = [
            f"- Casos totales: {int(report['casos_total'])}",
            f"- Evaluables: {int(report['evaluables']['total'])}",
            f"- Fuera de ámbito: {int(reasons.get('fuera_del_ambito', 0))}",
            f"- Sin trazado: {int(reasons.get('sin_geometria', 0))}",
            f"- Aciertos (candidatos): {int(report['precision']['candidatos_acertados'])}",
        ]
        label = report["etiqueta"]
    except FileNotFoundError:
        return ["Aviso: no existe el informe de `medir-candidatos`; ejecútalo antes."]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ["Aviso: el informe de `medir-candidatos` no se puede leer."]
    lines = [f"- Etiqueta del conjunto: {label if label else 'no congelado'}", *figures]
    if label != expected:
        lines.append(
            "Aviso: el informe es de otro conjunto que el vigente "
            f"({expected if expected else 'ninguno congelado'}); vuelve a ejecutar "
            "`medir-candidatos`."
        )
    return lines


def _closing_row(code: str, collection: str, counts: ReviewCounts) -> str:
    return (
        f"| {code} | {collection} | {counts.total} | {counts.proposed} | {counts.approved} | "
        f"{counts.rejected} | {counts.stale} | {counts.en_disputa} | {counts.precision} |"
    )


def build_summarize_batch_use_case(input_dir: Path, cache_dir: Path) -> SummarizeBatchUseCase:
    """Composition root de `resumen-tanda` (historia #965, ADR 0166): solo lectores de ficheros
    ya escritos en `input_dir` (`data/derived`) y de la caché de Sentinel-2 en `cache_dir`
    (`data/raw`). Sin red ni LLM."""
    pieces_dir = input_dir / "vias_pecuarias"

    def layer_date(ine: str) -> date | None:
        path = pieces_dir / f"{ine}.geojson"
        if not path.is_file():
            return None
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).date()

    return SummarizeBatchUseCase(
        pieces=GeoJsonLivestockTrailPiecesReader(pieces_dir),
        series=JsonComparisonSeriesReader(input_dir / "comparacion_serie_indicios"),
        scenes=CachedSentinelNdviScenes(cache_dir),
        internal_reports=GeoJsonDiscrepancyReportReader(input_dir / "discrepancias" / "interno"),
        publishable_reports=GeoJsonDiscrepancyReportReader(
            input_dir / "discrepancias" / "publicable"
        ),
        stretches=JsonIndicioStretchReader(input_dir / "tramos_indicio" / "interno"),
        candidates=GeoJsonCutCandidateReader(input_dir / "candidatos" / "interno"),
        idem_url=livestock_client.WFS_URL,
        layer_date=layer_date,
    )


def _resumen_tanda(args: argparse.Namespace) -> int:
    if args.minutos_por_tramo is not None and not (args.fuente_ritmo or "").strip():
        print("--minutos-por-tramo exige --fuente-ritmo con la cita del ritmo.", file=sys.stderr)
        return 2
    if args.minutos_por_tramo is not None and args.minutos_por_tramo <= 0:
        print("--minutos-por-tramo ha de ser positivo.", file=sys.stderr)
        return 2
    if args.indicios_por_hora is not None and args.indicios_por_hora <= 0:
        print("--indicios-por-hora ha de ser positivo.", file=sys.stderr)
        return 2
    use_case = build_summarize_batch_use_case(args.entrada, args.cache)
    summary = use_case.execute(
        args.tanda,
        args.campana,
        args.minutos_por_tramo,
        args.fuente_ritmo,
        args.indicios_por_hora,
    )
    output_dir: Path = args.salida / args.tanda
    output_dir.mkdir(parents=True, exist_ok=True)
    markdown = render_summary_markdown(summary)
    (output_dir / "resumen.json").write_text(render_summary_json(summary), encoding="utf-8")
    (output_dir / "resumen.md").write_text(markdown, encoding="utf-8")
    print(markdown, end="")
    for ine, source in summary.failures:
        print(f"FALLO {ine}: {source}: fichero ilegible", file=sys.stderr)
    return 1 if summary.failures else 0


def _cierre_piloto(args: argparse.Namespace) -> int:
    """`cierre-piloto` (historia #960): informe interno de solo lectura, sin red ni LLM, con
    los agregados de revisión por municipio y colección y el estado de la validación. Las
    cifras salen de los mismos lectores y del mismo recuento que `revision-indicios` y
    `revision-candidatos`. Solo agregados: ni ids, ni huellas, ni revisoras, ni vías."""
    codes: list[str] = list(AMBITO_HITO_INE) if args.ambito or not args.municipio else []
    codes.extend(code for code in args.municipio if code not in codes)
    indicio_listings = build_indicio_review_use_case(
        args.curated_indicios, args.revisoras, args.publicado, args.revisables
    ).execute(codes)
    candidate_listings = build_candidate_review_use_case(
        args.curated_candidatos,
        args.entrada,
        args.comparacion,
        args.prioridad,
        _barrier_review_dir(args),
    ).execute(codes)
    failed = [listing.municipality_code for listing in indicio_listings if listing.failed]
    failed += [listing.municipality_code for listing in candidate_listings if listing.failed]
    if failed:
        for code in sorted(set(failed)):
            shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
            print(
                f"FALLO {shown}: revisión ilegible o no vigente; "
                "ejecuta revision-indicios y revision-candidatos para el detalle",
                file=sys.stderr,
            )
        print("No se ha impreso el informe.", file=sys.stderr)
        return 1
    rows: list[str] = []
    totals: dict[str, list[ReviewCounts]] = {"tramos": [], "candidatos": []}
    for indicios, candidates in zip(indicio_listings, candidate_listings, strict=True):
        indicio_state = indicios.state
        candidate_state = candidates.state
        indicio_counts = review_counts(
            item.status for item in (indicio_state.indicios if indicio_state else ())
        )
        candidate_counts = review_counts(
            item.status for item in (candidate_state.candidates if candidate_state else ())
        )
        totals["tramos"].append(indicio_counts)
        totals["candidatos"].append(candidate_counts)
        rows.append(_closing_row(indicios.municipality_code, "tramos", indicio_counts))
        rows.append(_closing_row(candidates.municipality_code, "candidatos", candidate_counts))
    for collection, items in totals.items():
        rows.append(
            _closing_row(
                "total",
                collection,
                ReviewCounts(
                    total=sum(c.total for c in items),
                    proposed=sum(c.proposed for c in items),
                    approved=sum(c.approved for c in items),
                    rejected=sum(c.rejected for c in items),
                    stale=sum(c.stale for c in items),
                    en_disputa=sum(c.en_disputa for c in items),
                ),
            )
        )
    lines = [
        "# Cierre del piloto: cifras",
        "",
        f"Fecha de las cifras: {_today().isoformat()}",
        "",
        "## Revisión por municipio y colección",
        "",
        "Precisión revisada = aprobados / (aprobados + rechazados); `n/d` sin revisados. "
        "No es precisión contra una verdad independiente y ningún candidato es dictamen.",
        "",
        "| Municipio | Colección | Total | Propuestos | Aprobados | Rechazados | Caducados "
        "| En disputa | Precisión revisada |",
        "|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        "## Conjunto de validación vigente",
        "",
        *_closing_validation_block(args.casos, args.medicion),
    ]
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if args.salida is not None:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(text, encoding="utf-8")
    return 0


def build_transfer_reviews_use_case(
    *,
    curated_dir: Path,
    previous_published: Path,
    previous_revisables: Path | None,
    new_published: Path,
    new_revisables: Path | None,
    previous_candidates: Path | None,
    new_candidates: Path | None,
    date: str,
    commit: str | None,
    discrepancies: Path | None = None,
    crossings: Path | None = None,
) -> TransferReviews:
    """Composition root de `trasladar-revisiones` (historia #847, ADR 0148). Solo ficheros
    locales: lee lo publicado y lo revisable de antes y de ahora, los candidatos de antes y de
    ahora, el informe interno de discrepancias nuevo (motivo `cubierto_por_red_ign`, #845), los
    cruces con infraestructura (motivo `retirado_por_cruce`, #852) y `curated/`, y escribe solo
    `curated/<colección>/<ine>/traslados/`."""
    return TransferReviews(
        old_indicios=build_indicio_source(previous_published, previous_revisables),
        new_indicios=build_indicio_source(new_published, new_revisables),
        old_candidates=(
            GeoJsonCutCandidateReader(previous_candidates, accept_other_criterion=True)
            if previous_candidates is not None
            else None
        ),
        new_candidates=(
            GeoJsonCutCandidateReader(new_candidates) if new_candidates is not None else None
        ),
        indicio_reviews=CuratedIndicioReviewFiles(
            curated_dir / "indicios", curated_dir / "candidatos" / "revisoras.json"
        ),
        candidate_reviews=CuratedCandidateReviewFiles(curated_dir / "candidatos"),
        field_checks=CuratedFieldCheckFiles(curated_dir / "campo", curated_dir),
        sink=CuratedReviewTransferFiles(curated_dir),
        date=date,
        commit=commit,
        previous_candidates=_shown_path(previous_candidates),
        discrepancies=(
            GeoJsonDiscrepancyReportReader(discrepancies) if discrepancies is not None else None
        ),
        crossings=JsonInfrastructureCrossingReader(crossings) if crossings is not None else None,
    )


def _shown_path(path: Path | None) -> str | None:
    """La ruta tal como se escribe en la procedencia: relativa al directorio de trabajo si se
    puede y, si no, solo su nombre (nunca una ruta absoluta del equipo)."""
    if path is None:
        return None
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.name or None


def _git_commit(path: Path) -> str | None:
    """Último commit que tocó `path` (best effort: None sin git o fuera de un repo)."""
    import subprocess

    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", str(path)],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    return value if result.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", value) else None


def _print_transfer_result(result: MunicipalTransferResult, *, list_pending: bool) -> None:
    """Resumen por municipio y colección con recuentos por motivo; en local, la lista de los
    no trasladados para el fundador (ids públicos, sin notas ni personas)."""
    code = result.municipality_code
    if result.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"FALLO {shown}: {result.error}", file=sys.stderr)
        return
    for note in result.notes:
        print(f"AVISO {code}: {note}", file=sys.stderr)
    if result.outcome == "sin_cambios":
        print(f"{code}: nada que trasladar")
        return
    for summary, file in zip(result.summaries(), result.files, strict=True):
        reasons = ", ".join(f"{reason} {n}" for reason, n in summary.by_reason) or "ninguno"
        print(
            f"{code} {summary.collection}: {summary.transferred} trasladados, "
            f"{summary.not_transferred} sin traslado ({reasons})"
        )
        if list_pending:
            for item in file.no_transfers:
                related = f" -> {', '.join(item.related)}" if item.related else ""
                print(f"  sin traslado {item.origin_id}: {item.reason}{related}")
    for path in result.written:
        print(f"  escrito curated/{path}")


def build_transfer_tanda_use_case(
    previous_dir: Path,
    packages_dir: Path,
    *,
    dry_run: bool,
    crossings: Path | None,
    discrepancies: Path | None,
) -> TransferTandaReviewsUseCase:
    """Composition root de `trasladar-tanda` (historia #1043, ADR 0175). Solo ficheros locales:
    lee los paquetes de indicios desplegados (`previous_dir`) y los nuevos (`packages_dir`), los
    cruces de `revision-tanda` y, si se pide, el informe de discrepancias; escribe solo
    `<packages_dir>/<ine>/traslados_tanda.json` (nada con `dry_run`)."""
    unused = Path("sin-uso")
    previous = FileBackofficeDeploymentDirectory(
        unused, unused, unused, review_indicio_packages_dir=previous_dir
    )
    current = FileBackofficeDeploymentDirectory(
        unused, unused, unused, review_indicio_packages_dir=packages_dir
    )
    return TransferTandaReviewsUseCase(
        previous=previous.read_review_indicio_packages,
        current=current.read_review_indicio_packages,
        sink=None if dry_run else FileTandaTransferSink(packages_dir),
        crossings=JsonInfrastructureCrossingReader(crossings) if crossings is not None else None,
        discrepancies=(
            GeoJsonDiscrepancyReportReader(discrepancies) if discrepancies is not None else None
        ),
    )


TANDA_TRANSFER_MUNICIPALITY_REFUSED = (
    "municipio {ine} fuera de la tanda {tanda}: solo se traslada la tanda pedida"
)
TANDA_TRANSFER_SAME_DIRECTORY = (
    "ERROR --anterior y --paquetes son el mismo directorio: el mapa se calcula entre dos "
    "despliegues distintos. No se ha escrito nada."
)
TANDA_TRANSFER_FORBIDDEN_DIRECTORY = (
    "ERROR {option}: los paquetes de una tanda son internos; nunca bajo site/, curated/ ni "
    "infra/. No se ha escrito nada."
)


def _print_tanda_transfer(result: TandaTransferOutcome, *, dry_run: bool) -> None:
    """Una línea por municipio con pares y recuentos por motivo; sin ids."""
    code = result.municipality_code
    for note in result.notes:
        print(f"AVISO {code}: {note}", file=sys.stderr)
    if result.outcome == "fallo":
        print(f"FALLO {code}: {result.error}", file=sys.stderr)
    elif result.outcome == "sin_anterior":
        print(f"{code}: sin paquetes desplegados; nada que trasladar")
    elif result.outcome == "sin_cambios":
        print(f"{code}: nada que trasladar")
    else:
        reasons = ", ".join(f"{reason} {n}" for reason, n in result.not_transferred.items())
        print(
            f"{code}: {result.pairs} pares, {sum(result.not_transferred.values())} sin traslado "
            f"({reasons or 'ninguno'})"
            + (" [ensayo: nada escrito]" if dry_run else f" -> {result.written}")
        )


def _trasladar_tanda(args: argparse.Namespace) -> int:
    """Historia #1043 (hija A de #1037, ADR 0175): calcula, para los municipios de una tanda en
    `revision`, qué tramo nuevo corresponde a cada tramo desplegado y deja `traslados_tanda.json`
    junto a los paquetes nuevos. Interno y local; sin red ni LLM. Salidas: 0 bien, 1 fallo o uso,
    2 tanda que no está en `revision` o municipio de fuera de la tanda (sin leer nada)."""
    refused = _reject_not_in_review([args.tanda])
    if refused is not None:
        return refused
    members = batch_codes(args.tanda)
    outside = [code for code in dict.fromkeys(args.municipio) if code not in members]
    for code in outside:
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(
            TANDA_TRANSFER_MUNICIPALITY_REFUSED.format(ine=shown, tanda=args.tanda),
            file=sys.stderr,
        )
    if outside:
        return 2
    previous_dir: Path = args.anterior
    packages_dir: Path = args.paquetes
    if previous_dir.resolve() == packages_dir.resolve():
        print(TANDA_TRANSFER_SAME_DIRECTORY, file=sys.stderr)
        return 1
    for option, path in (("--anterior", previous_dir), ("--paquetes", packages_dir)):
        if is_forbidden_review_output(path):
            print(TANDA_TRANSFER_FORBIDDEN_DIRECTORY.format(option=option), file=sys.stderr)
            return 1
    codes = tuple(dict.fromkeys(args.municipio)) or members
    use_case = build_transfer_tanda_use_case(
        previous_dir,
        packages_dir,
        dry_run=args.ensayo,
        crossings=args.cruces,
        discrepancies=args.discrepancias,
    )
    results = use_case.execute(args.tanda, codes)
    for result in results:
        _print_tanda_transfer(result, dry_run=args.ensayo)
    return 1 if any(result.outcome == "fallo" for result in results) else 0


def _trasladar_revisiones(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    if any(not re.fullmatch(r"[0-9]{5}", code) for code in codes):
        print("Código INE no válido: 5 dígitos.", file=sys.stderr)
        return 1
    if args.fecha is not None and not re.fullmatch(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", args.fecha):
        print("--fecha debe tener la forma AAAA-MM-DD.", file=sys.stderr)
        return 1
    commit = args.commit_anterior
    if commit is not None and not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        print("--commit-anterior debe ser un hash de git en hex.", file=sys.stderr)
        return 1
    use_case = build_transfer_reviews_use_case(
        curated_dir=args.curated,
        previous_published=args.anterior_indicios,
        previous_revisables=args.anterior_revisables,
        new_published=args.nuevo_indicios,
        new_revisables=args.nuevo_revisables,
        previous_candidates=args.anterior_candidatos,
        new_candidates=args.nuevo_candidatos,
        date=args.fecha or date.today().isoformat(),
        commit=commit if commit is not None else _git_commit(args.anterior_indicios),
        discrepancies=args.discrepancias,
        crossings=args.cruces,
    )
    results = use_case.execute(codes)
    for result in results:
        _print_transfer_result(result, list_pending=not args.sin_lista)
    return 1 if any(result.outcome == "fallo" for result in results) else 0


CLOSE_TANDA_REFUSAL = (
    "el cierre de una tanda en revisión solo lo lanza el fundador desde su terminal o el "
    "workflow del repo de datos privados"
)
CLOSE_TANDA_FORBIDDEN_DIRECTORY = (
    "ERROR --curated no puede ser ni estar dentro de un directorio candidatos. "
    "No se ha escrito nada."
)


def build_close_tanda_use_case(
    packages_dir: Path, previous_dir: Path, curated: Path, roster_path: Path
) -> CloseTandaUseCase:
    """Composition root de `cerrar-tanda` (historia #1081, ADR 0179 §5): paquetes desplegados e
    índices anteriores locales, exportaciones en ficheros y los escritores de `curated/`. Las
    exportaciones de campo admiten registros raíz sin `indicio`."""
    unused = Path("sin-uso")
    return CloseTandaUseCase(
        directory=FileBackofficeDeploymentDirectory(
            unused, unused, unused, review_indicio_packages_dir=packages_dir
        ),
        previous=PreviousIndexFiles(previous_dir),
        indicio_exports=IndicioExportFiles(),
        field_exports=FieldCheckExportFiles(admit_roots=True),
        indicio_reviews=CuratedIndicioReviewFiles(curated / "indicios", roster_path),
        field_checks=CuratedFieldCheckFiles(curated / "campo"),
        indicio_sink=CuratedIndicioReviewerFilesWriter(curated / "indicios"),
        field_sink=CuratedFieldCheckFilesWriter(curated / "campo"),
        transfer_sink=CuratedReviewTransferFiles(curated),
    )


def _print_close_tanda(result: CloseTandaResult, *, dry_run: bool) -> None:
    """Recuentos por municipio y motivo; nunca un id, una huella ni un alias."""
    for code, counts in result.queue:
        shown = ", ".join(f"{reason} {n}" for reason, n in counts)
        print(f"COLA ABIERTA {code}: {shown}", file=sys.stderr)
    for code, reason in result.failures:
        print(f"FALLO {code}: {reason}", file=sys.stderr)
    for item in result.municipalities:
        no_transfer = ", ".join(f"{r} {n}" for r, n in item.no_transfer) or "ninguno"
        informative = ", ".join(f"{r} {n}" for r, n in item.informative)
        print(
            f"{item.municipality_code}: {item.direct} directas, {item.roots} raíces, "
            f"{item.field_direct} de campo directas, {item.field_roots} de campo raíz, "
            f"{item.steps} pasos de traslado, sin traslado del mapa: {no_transfer}; "
            f"no viajan: {item.other}; sin destino: {item.orphans}; {informative}; "
            f"{item.indicio_files} ficheros de revisiones, {item.field_files} de campo"
            + (" [ensayo: nada escrito]" if dry_run else "")
        )
        if item.transfer_written is not None:
            print(f"  escrito curated/{item.transfer_written}")


def _cerrar_tanda(args: argparse.Namespace) -> int:
    """Historia #1081 (hija 4 de #1077, ADR 0179 §5): lleva a `curated/` las decisiones de una
    tanda en `revision`: directas, raíces y el mapa como pasos de traslado. Todo o nada por
    tanda; se niega con la cola abierta. Salidas: 0 bien, 1 fallo, cola abierta o guarda, 2 tanda
    que no está en `revision` (sin leer nada)."""
    refused = _reject_not_in_review([args.tanda])
    if refused is not None:
        return refused
    if _private_repo_guard_active():
        print(CLOSE_TANDA_REFUSAL, file=sys.stderr)
        return 1
    if is_candidates_directory(args.curated):
        print(CLOSE_TANDA_FORBIDDEN_DIRECTORY, file=sys.stderr)
        return 1
    codes = batch_codes(args.tanda)
    folder: Path = args.exportaciones
    use_case = build_close_tanda_use_case(
        args.paquetes, args.anteriores, args.curated, args.revisoras
    )
    result = use_case.execute(
        args.tanda,
        codes,
        _today().isoformat(),
        args.ensayo,
        {code: str(folder / f"exportacion_indicios_{code}.json") for code in codes},
        {code: str(folder / f"exportacion_campo_{code}.json") for code in codes},
    )
    _print_close_tanda(result, dry_run=args.ensayo)
    return 0 if result.ok() else 1


def build_field_check_use_case(
    curated_dir: Path,
    published_dir: Path,
    candidates_dir: Path,
    revisables_dir: Path | None = None,
) -> ListFieldChecksUseCase:
    """Composition root de `revision-campo` (historia #655, ADR 0123). Solo lectores de
    ficheros: nada con red, base de datos ni LLM, y nada que escriba."""
    return ListFieldChecksUseCase(
        published=build_indicio_source(published_dir, revisables_dir),
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        checks=CuratedFieldCheckFiles(curated_dir),
    )


def _print_field_check_listing(listing: MunicipalFieldCheckListing) -> None:
    """Salida del §9 del ADR 0123. No imprime notas (no existen aquí), rutas ni fotos."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"FALLO {shown}: {listing.error}", file=sys.stderr)
        return
    state = listing.state
    assert state is not None  # garantizado con "listado" y "sin_comprobaciones"
    if listing.outcome == "sin_comprobaciones":
        print(f"{code}: sin comprobaciones de campo")
        return
    print(f"{code}: comprobaciones de campo")
    marks = 0
    for listed in listing.elements:
        element = listed.element
        if listed.mark is not None:
            marks += 1
            mark = listed.mark.texto
        else:
            mark = "textos sin aprobar" if listed.texts_unapproved else "-"
        print(
            f"  {element.collection} {element.element_id} huella={element.fingerprint} marca={mark}"
        )
        for check in element.checks:
            validity = "vigente" if check.fingerprint == element.fingerprint else "caducado"
            print(f"    {check.checked_by} {check.result} {check.month} {validity}")
    for orphan in state.blocking_orphans():
        related = f" -> {','.join(orphan.related)}" if orphan.related else ""
        check = orphan.check
        print(
            f"  huérfana {check.collection} {check.element_id} {check.checked_by}: "
            f"{orphan.reason}{related}"
        )
    _print_listed_orphans(code, listing.listed_by_reason, "comprobaciones huérfanas")
    current = [c for e in state.elements for c in e.current()]
    print(
        f"resumen {code}: "
        f"comprobados={sum(1 for c in current if c.result == 'comprobado_en_campo')} "
        f"no_comprobables={sum(1 for c in current if c.result == 'no_comprobable')} "
        f"caducados={state.stale_count()} huerfanos={len(state.blocking_orphans())}"
        f"{_listed_field(len(state.listed_orphans()), 'listados')} marcas={marks}"
    )


def _revision_campo(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_field_check_use_case(
        args.curated, args.publicado, args.entrada_candidatos, args.revisables
    )
    listings = use_case.execute(codes)
    for listing in listings:
        _print_field_check_listing(listing)
    return 1 if any(listing.failed for listing in listings) else 0


def build_field_case_use_case(
    output_dir: Path,
    field_dir: Path,
    indicio_reviews_dir: Path,
    candidate_reviews_dir: Path,
    roster_path: Path,
    published_dir: Path,
    candidates_dir: Path,
) -> DeriveFieldCasesUseCase:
    """Composition root de `casos-campo` (historia #547, ADR 0125). Lectores de ficheros y un
    único escritor, el de `curated/validacion/campo/`: nada con red, base de datos ni LLM."""
    return DeriveFieldCasesUseCase(
        published=PublishedIndicioFileReader(published_dir),
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        indicio_reviews=CuratedIndicioReviewFiles(indicio_reviews_dir, roster_path),
        candidate_reviews=CuratedCandidateReviewFiles(candidate_reviews_dir),
        checks=CuratedFieldCheckFiles(field_dir),
        projection=PyprojMetricProjection(),
        sink=CasosCampoFiles(output_dir),
    )


def _is_within(path: Path, directory: Path) -> bool:
    resolved = path.resolve()
    target = directory.resolve()
    return resolved == target or target in resolved.parents


def _print_field_case_outcome(outcome: MunicipalFieldCaseOutcome) -> None:
    """Salida de `casos-campo` (Diseño de #547 §5). Ids públicos y valores cerrados: nunca
    alias, notas, rutas ni referencias. La frase de los positivos solo con su marca vigente."""
    code = outcome.municipality_code
    if outcome.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"FALLO {shown}: {outcome.error}", file=sys.stderr)
        return
    print(f"{code}: {outcome.outcome}")
    derivation = outcome.derivation
    if derivation is None:
        return
    show_text = field_case_texts.field_case_texts_approved()
    for collection, summary in derivation.file.summary:
        print(f"  {collection}: positivos={summary.positives} negativos={summary.negatives}")
        for reason, count in summary.excluded:
            print(f"    fuera {reason}={count}")
        for discard, count in summary.discarded:
            print(f"    descartadas {discard}={count}")
    for case in derivation.file.cases:
        print(f"  {case.label} {case.collection} {case.element_id} {case.month} {case.role}")
        if case.label == "positivo" and show_text:
            print(f"    {field_case_texts.FIELD_CASE_POSITIVE_TEXT}")
    for exclusion in derivation.exclusions:
        print(f"  fuera {exclusion.collection} {exclusion.element_id}: {exclusion.reason}")


def _casos_campo(args: argparse.Namespace) -> int:
    """`casos-campo` (historia #547, ADR 0125). Se niega en CI y si `--salida` cae en una
    entrada humana; no lee nada antes de esas comprobaciones."""
    if any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD):
        print(
            "casos-campo no se ejecuta en CI: lo lanza el fundador en su equipo.",
            file=sys.stderr,
        )
        return 1
    output: Path = args.salida
    for protected in (args.campo, args.revisiones_indicios, args.revisiones_candidatos):
        if _is_within(output, protected):
            print(
                "--salida no puede ser ni estar dentro de curated/campo, curated/indicios "
                "ni curated/candidatos.",
                file=sys.stderr,
            )
            return 1
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_field_case_use_case(
        output,
        args.campo,
        args.revisiones_indicios,
        args.revisiones_candidatos,
        args.revisoras,
        args.publicado,
        args.entrada_candidatos,
    )
    print(FIELD_CASE_CIRCULARITY)
    outcomes = use_case.execute(codes, check_only=args.comprobar)
    for outcome in outcomes:
        _print_field_case_outcome(outcome)
    return 1 if any(outcome.failed for outcome in outcomes) else 0


def _print_archive_catalog(code: str, catalog: ArchiveCatalog) -> None:
    groups = catalog.by_fund()
    total = len(catalog.citations)
    counts = ", ".join(f"{fund} {len(groups[fund])}" for fund in ARCHIVE_FUNDS)
    print(f"{code}: {total} {'ficha' if total == 1 else 'fichas'} ({counts})")
    for fund in ARCHIVE_FUNDS:
        for citation in groups[fund]:
            print(
                f"  {fund} {citation.theme} {citation.document_date}: "
                f"{format_archive_citation(citation)}"
            )
            if citation.observations:
                print(f"    observaciones: {', '.join(citation.observations)}")


def _catalogo_archivo(args: argparse.Namespace) -> int:
    """Composition root de `catalogo-archivo` (historia #623, ADR 0112): solo lee
    `<curated>/<ine>/pares.json`; sin red, LLM ni escritura."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    report = ReadArchiveCatalogsUseCase(CuratedArchiveCatalog(Path(args.curated))).execute(codes)
    for outcome in report.outcomes:
        code = outcome.municipality_code
        if outcome.failure is not None:
            print(f"FALLO {code}: {outcome.failure}", file=sys.stderr)
        elif outcome.catalog is None:
            print(f"{code}: sin catálogo")
        else:
            _print_archive_catalog(code, outcome.catalog)
    for problem in report.coherence_problems:
        print(problem, file=sys.stderr)
    return 0 if report.ok else 1


def build_publish_strip_use_case(
    curated_dir: Path,
    roster_path: Path,
    derived_dir: Path,
    width_dir: Path,
    occupation_dir: Path,
    parcel_strip_dir: Path,
    output_dir: Path,
    withdrawn_dir: Path | None = None,
    published_dir: Path | None = None,
) -> PublishStripIndiciosUseCase:
    """Composition root de `publicar-franja` (historia #538, ADR 0104). Solo ficheros: sin
    red, base de datos ni LLM. El lector de SIGPAC se inyecta, pero con la puerta de su
    licencia cerrada el caso de uso no lo llama. Con `withdrawn_dir` y `published_dir` (#772,
    ADR 0136) recorta cada pieza con el fichero interno de trozos retirados de
    `publicar-discrepancias` y lo casa con `discrepancias/<ine>.geojson` publicado; sin ellos
    no recorta (solo tests anteriores a #772)."""
    return PublishStripIndiciosUseCase(
        pieces=GeoJsonLivestockTrailPiecesReader(derived_dir / "vias_pecuarias", strict=True),
        layers=_trail_layer_reader(derived_dir),
        signals={
            "estrechamiento_via_pecuaria": GeoJsonWidthSignalReader(width_dir),
            "ocupacion_franja_sigpac": GeoJsonStripOccupationReader(occupation_dir),
            "parcela_en_franja": GeoJsonParcelStripReader(parcel_strip_dir),
        },
        reviews=CuratedStripReviewFiles(curated_dir, roster_path),
        sink=GeoJsonPublishedStripSink(output_dir, REPOSITORY_URL),
        withdrawn=JsonWithdrawnPiecesReader(withdrawn_dir) if withdrawn_dir is not None else None,
        published=PublishedIndicioFileReader(published_dir) if published_dir is not None else None,
        cutter=ShapelyCorridorSubtractor() if withdrawn_dir is not None else None,
    )


_CLOSED_SIGNAL_REASON = {
    "ocupacion_franja_sigpac": "licencia de SIGPAC sin confirmar en REGISTRY.md",
}


def _print_strip_publication(result: StripPublicationResult, output_dir: Path) -> None:
    for name, unused in result.closed_signals.items():
        if name == "ocupacion_franja_sigpac" or unused:
            reason = _CLOSED_SIGNAL_REASON.get(name, "puerta de publicación cerrada")
            print(f"{name}: no se publica ({reason}); {unused} revisiones sin usar")
    published = {f.municipality_code: f for f in result.published}
    for item in result.municipalities:
        code = item.municipality_code
        if item.error is not None:
            continue
        if item.publication is None:
            suffix = "; retirado" if code in result.retired else ""
            if item.cut_notes is not None and item.cut_notes.removed:
                print(
                    f"{code}: sin piezas que publicar: las {item.cut_notes.removed} piezas "
                    f"aprobadas quedan dentro de trozos retirados{suffix}"
                )
            else:
                print(f"{code}: sin indicios aprobados{suffix}")
            continue
        counts = " ".join(f"{name} {n}" for name, n in sorted(item.counts.items()))
        file = published.get(code)
        head = f"{code}: {len(item.publication.items)} piezas ({counts})"
        if file is None:
            print(f"{head}; no se escribe (otro municipio falla)")
        else:
            print(f"{head} -> {output_dir / file.path}")
        notes = item.cut_notes
        if notes is not None:
            print(
                f"{code}: recorte por trozos retirados: {notes.cut} piezas recortadas, "
                f"{notes.removed} sin resto (no se publican, su aprobación sigue vigente), "
                f"{notes.holed_parts} partes con hueco descartadas"
            )


def _publicar_franja(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    nothing_written = f"No se ha escrito nada en {args.salida}."
    use_case = build_publish_strip_use_case(
        args.curated,
        args.revisoras,
        args.capas,
        args.estrechamiento,
        args.ocupacion,
        args.parcela_franja,
        args.salida,
        withdrawn_dir=args.retirados,
        published_dir=args.publicado,
    )
    try:
        result = use_case.execute(codes)
    except (PublishedLayerError, OSError) as error:
        print(f"ERROR al publicar: {error}", file=sys.stderr)
        print(nothing_written, file=sys.stderr)
        return 1
    if result.texts_error is not None:
        print(f"ERROR: {result.texts_error}", file=sys.stderr)
        print(nothing_written, file=sys.stderr)
        return 1
    _print_strip_publication(result, args.salida)
    for item in result.municipalities:
        if item.error is not None:
            code = item.municipality_code
            shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
            print(f"FALLO {shown}: {item.error}", file=sys.stderr)
    if result.failed:
        print(nothing_written, file=sys.stderr)
        return 1
    return 0


def build_year_observation_use_case(
    curated_dir: Path, candidates_dir: Path, comparison_dir: Path
) -> ListYearObservationsUseCase:
    """Composition root de `observaciones-candidatos` (historia #252, ADR 0063). Solo
    lectores de ficheros: nada con red, base de datos ni LLM, y nada que escriba."""
    return ListYearObservationsUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        reviews=CuratedCandidateReviewFiles(curated_dir),
        observations=CuratedYearObservationFiles(curated_dir),
        comparisons=JsonComparisonManifestReader(comparison_dir),
    )


def _describe_result(item: CandidateSeries) -> str:
    if item.series is None:
        return f"sin serie ({item.unavailable_reason})"
    result = item.result
    if isinstance(result, DisappearanceInterval):
        return (
            f"intervalo {result.from_year} → {result.to_year} "
            f"(visible en {result.visible.entry.period}, "
            f"no visible en {result.not_visible.entry.period})"
        )
    if isinstance(result, NoChange):
        return result.kind.replace("_", " ")
    if isinstance(result, Inconclusive):
        return f"no concluyente ({result.reason})"
    assert isinstance(result, NotObserved)
    return "sin observaciones"


def _print_observation_listing(listing: MunicipalObservationListing) -> None:
    """Salida del Diseño de #210. No imprime el usuario, la nota ni URLs."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"municipio {shown}: fallo: {listing.error}", file=sys.stderr)
        return
    if listing.outcome == "sin_candidatos":
        print(
            f"{code}: sin candidatos ({listing.unchecked_observations} observaciones sin comprobar)"
        )
        return
    state, review = listing.state, listing.review
    assert state is not None and review is not None  # garantizado con "listado"
    labels = {item.candidate.candidate_id: _REVIEW_LABEL[item.status] for item in review.candidates}
    checked = [o for c in state.candidates for o in c.observations]
    print(
        f"{code}: {len(state.candidates)} candidatos; observaciones: "
        f"{sum(1 for o in checked if o.status == 'vigente')} vigentes, "
        f"{len(state.stale())} caducadas, {len(state.orphan_keys())} huérfanas"
    )
    for item in state.candidates:
        print(f"  {item.candidate_id} {labels[item.candidate_id]}: {_describe_result(item)}")
        observed = {vintage_label(o.observation.vintage): o for o in item.observations}
        for entry in item.series or ():
            found = observed.pop(vintage_label(entry.vintage), None)
            if found is None:
                shown = "sin observar"
            elif found.status == "caducada":
                shown = f"{found.observation.state} (caducada)"
            else:
                shown = found.observation.state
            print(
                f"    {vintage_label(entry.vintage)}  {entry.period}  {entry.slot}  "
                f"{entry.fingerprint}  {shown}"
            )
        for label in observed:
            print(f"    {label}  fuera de la serie (huérfana)")
    if state.orphan_keys():
        print("huérfanas: " + ", ".join(f"{c} {v}" for c, v in state.orphan_keys()))
    if state.stale():
        print("caducadas: " + ", ".join(f"{c} {v}" for c, v in state.stale()))


def _observaciones_candidatos(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    use_case = build_year_observation_use_case(args.curated, args.entrada, args.comparacion)
    listings = use_case.execute(codes)
    for listing in listings:
        _print_observation_listing(listing)
    return 1 if any(listing.failed for listing in listings) else 0


def build_historic_sheet_annotation_use_case(
    curated_dir: Path, candidates_dir: Path, derived_dir: Path, data_dir: Path
) -> AnnotateHistoricSheetsUseCase:
    """Composition root de `anotaciones-catastro-historico` (historia #306, ADR 0074). Solo
    lectores de ficheros y el escritor del recorte interno: sin red, base de datos ni LLM."""
    return AnnotateHistoricSheetsUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        sheets=FittedSheetFiles(derived_dir),
        images=SheetImageFiles(CuratedSheetFiles(curated_dir, data_dir)),
        annotations=CuratedSheetAnnotationFiles(curated_dir),
        evidence=SheetEvidenceFiles(derived_dir),
    )


def _print_sheet_listing(listing: MunicipalSheetListing) -> None:
    """Salida de `anotaciones-catastro-historico`. No imprime el usuario, la nota, rutas ni
    geometrías; solo ids de candidato, hojas, resultados y años."""
    code = listing.municipality_code
    if listing.outcome == "fallo":
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"municipio {shown}: fallo: {listing.error}", file=sys.stderr)
        return
    if listing.outcome == "sin_hojas":
        print(f"{code}: sin hojas ({listing.unchecked_annotations} anotaciones sin comprobar)")
        return
    if listing.outcome == "sin_candidatos":
        print(f"{code}: sin candidatos ({listing.unchecked_annotations} anotaciones sin comprobar)")
        return
    state = listing.state
    assert state is not None  # garantizado con "listado"
    print(
        f"{code}: {len(listing.candidate_ids)} candidatos, {len(listing.sheets)} hojas; "
        f"con hoja {len(listing.with_sheet)}, sin hoja {len(listing.without_sheet)}, "
        f"anotados {len(listing.annotated)}, pendientes {len(listing.pending_pairs)} pares; "
        f"anotaciones: {sum(1 for a in state.annotations if a.status == 'vigente')} vigentes, "
        f"{len(state.stale())} caducadas"
    )
    by_candidate: dict[str, list[str]] = {}
    for pair in state.pairs:
        accuracy = (
            f"encaje aproximado (±{pair.loo_rmse_m:.1f} m)"
            if pair.accuracy == "aproximada"
            else "encaje preciso"
        )
        mark = " [fuera de la envolvente de los puntos de control]" if pair.extrapolated else ""
        by_candidate.setdefault(pair.candidate_id, []).append(
            f"    {pair.unit_id} {pair.product} polígono {pair.polygon} hoja "
            f"{pair.sheet_label}: {accuracy}{mark}; huella_hoja={pair.sheet_fingerprint} "
            f"huella_candidato={pair.candidate_fingerprint}"
        )
    annotated = {(a.annotation.candidate_id, a.annotation.unit_id): a for a in state.annotations}
    extremes = {e.candidate_id: e for e in listing.extremes}
    for candidate_id in listing.candidate_ids:
        if candidate_id in listing.without_sheet:
            print(f"  {candidate_id}: sin hoja")
            continue
        print(f"  {candidate_id}: {extremes[candidate_id].text}")
        for line in by_candidate[candidate_id]:
            print(line)
            unit_id = line.split()[0]
            item = annotated.get((candidate_id, unit_id))
            if item is None:
                print("      sin anotar")
            else:
                reasons = ", ".join(item.stale_reasons)
                suffix = f" (caducada: {reasons})" if reasons else ""
                print(f"      {item.annotation.result} en {item.annotation.sheet_date}{suffix}")
    if listing.manifest_path is not None:
        print(f"  evidencia interna: {len(listing.evidence)} recortes -> {listing.manifest_path}")
    if state.stale():
        print("caducadas: " + ", ".join(f"{c} {u}" for c, u in state.stale()))


def _anotaciones_catastro_historico(args: argparse.Namespace) -> int:
    if not args.municipio:
        print("Indica --municipio <INE> (repetible).", file=sys.stderr)
        return 1
    try:
        use_case = build_historic_sheet_annotation_use_case(
            args.curated, args.entrada, args.derivado, args.datos
        )
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    listings = use_case.execute(list(args.municipio), with_evidence=not args.sin_evidencia)
    for listing in listings:
        _print_sheet_listing(listing)
    return 1 if any(listing.failed for listing in listings) else 0


def _ratio_entry(value: float | None, **counts: int | str | list[str]) -> dict[str, object]:
    return {"valor": None if value is None else round(value, 4), **counts}


def build_measurement_report(
    result: EvaluationResult,
    *,
    label: str | None,
    sha256: str,
    frozen: bool,
    run_date: date,
    candidate_methods: list[str],
    total_cases: int,
    geometry_counts: tuple[int, int] | None = None,
) -> dict[str, object]:
    """Informe agregado de `medir-candidatos` (historia #111). Solo ids públicos de caso
    y agregados: ni ids de candidato, ni descripciones, ni referencias catastrales. Con
    geometrías de `curated/validacion` (historia #540) `geometrias_casos` = (casos con línea
    de `casos.json`, casos con línea de `curated/validacion`), solo agregados."""
    reasons = Counter(item.reason for item in result.not_evaluable_cases)
    criterion = result.criterion
    report: dict[str, object] = {
        "etiqueta": label,
        "sha256": sha256,
        "congelado": frozen,
        "fecha": run_date.isoformat(),
        "metodo_candidatos": candidate_methods,
        "criterio_casamiento": {
            "identificador": criterion.identifier,
            "version": criterion.version,
            "distancia_max_m": criterion.max_distance_m,
            "solape_min": criterion.min_overlap,
            "paso_muestreo_m": result.sample_step_m,
        },
        "casos_total": total_cases,
        "evaluables": {
            "total": len(result.evaluable_case_ids),
            "casos": list(result.evaluable_case_ids),
        },
        "no_evaluables": {
            "total": len(result.not_evaluable_cases),
            "por_motivo": {reason: reasons[reason] for reason in sorted(reasons)},
            "casos": [
                {"caso": item.case_id, "motivo": item.reason} for item in result.not_evaluable_cases
            ],
        },
        "cobertura": _ratio_entry(
            result.coverage,
            casos_senalados=len(result.flagged_case_ids),
            casos_evaluables=len(result.evaluable_case_ids),
            casos=list(result.flagged_case_ids),
        ),
        "precision": _ratio_entry(
            result.precision,
            cota="inferior",
            candidatos_acertados=result.hit_candidates,
            candidatos_evaluables=result.evaluable_candidates,
        ),
        "candidatos": {
            "no_evaluables": result.not_evaluable_candidates,
            "descartados": result.discarded_candidates,
        },
    }
    if geometry_counts is not None:
        report["geometrias_casos"] = {
            "casos_json": geometry_counts[0],
            "curated_validacion": geometry_counts[1],
        }
    return report


def _percent(entry: object) -> str:
    value = entry.get("valor") if isinstance(entry, dict) else None
    return "no calculable" if value is None else f"{value * 100:.1f} %"


@dataclass(frozen=True)
class LoadedValidationSet:
    """Conjunto de validación cargado (historia #540): casos (con las líneas de `curated`
    aplicadas), huella de `casos.json`, última versión congelada, si el conjunto está
    congelado y el recuento de casos con línea por origen (`None` sin curated). Con una
    vigente con partes (historia #549), `changed_parts` nombra las partes cuya huella no
    coincide y `applied_geometries` cuenta las geometrías curadas aplicadas."""

    cases: list[ValidationCase]
    sha256: str
    current: Congelado | None
    frozen: bool
    geometry_counts: tuple[int, int] | None
    changed_parts: tuple[str, ...] = ()
    applied_geometries: int = 0

    @property
    def label(self) -> str | None:
        return self.current.etiqueta if self.frozen and self.current is not None else None

    @property
    def notice(self) -> str:
        if self.current is not None and self.current.partes is not None:
            return frozen_parts_notice(self.current, self.changed_parts, self.applied_geometries)
        if self.geometry_counts is not None:
            return CURATED_GEOMETRIES_NOTICE
        return "conjunto no congelado: la huella no coincide con la vigente"


CURATED_GEOMETRIES_NOTICE = (
    "conjunto no congelado: incluye geometrías de curated/validacion aún no congeladas"
)


def frozen_parts_notice(current: Congelado, changed: Sequence[str], applied: int) -> str:
    """Aviso de un conjunto con partes (historia #549, ADR 0143): nombres de parte y recuentos,
    nunca ids ni rutas."""
    assert current.partes is not None
    reasons: list[str] = []
    if changed:
        reasons.append(f"cambió {', '.join(changed)} desde {current.etiqueta}")
    if applied != current.partes.geometrias_total:
        reasons.append(
            f"geometrias aplicadas {applied} de {current.partes.geometrias_total} congeladas"
        )
    return "conjunto no congelado: " + "; ".join(reasons)


def _load_validation_set(
    casos_path: Path,
    geometrias: Path | None = None,
    boundaries: MunicipalBoundaryPort | None = None,
    campo: Path | None = None,
) -> LoadedValidationSet | None:
    """Casos, huella, última versión congelada y si la huella coincide (`medir-candidatos`
    #111 y `calibrar-parcela-franja` #444). Con `geometrias` (historia #540) aplica en
    memoria las líneas aprobadas y vigentes de `curated/validacion/geometrias`. Con una
    vigente sin partes (v1), alguna geometría aplicada desmarca el conjunto. Con una vigente
    con partes (historia #549, ADR 0143) está congelado si coinciden las huellas de las
    partes pasadas (`casos.json`, `geometrias`, `campo`) y se aplican tantas geometrías como
    `geometrias_total`. Avisa en stderr (sin ids de caso); con un conjunto no válido imprime
    el error y devuelve `None`."""
    try:
        raw_cases = cargar_casos(casos_path)
        frozen_versions = versiones(casos_path.parent)
        cases = parse_validation_cases({"casos": raw_cases})
        curated = (
            cargar_geometrias_curadas(geometrias, raw_cases, boundaries)
            if geometrias is not None
            else None
        )
    except (ErrorCongelacion, ValueError, OSError) as error:
        print(f"ERROR en el conjunto de validación: {error}", file=sys.stderr)
        return None
    geometry_counts: tuple[int, int] | None = None
    applied = 0
    if curated is not None:
        for warning in curated.warnings:
            print(f"AVISO: geometrías curadas: {warning}", file=sys.stderr)
        applied = len(curated.lines)
        if curated.lines:
            geometry_counts = (
                sum(1 for case in cases if case.line is not None),
                len(curated.lines),
            )
            cases = apply_curated_lines(cases, curated.lines)
    sha256 = calcular_huella(casos_path)
    current = frozen_versions[-1] if frozen_versions else None
    changed: tuple[str, ...] = ()
    if current is not None and current.partes is not None:
        changed = partes_cambiadas(current, casos_path, geometrias=geometrias, campo=campo)
        frozen = not changed and applied == current.partes.geometrias_total
    else:
        frozen = current is not None and current.sha256 == sha256 and geometry_counts is None
    if not frozen:
        if current is not None and current.partes is not None:
            reason = frozen_parts_notice(current, changed, applied).removeprefix(
                "conjunto no congelado: "
            )
        elif geometry_counts is not None:
            reason = CURATED_GEOMETRIES_NOTICE.removeprefix("conjunto no congelado: ")
        elif current is None:
            reason = "no hay ningún CONGELADO*.md"
        else:
            reason = f"la huella no coincide con la de {current.etiqueta}"
        print(f"AVISO: conjunto no congelado: {reason}", file=sys.stderr)
    return LoadedValidationSet(
        list(cases), sha256, current, frozen, geometry_counts, changed, applied
    )


def _not_frozen_parts(loaded: LoadedValidationSet) -> list[str] | None:
    """`partes_no_congeladas` del informe (historia #549): nombres de parte, solo con una
    vigente con partes y el conjunto no congelado; `geometrias` también si no cuadra el
    recuento de aplicadas."""
    current = loaded.current
    if loaded.frozen or current is None or current.partes is None:
        return None
    parts = list(loaded.changed_parts)
    if loaded.applied_geometries != current.partes.geometrias_total and "geometrias" not in parts:
        parts.append("geometrias")
    return [part for part in PARTES if part in parts]


def _validation_boundaries(args: argparse.Namespace) -> MunicipalBoundaryPort:
    """Límites del IGN desde la caché cruda para comprobar «dentro del término» (#540);
    con `--sin-red`, solo la caché (un límite ausente = «no utilizable»)."""
    fetcher = CachedRawFetcher(
        ign_client.default_http_getter, args.cache, _today, offline=args.sin_red
    )
    return _OfflineBoundaries(
        IgnAdministrativeUnitsAdapter(AMBITO_HITO_BBOX_ETRS89, fetcher=fetcher, today=_today)
    )


def build_field_precision_use_case(
    field_cases_dir: Path, published_dir: Path, reference_candidates_dir: Path
) -> MeasureFieldPrecisionUseCase:
    """Composition root de la precisión de campo (historia #548, ADR 0142): solo lectores de
    ficheros locales; sin red, base de datos ni LLM."""
    return MeasureFieldPrecisionUseCase(
        cases=CasosCampoFiles(field_cases_dir),
        published=PublishedIndicioFileReader(published_dir),
        reference_candidates=GeoJsonCutCandidateReader(reference_candidates_dir),
    )


def _field_precision_entry(item: FieldPrecision) -> dict[str, object]:
    """Una colección en un municipio o en el total. Lista blanca: solo recuentos."""
    precision = item.precision
    entry: dict[str, object] = {
        "casos": item.cases,
        "positivos": item.positives,
        "negativos": item.negatives,
        "caso_caducado": item.stale,
        "ya_no_senalado": item.no_longer_flagged,
        "evaluables": item.evaluable,
        "verdaderos_positivos": item.true_positives,
        "falsos_positivos": item.false_positives,
        "precision": None if precision is None else round(precision, 4),
    }
    if precision is None:
        entry["nota"] = NOT_ENOUGH_FIELD_CASES
    entry["fuera"] = dict(item.excluded)
    return entry


def build_field_precision_block(
    measurement: FieldPrecisionMeasurement, criterion: MatchCriterion
) -> dict[str, object]:
    """Bloque `campo` de `medicion.json` y `parcela_franja.json` (historia #548, ADR 0142):
    solo agregados, ni ids de caso ni de candidato. Las colecciones nunca se mezclan."""
    block: dict[str, object] = {"aviso": FIELD_CASE_CIRCULARITY}
    if not measurement.has_files:
        block["nota"] = NO_FIELD_CASES
    measured = [m for m in measurement.municipalities if m.precision is not None]
    block["minimo_evaluables"] = field_case_domain.FIELD_CASE_MIN_EVALUABLE
    block["criterio_casamiento"] = {
        "identificador": criterion.identifier,
        "version": criterion.version,
    }
    block["municipios_sin_fichero"] = sum(
        1 for m in measurement.municipalities if m.status == "sin_fichero"
    )
    collections: dict[str, object] = {}
    for collection, total in measurement.total:
        collections[collection] = {
            "total": _field_precision_entry(total),
            "municipios": {
                m.municipality_code: _field_precision_entry(m.precision.collection(collection))
                for m in measured
                if m.precision is not None
            },
        }
    block["colecciones"] = collections
    return block


def _measure_field_precision(
    args: argparse.Namespace, codes: Sequence[str], measured: Sequence[EvaluableCandidate]
) -> FieldPrecisionMeasurement | None:
    """Mide la precisión de campo; con un municipio fallido imprime los fallos (sin valores)
    y devuelve `None`: quien llama no escribe el informe (CA6 de #548)."""
    measurement = build_field_precision_use_case(
        args.campo, args.publicado, args.referencia_candidatos
    ).execute(sorted(set(codes)), measured, MATCH_CRITERION_V1)
    if not measurement.failed:
        return measurement
    for item in measurement.municipalities:
        if item.status == "fallo":
            print(f"FALLO {item.municipality_code}: {item.error}", file=sys.stderr)
    print("No se ha escrito el informe.", file=sys.stderr)
    return None


def _print_field_precision(measurement: FieldPrecisionMeasurement) -> None:
    """Consola: la frase de circularidad y el total de cada colección. Nunca ids."""
    print(FIELD_CASE_CIRCULARITY)
    if not measurement.has_files:
        print(NO_FIELD_CASES)
        return
    for collection, total in measurement.total:
        precision = total.precision
        if precision is None:
            print(f"Campo {collection}: {NOT_ENOUGH_FIELD_CASES} ({total.evaluable} evaluables)")
        else:
            print(
                f"Campo {collection}: {total.true_positives}/{total.evaluable} = "
                f"{precision * 100:.1f} %"
            )


def _medir_candidatos(args: argparse.Namespace) -> int:
    """Composition root de `medir-candidatos` (historia #111). Sin red ni LLM."""
    loaded = _load_validation_set(
        args.casos, args.geometrias, _validation_boundaries(args), args.campo
    )
    if loaded is None:
        return 1
    cases = loaded.cases

    reader = GeoJsonCutCandidateReader(args.entrada)
    candidates: list[EvaluableCandidate] = []
    with_candidates: set[str] = set()
    methods: set[str] = set()
    try:
        # Los municipios de los casos y los 7 del ámbito (historia #170, ADR 0048 §9): los
        # candidatos de un municipio del ámbito sin casos cuentan como no evaluables, y así
        # `metodo_candidatos` recoge lo que de verdad se midió.
        case_codes = {case.municipality_ine for case in cases if case.municipality_ine}
        measured_codes = sorted(case_codes | set(HITO_MUNICIPALITY_CODES))
        for code in measured_codes:
            report = reader.get_report(code)
            if report is None:
                continue
            with_candidates.add(code)
            methods.add(f"{report.method.identifier}@{report.method.version}")
            candidates.extend(
                EvaluableCandidate(c.candidate_id, c.municipality_code, c.stretch)
                for c in report.candidates
            )
        result = EvaluateCandidatesUseCase().execute(
            cases, candidates, with_candidates, MATCH_CRITERION_V1
        )
        field = _measure_field_precision(args, measured_codes, candidates)
    except CutCandidateFileError as error:
        print(f"ERROR fichero de candidatos {error.path}: {error.detail}", file=sys.stderr)
        print("No se ha escrito el informe.", file=sys.stderr)
        return 1
    except CandidateEvaluationInputError as error:
        print(f"ERROR en la evaluación: {error}; no se ha escrito el informe.", file=sys.stderr)
        return 1
    if field is None:
        return 1

    report_data = build_measurement_report(
        result,
        label=loaded.label,
        sha256=loaded.sha256,
        frozen=loaded.frozen,
        run_date=_today(),
        candidate_methods=sorted(methods),
        total_cases=len(cases),
        geometry_counts=loaded.geometry_counts,
    )
    if not loaded.frozen:
        report_data["aviso"] = loaded.notice
    not_frozen_parts = _not_frozen_parts(loaded)
    if not_frozen_parts is not None:
        report_data["partes_no_congeladas"] = not_frozen_parts
    report_data["campo"] = build_field_precision_block(field, MATCH_CRITERION_V1)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(
        json.dumps(report_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    no_eval = report_data["no_evaluables"]
    assert isinstance(no_eval, dict)
    print(
        f"Casos: {len(cases)}; evaluables: {len(result.evaluable_case_ids)}; "
        f"no evaluables: {no_eval['total']} {no_eval['por_motivo']}\n"
        f"Cobertura: {_percent(report_data['cobertura'])} "
        f"({len(result.flagged_case_ids)}/{len(result.evaluable_case_ids)} casos)\n"
        f"Precisión (cota inferior): {_percent(report_data['precision'])} "
        f"({result.hit_candidates}/{result.evaluable_candidates} candidatos)"
    )
    _print_field_precision(field)
    print(f"-> {args.salida}")
    return 0


def _histogram_text(histogram: tuple[int, ...]) -> str:
    return " ".join(
        f"[{k / 10:g},{(k + 1) / 10:g}{']' if k == 9 else ')'}={histogram[k]}" for k in range(10)
    )


def _calibration_entry(calibration: MunicipalCalibration) -> dict[str, object]:
    """Solo agregados: recuentos e histogramas por décimas (lista blanca, CA1)."""
    return {
        "piezas": calibration.pieces,
        "indicio": calibration.indicio,
        "sin_indicio": calibration.sin_indicio,
        "no_evaluable": calibration.no_evaluable,
        "sin_datos": calibration.sin_datos,
        "confianza": dict(calibration.confidence),
        "histograma_nucleo_no_camino": list(calibration.core_histogram),
        "histograma_no_camino": list(calibration.non_road_histogram),
        "histograma_camino": list(calibration.road_histogram),
        "histograma_parcela_otra": list(calibration.other_histogram),
        "histograma_sin_parcela": list(calibration.unparcelled_histogram),
    }


def build_parcel_strip_measurement_report(
    measurement: ParcelStripMeasurement,
    *,
    label: str | None,
    sha256: str,
    frozen: bool,
    run_date: date,
    total_cases: int,
    notice: str = "conjunto no congelado: la huella no coincide con la vigente",
    geometry_counts: tuple[int, int] | None = None,
) -> dict[str, object]:
    """Informe de `calibrar-parcela-franja` (historia #444): el de `medir-candidatos`
    (mismo arnés, método propio) más la calibración. Solo agregados."""
    report = build_measurement_report(
        measurement.evaluation,
        label=label,
        sha256=sha256,
        frozen=frozen,
        run_date=run_date,
        candidate_methods=[measurement.method],
        total_cases=total_cases,
        geometry_counts=geometry_counts,
    )
    report["umbrales"] = {
        "indicio": PARCEL_STRIP_THRESHOLD,
        "confianza_media": MEDIUM_CONFIDENCE_FRACTION,
        "confianza_alta": HIGH_CONFIDENCE_FRACTION,
        "tolerancia_m": PARCEL_STRIP_TOLERANCE_M,
        "area_minima_m2": MIN_PIECE_AREA_M2,
        "validados": False,
    }
    report["calibracion"] = {
        "total": _calibration_entry(measurement.total),
        "municipios": {
            m.municipality_code: (
                _calibration_entry(m.calibration) if m.calibration is not None else m.status
            )
            for m in measurement.municipalities
        },
    }
    if not frozen:
        report["aviso"] = notice
    return report


def _calibrar_parcela_franja(args: argparse.Namespace) -> int:
    """Composition root de `calibrar-parcela-franja` (historia #444, ADR 0087). Sin red ni
    LLM; solo lee ficheros internos y escribe un informe agregado interno."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    loaded = _load_validation_set(
        args.casos, args.geometrias, _validation_boundaries(args), args.campo
    )
    if loaded is None:
        return 1
    cases = loaded.cases
    try:
        measurement = CalibrateParcelInStripUseCase(
            GeoJsonParcelStripCalibrationReader(args.entrada)
        ).execute(codes, cases, MATCH_CRITERION_V1)
    except CandidateEvaluationInputError as error:
        print(f"ERROR en la evaluación: {error}; no se ha escrito el informe.", file=sys.stderr)
        return 1
    for item in measurement.municipalities:
        if item.status == "fallo":
            print(f"FALLO {item.municipality_code}: fichero no válido", file=sys.stderr)
        elif item.status == "sin_fichero":
            print(f"{item.municipality_code}: sin fichero de la señal")
        elif item.calibration is not None:
            c = item.calibration
            print(
                f"{item.municipality_code}: {c.pieces} piezas (indicio={c.indicio}, "
                f"sin_indicio={c.sin_indicio}, no_evaluable={c.no_evaluable}, "
                f"sin_datos={c.sin_datos})\n"
                f"  histograma núcleo: {_histogram_text(c.core_histogram)}\n"
                f"  histograma no camino: {_histogram_text(c.non_road_histogram)}\n"
                f"  histograma camino: {_histogram_text(c.road_histogram)}\n"
                f"  histograma parcela otra: {_histogram_text(c.other_histogram)}\n"
                f"  histograma sin parcela: {_histogram_text(c.unparcelled_histogram)}"
            )
    if measurement.failed:
        print("No se ha escrito el informe.", file=sys.stderr)
        return 1
    try:
        field = _measure_field_precision(args, codes, measurement.measured)
    except CandidateEvaluationInputError as error:
        print(f"ERROR en la evaluación: {error}; no se ha escrito el informe.", file=sys.stderr)
        return 1
    if field is None:
        return 1
    report_data = build_parcel_strip_measurement_report(
        measurement,
        label=loaded.label,
        sha256=loaded.sha256,
        frozen=loaded.frozen,
        run_date=_today(),
        total_cases=len(cases),
        notice=loaded.notice,
        geometry_counts=loaded.geometry_counts,
    )
    not_frozen_parts = _not_frozen_parts(loaded)
    if not_frozen_parts is not None:
        report_data["partes_no_congeladas"] = not_frozen_parts
    report_data["campo"] = build_field_precision_block(field, MATCH_CRITERION_V1)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(
        json.dumps(report_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    result = measurement.evaluation
    print(
        f"Casos: {len(cases)}; evaluables: {len(result.evaluable_case_ids)}\n"
        f"Cobertura: {_percent(report_data['cobertura'])} "
        f"({len(result.flagged_case_ids)}/{len(result.evaluable_case_ids)} casos)\n"
        f"Precisión (cota inferior): {_percent(report_data['precision'])} "
        f"({result.hit_candidates}/{result.evaluable_candidates} candidatos)"
    )
    _print_field_precision(field)
    print(f"-> {args.salida}")
    return 0


FREEZE_VALIDATION_CI_REFUSAL = (
    "congelar-validacion no se ejecuta en CI: lo lanza el fundador en su equipo."
)
_FIELD_FILE_RE = re.compile(r"^[0-9]{5}\.json$")


def _curated_geometry_entries(directory: Path) -> int:
    """Entradas de todos los `<ine>.json` de geometrías curadas (ya validados por
    `cargar_geometrias_curadas`)."""
    if not directory.is_dir():
        return 0
    total = 0
    for path in sorted(directory.iterdir()):
        if path.is_file() and _FIELD_FILE_RE.match(path.name):
            data = json.loads(path.read_text(encoding="utf-8"))
            entries = data.get("geometrias") if isinstance(data, dict) else None
            total += len(entries) if isinstance(entries, list) else 0
    return total


def _freeze_geometries(args: argparse.Namespace, raw_cases: list[dict[str, object]]) -> int | None:
    """Geometrías curadas para `congelar-validacion` (CA8 de #549): todas deben aplicarse. Con
    alguna sin aplicar imprime los recuentos por motivo (sin ids ni coordenadas) y devuelve
    `None`; si no, el número de aplicadas."""
    try:
        curated = cargar_geometrias_curadas(
            args.geometrias, raw_cases, _validation_boundaries(args)
        )
        entries = _curated_geometry_entries(args.geometrias)
    except (ValueError, OSError) as error:
        print(f"ERROR en las geometrías curadas: {error}", file=sys.stderr)
        return None
    unapproved = sum(1 for w in curated.warnings if "sin aprobar" in w)
    stale = sum(1 for w in curated.warnings if "caducada" in w)
    no_boundary = entries - len(curated.lines) - unapproved - stale
    if unapproved or stale or no_boundary:
        print(
            "No se congela: hay geometrías curadas que no se aplican al medir "
            f"(sin aprobar: {unapproved}; caducadas por huella_caso: {stale}; "
            f"sin el límite del IGN en la caché: {no_boundary}).",
            file=sys.stderr,
        )
        return None
    return len(curated.lines)


def _freeze_field_cases(args: argparse.Namespace) -> int | None:
    """Casos de campo para `congelar-validacion` (CA4 de #549): cada fichero debe validar el
    esquema de #547 y ningún caso estar caducado frente a la referencia de #548. Devuelve el
    número de casos o `None` (con los recuentos en stderr, sin ids)."""
    names: list[str] = []
    if args.campo.is_dir():
        names = sorted(p.name for p in args.campo.iterdir() if p.is_file() and p.suffix == ".json")
    wrong_names = [name for name in names if not _FIELD_FILE_RE.match(name)]
    if wrong_names:
        print(
            f"No se congela: {len(wrong_names)} fichero(s) de campo sin nombre <ine>.json.",
            file=sys.stderr,
        )
        return None
    codes = sorted(set(HITO_MUNICIPALITY_CODES) | {name.removesuffix(".json") for name in names})
    measurement = build_field_precision_use_case(
        args.campo, args.publicado, args.referencia_candidatos
    ).execute(codes, [], MATCH_CRITERION_V1)
    failed = sum(1 for item in measurement.municipalities if item.status == "fallo")
    stale = sum(total.stale for _, total in measurement.total)
    if failed or stale:
        # Solo el código del municipio y un motivo genérico: el texto del error podría llevar
        # ids de caso (nota del revisor de #549).
        for item in measurement.municipalities:
            if item.status == "fallo":
                print(
                    f"FALLO {item.municipality_code}: fichero de campo o referencia no válido",
                    file=sys.stderr,
                )
        print(
            "No se congela: hay casos de campo caducados o no válidos "
            f"(ficheros no válidos: {failed}; casos caducados: {stale}). "
            "Regenera con `casos-campo`.",
            file=sys.stderr,
        )
        return None
    return sum(total.cases for _, total in measurement.total)


def _congelar_validacion(args: argparse.Namespace) -> int:
    """`congelar-validacion` (historia #549, ADR 0143): congela la versión siguiente del
    conjunto con sus tres partes. Se niega en CI antes de leer nada; nunca sobrescribe; ante
    cualquier error sale con 1 sin escribir."""
    if any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD):
        print(FREEZE_VALIDATION_CI_REFUSAL, file=sys.stderr)
        return 1
    if not args.motivo.strip():
        print("Hace falta un --motivo no vacío.", file=sys.stderr)
        return 1
    directory: Path = args.casos.parent
    try:
        raw_cases = cargar_casos(args.casos)
        version = len(versiones(directory)) + 1
    except (ErrorCongelacion, OSError) as error:
        print(f"ERROR en el conjunto de validación: {error}", file=sys.stderr)
        return 1
    if version < 2:
        print("No hay validacion-v1: congela antes casos.json (CONGELADO.md).", file=sys.stderr)
        return 1
    target = directory / nombre_fichero(version)
    if target.exists():
        print(f"{target.name} ya existe; no se sobrescribe.", file=sys.stderr)
        return 1
    geometries = _freeze_geometries(args, raw_cases)
    if geometries is None:
        return 1
    field_cases = _freeze_field_cases(args)
    if field_cases is None:
        return 1
    try:
        frozen = congelar(
            args.casos,
            args.fecha or _today(),
            directory,
            version=version,
            motivo=args.motivo,
            partes=OrigenPartes(args.geometrias, args.campo, geometries, field_cases),
        )
    except ErrorCongelacion as error:
        print(f"ERROR al congelar: {error}", file=sys.stderr)
        return 1
    assert frozen.partes is not None
    print(
        f"{frozen.etiqueta} -> {target}\n"
        f"  casos.json: {frozen.sha256[:12]} ({frozen.casos_total} casos, "
        f"{frozen.casos_ambito} en el ámbito)\n"
        f"  geometrias: {frozen.partes.sha256_geometrias[:12]} "
        f"({frozen.partes.geometrias_total} aplicadas)\n"
        f"  campo: {frozen.partes.sha256_campo[:12]} ({frozen.partes.campo_casos} casos)\n"
        f"  conjunto: {frozen.partes.sha256_conjunto[:12]}"
    )
    return 0


def _comprobar_validacion(args: argparse.Namespace) -> int:
    """`comprobar-validacion` (historia #549, CA7): por parte, si su huella coincide con la de
    la versión vigente. Sin red ni caché; solo hashes de ficheros. 0 si todo es igual."""
    try:
        current = versiones(args.casos.parent)
    except (ErrorCongelacion, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if not current:
        print("ERROR: no hay ningún CONGELADO*.md", file=sys.stderr)
        return 1
    vigente = current[-1]
    if not args.casos.is_file():
        print("ERROR: no se encuentra casos.json", file=sys.stderr)
        return 1
    changed = partes_cambiadas(vigente, args.casos, geometrias=args.geometrias, campo=args.campo)
    print(f"Vigente: {vigente.etiqueta} ({nombre_fichero(vigente.version)})")
    for part in PARTES:
        if part != "casos.json" and vigente.partes is None:
            status = f"no congelada en {vigente.etiqueta}"
        else:
            status = "cambió" if part in changed else "igual"
        print(f"  {part}: {status}")
    if changed:
        print(
            f"Cambió {', '.join(changed)} desde {vigente.etiqueta}: hace falta "
            f"{etiqueta_de(vigente.version + 1)} con motivo.",
            file=sys.stderr,
        )
        return 1
    return 0


def build_publish_use_case(
    derived_dir: Path,
    output_dir: Path,
    size_threshold_bytes: int = PUBLISH_SIZE_THRESHOLD_BYTES,
) -> PublishLayersUseCase:
    """Composition root de `publicar-capas` (historias #84 y #224, ADR 0036 y 0067).

    Lee las mismas capas derivadas que `discrepancias` y la de montes de
    `montes-utilidad-publica-municipios`, y escribe en `output_dir` (normalmente
    `site/datos`). Sin red."""
    return PublishLayersUseCase(
        layers=GeoJsonTrailLayerReader(
            {
                "via_pecuaria_oficial": derived_dir / "vias_pecuarias",
                "ign_red_transporte": derived_dir / "camino_actual",
            }
        ),
        sink=GeoJsonPublishedLayerSink(
            output_dir, REPOSITORY_URL, size_threshold_bytes=size_threshold_bytes
        ),
        forests=GeoJsonPublicUtilityForestLayerReader(derived_dir / "montes_utilidad_publica"),
        easements=GeoJsonWatercourseEasementLayerReader(derived_dir / "servidumbre_cauces"),
        named_places=GeoJsonNamedPlaceLayerReader(derived_dir / "nomenclator_ngbe"),
        planning=GeoJsonPlanningZoneReader(derived_dir / "planeamiento"),
    )


_REGENERATE_HINT = (
    "regenera la capa con vias-pecuarias-municipios --sin-red o camino-actual-municipios --sin-red"
)
_FOREST_REGENERATE_HINT = "regenera la capa con montes-utilidad-publica-municipios --sin-red"
_EASEMENT_REGENERATE_HINT = "regenera la capa con servidumbre-cauces-municipios --sin-red"
_NAMED_PLACE_REGENERATE_HINT = "regenera la capa con nomenclator-ngbe-municipios --sin-red"
_PLANNING_REGENERATE_HINT = "regenera la capa con planeamiento-municipios --sin-red"
_AREA_REGENERATE_HINTS: dict[AreaLayerId, str] = {
    "montes_utilidad_publica": _FOREST_REGENERATE_HINT,
    "servidumbre_cauces": _EASEMENT_REGENERATE_HINT,
    "planeamiento": _PLANNING_REGENERATE_HINT,
}


def build_publish_coverage_use_case(
    cache_dir: Path,
    output_dir: Path,
    offline: bool,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> PublishCoverageUseCase:
    """Composition root de `publicar-cobertura` (historia #185, ADR 0051): límites del IGN
    desde la caché cruda (la misma que `vias-pecuarias-municipios`) a `output_dir`."""
    fetcher = CachedRawFetcher(ign_http_get, cache_dir, today, sleep=sleep, offline=offline)
    return PublishCoverageUseCase(
        boundaries=IgnAdministrativeUnitsAdapter(
            AMBITO_HITO_BBOX_ETRS89, fetcher=fetcher, today=today
        ),
        sink=GeoJsonCoverageSink(output_dir),
    )


def _publicar_cobertura(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_publish_coverage_use_case(args.cache, args.salida, args.sin_red)
    try:
        published = use_case.execute(codes)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        NotRedistributableError,
        RawCacheMissError,
        RawCacheCorruptError,
        PublishedLayerError,
        OSError,
    ) as error:
        print(f"ERROR al publicar la cobertura: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"Error de red: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    print(
        f"publicada {args.salida / published.path} {published.size_bytes} bytes "
        f"({len(published.municipality_codes)} municipios: "
        f"{', '.join(published.municipality_codes)})"
    )
    return 0


def build_publish_inventory_status_use_case(
    curated_path: Path, output_dir: Path, today: Callable[[], date] = _today
) -> PublishInventoryStatusUseCase:
    """Composition root de `publicar-inventario` (historia #238, ADR 0144): sin red. La marca
    de los textos se lee del módulo en cada llamada (un test puede retirarla)."""
    return PublishInventoryStatusUseCase(
        source=CuratedInventoryStatusFile(curated_path, today=today),
        sink=InventoryStatusJsonSink(output_dir),
        validation=lambda: inventory_status_module.INVENTORY_TEXT_VALIDATION,
    )


def _publicar_inventario(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_publish_inventory_status_use_case(args.curated, args.salida)
    try:
        published = use_case.execute(codes)
    except InventoryStatusFileError as error:
        print(f"ERROR: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    except (
        inventory_status_module.InvalidInventoryStatusError,
        inventory_status_module.InventoryTextsNotApprovedError,
        PublishedLayerError,
        OSError,
    ) as error:
        print(f"ERROR: {args.curated}: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    print(
        f"publicado {published.path} ({len(published.municipality_codes)} municipios, "
        f"{published.size_bytes} bytes)"
    )
    return 0


def _publicar_solicitud_inventario(args: argparse.Namespace) -> int:
    """`publicar-solicitud-inventario` (historia #249): sin red; solo genera la página con la
    revisión jurídica vigente y la huella del texto actual."""
    use_case = BuildInventoryRequestPageUseCase(
        CuratedLegalReviewFile(args.revision), StaticRequestPage(args.salida)
    )
    try:
        path = use_case.execute()
    except TextModifiedAfterReviewError as error:
        print(f"ERROR: {error}; no se ha generado la página", file=sys.stderr)
        return 1
    except (LegalReviewFileError, InventoryRequestTextInvalidError, OSError) as error:
        print(f"ERROR: {args.revision}: {error}; no se ha generado la página", file=sys.stderr)
        return 1
    if path is None:
        print("sin revisión jurídica vigente: no se genera la página del modelo")
    else:
        print(f"generada {path}")
    return 0


def route_axis_skeleton() -> StripSkeletonPort:
    """Esqueleto del eje de `publicar-vias` (#1148): el Voronoi de `ShapelyStripSkeleton`, el
    mismo que `tramos-indicio`. Tarda minutos con el ámbito entero: los tests lo sustituyen por
    un doble rápido (`tests/conftest.py`)."""
    return ShapelyStripSkeleton()


def publish_livestock_trail_routes(
    cache_dir: Path,
    published_dir: Path,
    output_dir: Path,
    ign_http_get: HttpGet = ign_client.default_http_getter,
    idem_http_get: HttpGet = livestock_client.default_http_getter,
    curated_dir: Path = Path("curated/vias_pecuarias"),
    normative_dir: Path = Path("curated/normativa"),
    stretches_dir: Path | None = None,
    skeleton: StripSkeletonPort | None = None,
) -> int:
    """Composition root de `publicar-vias` (historia #404, ADR 0083). Siempre los 7
    municipios y siempre sin red: la caché cruda se lee con `offline=True`, fijo. Desde #469
    (ADR 0093) inyecta la anchura legal curada de `curated_dir` y desde #522 (ADR 0100) el
    catálogo normativo de `normative_dir` para la divulgación del tipo. Desde #1148 (ADR 0184)
    calcula el eje de cada vía (`ShapelyStripSkeleton`, o `skeleton` en los tests) y publica
    `ejes.json`; los ficheros internos de `tramos-indicio` de `stretches_dir`, si los hay,
    solo se comparan con lo calculado."""
    missing_axes: list[str] = []
    try:
        recorded = _recorded_route_axes(stretches_dir, missing_axes)
    except IndicioStretchFileUnreadableError as error:
        print(
            f"ERROR {error.municipality_code}: el fichero interno de tramos-indicio no se puede "
            "leer; vuelve a ejecutar tramos-indicio; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    try:
        layers = build_municipal_layers(
            cache_dir, offline=True, ign_http_get=ign_http_get, idem_http_get=idem_http_get
        )
    except (RawCacheMissError, RawCacheCorruptError) as error:
        print(
            "ERROR: falta la caché de vías pecuarias o límites: ejecuta "
            f"vias-pecuarias-municipios ({error}); no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
    ) as error:
        print(f"ERROR: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    use_case = PublishLivestockTrailRoutesUseCase(
        published=PublishedTrailGeometrySource(published_dir),
        sink=JsonLivestockTrailRouteSink(output_dir),
        legal_widths=CuratedLegalWidthCatalog(curated_dir),
        legal_statuses=AssociateLegalStatusesUseCase(
            CuratedLegalStatusCatalog(curated_dir, curated_dir.parent / "bocm_historico"),
            CuratedLegalWidthCatalog(curated_dir),
        ),
        normative=CuratedNormativeCatalogFile(normative_dir),
        skeleton=skeleton if skeleton is not None else route_axis_skeleton(),
        axis_sink=JsonLivestockTrailAxisSink(output_dir),
        recorded_axes=recorded,
    )
    try:
        routes, published, axes_file = use_case.execute(layers)
    except RouteTypeTextError as error:
        print(
            f"ERROR: divulgación del tipo: {error.reason}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (RouteLegalWidthError, RouteLegalStatusError) as error:
        where = f"ERROR {error.municipality_code}" if error.municipality_code else "ERROR"
        what = "anchura legal" if isinstance(error, RouteLegalWidthError) else "estado jurídico"
        print(
            f"{where}: {what}: {error.reason}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except RouteConsistencyError as error:
        print(
            f"ERROR {error.municipality_code}: la capa publicada no corresponde a la caché "
            f"({error.reason}); vuelve a publicar con publicar-capas --ambito; "
            "no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except RouteAxisMismatchError as error:
        print(
            f"ERROR {error.municipality_code}: el eje calculado no coincide con el de "
            "tramos-indicio; vuelve a ejecutar tramos-indicio; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (
        RouteBuildError,
        PublishedAxisError,
        PublishedLayerFileError,
        PublishedLayerError,
        NotRedistributableError,
        OSError,
    ) as error:
        print(f"ERROR: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    for line in _route_summary(routes):
        print(line)
    print(_axis_summary(routes, recorded, missing_axes))
    print(_contact_summary(routes))
    print(f"fichero: {output_dir / published.path} ({published.size_bytes} bytes)")
    print(f"fichero: {output_dir / axes_file.path} ({axes_file.size_bytes} bytes)")
    return 0


def _axis_summary(
    routes: RouteSet, recorded: Sequence[RecordedAxes], missing: Sequence[str]
) -> str:
    """Línea del eje publicado (CA1 de #1148): vías con eje, motivos sin eje y comprobación."""
    with_secondary = sum(1 for r in routes.routes if r.secondary_axes)
    with_gaps = sum(1 for a in routes.axes if any(line.gaps_km_m for line in a.lines))
    reasons = Counter(reason for _, reason in routes.axis_failures)
    checked = len({via for item in recorded for via, _ in item.lengths})
    return (
        f"eje publicado: {len(routes.axes)} de {len(routes.routes)} vías "
        f"({with_secondary} con ejes secundarios, {with_gaps} con huecos); sin eje: "
        + ", ".join(f"{reason}={reasons.get(reason, 0)}" for reason in NO_PUBLISHED_AXIS_REASONS)
        + f"; comprobadas con tramos-indicio: {checked} "
        f"(municipios sin fichero: {', '.join(missing) or 'ninguno'})"
    )


def _contact_summary(routes: RouteSet) -> str:
    """Línea de los contactos entre vías (historia #1151, ADR 0185)."""
    summary = routes.contact_summary
    pairs = 0 if summary is None else summary.pairs_in_contact
    discarded = 0 if summary is None else summary.discarded_points
    return (
        f"contactos entre vías: {len(routes.contacts)} ({pairs} parejas; "
        f"puntos descartados: {discarded})"
    )


def _recorded_route_axes(stretches_dir: Path | None, missing: list[str]) -> list[RecordedAxes]:
    """Lo que dicen de cada vía los ficheros internos de `tramos-indicio` de los 7 municipios
    (#865, #906), solo para compararlo con el eje calculado (#1148). Un municipio sin fichero
    va a `missing` y el resumen lo dice: no es un error, para no exigir `tramos-indicio` a
    quien solo publica."""
    if stretches_dir is None:
        return []
    reader = JsonRouteAxisLengthReader(stretches_dir)
    found: list[RecordedAxes] = []
    for code in AMBITO_HITO_INE:
        lengths = reader.axis_lengths(code)
        if lengths is None:
            missing.append(code)
            continue
        secondary = reader.secondary_axes(code) or {}
        found.append(
            RecordedAxes(
                municipality_code=code,
                lengths=tuple(sorted(lengths.items())),
                secondary=tuple(sorted(secondary.items())),
            )
        )
    return found


def _route_summary(routes: RouteSet) -> list[str]:
    pieces = [piece for route in routes.routes for piece in route.pieces]
    crossing = [r for r in routes.routes if len({p.municipality_code for p in r.pieces}) > 1]
    spanning = [r for r in routes.routes if len(r.municipalities) > 1]
    lines = [
        f"vías: {len(routes.routes)} (trozos: {len(pieces)}, "
        f"astillas: {sum(1 for p in pieces if p.sliver)})",
        f"con trozos en varios municipios: {len(crossing)}",
        f"recorren varios municipios: {len(spanning)}",
        f"solo astillas: {sum(1 for r in routes.routes if not r.municipalities)}",
        _legal_width_summary(routes),
        _type_text_summary(routes),
        "órdenes citadas: " + (", ".join(_cited_orders(routes)) or "ninguna"),
        _route_legal_status_summary(routes),
    ]
    lines.extend(
        f"{r.route_id} «{r.name}»: {', '.join(r.municipalities)}"
        for r in sorted(spanning, key=lambda r: r.route_id)
    )
    lines.extend(
        f"mismo nombre, código distinto: «{g.normalized_name}» {', '.join(g.trail_codes)} "
        f"({', '.join(g.municipalities)})"
        for g in routes.same_name_groups
    )
    return lines


def _legal_width_summary(routes: RouteSet) -> str:
    counts = Counter(r.legal_width.outcome for r in routes.routes if r.legal_width is not None)
    return "anchura legal: " + " ".join(
        f"{outcome}={counts[outcome]}" for outcome in PUBLISHED_WIDTH_OUTCOMES
    )


def _route_legal_status_summary(routes: RouteSet) -> str:
    counts = Counter(item.state for r in routes.routes for item in (r.legal_status or ()))
    with_file = ", ".join(routes.municipalities_with_legal_status) or "ninguno"
    return (
        "estado jurídico: "
        + " ".join(f"{state}={counts[state]}" for state in TRAIL_LEGAL_STATES)
        + f" (municipios con fichero: {with_file})"
    )


def _type_text_summary(routes: RouteSet) -> str:
    counts = Counter(r.type_text.text_class for r in routes.routes if r.type_text is not None)
    return "divulgación del tipo: " + " ".join(
        f"{text_class}={counts[text_class]}" for text_class in TYPE_TEXT_CLASSES
    )


def _cited_orders(routes: RouteSet) -> list[str]:
    return sorted(
        {
            value.order.identifier
            for route in routes.routes
            if route.legal_width is not None
            for value in route.legal_width.values
        }
    )


def _publicar_vias(args: argparse.Namespace) -> int:
    return publish_livestock_trail_routes(
        args.cache,
        args.publicado,
        args.salida,
        curated_dir=args.curated_vias,
        normative_dir=args.curated_normativa,
        stretches_dir=args.tramos_indicio,
    )


def _publicar_capas(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    layer_ids: list[PublishableLayerId] = []
    for layer_id in args.capa or DEFAULT_LAYERS:
        if layer_id not in layer_ids:
            layer_ids.append(layer_id)
    use_case = build_publish_use_case(
        args.entrada, args.salida, size_threshold_bytes=PUBLISH_SIZE_THRESHOLD_BYTES
    )
    try:
        result = use_case.execute(codes, layer_ids)
    except NamedPlaceTextsNotApprovedError as error:
        print(
            f"ERROR capa nomenclator_ngbe: {error}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except NamedPlaceLayerFormatError as error:
        print(
            f"ERROR fichero corrupto {error.path} (capa nomenclator_ngbe): "
            f"{error.detail}; {_NAMED_PLACE_REGENERATE_HINT}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except TrailLayerFormatError as error:
        print(
            f"ERROR fichero corrupto {error.path} (fuente {error.source}): {error.detail}; "
            "no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except PublicUtilityForestLayerFormatError as error:
        print(
            f"ERROR fichero corrupto {error.path} (capa montes_utilidad_publica): "
            f"{error.detail}; {_FOREST_REGENERATE_HINT}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except WatercourseEasementLayerFormatError as error:
        print(
            f"ERROR fichero corrupto {error.path} (capa servidumbre_cauces): "
            f"{error.detail}; {_EASEMENT_REGENERATE_HINT}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except PlanningLayerFormatError as error:
        print(
            f"ERROR fichero corrupto {error.path} (capa planeamiento): "
            f"{error.detail}; {_PLANNING_REGENERATE_HINT}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (PublishedLayerError, OSError) as error:
        print(f"ERROR al publicar: {error}; no se ha publicado nada", file=sys.stderr)
        return 1
    for failure in result.failures:
        hint = ""
        if is_area_layer(failure.layer_id):
            # Superficies (#224 y #251): la pista de su capa sale con «sin capa» y
            # «no redistribuible».
            hint = f"; {_AREA_REGENERATE_HINTS[failure.layer_id]}"
        elif is_point_layer(failure.layer_id):
            hint = f"; {_NAMED_PLACE_REGENERATE_HINT}"
        elif failure.reason.startswith("no redistribuible"):
            hint = f"; {_REGENERATE_HINT}"
        print(
            f"ERROR {failure.layer_id} {failure.municipality_code}: {failure.reason}{hint}",
            file=sys.stderr,
        )
    if result.failures:
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    for layer_id, code in result.empty:
        print(f"capa vacía, no se publica: {layer_id} {code}")
    for published in result.published:
        print(f"publicada {args.salida / published.path} {published.size_bytes} bytes")
        if published.simplification is not None:
            print(
                f"  simplificada con tolerancia {published.simplification.tolerance_m} m "
                f"(antes {published.simplification.bytes_before} bytes)"
            )
        if published.repaired_ids:
            print(f"  reparados tras redondear: {', '.join(published.repaired_ids)}")
        if published.over_threshold:
            print("  AVISO: sigue por encima del umbral")
    return 0


def build_publish_discrepancies_use_case(
    input_dir: Path,
    internal_dir: Path,
    comparison_dir: Path,
    output_dir: Path,
    derived_dir: Path,
    historic: HistoricCoverageSource,
    curated_trails_dir: Path,
    appears_min_fraction: float = APPEARS_MIN_FRACTION,
    size_threshold_bytes: int = PUBLISH_SIZE_THRESHOLD_BYTES,
    stretches_dir: Path = Path("data/derived/tramos_indicio/interno"),
    built_zone_dir: Path = Path("data/derived/zona_edificada/interno"),
    planning_stretches_dir: Path = Path("data/derived/planeamiento_trozos/interno"),
    road_crossings_dir: Path = Path("data/derived/red_ign_trozos/interno"),
    indicio_reviews_dir: Path = Path("curated/indicios"),
    roster_path: Path = Path("curated/candidatos/revisoras.json"),
    field_dir: Path = Path("curated/campo"),
    crossings_dir: Path | None = None,
    withdrawn_dir: Path | None = None,
    revisables_dir: Path | None = None,
    series_dir: Path = Path("data/derived/comparacion_serie_indicios"),
    series: ComparisonSeriesSource | None = None,
) -> PublishDiscrepanciesUseCase:
    """Composition root de `publicar-discrepancias` (historias #94, #316 y #399, ADR 0044,
    0057 y 0088).

    Lee el fichero publicable de `discrepancias` en `input_dir`, el interno casado en
    `internal_dir`, el manifiesto de `imagenes-comparacion-indicios` en `comparison_dir`,
    las capas derivadas de `derived_dir` (también las piezas de vías pecuarias de
    `vias_pecuarias/`), la cobertura histórica de `historic` y el estado jurídico curado de
    `curated_trails_dir` (`<ine>/estado_juridico.json` y `anchuras.json`), y escribe en
    `output_dir` (normalmente `site/datos`). Sin red ni LLM. Un solo lector del manifiesto
    para la tabla y para las imágenes «antes y ahora» de cada indicio (#456, ADR 0092). Los
    tramos de cada indicio salen del fichero INTERNO de `tramos-indicio` en `stretches_dir`
    (#459, ADR 0097). La cita del callejero oficial (#625, ADR 0117) lee la capa interna de
    `derived_dir / "callejero_caminos"` (#624). El contexto de planeamiento (#403, ADR 0124)
    lee la capa derivada de `derived_dir / "planeamiento"` (#398) con el lector de #401, solo
    con la marca vigente de sus textos (leída en cada llamada: los tests la cambian). La
    retirada de trozos (#416, ADR 0128) lee los ficheros INTERNOS de `zona-edificada` en
    `built_zone_dir` y de `planeamiento-trozos` en `planning_stretches_dir`, y el sha256 de la
    capa derivada de `derived_dir / "planeamiento"`. Desde #844 (ADR 0150) también el fichero
    interno de `red-ign-trozos` en `road_crossings_dir` y el sha256 de la capa de
    `derived_dir / "camino_asfaltado"`. La marca de revisión y de campo (#735,
    ADR 0129) lee `curated/indicios/` (`indicio_reviews_dir`, con el régimen de
    `roster_path`) y `curated/campo/` (`field_dir`); la marca de sus textos se lee del módulo
    en cada llamada. Con `crossings_dir`, deja los cruces con suelo de infraestructuras (#706) en
    `<ine>.json` de ese directorio, INTERNO (#745, ADR 0131); sin él, no los guarda. Con
    `withdrawn_dir`, deja igual los trozos retirados por #416 (`trozos_retirados@1`, #772, ADR
    0136) con los que `publicar-franja` recorta; sin él, no los guarda. Con `revisables_dir`,
    deja la colección revisable interna de cada municipio, lo que se publicaría sin aplicar
    decisiones (#870, ADR 0153); sin él, no la guarda. El recorrido de cada indicio (#880, ADR
    0155) lee el manifiesto v3 de `imagenes-serie-indicios` en `series_dir`; sin él, el
    municipio no se publica."""
    comparisons = JsonComparisonManifestReader(comparison_dir)
    return PublishDiscrepanciesUseCase(
        reports=GeoJsonDiscrepancyReportReader(input_dir),
        sink=GeoJsonPublishedDiscrepancySink(
            output_dir, REPOSITORY_URL, size_threshold_bytes=size_threshold_bytes
        ),
        internal_reports=GeoJsonDiscrepancyReportReader(internal_dir),
        convergence=BuildConvergenceTablesUseCase(
            layers=_trail_layer_reader(derived_dir),
            historic=historic,
            comparisons=comparisons,
            appears_min_fraction=appears_min_fraction,
            # Un indicio demasiado largo sale sin filas de ortofoto (ADR 0057 §4).
            without_images_if_too_long=True,
        ),
        legal_statuses=BuildIndicioLegalStatusesUseCase(
            GeoJsonLivestockTrailPiecesReader(derived_dir / "vias_pecuarias"),
            AssociateLegalStatusesUseCase(
                CuratedLegalStatusCatalog(
                    curated_trails_dir, curated_trails_dir.parent / "bocm_historico"
                ),
                CuratedLegalWidthCatalog(curated_trails_dir),
            ),
        ),
        comparisons=comparisons,
        series=series if series is not None else JsonComparisonSeriesReader(series_dir),
        stretches=JsonIndicioStretchReader(stretches_dir),
        street_citations=BuildStreetCitationsUseCase(
            GeoJsonStreetRoadLayerReader(derived_dir / "callejero_caminos"),
            ShapelyLineProximityCover(),
        ),
        planning_contexts=BuildIndicioPlanningContextsUseCase(
            layers=GeoJsonPlanningZoneReader(derived_dir / "planeamiento"),
            cover=ShapelyLineAreaLength(),
            validation=planning_context_module.PLANNING_CONTEXT_TEXT_VALIDATION,
        ),
        withdrawals=DecidePieceWithdrawalsUseCase(
            JsonBuiltZoneReader(built_zone_dir),
            JsonPlanningStretchReader(planning_stretches_dir),
            FilePlanningLayerDigest(derived_dir / "planeamiento"),
            JsonRoadCrossingReader(road_crossings_dir),
            GeoJsonPavedRoadReader(derived_dir / "camino_asfaltado"),
        ),
        reviews=CuratedIndicioReviewFiles(indicio_reviews_dir, roster_path),
        field_checks=CuratedFieldCheckFiles(field_dir),
        crossings=(
            JsonInfrastructureCrossingSink(crossings_dir) if crossings_dir is not None else None
        ),
        withdrawn=JsonWithdrawnPiecesSink(withdrawn_dir) if withdrawn_dir is not None else None,
        revisables=(
            GeoJsonRevisableIndicioWriter(revisables_dir) if revisables_dir is not None else None
        ),
    )


DEFAULT_WITHDRAWN_DIR = Path("data/derived/retirada/interno")
"""Destino por defecto de `publicar-discrepancias --retirados` y origen de `publicar-franja
--retirados` (#772). Constante de módulo: los tests la apuntan a un directorio temporal."""
DEFAULT_STRIP_PUBLISHED_DIR = Path("site/datos")
"""Capas publicadas que lee `paquete-franjas` (#784) para casar la huella de los trozos."""
DEFAULT_CROSSINGS_DIR = Path("data/derived/cruces_infraestructura/interno")
DEFAULT_REVISABLES_DIR = Path("data/derived/discrepancias/revisables")
"""Colección revisable interna de los indicios (#870, ADR 0153): destino de `publicar-discrepancias
--revisables` y origen de los comandos que revisan, importan o empaquetan indicios. Constante de
módulo: los tests la apuntan a un directorio temporal."""
DEFAULT_BACKOFFICE_CROSSINGS_DIR = Path("data/derived/backoffice/cruces_infraestructura")
DEFAULT_BACKOFFICE_STRIP_PACKAGES_DIR = Path("data/derived/backoffice/paquetes_franjas")
DEFAULT_REVIEW_OUTPUT_DIR = Path("data/derived/revision")
"""Salida por defecto de `revision-tanda` (#988, ADR 0168)."""
DEFAULT_REVIEW_PACKAGES_DIR = DEFAULT_REVIEW_OUTPUT_DIR / "paquetes_indicios"
"""Paquetes de indicios de `revision-tanda`: lo que lee `armar-backoffice --tanda`."""
DEFAULT_BACKOFFICE_REVIEW_PACKAGES_DIR = Path("data/derived/backoffice/paquetes_indicios_revision")
"""Donde `datos-privados sincronizar` deja los paquetes en revisión para `preparar-despliegue`."""
"""Destino por defecto de `publicar-discrepancias --cruces` (#745). Constante de módulo: los
tests la apuntan a un directorio temporal para no escribir en `data/`."""

REVISABLES_UNDER_SITE = (
    "ERROR --revisables: la colección revisable es interna; nunca bajo site/. "
    "No se ha escrito nada."
)

_INDICIO_KINDS: tuple[DiscrepancyKind, ...] = ("AUSENTE_EN_FUENTE", "DESPLAZAMIENTO", "SOLAPE")


def _format_omitted(omitted: OmittedByLicense) -> str:
    return (
        f"omitidos por licencia {omitted.total} "
        f"(lado A: {omitted.subject}, contraparte: {omitted.counterpart})"
    )


def union_summary_line(code: str, union: UnionNotes) -> str:
    """Resumen de la unión por fuente de contraste (#759); con candidatos casi iguales (#804, ADR
    0140), también los unidos y no unidos por casi igualdad."""
    if union.near_candidates:
        return (
            f"{code}: tramos unidos: {union.merged} (casi iguales {union.merged_near}, "
            f"absorbidos {union.absorbed}, no unidos {union.not_merged}, "
            f"casi iguales no unidos {union.near_not_merged})"
        )
    return (
        f"{code}: tramos unidos: {union.merged} "
        f"(absorbidos {union.absorbed}, no unidos {union.not_merged})"
    )


def union_warning_line(warning: str) -> str:
    """Aviso de la unión por fuente de contraste sin la marca de sus textos (#759, CA10), con la
    huella que el fundador tiene que aprobar."""
    return f"AVISO {warning} (huella {compute_union_text_hash()})"


def _publicar_discrepancias(args: argparse.Namespace) -> int:
    try:
        threshold = check_appears_min_fraction(args.umbral_aparece)
    except ValueError:
        print("ERROR --umbral-aparece: debe estar en (0, 1]", file=sys.stderr)
        return 1
    if is_under_site(args.revisables):
        print(REVISABLES_UNDER_SITE, file=sys.stderr)
        return 1
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    historic = build_historic_coverage_source(args.curated_historico, args.cache_historico)
    use_case = build_publish_discrepancies_use_case(
        args.entrada,
        args.interno,
        args.comparacion,
        args.salida,
        args.capas,
        historic,
        args.curated_vias,
        appears_min_fraction=threshold,
        stretches_dir=args.tramos,
        built_zone_dir=args.zona_edificada,
        planning_stretches_dir=args.planeamiento_trozos,
        road_crossings_dir=args.red_ign_trozos,
        indicio_reviews_dir=args.revisiones_indicios,
        roster_path=args.revisoras,
        field_dir=args.campo,
        crossings_dir=args.cruces if args.cruces is not None else DEFAULT_CROSSINGS_DIR,
        withdrawn_dir=args.retirados if args.retirados is not None else DEFAULT_WITHDRAWN_DIR,
        revisables_dir=args.revisables,
        series_dir=args.serie,
    )
    try:
        result = use_case.execute(codes)
    except DiscrepancyFileFormatError as error:
        print(f"ERROR fichero corrupto {error.path}: {error.detail}", file=sys.stderr)
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    except PlanningLayerFormatError as error:
        print(
            f"ERROR fichero corrupto {error.path} (capa planeamiento): {error.detail}; "
            f"{_PLANNING_CONTEXT_REGENERATE_HINT}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (PublishedLayerError, OSError) as error:
        print(f"ERROR al publicar: {error}", file=sys.stderr)
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    finally:
        # Unidades históricas con veredicto negativo: trabajo en curso, no un fallo (#315).
        for unit_id, reasons in historic.skipped_units():
            print(f"unidad histórica omitida {unit_id}: {'; '.join(reasons)}")
    for failure in result.failures:
        print(f"ERROR {failure.municipality_code}: {failure.reason}", file=sys.stderr)
    if result.failures:
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    omitted = dict(result.omitted)
    for code in result.empty:
        print(f"sin indicios publicables, no se publica: {code}; {_format_omitted(omitted[code])}")
        previous = args.salida / "discrepancias" / f"{code}.geojson"
        if previous.is_file():
            print(
                f"  AVISO: sigue publicado el fichero anterior {previous}; "
                "bórralo a mano si procede"
            )
    kinds = dict(result.kinds)
    images = {code: (with_, without) for code, with_, without in result.image_counts}
    stretch_counts = {entry[0]: entry[1:] for entry in result.stretch_counts}
    street_counts = {
        code: (with_, without) for code, with_, without in result.street_citation_counts
    }
    planning_counts = dict(result.planning_counts)
    withdrawal_counts = dict(result.withdrawal_counts)
    review_counts = dict(result.review_counts)
    crossing_counts = {
        code: (applied, unmapped) for code, applied, unmapped in result.crossing_counts
    }
    context_counts = dict(result.withdrawn_context_counts)
    union_counts = dict(result.union_counts)
    if result.union_warning is not None:
        print(union_warning_line(result.union_warning), file=sys.stderr)
    for published in result.published:
        by_kind = Counter(kinds[published.municipality_code])
        total = sum(by_kind.values())
        summary = ", ".join(f"{kind}={by_kind[kind]}" for kind in _INDICIO_KINDS)
        with_images, without_images = images.get(published.municipality_code, (0, 0))
        print(
            f"publicado {args.salida / published.path} {published.size_bytes} bytes: "
            f"{total} indicios ({summary}); "
            f"{_format_omitted(omitted[published.municipality_code])}, "
            f"{with_images} con imágenes, {without_images} sin imágenes "
            "(tramo demasiado largo o sin ventana sobre el tramo)"
        )
        counts = stretch_counts.get(published.municipality_code)
        if counts is not None:
            indicios, stretches, too_short, without, outside, not_significant = counts
            motivos = ", ".join(f"{motivo}={n}" for motivo, n in without)
            print(
                f"{published.municipality_code}: {indicios} indicios en {stretches} tramos "
                f"({too_short} muy cortos); {sum(n for _, n in without)} sin tramos"
                + (f" ({motivos})" if motivos else "")
                + f"; {outside} fuera del municipio"
                + f"; {not_significant} sin tramos significativos"
            )
        street = street_counts.get(published.municipality_code)
        if street is not None:
            print(
                f"{published.municipality_code}: callejero: {street[0]} tramos con cita, "
                f"{street[1]} sin cita"
            )
        planning = planning_counts.get(published.municipality_code)
        if planning is not None:
            print(f"{published.municipality_code}: planeamiento: {_planning_summary(planning)}")
        withdrawal = withdrawal_counts.get(published.municipality_code)
        if withdrawal is not None:
            line, warning = _withdrawal_summary(published.municipality_code, withdrawal)
            print(line)
            if warning is not None:
                print(warning, file=sys.stderr)
        context = context_counts.get(published.municipality_code)
        if context is not None:
            print(_withdrawn_context_summary(published.municipality_code, context))
        union = union_counts.get(published.municipality_code)
        if union is not None:
            print(union_summary_line(published.municipality_code, union))
        review = review_counts.get(published.municipality_code)
        if review is not None:
            for line in _review_summary(published.municipality_code, review):
                print(line)
        crossing = crossing_counts.get(published.municipality_code)
        if crossing is not None and result.crossings_failure is None:
            print(
                f"{published.municipality_code}: cruces con infraestructura: {crossing[0]} "
                f"en el fichero interno, {crossing[1]} sin proyección"
            )
    withdrawn_pieces = dict(result.withdrawn_piece_counts)
    for code, count in sorted(withdrawn_pieces.items()):
        if result.withdrawn_pieces_failure is None:
            print(f"{code}: trozos retirados en el fichero interno: {count}")
    if result.withdrawn_pieces_failure is not None:
        print(f"ERROR {result.withdrawn_pieces_failure}", file=sys.stderr)
    if result.crossings_failure is not None:
        print(f"ERROR {result.crossings_failure}", file=sys.stderr)
    if result.revisables_failure is not None:
        print(f"ERROR {result.revisables_failure}", file=sys.stderr)
    if (
        result.crossings_failure is not None
        or result.withdrawn_pieces_failure is not None
        or result.revisables_failure is not None
    ):
        return 1
    return 0


def _withdrawn_context_summary(code: str, notes: WithdrawnContextNotes) -> str:
    """Línea del contexto retirado de la ficha de la vía (#730); sin ids de vía."""
    if notes.validation is None:
        return (
            f"{code}: contexto retirado: {notes.routes} vías con trozos retirados o recortados "
            "por infraestructura; textos sin la marca del fundador "
            f"(huella {compute_withdrawn_context_text_hash()}); no se publica"
        )
    return f"{code}: contexto retirado: {notes.routes} vías con texto en la ficha"


def _review_summary(code: str, notes: IndicioReviewNotes) -> list[str]:
    """Líneas de la revisión y del campo de un municipio (#735, CA7); sin ids."""
    lines = [
        f"{code}: revisión: revisados={notes.reviewed} "
        f"retirados_por_revision={notes.withdrawn} marcas_campo={notes.field_marks}"
    ]
    if notes.stale_reviews or notes.orphan_reviews or notes.stale_checks or notes.orphan_checks:
        lines.append(
            f"{code}: revisión no vigente: caducadas={notes.stale_reviews} "
            f"huérfanas={notes.orphan_reviews}; campo no vigente: "
            f"caducadas={notes.stale_checks} huérfanas={notes.orphan_checks}; "
            "ejecuta revision-indicios y revision-campo"
        )
    if notes.informative > 0:  # #825, ADR 0145
        lines.append(f"{code}: {notes.informative} tramos informativos")
    return lines


def _withdrawal_summary(code: str, notes: WithdrawalNotes) -> tuple[str, str | None]:
    """Línea de resumen de la retirada de trozos de un municipio y su aviso (#416, CA3, CA4);
    sin ids."""
    reasons = dict(notes.pieces_by_reason)
    missing = dict(notes.pieces_missing)
    line = (
        f"{code}: retirada: {notes.indicios_withdrawn} indicios enteros, "
        f"{notes.indicios_cut} recortados, {notes.stretches_cut} tramos recortados, "
        f"{notes.stretches_withdrawn} tramos retirados, {notes.slivers_withdrawn} residuos, "
        f"{notes.parts_insignificant} partes de menos de 10 m; "
        "trozos: "
        + ", ".join(f"{reason} {reasons[reason]}" for reason in WITHDRAWAL_REASONS)
        + f"; sin datos: zona edificada {missing['zona_edificada']}, "
        f"planeamiento {missing['planeamiento']}; infraestructura: "
        f"{notes.infrastructure_crossings} cruces, {notes.infrastructure_metres} m, "
        f"{notes.infrastructure_unmapped} sin proyección; red IGN: "
        f"{notes.road_crossings} cruces, {notes.road_metres} m, {notes.road_partial} parciales, "
        f"{notes.road_unmapped} sin km"
    )
    if not missing["zona_edificada"] and not missing["planeamiento"]:
        return line, None
    return line, (
        f"AVISO {code}: {missing['zona_edificada'] + missing['planeamiento']} señales de trozo "
        "sin datos; esa señal no retira el trozo"
    )


_PLANNING_CONTEXT_REGENERATE_HINT = "regenera la capa con planeamiento-municipios --sin-red"


def _planning_summary(notes: PlanningContextNotes) -> str:
    """Línea de resumen del contexto de planeamiento de un municipio (#403, CA4 y CA6)."""
    if notes.status == "sin_marca":
        return (
            "textos sin la marca del fundador "
            f"(huella {compute_planning_context_text_hash()}); no se publica la línea"
        )
    if notes.status == "sin_capa":
        return "sin capa; ejecuta planeamiento-municipios"
    if notes.status == "no_redistribuible":
        return "no redistribuible; no se publica la línea"
    return (
        f"{notes.with_block} tramos con línea, {notes.below_threshold} por debajo de "
        f"{notes.min_metres:g} m, {notes.without_livestock_trail} sin vía pecuaria"
    )


def _offline_http_get(url: str, headers: Mapping[str, str]) -> bytes:
    raise RuntimeError("publicar no usa red")


def build_historic_coverage_source(
    curated: Path,
    cache: Path,
    today: Callable[[], date] = _today,
    empty_coverage_clock: Callable[[], date] | None = None,
) -> CuratedHistoricCoverageSource:
    """Cobertura histórica de la tabla de convergencia desde `curated/historico/` y la caché
    de imágenes de trabajo, sin red ni PostGIS (historia #313, ADR 0057 §7). La comparten
    `publicar-candidatos` (#315) y `publicar-discrepancias` (#316)."""
    files = CuratedHistoricFiles(curated)
    return CuratedHistoricCoverageSource(
        files,
        files,
        IgnHistoricImageAdapter(cache, http_get=_offline_http_get, clock=today, offline=True),
        empty_coverage_clock or today,
    )


def build_publish_candidates_use_case(
    measurement_path: Path,
    candidates_dir: Path,
    curated_dir: Path,
    comparison_dir: Path,
    series_dir: Path,
    output_dir: Path,
    derived_dir: Path,
    historic: HistoricCoverageSource,
    appears_min_fraction: float = APPEARS_MIN_FRACTION,
    size_threshold_bytes: int = PUBLISH_SIZE_THRESHOLD_BYTES,
    series: ComparisonSeriesSource | None = None,
) -> PublishCandidatesUseCase:
    """Composition root de `publicar-candidatos` (historias #170, #172, #315 y #879, ADR 0048,
    0049, 0057 y 0155). Solo ficheros: nada con red, base de datos ni LLM. La tabla de
    convergencia lee las capas derivadas de `derived_dir` y la cobertura de `historic`."""
    comparisons = JsonComparisonManifestReader(comparison_dir)
    return PublishCandidatesUseCase(
        measurement=JsonMeasurementReportReader(measurement_path),
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        reviews=CuratedCandidateReviewFiles(curated_dir),
        comparisons=comparisons,
        series=series if series is not None else JsonComparisonSeriesReader(series_dir),
        sink=GeoJsonPublishedCandidateSink(
            output_dir, REPOSITORY_URL, size_threshold_bytes=size_threshold_bytes
        ),
        convergence=BuildConvergenceTablesUseCase(
            layers=_trail_layer_reader(derived_dir),
            historic=historic,
            comparisons=comparisons,
            appears_min_fraction=appears_min_fraction,
        ),
        observations=CuratedYearObservationFiles(curated_dir),
        # Solo para validar los traslados de #847: `curated/campo` junto a `curated/candidatos`.
        field_checks=CuratedFieldCheckFiles(curated_dir.parent / "campo"),
    )


def _publicar_candidatos(args: argparse.Namespace) -> int:
    try:
        threshold = check_appears_min_fraction(args.umbral_aparece)
    except ValueError:
        print("ERROR --umbral-aparece: debe estar en (0, 1]", file=sys.stderr)
        return 1
    codes: list[str] = []
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible).", file=sys.stderr)
        return 1
    nothing_written = f"No se ha escrito nada en {args.salida}."
    historic = build_historic_coverage_source(args.curated_historico, args.cache_historico)
    use_case = build_publish_candidates_use_case(
        args.medicion,
        args.entrada,
        args.curated,
        args.comparacion,
        args.serie,
        args.salida,
        args.capas,
        historic,
        appears_min_fraction=threshold,
    )
    try:
        result = use_case.execute(codes)
    except (PublishedLayerError, OSError) as error:
        print(f"ERROR al publicar: {error}", file=sys.stderr)
        print(nothing_written, file=sys.stderr)
        return 1
    finally:
        # Unidades históricas con veredicto negativo: trabajo en curso, no un fallo (CA14).
        for unit_id, reasons in historic.skipped_units():
            print(f"unidad histórica omitida {unit_id}: {'; '.join(reasons)}")
    if result.measurement_error is not None:
        print(f"ERROR informe de medición: {result.measurement_error}", file=sys.stderr)
        print(nothing_written, file=sys.stderr)
        return 1
    for failure in result.failures:
        code = failure.municipality_code
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        print(f"ERROR {shown}: {failure.reason}", file=sys.stderr)
    if result.failures:
        print(nothing_written, file=sys.stderr)
        return 1
    reviews = {r.municipality_code: r for r in result.review_counts}
    intervals = dict(result.with_interval)
    for published in result.published:
        review = reviews[published.municipality_code]
        approved = review.simple + review.double + review.tiebreak
        print(
            f"publicado {args.salida / published.path} {published.size_bytes} bytes: "
            f"{approved} tramos aprobados (revisión simple: {review.simple}, "
            f"doble revisión: {review.double}, con desempate: {review.tiebreak}; "
            f"sin publicar: {review.proposed} propuestos, "
            f"{review.pending_second} pendientes de segunda revisión, "
            f"{review.disputed} en disputa, {review.rejected} rechazados), "
            f"{intervals.get(published.municipality_code, 0)} con intervalo de desaparición"
        )
    for code, by_reason in result.listed_orphans:
        shown_reasons = ", ".join(f"{reason} {n}" for reason, n in by_reason)
        print(
            f"{code}: revisiones huérfanas listadas en sin_traslado, sin publicar ({shown_reasons})"
        )
    if result.measurement_texts:
        print("medición: " + " ".join(result.measurement_texts[:3]))
    return 0


def build_evidence_packages_use_case(
    candidates_dir: Path,
    discrepancies_dir: Path,
    derived_dir: Path,
    comparison_dir: Path,
    measurement_path: Path,
    priority_dir: Path,
    curated_dir: Path,
    curated_widths_dir: Path,
    historic: HistoricCoverageSource,
    published_dir: Path,
    output_dir: Path,
    parcel_strip_dir: Path,
    occupation_dir: Path,
) -> BuildEvidencePackagesUseCase:
    """Composition root de `paquete-evidencia` (historia #393, ADR 0080). Solo ficheros: sin
    red, base de datos ni LLM. De `curated_dir` solo se leen las observaciones por vuelo; nunca
    las revisiones (revisión ciega, CA7). `published_dir` (`site/datos`) solo se lee."""
    comparisons = JsonComparisonManifestReader(comparison_dir)
    layers = _trail_layer_reader(derived_dir)
    return BuildEvidencePackagesUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        discrepancies=GeoJsonDiscrepancyReportReader(discrepancies_dir),
        layers=layers,
        line_clipping=ShapelyLineClipper(),
        # Un recorte con huecos se parte en piezas sin anillos interiores (#997, #1106).
        polygon_clipping=ShapelyHolePartitioningClipper(),
        comparisons=comparisons,
        measurement=JsonMeasurementReportReader(measurement_path),
        priorities=JsonNetworkPriorityReader(priority_dir),
        observations=CuratedYearObservationFiles(curated_dir),
        convergence=BuildConvergenceTablesUseCase(
            layers=layers,
            historic=historic,
            comparisons=comparisons,
            without_images_if_too_long=True,
        ),
        connections=ComputeInventoryConnectionsUseCase(PublishedTrailGeometrySource(published_dir)),
        legal_widths=AssociateLegalWidthsUseCase(CuratedLegalWidthCatalog(curated_widths_dir)),
        strip_sources=ReadStripParcelSourcesUseCase(
            GeoJsonLivestockTrailPiecesReader(derived_dir / "vias_pecuarias"),
            GeoJsonParcelStripReader(parcel_strip_dir),
            GeoJsonStripOccupationReader(occupation_dir),
        ),
        sink=JsonEvidencePackageSink(output_dir),
    )


def _evidence_livestock_layers(cache_dir: Path) -> tuple[MunicipalLivestockTrailLayer, ...] | None:
    """Las capas de #36 desde la caché, sin red, para la anchura legal; si falta la caché o un
    límite, None (la anchura sale «sin datos»): no es un fallo."""
    try:
        return build_municipal_layers(cache_dir, True)
    except (
        MunicipalBoundaryNotFoundError,
        MunicipalBoundaryUnusableError,
        IncompleteWfsResponseError,
        ClippedGeometryHasHolesError,
        RawCacheMissError,
        RawCacheCorruptError,
    ):
        return None


def _paquete_evidencia(args: argparse.Namespace) -> int:
    """Historia #393 (ADR 0080): un paquete de evidencia por candidato e índice de la cola, en
    `--salida/<ine>/`. Interno: nunca bajo `site/`. Sin red ni LLM."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    if is_under_site(args.salida):
        print("ERROR --salida: los paquetes son internos; nunca bajo site/", file=sys.stderr)
        return 1
    historic = build_historic_coverage_source(args.curated_historico, args.cache_historico)
    use_case = build_evidence_packages_use_case(
        args.entrada,
        args.discrepancias,
        args.capas,
        args.comparacion,
        args.medicion,
        args.prioridad,
        args.curated,
        args.curated_anchuras,
        historic,
        args.publicado,
        args.salida,
        args.parcela_franja,
        args.ocupacion,
    )
    try:
        results = use_case.execute(codes, _evidence_livestock_layers(args.cache))
    finally:
        for unit_id, reasons in historic.skipped_units():
            print(f"unidad histórica omitida {unit_id}: {'; '.join(reasons)}")
    failed = False
    for result in results:
        code = result.municipality_code
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        if result.outcome == "escrito" and result.written is not None:
            print(
                f"{code}: {result.packages} paquetes -> {args.salida / result.written.directory}/ "
                f"({result.written.size_bytes} bytes)"
            )
        elif result.outcome == "sin_candidatos":
            print(f"{code}: sin candidatos")
        else:
            failed = True
            print(f"FALLO {shown}: {result.reason}", file=sys.stderr)
    return 1 if failed else 0


def build_indicio_packages_use_case(
    published_dir: Path,
    output_dir: Path,
    crossings_dir: Path | None = None,
    revisables_dir: Path | None = None,
) -> BuildIndicioPackagesUseCase:
    """Composition root de `paquete-indicios` (historia #563). Solo ficheros publicados
    (`site/datos`, solo lectura) y, con `crossings_dir`, el fichero interno de cruces con
    infraestructura (#746, ADR 0131): sin red, base de datos ni LLM."""
    return BuildIndicioPackagesUseCase(
        source=build_indicio_source(published_dir, revisables_dir),
        layers=PublishedLayerFileReader(published_dir),
        sink=JsonIndicioPackageSink(output_dir),
        crossings=(
            JsonInfrastructureCrossingReader(crossings_dir) if crossings_dir is not None else None
        ),
        imagery=WmsReviewImageryPlanner(),
        watercourse=_watercourse_assessor(published_dir),
        containment=AssessIndicioContainmentUseCase(PyprojMetricProjection()),
    )


def _paquete_indicios(args: argparse.Namespace) -> int:
    """Historia #563: un paquete de evidencia por indicio publicado e índice, en
    `--salida/<ine>/`. Interno: nunca bajo `site/`. Solo lee lo publicado; sin red ni LLM."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in codes):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if is_under_site(args.salida):
        print("ERROR --salida: los paquetes son internos; nunca bajo site/", file=sys.stderr)
        return 1
    use_case = build_indicio_packages_use_case(
        args.publicado, args.salida, args.cruces, args.revisables
    )
    failed = False
    for result in use_case.execute(codes):
        code = result.municipality_code
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        if result.outcome == "escrito" and result.written is not None:
            print(
                f"{code}: {result.packages} paquetes -> {args.salida / result.written.directory}/ "
                f"({result.written.size_bytes} bytes)"
            )
            if result.crossings:
                print(f"{code}: {result.crossings} cruces con infraestructura")
            if result.crossings_warning is not None:
                print(f"AVISO {code}: {result.crossings_warning}")
            if result.watercourse_crossings:
                print(f"{code}: {result.watercourse_crossings} tramos con cruce de cauce")
            if result.watercourse_warning is not None:
                print(f"AVISO {code}: {result.watercourse_warning}")
            if result.groups:
                print(
                    f"{code}: {result.groups} grupos de tramos ({result.ambiguous_groups} ambiguos)"
                )
            if result.groups_warning is not None:
                print(f"AVISO {code}: {result.groups_warning}")
        elif result.outcome == "sin_indicios":
            print(f"{code}: sin indicios publicados")
        else:
            failed = True
            print(f"FALLO {shown}: {result.reason}", file=sys.stderr)
    return 1 if failed else 0


def build_strip_packages_use_case(
    curated_dir: Path,
    roster_path: Path,
    derived_dir: Path,
    width_dir: Path,
    parcel_strip_dir: Path,
    output_dir: Path,
    withdrawn_dir: Path | None = None,
    published_dir: Path | None = None,
) -> BuildStripPackagesUseCase:
    """Composition root de `paquete-franjas` (historia #771, ADR A de #769). Solo ficheros
    internos: las señales de `queue_signals()` (SIGPAC no), la capa de vías pecuarias y las
    revisiones de `curated/franjas/`. Con `withdrawn_dir` y `published_dir` (#783, ADR 0138)
    añade los trozos retirados por #416 con señal de franja; sin ellos, solo franjas. Sin red,
    base de datos ni LLM."""
    signals: dict[StripSignalName, StripSignalSource] = {
        "estrechamiento_via_pecuaria": GeoJsonWidthSignalReader(width_dir),
        "parcela_en_franja": GeoJsonParcelStripReader(parcel_strip_dir),
    }
    layers = _trail_layer_reader(derived_dir)
    pieces = GeoJsonLivestockTrailPiecesReader(derived_dir / "vias_pecuarias")
    with_withdrawn = withdrawn_dir is not None and published_dir is not None
    return BuildStripPackagesUseCase(
        listing=ListStripReviewsUseCase(
            pieces=pieces,
            layers=layers,
            signals={name: signals[name] for name in queue_signals()},
            reviews=CuratedStripReviewFiles(curated_dir, roster_path),
        ),
        signals=signals,
        layers=layers,
        sink=JsonStripPackageSink(output_dir, WmsReviewImageryPlanner()),
        withdrawn=JsonWithdrawnPiecesReader(withdrawn_dir) if withdrawn_dir is not None else None,
        published=PublishedIndicioFileReader(published_dir) if published_dir is not None else None,
        pieces=pieces if with_withdrawn else None,
        withdrawn_reviews=(
            CuratedWithdrawnStripReviewFiles(curated_dir, roster_path) if with_withdrawn else None
        ),
    )


def _withdrawn_strip_line(counts: WithdrawnStripCounts) -> str:
    """La línea de trozos retirados de `paquete-franjas --retirados` (#783, ADR 0138)."""
    if counts.without_publication:
        return "trozos retirados: sin discrepancias publicadas; solo franjas"
    return (
        f"trozos retirados: {counts.queued} en cola, {counts.without_signal} sin señal, "
        f"{counts.without_piece} sin pieza, {counts.without_route} sin eje, "
        f"{counts.resolved} resueltos"
    )


def _paquete_franjas(args: argparse.Namespace) -> int:
    """Historia #771: un paquete de evidencia por indicio de franja pendiente de revisar
    (confianza alta o media, sin SIGPAC) e índice, en `--salida/<ine>/`. Interno: nunca bajo
    `site/` ni dentro de `infra/`. Solo ficheros internos; sin red ni LLM."""
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    if is_forbidden_output(args.salida):
        print(
            "ERROR --salida: los paquetes son internos; nunca bajo site/ ni dentro de infra/",
            file=sys.stderr,
        )
        return 1
    withdrawn_dir: Path | None = args.retirados
    published_dir: Path | None = args.publicado
    if args.sin_retirados:
        if args.retirados != DEFAULT_WITHDRAWN_DIR or args.publicado != DEFAULT_STRIP_PUBLISHED_DIR:
            print("ERROR: --sin-retirados no va con --retirados ni --publicado.", file=sys.stderr)
            return 2
        withdrawn_dir = published_dir = None
    use_case = build_strip_packages_use_case(
        args.curated,
        args.revisoras,
        args.capas,
        args.estrechamiento,
        args.parcela_franja,
        args.salida,
        withdrawn_dir=withdrawn_dir,
        published_dir=published_dir,
    )
    failed = False
    for result in use_case.execute(codes):
        code = result.municipality_code
        shown = code if code.isascii() and code.isdigit() and len(code) == 5 else "(no válido)"
        if result.outcome == "escrito":
            print(
                f"{shown}: {result.packages} paquetes (alta {result.high}, media {result.medium})"
            )
            if result.withdrawn is not None:
                print(f"{shown}: {_withdrawn_strip_line(result.withdrawn)}")
        elif result.outcome == "sin_vias":
            print(f"{shown}: sin vías pecuarias que revisar")
        else:
            failed = True
            print(f"FALLO {shown}: {result.reason}", file=sys.stderr)
    return 1 if failed else 0


def _add_review_tanda_arguments(
    parser: argparse.ArgumentParser,
    *,
    repeatable: bool,
    default_packages: Path = DEFAULT_REVIEW_PACKAGES_DIR,
) -> None:
    """`--tanda` de los comandos de `REVIEW_DEPLOYMENT_COMMANDS` (#988, ADR 0168): solo admite
    tandas en `revision`; lo comprueba el manejador, con salida 2 y `REVIEW_SCOPE_REFUSED`."""
    parser.add_argument(
        "--tanda",
        type=_scope_batch_id,
        action="append",
        default=[],
        help="Tanda en `revision` cuyos paquetes de indicios entran en el despliegue; repetible. "
        "Una tanda en preparación o publicada sale con 2 (ADR 0168)",
    )
    parser.add_argument(
        "--paquetes-indicios-revision",
        type=Path,
        default=default_packages,
        help="Paquetes de indicios de las tandas en revisión (<ine>/ por municipio)",
    )


def _armar_backoffice(args: argparse.Namespace) -> int:
    """Historia #436 (ADR 0078 §6): arma `--salida` con el Worker, sus activos y los paquetes
    de evidencia de los municipios pedidos. Interno: nunca bajo `site/` ni dentro de `infra/`.
    Sin red ni LLM; ningún workflow lo ejecuta."""
    refused = _reject_not_in_review(args.tanda)
    if refused is not None:
        return refused
    if (
        not args.municipio
        and not args.municipio_indicios
        and not args.municipio_franjas
        and not args.tanda
    ):
        print(
            "Indica --municipio <INE>, --municipio-indicios <INE>, --municipio-franjas <INE> "
            "o --tanda <id> (repetibles).",
            file=sys.stderr,
        )
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio_indicios):
        print("--municipio-indicios: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio_franjas):
        print("--municipio-franjas: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if is_forbidden_output(args.salida):
        print(
            "ERROR --salida: el despliegue es interno; nunca bajo site/ ni dentro de infra/",
            file=sys.stderr,
        )
        return 1
    codes = tuple(dict.fromkeys(args.municipio))
    indicio_codes = tuple(dict.fromkeys(args.municipio_indicios))
    strip_codes = tuple(dict.fromkeys(args.municipio_franjas))
    use_case = AssembleBackofficeDeploymentUseCase(
        FileBackofficeDeploymentDirectory(
            args.paquetes,
            args.worker,
            args.salida,
            args.paquetes_indicios,
            args.paquetes_franjas,
            review_indicio_packages_dir=args.paquetes_indicios_revision,
        ),
        _backoffice_transfer_sources(args.curated),
    )
    try:
        result = use_case.execute(
            codes, indicio_codes, strip_codes, tuple(dict.fromkeys(args.tanda))
        )
    except (
        BackofficeDeploymentMissingPackagesError,
        BackofficeDeploymentMissingIndicioPackagesError,
        BackofficeDeploymentMissingStripPackagesError,
    ) as error:
        print(f"FALLO {error.municipality_code}: {error}", file=sys.stderr)
        return 1
    except BackofficeDeploymentRejectedError as error:
        for problem in error.problems:
            print(f"FALLO {problem}", file=sys.stderr)
        print("No se ha escrito nada; el despliegue anterior queda intacto.", file=sys.stderr)
        return 1
    for item in result.municipalities:
        print(f"{item.municipality_code}: {item.files} ficheros, {item.size_bytes} bytes")
    for item in result.indicio_municipalities:
        print(f"indicios {item.municipality_code}: {item.files} ficheros, {item.size_bytes} bytes")
    for item in result.review_indicio_municipalities:
        print(f"revision {item.municipality_code}: {item.files} ficheros, {item.size_bytes} bytes")
    for item in result.strip_municipalities:
        print(f"franjas {item.municipality_code}: {item.files} ficheros, {item.size_bytes} bytes")
    if result.transfer_municipalities:
        print(_transfers_line(result))
    if result.tanda_transfer_municipalities:
        print(f"municipios con traslados de tanda: {result.tanda_transfer_municipalities}")
    print(f"despliegue: {result.total_files} paquetes e índices -> {args.salida}/")
    return 0


def _backoffice_transfer_sources(curated_dir: Path) -> BackofficeTransferSources:
    """Los lectores de `curated/` con traslados que el despliegue lleva al Worker (#942, ADR 0164):
    revisiones de indicios y de candidatos y comprobaciones de campo. Solo lectura."""
    return BackofficeTransferSources(
        indicios=CuratedIndicioReviewFiles(
            curated_dir / "indicios", curated_dir / "candidatos" / "revisoras.json"
        ),
        candidates=CuratedCandidateReviewFiles(curated_dir / "candidatos"),
        field_checks=CuratedFieldCheckFiles(curated_dir / "campo", curated_dir),
    )


def _transfers_line(result: AssembleResult | PreparationResult) -> str:
    return (
        f"traslados: {result.transferred_decisions} decisiones y "
        f"{result.transferred_field_checks} comprobaciones en "
        f"{result.transfer_municipalities} municipios"
    )


PREPARE_EXIT_GENERATION = 3
PREPARE_EXIT_ARMING = 4
PREPARE_EXIT_STATE = 5


def build_prepare_backoffice_release(
    published_dir: Path,
    packages_dir: Path,
    indicio_packages_dir: Path,
    worker_dir: Path,
    output_dir: Path,
    state_path: Path | None,
    crossings_dir: Path | None = None,
    strip_packages_dir: Path = DEFAULT_BACKOFFICE_STRIP_PACKAGES_DIR,
    revisables_dir: Path | None = None,
    curated_dir: Path | None = None,
    review_indicio_packages_dir: Path | None = None,
) -> PrepareBackofficeReleaseUseCase:
    """Composition root de `preparar-despliegue-backoffice` (historia #651, ADR de #649). Solo
    ficheros: sin red, Wrangler, Cloudflare ni LLM; nunca despliega."""
    directory = FileBackofficeDeploymentDirectory(
        packages_dir,
        worker_dir,
        output_dir,
        indicio_packages_dir,
        strip_packages_dir=strip_packages_dir,
        review_indicio_packages_dir=review_indicio_packages_dir,
    )
    return PrepareBackofficeReleaseUseCase(
        indicio_packages=build_indicio_packages_use_case(
            published_dir, indicio_packages_dir, crossings_dir, revisables_dir
        ),
        assembler=AssembleBackofficeDeploymentUseCase(
            directory,
            _backoffice_transfer_sources(curated_dir) if curated_dir is not None else None,
        ),
        directory=directory,
        state=JsonReleaseStateFile(state_path) if state_path is not None else None,
    )


def _prepare_usage_problem(args: argparse.Namespace) -> str | None:
    if args.todos_los_paquetes and args.municipio:
        return "--todos-los-paquetes no se combina con --municipio"
    if args.indicios_ambito and args.municipio_indicios:
        return "--indicios-ambito no se combina con --municipio-indicios"
    if not (
        args.todos_los_paquetes
        or args.municipio
        or args.indicios_ambito
        or args.municipio_indicios
        or args.tandas_revision
        or args.tanda
    ):
        return (
            "Indica un tipo de paquete: --municipio o --todos-los-paquetes, "
            "--municipio-indicios o --indicios-ambito, o --tandas-revision."
        )
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        return "--municipio: código INE de 5 dígitos esperado"
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio_indicios):
        return "--municipio-indicios: código INE de 5 dígitos esperado"
    if is_forbidden_output(args.salida):
        return "ERROR --salida: el despliegue es interno; nunca bajo site/ ni dentro de infra/"
    if args.resumen is not None and is_under_site(args.resumen):
        return "ERROR --resumen: el resumen es interno; nunca bajo site/"
    return None


def _preparar_despliegue_backoffice(args: argparse.Namespace) -> int:
    """Historia #651 (ADR de #649): genera los paquetes de indicios publicados, arma `--salida`
    como `armar-backoffice` y calcula la huella del despliegue. No despliega ni toca
    credenciales. Salidas: 0 bien, 1 uso, 3 generación, 4 armado, 5 estado. En pantalla solo
    recuentos: ni ids de candidato, ni nombres de fichero, ni valores."""
    problem = _prepare_usage_problem(args)
    if problem is not None:
        print(problem, file=sys.stderr)
        return 1
    refused = _reject_not_in_review(args.tanda)
    if refused is not None:
        return refused
    review_batches = tuple(
        dict.fromkeys([*(review_batch_ids() if args.tandas_revision else ()), *args.tanda])
    )
    review_requested = bool(args.tandas_revision or args.tanda)
    indicio_codes = (
        tuple(AMBITO_HITO_INE)
        if args.indicios_ambito
        else tuple(dict.fromkeys(args.municipio_indicios))
    )
    candidate_codes = None if args.todos_los_paquetes else tuple(dict.fromkeys(args.municipio))
    use_case = build_prepare_backoffice_release(
        args.publicado,
        args.paquetes,
        args.paquetes_indicios,
        args.worker,
        args.salida,
        args.estado,
        args.cruces,
        args.paquetes_franjas,
        revisables_dir=args.revisables,
        curated_dir=args.curated,
        review_indicio_packages_dir=args.paquetes_indicios_revision if review_requested else None,
    )
    result = use_case.execute(
        candidate_codes, indicio_codes, review_batches, report_review=review_requested
    )
    if result.phase == "generacion":
        print(f"FALLO generacion {result.failed_municipality}", file=sys.stderr)
        return PREPARE_EXIT_GENERATION
    if result.phase == "armado":
        for failure in result.arming_failures:
            if failure.kind == "ámbito":
                print("FALLO armado: fuera del ámbito del despliegue", file=sys.stderr)
            elif failure.kind == "despliegue":
                print(
                    f"FALLO armado: {failure.problems} problemas en el despliegue", file=sys.stderr
                )
            else:
                print(
                    f"FALLO armado: {failure.problems} problemas en {failure.kind} "
                    f"de {failure.municipality_code or '(sin municipio)'}",
                    file=sys.stderr,
                )
        print("El despliegue anterior queda intacto.", file=sys.stderr)
        return PREPARE_EXIT_ARMING
    if result.phase == "estado":
        print(f"FALLO estado: {result.state_field}: {result.state_reason}", file=sys.stderr)
        return PREPARE_EXIT_STATE
    summary = result.summary
    assert summary is not None
    if args.resumen is not None:
        try:
            args.resumen.parent.mkdir(parents=True, exist_ok=True)
            args.resumen.write_bytes(render_preparation_summary(summary))
        except OSError:
            print("ERROR --resumen: no se pudo escribir", file=sys.stderr)
            return 1
    print(f"huella: {summary.huella_despliegue}")
    print(f"cambios: {'no' if summary.sin_cambios else 'si'}")
    candidates = ",".join(summary.municipios) or "ninguno"
    indicios = ",".join(summary.municipios_indicios) or "ninguno"
    print(f"candidatos: {candidates} ({sum(i.files for i in result.candidates)} ficheros)")
    print(f"indicios: {indicios} ({sum(i.files for i in result.indicios)} ficheros)")
    if summary.municipios_revision is not None:
        shown = ",".join(summary.municipios_revision) or "ninguno"
        print(
            f"revision: {shown} ({sum(i.files for i in result.review_indicios)} ficheros; "
            f"{summary.ignorados_revision} ignorados)"
        )
    if result.strips:
        strip_codes = ",".join(i.municipality_code for i in result.strips)
        print(f"franjas: {strip_codes} ({sum(i.files for i in result.strips)} ficheros)")
    if result.without_indicios:
        print(f"sin indicios publicados: {','.join(result.without_indicios)}")
    if result.crossings or result.crossings_warnings:
        print(
            f"cruces con infraestructura: {result.crossings} "
            f"({result.crossings_warnings} municipios sin cruces por aviso)"
        )
    if result.watercourse_crossings or result.watercourse_warnings:
        print(_watercourse_line(result))
    if result.groups or result.groups_warnings:
        print(_groups_line(result))
    if result.transfer_municipalities:
        print(_transfers_line(result))
    if result.tanda_transfer_municipalities:
        print(f"municipios con traslados de tanda: {result.tanda_transfer_municipalities}")
    print(f"total: {summary.ficheros} ficheros, {summary.bytes} bytes")
    return 0


def _watercourse_line(result: PreparationResult) -> str:
    """Línea de los cruces de cauce (#1011, ADR 0169): solo recuentos, nunca ids ni nombres."""
    line = (
        f"cruces de cauce: {result.watercourse_crossings} tramos en "
        f"{result.watercourse_municipalities} municipios"
    )
    extras = []
    if result.watercourse_warnings:
        extras.append(f"{result.watercourse_warnings} municipios sin cruces por aviso")
    if result.watercourse_without_layer:
        extras.append(f"{result.watercourse_without_layer} sin capa publicada")
    return f"{line} ({', '.join(extras)})" if extras else line


def _groups_line(result: PreparationResult) -> str:
    """Línea de los grupos de tramos (#1024, ADR 0172): solo recuentos, nunca ids."""
    line = (
        f"grupos de tramos: {result.groups} en {result.groups_municipalities} municipios "
        f"({result.ambiguous_groups} ambiguos)"
    )
    if result.groups_warnings:
        line += f" ({result.groups_warnings} municipios sin grupos por aviso)"
    return line


def build_prepare_batch_review(args: argparse.Namespace) -> PrepareBatchReviewUseCase:
    """Composition root de `revision-tanda` (historia #988, ADR 0168): los casos de uso de
    `publicar-capas`, `publicar-discrepancias` y `paquete-indicios` con TODAS las salidas bajo
    `--salida` (nunca `site/`, `curated/` ni `infra/`). Lee `curated/` solo (revisiones, campo,
    estado jurídico). Sin red ni LLM."""
    out: Path = args.salida
    published = out / "datos"
    historic = build_historic_coverage_source(args.curated_historico, args.cache_historico)
    return PrepareBatchReviewUseCase(
        layers=build_publish_use_case(args.capas, published),
        discrepancies=build_publish_discrepancies_use_case(
            args.entrada,
            args.interno,
            args.comparacion,
            published,
            args.capas,
            historic,
            args.curated_vias,
            stretches_dir=args.tramos,
            built_zone_dir=args.zona_edificada,
            planning_stretches_dir=args.planeamiento_trozos,
            road_crossings_dir=args.red_ign_trozos,
            indicio_reviews_dir=args.revisiones_indicios,
            roster_path=args.revisoras,
            field_dir=args.campo,
            crossings_dir=out / "cruces",
            withdrawn_dir=out / "trozos_retirados",
            revisables_dir=out / "revisables",
            series_dir=args.serie,
        ),
        packages=build_indicio_packages_use_case(
            published, out / "paquetes_indicios", out / "cruces", out / "revisables"
        ),
        watercourse=build_watercourse_crossings_use_case(
            published, out / "revisables", out / "cruces_cauce"
        ),
    )


def _revision_tanda(args: argparse.Namespace) -> int:
    """Historia #988 (ADR 0168): produce en local los paquetes de indicios de una tanda en
    `revision` bajo `--salida`, sin `publicar-*` ni `site/` ni `curated/`. Salidas: 0 bien, 1
    fallo, 2 tanda que no está en `revision`."""
    refused = _reject_not_in_review([args.tanda])
    if refused is not None:
        return refused
    if is_forbidden_review_output(args.salida):
        print(
            "ERROR --salida: la revisión de tanda es interna; nunca bajo site/, curated/ ni "
            "infra/. No se ha escrito nada.",
            file=sys.stderr,
        )
        return 1
    result = build_prepare_batch_review(args).execute(args.tanda, batch_codes(args.tanda))
    for code in result.municipalities:
        if code in result.indicios:
            print(
                f"{code}: {result.indicios[code]} paquetes -> {args.salida / 'paquetes_indicios'}/"
            )
    for code, count in sorted(result.watercourse.items()):
        print(f"{code}: {count} tramos con cruce de cauce -> {args.salida / 'cruces_cauce'}/")
    if result.groups:
        print(
            f"grupos de tramos: {sum(result.groups.values())} en {len(result.groups)} municipios "
            f"({sum(result.ambiguous_groups.values())} ambiguos)"
        )
        for code, count in sorted(result.groups.items()):
            print(f"{code}: {count} grupos de tramos ({result.ambiguous_groups[code]} ambiguos)")
    for code, reason in result.warnings:
        print(f"AVISO {code}: {reason}")
    for code, reason in result.failures:
        print(f"FALLO {code}: {reason}", file=sys.stderr)
    return 1 if result.failures else 0


DOSSIER_REMINDER = (
    "Recordatorio: el dossier no es un dictamen y solo debe entregarse tras una revisión "
    "humana real."
)


def build_generate_dossier_use_case(
    candidates_dir: Path,
    curated_dir: Path,
    output_dir: Path,
    comparison_dir: Path = Path("data/derived/comparacion"),
    cache_dir: Path = Path("data/raw"),
    published_dir: Path = Path("site/datos"),
    curated_widths_dir: Path = Path("curated/vias_pecuarias"),
    curated_normative_dir: Path = Path("curated/normativa"),
    frames_dir: Path | None = None,
) -> GenerateDossierUseCase:
    """Composition root de `dossier` (historias #192 y #193). Solo ficheros: sin red, base de
    datos ni LLM; lee el manifiesto de `imagenes-comparacion` y sus imágenes de la caché
    cruda (solo lectura, nunca descarga); para la ficha de inventario (#381) lee además lo
    publicado, los códigos de `curated_dir`, las anchuras y el catálogo normativo; escribe
    únicamente bajo `output_dir`. Con `frames_dir` (`--fotogramas`, #628) lee los fotogramas
    históricos encajados de `data/derived/fotogramas/` (solo lectura); la sección solo sale
    con la marca de textos del fundador (`HISTORIC_FRAMES_TEXT_VALIDATION`)."""
    return GenerateDossierUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        reviews=CuratedCandidateReviewFiles(curated_dir),
        comparisons=JsonComparisonManifestReader(comparison_dir),
        image_bytes=CachedComparisonImageReader(cache_dir),
        sink=FileDossierSink(output_dir),
        inventory=CuratedCandidateInventoryFiles(curated_dir),
        connections=ComputeInventoryConnectionsUseCase(PublishedTrailGeometrySource(published_dir)),
        official_width=ComputeInventoryOfficialWidthUseCase(
            CuratedLegalWidthCatalog(curated_widths_dir),
            CuratedNormativeCatalogFile(curated_normative_dir),
        ),
        frames=None if frames_dir is None else HistoricFrameEvidenceFiles(frames_dir),
        frame_texts_validation=dossier_frames.HISTORIC_FRAMES_TEXT_VALIDATION,
    )


FRAMES_REFUSAL = (
    "los fotogramas históricos se preparan en local: con CI o GITHUB_ACTIONS definidas "
    "el comando se niega"
)
"""`fotogramas-candidatos` (historia #626, ADR de #621) se niega con este texto en las mismas
condiciones que `importar-decisiones`."""


def build_historic_frames_use_case(
    candidates_dir: Path,
    curated_dir: Path,
    cache_dir: Path,
    output_dir: Path,
    offline: bool,
    http_get: HttpGet = fototeca_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> PrepareHistoricFramesUseCase:
    """Composition root de `fotogramas-candidatos preparar` (historia #626): los recortes
    entran en la caché cruda `<cache_dir>/fototeca_cnig/`; el manifiesto y las copias de trabajo
    van a `output_dir` (nunca bajo `site/` ni `curated/`). Con `offline=True` no hay red."""
    fetcher = CachedRawFetcher(
        http_get, cache_dir / "fototeca_cnig", today, sleep=sleep, offline=offline
    )
    return PrepareHistoricFramesUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        reviews=CuratedCandidateReviewFiles(curated_dir),
        footprints=FototecaFootprintAdapter(fetcher),
        images=FototecaFrameWindowAdapter(fetcher),
        sink=HistoricFrameFilesSink(output_dir),
    )


def _fotogramas_candidatos_preparar(args: argparse.Namespace) -> int:
    if _private_data_guard_active():
        print(FRAMES_REFUSAL, file=sys.stderr)
        return 1
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    try:
        use_case = build_historic_frames_use_case(
            args.entrada, args.curated, args.cache, args.salida, args.sin_red
        )
    except HistoricFrameFileError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 1
    failed = False
    for code in codes:
        try:
            result = use_case.execute(code)
        except (
            HistoricFramePrepareError,
            HistoricFrameFileError,
            FrameFootprintResponseError,
            InvalidFrameUrlError,
            InvalidFrameFootprintError,
            RawCacheMissError,
            RawCacheCorruptError,
            OSError,
        ) as error:
            print(f"FALLO {code}: {error}; no se ha escrito nada", file=sys.stderr)
            failed = True
            continue
        except requests.RequestException as error:
            print(f"FALLO {code}: error de red ({type(error).__name__})", file=sys.stderr)
            failed = True
            continue
        if result.status == "sin_candidatos":
            print(f"{code}: sin candidatos")
        else:
            print(
                f"{code}: {result.candidates} candidatos aprobados, {result.with_crop} recortes, "
                f"{result.without_frame} sin fotograma -> {result.path}"
            )
    return 1 if failed else 0


def build_fit_historic_frames_use_case(
    candidates_dir: Path,
    curated_dir: Path,
    curated_frames_dir: Path,
    derived_dir: Path,
) -> FitHistoricFramesUseCase:
    """Composition root de `fotogramas-candidatos encaje` (historia #627): lee el manifiesto y
    las copias de trabajo de `derived_dir` y la entrada humana de `curated_frames_dir`; escribe
    en `derived_dir/<ine>/encajes/` (nunca bajo `site/` ni `curated/`). Sin red."""
    manifests = HistoricFrameManifestFiles(derived_dir)
    return FitHistoricFramesUseCase(
        candidates=GeoJsonCutCandidateReader(candidates_dir),
        reviews=CuratedCandidateReviewFiles(curated_dir),
        manifests=manifests,
        crops=manifests,
        curated=CuratedFrameFiles(curated_frames_dir),
        renderer=PillowFrameEvidenceRenderer(),
        sink=FrameFitFiles(derived_dir),
    )


def _print_frame_fit_outcome(code: str, outcome: FrameFitOutcome) -> None:
    """Salida por unidad de `fotogramas-candidatos encaje` (historia #627, CA6)."""
    report = outcome.report
    print(f"{code} {outcome.unit_key}: {outcome.status}")
    if report is None:
        if outcome.reason is not None:
            print(f"  motivo: {outcome.reason}")
        return
    spec, fit, check = report.spec, report.fit, report.check
    print(f"  candidato={spec.candidate_id} vuelo={spec.flight_id} fotograma={spec.frame_code}")
    if fit is not None:
        print(
            f"  retenidos={fit.n_retained} cuadrantes={fit.quadrants} reparto={fit.spread:.2f} "
            f"rmse={fit.rmse_m:.2f} m rmse_loo={fit.loo_rmse_m:.2f} m "
            f"residuo_max={fit.max_residual_m:.2f} m banda=±{report.margin_m} m"
        )
    else:
        print(f"  sin ajuste: {report.fit_issue}")
    if check.rmse_m is not None and check.max_m is not None:
        print(f"  comprobacion n={check.n} rmse={check.rmse_m:.2f} m max={check.max_m:.2f} m")
    else:
        print(f"  comprobacion n={check.n} sin residuos")
    print(
        f"  umbrales ({FRAME_FIT_PROFILE}, no validados): retenidos>={FRAME_MIN_RETAINED} "
        f"cuadrantes>={FRAME_MIN_QUADRANTS} reparto>={FRAME_MIN_SPREAD:.2f} "
        f"rmse_loo<={FRAME_LOO_M:.0f} m residuo_max<={FRAME_MAX_RESIDUAL_M:.0f} m "
        f"comprobacion<={FRAME_CHECK_RMSE_M:.0f}/{FRAME_CHECK_MAX_M:.0f} m"
    )
    print(f"  veredicto: {'aceptable' if report.verdict.ok else 'no aceptable'}")
    for reason in report.verdict.reasons:
        print(f"  motivo: {reason}")
    residuals = {r.point_id: r.residual_m for r in (fit.residuals if fit is not None else ())}
    check_residuals = {r.point_id: r.residual_m for r in check.residuals}
    for point in report.control_points:
        residual = residuals.get(point.point_id)
        shown = "-" if residual is None else f"{residual:.2f} m"
        print(f"  punto {point.point_id} {point.status} residuo={shown}")
    for check_point in report.check_points:
        check_residual = check_residuals.get(check_point.point_id)
        shown = "-" if check_residual is None else f"{check_residual:.2f} m"
        print(f"  comprobacion {check_point.point_id} residuo={shown}")
    print(f"  huella (copiala en huella_sha256 al aprobar): {report.fingerprint}")
    print(f"  aprobacion: {report.approval}")
    if report.stretch_outside_hull:
        print("  aviso: el trazado sale de la envolvente de los puntos retenidos (extrapola)")
    if outcome.reason is not None:
        print(f"  motivo: {outcome.reason}")
    if outcome.path is not None:
        print(f"  escrito: {outcome.path}")


def _fotogramas_candidatos_encaje(args: argparse.Namespace) -> int:
    if _private_data_guard_active():
        print(FRAMES_REFUSAL, file=sys.stderr)
        return 1
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 1
    try:
        use_case = build_fit_historic_frames_use_case(
            args.entrada, args.curated, args.curated_fotogramas, args.derivado
        )
    except HistoricFrameFileError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 1
    failed = False
    for code in codes:
        try:
            result = use_case.execute(code)
        except (
            HistoricFrameFitError,
            HistoricFrameFileError,
            HistoricFrameManifestError,
            OSError,
        ) as error:
            print(f"FALLO {code}: {error}; no se ha escrito nada", file=sys.stderr)
            failed = True
            continue
        if result.status == "sin_candidatos":
            print(f"{code}: sin candidatos")
            continue
        if result.status == "sin_unidades":
            print(f"{code}: sin fotogramas con recorte en el manifiesto ni encajes curados")
            continue
        for outcome in result.outcomes:
            _print_frame_fit_outcome(code, outcome)
        print(
            f"resumen {code}: escritas={result.count('escrita')} "
            f"rechazadas={result.count('rechazada')} "
            f"pendientes={result.count('pendiente', 'pendiente_puntos')} "
            f"caducadas={result.count('caducada')} fallos={result.count('fallo')}"
        )
        if result.count("caducada", "fallo"):
            failed = True
    return 1 if failed else 0


def _dossier(args: argparse.Namespace) -> int:
    try:
        if not args.tramo:
            print("Indica --tramo <candidate_id> (repetible).", file=sys.stderr)
            return 1
        use_case = build_generate_dossier_use_case(
            args.entrada,
            args.curated,
            args.salida,
            args.comparacion,
            args.cache,
            args.publicado,
            args.curated_anchuras,
            args.curated_normativa,
            args.fotogramas,
        )
        result = use_case.execute(args.municipio, args.tramo, _today())
        for outcome in result.outcomes:
            if outcome.path is not None:
                print(f"generado {outcome.candidate_id}: {outcome.path}")
                for note in outcome.notes:
                    print(f"aviso {outcome.candidate_id}: {note}", file=sys.stderr)
            else:
                print(f"fallido {outcome.candidate_id}: {outcome.reason}", file=sys.stderr)
        print(
            f"resumen: {len(result.generated)} generados, {len(result.failed)} fallidos",
            file=sys.stderr,
        )
        return 1 if result.failed else 0
    finally:
        print(DOSSIER_REMINDER, file=sys.stderr)


REPORT_REMINDER = (
    "Recordatorio: el informe no es un dictamen y solo debe presentarse tras una revisión "
    "humana real."
)
REPORT_UNDER_PROTECTED = "ERROR --salida: el informe es interno; nunca bajo site/ ni curated/"


def build_generate_municipal_report_use_case(
    args: argparse.Namespace,
) -> GenerateMunicipalReportUseCase:
    """Composition root de `informe` (historia #571, ADR 0162). Solo ficheros: sin red, base
    de datos ni LLM. Compone la agregación de #570 (candidatos, revisiones, prioridad de red,
    catálogo de destinatarios, tabla de convergencia con la cobertura histórica offline y
    estado jurídico curado, como `publicar-candidatos` y `publicar-discrepancias`) con el
    dossier de #192 (`prepare`, sin escribir) y escribe solo bajo `--salida`. Las marcas de
    la carta y de los textos se leen del módulo en cada llamada (los tests las cambian)."""
    historic = build_historic_coverage_source(args.curated_historico, args.cache_historico)
    comparisons = JsonComparisonManifestReader(args.comparacion)
    curated_trails = args.curated_vias
    build = BuildMunicipalReportUseCase(
        candidates=GeoJsonCutCandidateReader(args.entrada),
        reviews=CuratedCandidateReviewFiles(args.curated),
        priorities=JsonNetworkPriorityReader(args.prioridad),
        recipients=CuratedRecipientCatalog(args.curated_destinatarios),
        convergence=BuildConvergenceTablesUseCase(
            layers=_trail_layer_reader(args.derivado),
            historic=historic,
            comparisons=comparisons,
            appears_min_fraction=APPEARS_MIN_FRACTION,
        ).execute,
        legal_statuses=BuildIndicioLegalStatusesUseCase(
            GeoJsonLivestockTrailPiecesReader(args.derivado / "vias_pecuarias"),
            AssociateLegalStatusesUseCase(
                CuratedLegalStatusCatalog(curated_trails, curated_trails.parent / "bocm_historico"),
                CuratedLegalWidthCatalog(curated_trails),
            ),
        ).execute,
    )
    dossier = build_generate_dossier_use_case(
        args.entrada,
        args.curated,
        args.salida,  # el sink del dossier no se usa: `prepare` no escribe
        args.comparacion,
        args.cache,
        args.publicado,
        args.curated_anchuras,
        args.curated_normativa,
        args.fotogramas,
    )
    return GenerateMunicipalReportUseCase(
        build_reports=build.execute,
        prepare_dossiers=dossier.prepare,
        sink=FileReportSink(args.salida),
        letter_validation=report_letter_module.REPORT_LETTER_TEXT_VALIDATION,
        text_validation=report_document_module.REPORT_TEXT_VALIDATION,
    )


def _informe(args: argparse.Namespace) -> int:
    """Historia #571: informe por destinatario y municipio en HTML autocontenido, interno
    (`data/derived/informes`, nunca `site/` ni `curated/`). Sin red, sin LLM."""
    try:
        codes = list(dict.fromkeys(args.municipio))
        if not codes:
            print("Indica --municipio <INE> (repetible).", file=sys.stderr)
            return 1
        if _under_protected_dir(args.salida, args.curated):
            print(REPORT_UNDER_PROTECTED, file=sys.stderr)
            return 1
        use_case = build_generate_municipal_report_use_case(args)
        try:
            result = use_case.execute(codes, args.destinatario, _today())
        except ReportTextsNotApprovedError as error:
            print(f"ERROR {error}; no se genera ningún informe", file=sys.stderr)
            return 1
        _print_report_result(result)
        return 1 if result.failed else 0
    finally:
        print(REPORT_REMINDER, file=sys.stderr)


def _print_report_result(result: ReportGenerationResult) -> None:
    for shown_id, reason in result.recipient_failures:
        print(f"fallido destinatario {shown_id}: {reason}", file=sys.stderr)
    written = failed = 0
    for outcome in result.outcomes:
        code, rid = outcome.municipality_code, outcome.recipient_id
        if outcome.status == "escrito":
            written += 1
            print(f"escrito {rid} {code}: {outcome.path}")
            for note in outcome.notes:
                print(f"aviso {code} {note}", file=sys.stderr)
        elif outcome.status == "sin_tramos_aprobados":
            print(f"sin tramos aprobados {code}", file=sys.stderr)
        else:
            failed += 1
            shown = code if re.fullmatch(r"[0-9]{5}", code) else "(no válido)"
            who = "" if rid is None else f" {rid}"
            print(f"fallido {shown}{who}: {outcome.reason}", file=sys.stderr)
    for path in result.index_paths:
        print(f"indice {Path(path).parent.name}: {path}")
    for index_id, reason in result.index_failures:
        print(f"indice no escrito {index_id}: {reason}", file=sys.stderr)
    print(
        f"resumen: {written} informes escritos, {failed} fallidos, "
        f"{len(result.index_paths)} índices",
        file=sys.stderr,
    )


def build_field_kit_use_case(input_dir: Path, output_dir: Path) -> PublishFieldKitUseCase:
    """Composition root de `publicar-kit-campo` (historia #213): lee lo ya publicado en
    `input_dir` (normalmente `site/datos`) y escribe en `output_dir`. Sin red ni LLM."""
    return PublishFieldKitUseCase(
        source=PublishedLayerFileReader(input_dir),
        sink=FileFieldKitSink(output_dir, REPOSITORY_URL),
    )


def _publicar_kit_campo(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_field_kit_use_case(args.entrada, args.salida)
    try:
        result = use_case.execute(codes, _today())
    except (KitSinkError, OSError) as error:
        print(f"ERROR al escribir el kit: {error}", file=sys.stderr)
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    for failure in result.failures:
        print(f"ERROR {failure.municipality_code}: {failure.reason}", file=sys.stderr)
    if result.failures:
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    for code, included, missing in result.included:
        print(
            f"kit {code}: capas incluidas: {', '.join(included)}; "
            f"capas que faltaban: {', '.join(missing) or 'ninguna'}"
        )
    for published in result.published:
        print(f"publicado {args.salida / published.path} {published.size_bytes} bytes")
    return 0


def build_field_project_use_case(
    input_dir: Path, output_dir: Path, include_in_index: bool = False
) -> PublishFieldProjectUseCase:
    """Composition root de `publicar-kit-campo-qfield` (historia #222): mismas lecturas que
    `publicar-kit-campo`; escribe el proyecto de QField. Sin red ni LLM."""
    return PublishFieldProjectUseCase(
        source=PublishedLayerFileReader(input_dir),
        sink=FileFieldProjectSink(output_dir, REPOSITORY_URL),
        include_in_index=include_in_index,
    )


def _publicar_kit_campo_qfield(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_field_project_use_case(args.entrada, args.salida, args.incluir_en_indice)
    try:
        result = use_case.execute(codes, _today())
    except (KitSinkError, OSError) as error:
        print(f"ERROR al escribir el proyecto de QField: {error}", file=sys.stderr)
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    for failure in result.failures:
        print(f"ERROR {failure.municipality_code}: {failure.reason}", file=sys.stderr)
    if result.failures:
        print(f"No se ha escrito nada en {args.salida}.", file=sys.stderr)
        return 1
    for code, included, missing in result.included:
        print(
            f"qfield {code}: capas incluidas: {', '.join(included)}; "
            f"capas que faltaban: {', '.join(missing) or 'ninguna'}"
        )
    for published in result.published:
        print(f"publicado {args.salida / published.path} {published.size_bytes} bytes")
    if not args.incluir_en_indice:
        print("kit/indice.json sin tocar (usa --incluir-en-indice tras probarlo en QField).")
    return 0


def build_comparison_use_case(
    cache_dir: Path,
    output_dir: Path,
    offline: bool,
    http_get: HttpGet = pnoa_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> BuildMunicipalComparisonsUseCase:
    """Composition root de `imagenes-comparacion` (historia #122, ADR 0042 §5).

    Las imágenes entran en la caché cruda; el manifiesto interno va a `output_dir`.
    Los vuelos `CM_*` van a la IDEM y el resto al IGN (historia #208), con un único
    fetcher (misma caché y pausa). Con `offline=True` nada llama a la red. Nada se escribe
    en `site/`."""
    windows = _comparison_windows_port(cache_dir, offline, http_get, today, sleep)
    return BuildMunicipalComparisonsUseCase(
        builder=BuildComparisonImagesUseCase(windows),
        sink=JsonComparisonManifestWriter(output_dir),
    )


def _comparison_windows_port(
    cache_dir: Path,
    offline: bool,
    http_get: HttpGet,
    today: Callable[[], date],
    sleep: Callable[[float], None],
) -> FlightRoutedWindowAdapter:
    """Ventanas de ortofoto de `imagenes-comparacion` y de `imagenes-serie` (#860): un único
    `CachedRawFetcher` (caché cruda, pausa, User-Agent) para el IGN y la IDEM."""
    fetcher = CachedRawFetcher(http_get, cache_dir, today, sleep=sleep, offline=offline)
    return FlightRoutedWindowAdapter(
        ign=PnoaWindowAdapter(fetcher), idem=IdemVuelosWindowAdapter(fetcher)
    )


def _imagenes_comparacion(args: argparse.Namespace) -> int:
    code: str = args.municipio
    try:
        requests_ = read_stretches(args.tramos, code)
    except StretchFileFormatError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 1
    use_case = build_comparison_use_case(args.cache, args.salida, args.sin_red)
    try:
        results = use_case.execute(code, requests_)
    except MunicipalWindowLimitError as error:
        print(f"ERROR {code}: {error}; no se ha pedido ni escrito nada", file=sys.stderr)
        return 1
    except DegenerateStretchError as error:
        print(f"ERROR {code}: tramo sin segmento medible: {error}", file=sys.stderr)
        return 1
    except ComparisonFailuresError as error:
        for stretch_id, slot, error_type in error.failures:
            print(f"FALLO {stretch_id} franja {slot}: {error_type}", file=sys.stderr)
        print(f"No se ha escrito el manifiesto de {code}.", file=sys.stderr)
        return 1
    except (ManifestTooLargeError, OSError) as error:
        print(f"ERROR {code}: {error}; no se ha escrito el manifiesto", file=sys.stderr)
        return 1
    _print_comparisons(results)
    print(f"{code}: {len(results)} tramos -> {args.salida / (code + '.json')}")
    return 0


def _print_comparisons(results: Sequence[StretchComparison]) -> None:
    for comparison in results:
        images = sum(len(window.images) for window in comparison.windows)
        omitted = [o for window in comparison.windows for o in window.omitted]
        reasons = Counter(o.reason for o in omitted)
        print(
            f"{comparison.stretch_id}: {comparison.status}; {len(comparison.windows)} ventanas, "
            f"{images} imágenes, {len(omitted)} omisiones "
            f"(sin_cobertura={reasons['sin_cobertura']})"
        )


def build_indicio_comparison_use_case(
    input_dir: Path,
    cache_dir: Path,
    output_dir: Path,
    offline: bool,
    http_get: HttpGet = pnoa_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> BuildIndicioComparisonsUseCase:
    """Composition root de `imagenes-comparacion-indicios` (historia #314, ADR 0055).

    Lee el informe INTERNO de `input_dir`; reutiliza el enrutado, la caché y la pausa de
    `imagenes-comparacion`. El manifiesto interno va a `output_dir`; nada va a `site/`."""
    return BuildIndicioComparisonsUseCase(
        reports=GeoJsonDiscrepancyReportReader(input_dir),
        comparisons=build_comparison_use_case(
            cache_dir, output_dir, offline, http_get, today, sleep
        ),
    )


def _imagenes_comparacion_indicios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_indicio_comparison_use_case(
        args.entrada, args.cache, args.salida, args.sin_red
    )
    failed = False
    for code in codes:
        try:
            results = use_case.execute(code)
        except MunicipalWindowLimitError as error:
            print(f"ERROR {code}: {error}; no se ha pedido ni escrito nada", file=sys.stderr)
            failed = True
        except (InternalReportRequiredError, DiscrepancyReportUnavailableError) as error:
            print(f"ERROR {error}; no se ha escrito nada", file=sys.stderr)
            failed = True
        except DiscrepancyFileFormatError as error:
            print(f"ERROR {code}: fichero corrupto {error.path}: {error.detail}", file=sys.stderr)
            failed = True
        except (DegenerateStretchError, InvalidConvergenceStretchError) as error:
            print(f"ERROR {code}: indicio sin trazo medible: {error}", file=sys.stderr)
            failed = True
        except ComparisonFailuresError as error:
            for stretch_id, slot, error_type in error.failures:
                print(f"FALLO {stretch_id} franja {slot}: {error_type}", file=sys.stderr)
            print(f"No se ha escrito el manifiesto de {code}.", file=sys.stderr)
            failed = True
        except (ManifestTooLargeError, OSError) as error:
            print(f"ERROR {code}: {error}; no se ha escrito el manifiesto", file=sys.stderr)
            failed = True
        else:
            _print_comparisons(results)
            print(f"{code}: {len(results)} indicios -> {args.salida / (code + '.json')}")
    return 1 if failed else 0


def build_series_use_case(
    cache_dir: Path,
    output_dir: Path,
    offline: bool,
    http_get: HttpGet = pnoa_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> BuildComparisonSeriesUseCase:
    """Composition root de `imagenes-serie` (historia #860, ADR 0152).

    El mismo enrutado, caché cruda y pausa que `imagenes-comparacion`: los vuelos que el v2
    ya pidió no se vuelven a pedir. El manifiesto v3 va a `output_dir`; nada va a `site/`."""
    return BuildComparisonSeriesUseCase(
        orthophotos=_comparison_windows_port(cache_dir, offline, http_get, today, sleep),
        sink=JsonComparisonSeriesWriter(output_dir),
    )


def build_indicio_series_use_case(
    input_dir: Path,
    cache_dir: Path,
    output_dir: Path,
    offline: bool,
    http_get: HttpGet = pnoa_client.default_http_getter,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> BuildIndicioComparisonSeriesUseCase:
    """Composition root de `imagenes-serie-indicios` (historia #860, ADR 0152): los tramos de
    `imagenes-comparacion-indicios` con la serie completa."""
    return BuildIndicioComparisonSeriesUseCase(
        reports=GeoJsonDiscrepancyReportReader(input_dir),
        series=build_series_use_case(cache_dir, output_dir, offline, http_get, today, sleep),
    )


def _print_series(manifest: SeriesManifest, output: Path, noun: str) -> None:
    for stretch in manifest.stretches:
        entries = [f for window in stretch.windows for f in window.flights]
        uncovered = sum(1 for f in entries if f.image is None)
        print(
            f"{stretch.stretch_id}: {stretch.status}; {len(stretch.windows)} ventanas, "
            f"{len(entries) - uncovered} imágenes, sin_cobertura={uncovered}"
        )
    excluded = manifest.series.excluded
    reasons = sorted({flight.reason for flight in excluded})
    detail = (
        ", ".join(str(flight.vintage) for flight in excluded) + f" ({', '.join(reasons)})"
        if excluded
        else "ninguno"
    )
    print(
        f"{manifest.municipality_code}: {len(manifest.stretches)} {noun}, "
        f"{manifest.window_count} ventanas; serie de {len(manifest.series.flights)} vuelos; "
        f"excluidos: {detail} -> {output / (manifest.municipality_code + '.json')}"
    )


def _series_failures(code: str, error: SeriesFailuresError) -> None:
    for stretch_id, vintage, error_type in error.failures:
        print(f"FALLO {stretch_id} vuelo {vintage}: {error_type}", file=sys.stderr)
    print(f"No se ha escrito el manifiesto de {code}.", file=sys.stderr)


def _imagenes_serie(args: argparse.Namespace) -> int:
    code: str = args.municipio
    try:
        requests_ = read_stretches(args.tramos, code)
    except StretchFileFormatError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 1
    use_case = build_series_use_case(args.cache, args.salida, args.sin_red)
    try:
        manifest = use_case.execute(code, requests_)
    except (MunicipalWindowLimitError, SeriesRequestLimitError) as error:
        print(f"ERROR {code}: {error}; no se ha pedido ni escrito nada", file=sys.stderr)
        return 1
    except DegenerateStretchError as error:
        print(f"ERROR {code}: tramo sin segmento medible: {error}", file=sys.stderr)
        return 1
    except SeriesFailuresError as error:
        _series_failures(code, error)
        return 1
    except (ManifestTooLargeError, OSError) as error:
        print(f"ERROR {code}: {error}; no se ha escrito el manifiesto", file=sys.stderr)
        return 1
    _print_series(manifest, args.salida, "tramos")
    return 0


def _imagenes_serie_indicios(args: argparse.Namespace) -> int:
    codes: list[str] = _scope_codes(args)
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible) o --ambito.", file=sys.stderr)
        return 2
    use_case = build_indicio_series_use_case(args.entrada, args.cache, args.salida, args.sin_red)
    failed = False
    for code in codes:
        try:
            manifest = use_case.execute(code)
        except (MunicipalWindowLimitError, SeriesRequestLimitError) as error:
            print(f"ERROR {code}: {error}; no se ha pedido ni escrito nada", file=sys.stderr)
            failed = True
        except (InternalReportRequiredError, DiscrepancyReportUnavailableError) as error:
            print(f"ERROR {error}; no se ha escrito nada", file=sys.stderr)
            failed = True
        except DiscrepancyFileFormatError as error:
            print(f"ERROR {code}: fichero corrupto {error.path}: {error.detail}", file=sys.stderr)
            failed = True
        except (DegenerateStretchError, InvalidConvergenceStretchError) as error:
            print(f"ERROR {code}: indicio sin trazo medible: {error}", file=sys.stderr)
            failed = True
        except SeriesFailuresError as error:
            _series_failures(code, error)
            failed = True
        except (ManifestTooLargeError, OSError) as error:
            print(f"ERROR {code}: {error}; no se ha escrito el manifiesto", file=sys.stderr)
            failed = True
        else:
            _print_series(manifest, args.salida, "indicios")
    return 1 if failed else 0


def build_historic_unit_use_case(
    curated: Path,
    cache: Path,
    offline: bool,
    repository: GeoreferenceRepositoryPort | None = None,
    http_get: HistoricHttpGet = historic_default_http_get,
    today: Callable[[], date] = _today,
) -> HistoricUnitUseCase:
    """Composition root de `historico ajuste|cargar` (historia #139, ADR 0044).

    `repository` solo hace falta para `cargar`; `ajuste` no usa la base."""
    return HistoricUnitUseCase(
        inputs=CuratedHistoricFiles(curated),
        images=IgnHistoricImageAdapter(
            raw_dir=cache, http_get=http_get, clock=today, offline=offline
        ),
        repository=repository,
    )


@contextmanager
def _georeference_repository() -> Iterator[GeoreferenceRepositoryPort]:
    connection = get_connection()
    try:
        yield PostgisGeoreferenceRepository(connection)
    finally:
        connection.close()


def _format_fit(
    spec: UnitSpec,
    image: WorkingImage,
    control_points: ControlPointSet,
    fit: GeoreferenceFit,
    verdict: Verdict,
) -> list[str]:
    points = control_points.points
    thresholds = unit_thresholds(spec)  # ADR 0110: por tipo (escala o umbral absoluto)
    loo_limit, max_limit = thresholds.loo_m, thresholds.max_residual_m
    quadrants = occupied_quadrants(points, spec.image_width_px, spec.image_height_px)
    lines = [
        f"unidad: {spec.unit_id}",
        f"documento: {spec.document_id}",
        *(["escala: indeterminada"] if spec.scale_denominator is None else []),
        f"imagen_sha256: {image.sha256}",
        f"puntos_sha256: {control_points.sha256}",
        f"candidatos: {len(points)}",
        f"retenidos: {fit.n_retained}",
        f"descartados: {len(points) - fit.n_retained}",
        f"cuadrantes: {quadrants}",
        f"rmse_m: {fit.rmse_m:.2f}",
        f"residuo_max_m: {fit.max_residual_m:.2f}",
        f"rmse_loo_m: {fit.loo_rmse_m:.2f}",
        f"umbral_rmse_loo_m: {loo_limit:.2f}",
        f"umbral_residuo_max_m: {max_limit:.2f}",
        "veredicto: aceptable"
        if verdict.ok
        else "veredicto: rechazada: " + "; ".join(verdict.reasons),
    ]
    retained = {p.point_id: p.retained for p in points}
    for residual in fit.residuals:
        state = "retenido" if retained[residual.point_id] else "descartado"
        loo = "-" if residual.loo_residual_m is None else f"{residual.loo_residual_m:.2f}"
        lines.append(f"{residual.point_id} {state} residuo_m={residual.residual_m:.2f} loo_m={loo}")
    return lines


def _historic_failure(error: Exception) -> str | None:
    """Motivo de un rechazo de la unidad, o `None` si el error no es de los esperados."""
    if isinstance(error, StaleApprovalError):
        return (
            "aprobación caducada: los puntos de control cambiaron; devolver a propuesto: "
            + ", ".join(error.trail_ids)
        )
    if isinstance(
        error,
        GeoreferenceRejectedError
        | RawImageMismatchError
        | WorkingImageUnavailableError
        | CuratedUnitNotFoundError
        | ValueError,
    ):
        return str(error)
    return None


def _historico_ajuste(args: argparse.Namespace) -> int:
    use_case = build_historic_unit_use_case(args.curated, args.cache, args.sin_red)
    try:
        assessment = use_case.assess(args.unit_id)
    except Exception as error:
        reason = _historic_failure(error)
        if reason is None:
            raise
        print(f"ERROR {args.unit_id}: {reason}", file=sys.stderr)
        return 1
    for line in _format_fit(
        assessment.spec,
        assessment.image,
        assessment.control_points,
        assessment.fit,
        assessment.verdict,
    ):
        print(line)
    if not assessment.verdict.ok:
        print(f"ERROR {args.unit_id}: " + "; ".join(assessment.verdict.reasons), file=sys.stderr)
        return 1
    return 0


def _historico_cargar(args: argparse.Namespace) -> int:
    try:
        with _georeference_repository() as repository:
            use_case = build_historic_unit_use_case(
                args.curated, args.cache, args.sin_red, repository
            )
            outcome = use_case.load(args.unit_id)
    except Exception as error:
        reason = _historic_failure(error)
        if reason is None:
            raise
        print(f"ERROR {args.unit_id}: {reason}; no se ha escrito nada", file=sys.stderr)
        return 1
    unit = outcome.unit
    for line in _format_fit(
        unit.spec, unit.image, unit.control_points, unit.fit, Verdict(ok=True, reasons=())
    ):
        print(line)
    sync = outcome.sync
    print(f"insertados: {len(sync.inserted)}")
    print(f"actualizados: {len(sync.updated)}")
    print(f"sin_cambios: {len(sync.unchanged)}")
    print(f"retirados: {len(sync.withdrawn)}")
    print(f"propuestos: {len(outcome.proposed)}")
    print(f"rechazados: {len(outcome.rejected)}")
    for trail_id, reason in outcome.extrapolated:
        print(f"extrapolado {trail_id}: {reason}")
    for attribution in outcome.attributions:
        print(f"atribucion: {attribution}")
    return 0


def build_evidence_use_case(
    curated: Path,
    cache: Path,
    cache_pnoa: Path,
    offline: bool,
    image_http_get: HistoricHttpGet = historic_default_http_get,
    pnoa_http_get: HttpGet = default_png_http_get,
    today: Callable[[], date] = _today,
    sleep: Callable[[float], None] = time.sleep,
) -> BuildTrailEvidenceUseCase:
    """Composition root de `historico evidencia` (historia #140, ADR 0043).

    Lee la entrada humana de `curated`, la imagen de trabajo de `cache` y pide PNOA en PNG a
    través de la caché cruda `cache_pnoa`. La evidencia se escribe junto a la entrada, en
    `curated/<unit_id>/evidencia/`. Con `offline=True` nada llama a la red."""
    fetcher = CachedRawFetcher(pnoa_http_get, cache_pnoa, today, sleep=sleep, offline=offline)
    return BuildTrailEvidenceUseCase(
        inputs=CuratedHistoricFiles(curated),
        images=IgnHistoricImageAdapter(cache, image_http_get, today, sleep=sleep, offline=offline),
        evidence=PngTrailEvidence(cache, curated, PnoaPngSource(fetcher)),
    )


def _historico_evidencia(args: argparse.Namespace) -> int:
    unit_id: str = args.unit_id
    use_case = build_evidence_use_case(args.curated, args.cache, args.cache_pnoa, args.sin_red)
    try:
        records = use_case.execute(unit_id)
    except GeoreferenceRejectedError as error:
        print(f"ERROR {unit_id}: {error}; no se ha escrito nada", file=sys.stderr)
        return 1
    except StaleApprovalError as error:
        print(
            f"ERROR {unit_id}: {error}; devuelve esos trazados a `propuesto` y regenera la "
            "evidencia; no se ha escrito nada",
            file=sys.stderr,
        )
        return 1
    except (
        CuratedUnitNotFoundError,
        RawImageMismatchError,
        WorkingImageUnavailableError,
        EvidenceImageFormatError,
        NotPngResponseError,
        RawCacheMissError,
        RawCacheCorruptError,
        requests.RequestException,
        ValueError,
        OSError,
    ) as error:
        print(f"ERROR {unit_id}: {error}", file=sys.stderr)
        return 1
    folder = args.curated / unit_id / "evidencia"
    for record in records:
        path = folder / f"{record.trail_id}.png"
        print(f"{record.trail_id}: {path} sha256={record.png_sha256}")
    print(f"{unit_id}: {len(records)} evidencias")
    return 0


def build_private_data_sync(data_root: Path) -> SyncPrivateDataUseCase:
    """Composition root de `datos-privados sincronizar` (historia #295, ADR 0059): el
    almacén sobre el `gh` del usuario y la zona local `data_root`. No crea nada."""
    return SyncPrivateDataUseCase(
        store=GhCliPrivateDataStore(PRIVATE_DATA_REPO),
        area=LocalPrivateDataArea(data_root),
    )


def _private_data_guard_active() -> bool:
    return any(name in os.environ for name in PRIVATE_DATA_ENV_GUARD)


def _private_repo_guard_active() -> bool:
    """Guarda de `datos-privados sincronizar` (historia #651) y de los tres importadores de
    decisiones (historia #708, ADR 0127): como `_private_data_guard_active`, salvo que
    `GITHUB_REPOSITORY` sea exactamente el repo privado (el workflow del propio privado).
    `datos-privados subir-paquetes` y `avisos` no la usan: siguen cerrados."""
    if not _private_data_guard_active():
        return False
    return os.environ.get("GITHUB_REPOSITORY") != PRIVATE_DATA_REPO


def build_package_publisher() -> PrivateDataPublisher:
    """Composition root del publicador de `datos-privados subir-paquetes` (historia #652)."""
    return GhCliPrivateDataPublisher(PRIVATE_DATA_REPO)


def _upload_today() -> date:
    return date.today()


def _upload_head_commit() -> str:
    return read_head_commit(Path("."))


def _print_package_upload(result: MunicipalUpload) -> None:
    code = result.municipality_code
    if result.status == "subido":
        print(
            f"{code}: subido {result.entry_id} "
            f"({result.packages} paquetes, {result.size_bytes} bytes)"
        )
    elif result.status == "sin_cambios":
        print(f"{code}: sin cambios")
    else:
        print(f"FALLO {code}: {result.reason}", file=sys.stderr)


def _datos_privados_subir_paquetes(args: argparse.Namespace) -> int:
    """Historia #652 (hija B de #649, ADR 0122): sube los paquetes de evidencia al repo
    privado. Solo local: con `CI` o `GITHUB_ACTIONS` definidas se niega sin excepción y antes
    de llamar a `gh` o a git. Los mensajes solo llevan recuentos."""
    if _private_data_guard_active():
        print(PRIVATE_UPLOAD_REFUSAL, file=sys.stderr)
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    codes = tuple(dict.fromkeys(args.municipio))
    try:
        commit = _upload_head_commit()
    except GitHeadError as error:
        print(str(error), file=sys.stderr)
        return 1
    try:
        results = run_package_upload(
            args.paquetes,
            args.paquetes_franjas,
            codes,
            commit,
            strips=args.fuente == "franjas",
        )
    except PrivateDataUnavailable:
        print(PRIVATE_UPLOAD_NO_ACCESS, file=sys.stderr)
        return 1
    for result in results:
        _print_package_upload(result)
    return 1 if any(result.status == "fallo" for result in results) else 0


def run_package_upload(
    packages: Path,
    strip_packages: Path,
    codes: tuple[str, ...],
    commit: str,
    *,
    strips: bool = False,
) -> tuple[MunicipalUpload, ...]:
    """Composition root de la subida de paquetes (`subir-paquetes` y `pasada-publicacion`)."""
    packages_root = strip_packages if strips else packages
    with tempfile.TemporaryDirectory(prefix="subir-paquetes-") as work:
        directory = FileBackofficeDeploymentDirectory(
            packages,
            Path("infra/revision-worker"),
            Path(work) / "despliegue",
            strip_packages_dir=strip_packages,
        )
        if strips:
            use_case = UploadEvidencePackagesUseCase(
                directory=directory,
                archiver=ReproducibleTarArchiver(recursive=True),
                publisher=build_package_publisher(),
                packages_root=packages_root,
                work_dir=Path(work),
                kind=STRIP_PACKAGES,
                validate=lambda _code, files: strip_package_set_problems(files),
                read=directory.read_strip_packages,
            )
        else:
            use_case = UploadEvidencePackagesUseCase(
                directory=directory,
                archiver=ReproducibleTarArchiver(),
                publisher=build_package_publisher(),
                packages_root=packages_root,
                work_dir=Path(work),
            )
        return use_case.execute(
            codes, day=_upload_today(), commit=commit, repository_url=REPOSITORY_URL
        )


TANDA_TRANSFER_UPLOAD_MISSING = (
    "los paquetes desplegados llevan traslados de tanda y los nuevos no: pasa trasladar-tanda"
)
TANDA_TRANSFER_UPLOAD_NO_DEPLOYED = (
    "AVISO sin paquetes desplegados locales: no se puede saber si faltan traslados de tanda; "
    "pasa `datos-privados sincronizar` si la tanda ya se desplegó"
)


def _tanda_transfer_upload_guard(
    deployed_dir: Path,
) -> Callable[[str, MunicipalPackageFiles], str | None]:
    """Guarda de `subir-paquetes-revision` (#1046): si los paquetes desplegados del municipio
    llevan `traslados_tanda.json` y los nuevos no, el municipio falla sin subir nada. Sin
    directorio desplegado local avisa una vez y sigue."""
    if not deployed_dir.is_dir():
        print(TANDA_TRANSFER_UPLOAD_NO_DEPLOYED, file=sys.stderr)
        return lambda _code, _files: None
    previous = FileBackofficeDeploymentDirectory(
        Path("sin-uso"),
        Path("sin-uso"),
        Path("sin-uso"),
        review_indicio_packages_dir=deployed_dir,
    )

    def guard(code: str, files: MunicipalPackageFiles) -> str | None:
        deployed = previous.read_review_indicio_packages(code)
        if (
            deployed is not None
            and deployed.tanda_transfers_state != "ausente"
            and files.tanda_transfers_state == "ausente"
        ):
            return TANDA_TRANSFER_UPLOAD_MISSING
        return None

    return guard


def _datos_privados_subir_paquetes_revision(args: argparse.Namespace) -> int:
    """Historia #989 (hija 3 de #970, ADR 0168): sube al repo privado los paquetes de indicios de
    las tandas en `revision` (fuente `backoffice_paquetes_revision`), para que el despliegue
    horario del backoffice los incluya. Solo local (misma guarda que `subir-paquetes`). Salidas:
    0 bien, 1 fallo o uso, 2 tanda que no está en `revision`. Sin `--municipio`: los municipios son
    los de la tanda."""
    if _private_data_guard_active():
        print(PRIVATE_UPLOAD_REFUSAL, file=sys.stderr)
        return 1
    refused = _reject_not_in_review(args.tanda)
    if refused is not None:
        return refused
    codes = tuple(dict.fromkeys(c for batch in args.tanda for c in review_batch_codes(batch)))
    try:
        commit = _upload_head_commit()
    except GitHeadError as error:
        print(str(error), file=sys.stderr)
        return 1
    root: Path = args.paquetes_indicios_revision
    with tempfile.TemporaryDirectory(prefix="subir-paquetes-revision-") as work:
        directory = FileBackofficeDeploymentDirectory(
            Path(work) / "sin-candidatos",
            Path("infra/revision-worker"),
            Path(work) / "despliegue",
            review_indicio_packages_dir=root,
        )
        use_case = UploadEvidencePackagesUseCase(
            directory=directory,
            archiver=ReproducibleTarArchiver(),
            publisher=build_package_publisher(),
            packages_root=root,
            work_dir=Path(work),
            kind=REVIEW_PACKAGES,
            validate=indicio_package_set_problems,
            read=directory.read_review_indicio_packages,
            guard=_tanda_transfer_upload_guard(args.anterior),
        )
        try:
            results = use_case.execute(
                codes, day=_upload_today(), commit=commit, repository_url=REPOSITORY_URL
            )
        except PrivateDataUnavailable:
            print(PRIVATE_UPLOAD_NO_ACCESS, file=sys.stderr)
            return 1
    for result in results:
        _print_package_upload(result)
    return 1 if any(result.status == "fallo" for result in results) else 0


def _datos_privados_subir_entrada_publicacion(args: argparse.Namespace) -> int:
    """Historia #830 (hija A de #823, ADR 0146): sube al repo privado la entrada de publicación
    de un municipio (espejo de `data/derived/` con manifiesto) y, con `--historico`, la caché
    `data/raw/ign_planimetrias`. Paso de la pasada de publicación de la sesión local, tras
    `publicar-*`. Misma guarda que `subir-paquetes`: con `CI` o `GITHUB_ACTIONS` definidas se
    niega antes de llamar a `gh` o a git. Las salidas solo llevan recuentos."""
    if _private_data_guard_active():
        print(PRIVATE_UPLOAD_REFUSAL, file=sys.stderr)
        return 1
    if not args.municipio and not args.historico:
        print("Indica --municipio <ine> (repetible) o --historico", file=sys.stderr)
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    codes = tuple(dict.fromkeys(args.municipio))
    try:
        commit = _upload_head_commit()
    except GitHeadError as error:
        print(str(error), file=sys.stderr)
        return 1
    try:
        results = run_publication_input_upload(
            args.derivados,
            args.publicado,
            args.cache_historico,
            codes,
            commit,
            historic=args.historico,
        )
    except PrivateDataUnavailable:
        print(PRIVATE_UPLOAD_NO_ACCESS, file=sys.stderr)
        return 1
    for result in results:
        _print_publication_input_upload(result)
    return 1 if any(result.status == "fallo" for result in results) else 0


def run_publication_input_upload(
    derived: Path,
    published: Path,
    historic_cache: Path,
    codes: tuple[str, ...],
    commit: str,
    *,
    historic: bool = False,
) -> list[MunicipalUpload]:
    """Composition root de la subida de entradas (`subir-entrada-publicacion` y
    `pasada-publicacion`)."""
    results: list[MunicipalUpload] = []
    with tempfile.TemporaryDirectory(prefix="subir-entrada-publicacion-") as work:
        use_case = UploadPublicationInputsUseCase(
            files=LocalPublicationInputFiles(derived, published, historic_cache),
            archiver=ReproducibleTarArchiver(recursive=True),
            publisher=build_package_publisher(),
            historic_root=historic_cache,
            work_dir=Path(work),
        )
        day = _upload_today()
        results.extend(
            use_case.execute(codes, day=day, commit=commit, repository_url=REPOSITORY_URL)
        )
        if historic:
            results.append(
                use_case.execute_historic(day=day, commit=commit, repository_url=REPOSITORY_URL)
            )
    return results


def _print_publication_input_upload(result: MunicipalUpload) -> None:
    label = result.municipality_code
    if result.status == "subido":
        what = "ficheros" if label == HISTORIC_LABEL else "miembros"
        print(
            f"{label}: subido {result.entry_id} ({result.packages} {what}, "
            f"{result.size_bytes} bytes)"
        )
    elif result.status == "sin_cambios":
        print(f"{label}: sin cambios")
    else:
        print(f"FALLO {label}: {result.reason}", file=sys.stderr)


def _datos_privados_subir_cruces(args: argparse.Namespace) -> int:
    """Historia #748 (ADR 0131 §4): sube al repo privado el fichero interno de cruces con
    infraestructura de #745. Misma guarda que `subir-paquetes`: con `CI` o `GITHUB_ACTIONS`
    definidas se niega antes de llamar a `gh` o a git. Las salidas solo llevan recuentos."""
    if _private_data_guard_active():
        print(PRIVATE_UPLOAD_REFUSAL, file=sys.stderr)
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    codes = tuple(dict.fromkeys(args.municipio))
    try:
        commit = _upload_head_commit()
    except GitHeadError as error:
        print(str(error), file=sys.stderr)
        return 1
    try:
        results = run_crossing_upload(args.cruces, codes, commit)
    except PrivateDataUnavailable:
        print(PRIVATE_UPLOAD_NO_ACCESS, file=sys.stderr)
        return 1
    for result in results:
        _print_crossing_upload(result)
    return 1 if any(result.status == "fallo" for result in results) else 0


def run_crossing_upload(
    crossings: Path, codes: tuple[str, ...], commit: str
) -> tuple[MunicipalUpload, ...]:
    """Composition root de la subida de cruces (`subir-cruces` y `pasada-publicacion`)."""
    with tempfile.TemporaryDirectory(prefix="subir-cruces-") as work:
        use_case = UploadInfrastructureCrossingsUseCase(
            source=JsonInfrastructureCrossingReader(crossings),
            publisher=build_package_publisher(),
            crossings_root=crossings,
            work_dir=Path(work),
        )
        return use_case.execute(
            codes, day=_upload_today(), commit=commit, repository_url=REPOSITORY_URL
        )


def _print_crossing_upload(result: MunicipalUpload) -> None:
    code = result.municipality_code
    if result.status == "subido":
        print(
            f"{code}: subido {result.entry_id} "
            f"({result.packages} cruces, {result.size_bytes} bytes)"
        )
    elif result.status == "sin_cambios":
        print(f"{code}: sin cambios")
    else:
        print(f"FALLO {code}: {result.reason}", file=sys.stderr)


def _source_argument(value: str) -> str:
    if not SOURCE_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("fuente no válida (^[a-z0-9_]{1,64}$)")
    return value


def _print_sync_summary(summary: SyncSummary) -> None:
    for result in summary.results:
        reason = f" ({result.reason})" if result.reason else ""
        print(f"{result.entry_id}: {result.outcome.value}{reason}")
    print(
        f"resumen: {summary.downloaded} descargados, {summary.present} ya estaban, "
        f"{summary.skipped} saltados, {summary.failed} fallidos"
    )


def _print_raw_verdict(verdict: LotVerdict) -> None:
    if verdict.fit:
        print(
            f"{verdict.label}: apto ({verdict.files} ficheros, {verdict.size_bytes} bytes, "
            f"{verdict.tables} tablas DBF revisadas, {verdict.covered_sets} juegos de "
            f"volúmenes cubiertos, {verdict.hidden} ocultos excluidos)"
        )
    for problem in verdict.problems:
        print(f"NO APTO {verdict.label}: {problem}")


def _datos_privados_comprobar_fuente(args: argparse.Namespace) -> int:
    """Historia #981 (hija A de #967, ADR 0167): comprueba sin red ni `gh` que un lote de
    descarga manual no trae titularidad y cabe en el repo privado y en FAT32. Solo lee
    `--crudos`; funciona igual con `CI` definida porque no toca nada privado."""
    source = RAW_SOURCES[args.fuente]
    lots = tuple(args.lote)
    if lots and source.lot_mode is LotMode.WHOLE:
        print("--lote: la fuente tiene un lote único", file=sys.stderr)
        return 2
    if not all(LOT_NAME_RE.fullmatch(lot) for lot in lots):
        print("--lote: nombre no válido (^[A-Za-z0-9_-]{1,40}$)", file=sys.stderr)
        return 2
    use_case = CheckRawSourceUseCase(LocalRawSourceDirectory(args.crudos))
    verdicts = use_case.execute(source, lots)
    if not verdicts:
        print(f"{source.id}: no hay lotes en {args.crudos / source.root}", file=sys.stderr)
        return 1
    for verdict in verdicts:
        _print_raw_verdict(verdict)
    return 0 if all(verdict.fit for verdict in verdicts) else 1


def _datos_privados_sincronizar(args: argparse.Namespace) -> int:
    if _private_repo_guard_active():
        print(PRIVATE_DATA_REFUSAL, file=sys.stderr)
        return 1
    replaced_root: str | None = args.sustituidas
    if replaced_root is not None:
        parts = PurePosixPath(replaced_root).parts
        if not args.fuente:
            print("--sustituidas exige --fuente", file=sys.stderr)
            return 2
        if not parts or PurePosixPath(replaced_root).is_absolute() or ".." in parts:
            print("--sustituidas: ruta relativa a --datos, sin '..'", file=sys.stderr)
            return 2
    use_case = build_private_data_sync(args.datos)
    sources = frozenset(args.fuente) if args.fuente else None
    try:
        if replaced_root is None:
            summary = use_case.execute(sources)
        else:
            summary = use_case.execute(sources, replaced_root)
    except PrivateDataUnavailable:
        print(PRIVATE_DATA_NO_ACCESS)
        return 0
    except PrivateCatalogError as error:
        print(f"catálogo no válido: {error}", file=sys.stderr)
        return 1
    except PrivateDataStoreError:
        print(PRIVATE_DATA_STORE_FAILURE, file=sys.stderr)
        return 1
    _print_sync_summary(summary)
    return 1 if summary.failed else 0


NOTICES_ENV_GUARD = ("CI", "GITHUB_ACTIONS", "CLAUDECODE")
NOTICES_REFUSAL = "los comandos de avisos solo los lanza una moderadora desde su equipo"
"""`avisos` (historia #428, ADR 0099) se niega, antes de leer credenciales, si cualquier variable
de `NOTICES_ENV_GUARD` está definida (aunque vacía): las fotos y el correo no pueden llegar a
Actions ni a una sesión de Claude Code (un tercero distinto de Cloudflare)."""
NOTICES_PUBLIC_URL_ENV = "PASO_COMUN_AVISOS_URL_PUBLICA"


def _notices_today() -> date:
    return date.today()


def _notices_now() -> datetime:
    return datetime.now(UTC)


def _build_notice_store(config: R2Config) -> NoticeStore:
    return R2NoticeStore(config, requests.Session(), _notices_now)


def build_notice_moderation(
    args: argparse.Namespace, store: NoticeStore, config: R2Config
) -> ModerateNoticesUseCase:
    """Composition root de `avisos` (historia #428, ADR 0099)."""
    return ModerateNoticesUseCase(
        store=store,
        redactor=PillowPhotoRedactor(),
        workspace=LocalModerationWorkspace(args.datos),
        roster=CuratedModeratorRoster(args.curated / "moderadoras.json"),
        trails=SitePublishedTrailIds(args.sitio),
        new_public_id=new_notice_public_id,
        new_photo_name=new_photo_name,
        public_base_url=config.public_base_url,
    )


def _print_moderation(result: ModerationResult) -> int:
    for line in result.lines:
        print(line)
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 1


def _print_expiry(result: ExpiryResult) -> int:
    for line in result.lines:
        print(line)
    for error in result.errors:
        print(error, file=sys.stderr)
    return 0 if result.ok else 1


def _avisos(args: argparse.Namespace) -> int:
    if any(name in os.environ for name in NOTICES_ENV_GUARD):
        print(NOTICES_REFUSAL, file=sys.stderr)
        return 1
    try:
        config = R2Config.from_env(os.environ)
    except MissingR2Settings as missing:
        names = ", ".join(missing.names)
        print(f"faltan o no valen estas variables de entorno: {names}", file=sys.stderr)
        return 1
    command: str = args.avisos_command
    if command == "aprobar" and config.public_base_url is None:
        print(f"falta la variable de entorno {NOTICES_PUBLIC_URL_ENV}", file=sys.stderr)
        return 1
    today = _notices_today()
    if command in ("caducidad", "borrar", "verificar"):
        expiry = ExpireNoticesUseCase(
            store=_build_notice_store(config), trails=SitePublishedTrailIds(args.sitio)
        )
        if command == "borrar":
            return _print_expiry(expiry.delete_on_request(args.codigo, today))
        if command == "verificar":
            return _print_expiry(expiry.verify(today))
        return _print_expiry(expiry.apply(today) if args.aplicar else expiry.preview(today))
    use_case = build_notice_moderation(args, _build_notice_store(config), config)
    if command == "listar":
        return _print_moderation(use_case.list_pending(today))
    if command == "revisar":
        return _print_moderation(use_case.review(args.codigo))
    if command == "tapar":
        return _print_moderation(use_case.redact(args.codigo))
    if command == "aprobar":
        return _print_moderation(use_case.approve(args.codigo, args.moderador, today))
    return _print_moderation(
        use_case.reject(args.codigo, args.moderador, RejectionReason(args.motivo), today)
    )


DEFAULT_INTERNAL_CANDIDATES = Path("data/derived/candidatos/interno")


def build_candidate_fingerprints(
    candidates_dir: Path | None, packages_dir: Path | None
) -> CandidateFingerprintSource:
    """Fuente de huellas de los importadores (historia #708, ADR 0127): los índices de los
    paquetes si se da `packages_dir`; si no, el fichero interno de candidatos."""
    if packages_dir is not None:
        return EvidenceIndexFingerprints(packages_dir)
    return InternalCandidateFingerprints(
        GeoJsonCutCandidateReader(candidates_dir or DEFAULT_INTERNAL_CANDIDATES)
    )


_COMMIT_HEX_RE = re.compile(r"[0-9a-f]{40}")

SUMMARY_UNDER_PROTECTED = (
    "--resumen y --salida no pueden estar bajo site/ ni bajo curated/: el resumen y el cuerpo "
    "de la PR son internos"
)


def _under_protected_dir(path: Path, curated: Path | None = None) -> bool:
    """`path` cae bajo `site/` o `curated/` (o bajo el `--curated` dado). No lee nada."""
    resolved = path.resolve()
    roots = [Path("site").resolve(), Path("curated").resolve()]
    if curated is not None:
        roots.append(curated.resolve())
    return any(resolved == root or root in resolved.parents for root in roots)


def _stale_line(stale: Sequence[str], missing: Sequence[str]) -> str:
    return f"  caducadas={len(stale)} ausentes={len(missing)}"


def _municipal_summary(
    code: str,
    counts: ImportCounts,
    files: int,
    stale: Sequence[str],
    missing: Sequence[str],
) -> MunicipalSummary:
    return MunicipalSummary(
        code=code,
        status="importado",
        new=counts.new,
        updated=counts.updated,
        unchanged=counts.unchanged,
        kept=counts.kept,
        files=files,
        stale=tuple(stale),
        missing=tuple(missing),
    )


def _write_import_summary(
    importer: Importer,
    path: Path | None,
    imported: Sequence[MunicipalSummary],
    failed_codes: Sequence[str],
) -> None:
    """Escribe el `resumen_importacion@1` si se pidió; un fallo de escritura avisa sin valores."""
    if path is None:
        return
    municipalities = sorted(
        [*imported, *(MunicipalSummary(code, "fallo") for code in failed_codes)],
        key=lambda m: m.code,
    )
    try:
        ImportSummaryFiles().write(ImportSummary(importer, tuple(municipalities)), path)
    except (OSError, ImportSummaryFileError, InvalidImportSummaryError) as error:
        print(f"ERROR: no se pudo escribir el resumen: {error}", file=sys.stderr)


def _cuerpo_pr_decisiones(args: argparse.Namespace) -> int:
    """`cuerpo-pr-decisiones` (historia #709): resúmenes de importación -> cuerpo de la PR de
    decisiones. Sin red, sin guarda de entorno: no lee nada privado."""
    if not _COMMIT_HEX_RE.fullmatch(args.commit):
        print("--commit: 40 caracteres hexadecimales esperados", file=sys.stderr)
        return 1
    if not args.resumen:
        print("cuerpo-pr-decisiones necesita al menos un --resumen", file=sys.stderr)
        return 1
    if _under_protected_dir(args.salida):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    summaries: list[ImportSummary] = []
    for path in args.resumen:
        try:
            summaries.append(ImportSummaryFiles().read(path))
        except ImportSummaryFileError as error:
            print(f"ERROR: resumen no válido: {error.detail}", file=sys.stderr)
            return 1
    try:
        body = decision_pr_body(summaries, args.commit)
    except InvalidDecisionPrBodyError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    try:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(body, encoding="utf-8")
    except OSError:
        print("ERROR: no se pudo escribir el cuerpo", file=sys.stderr)
        return 1
    print(f"cuerpo: {len(body)} caracteres -> {args.salida}")
    return 0


def _republicar_decisiones(args: argparse.Namespace) -> int:
    """`republicar-decisiones` (historia #831, ADR 0146): republica tramos a verificar e
    indicios de cada municipio desde su entrada de publicación si solo cambia lo que sale de las
    decisiones. Por municipio y en secuencia; sin red, privado, reloj ni LLM."""
    from parcel_intel.adapters.published_tree import FilePublicationInputSource, FilePublishedTree
    from parcel_intel.application.republish_decisions import RepublishDecisionsUseCase
    from parcel_intel.cli.republicacion import CommandPublicationRehearsal
    from parcel_intel.domain.republication_summary import (
        MunicipalRepublicationSummary,
        summary_document,
    )

    codes: list[str] = []
    codes.extend(code for code in args.municipio if code not in codes)
    if not codes:
        print("Indica --municipio <INE> (repetible).", file=sys.stderr)
        return 2
    if args.resumen is not None and _under_protected_dir(args.resumen):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    use_case = RepublishDecisionsUseCase(
        FilePublicationInputSource(args.entradas),
        FilePublishedTree(args.publicado),
        CommandPublicationRehearsal(
            args.entradas, args.publicado, args.cache_historico, args.curated
        ),
        # Los rechazos vigentes sobre la revisable del ensayo (#871, ADR 0153 §4), con el mismo
        # régimen que `publicar-discrepancias`.
        CuratedIndicioReviewFiles(
            args.curated / "indicios", args.curated / "candidatos" / "revisoras.json"
        ),
    )
    result = use_case.execute(codes)
    for item in result.municipalities:
        code = item.municipality_code
        counts = item.counts
        if item.status == "fallo":
            print(
                f"FALLO {code}: derivados distintos de los publicados ({item.reason})",
                file=sys.stderr,
            )
        elif item.status == "sin_cambios":
            print(f"{code}: sin cambios")
        else:
            print(
                f"{code}: republicado ({item.files_written} ficheros; "
                f"revisados {counts.reviewed}, retirados por revisión {counts.withdrawn}, "
                f"informativos {counts.informative}, marcas de campo {counts.field_marks}, "
                f"tramos a verificar {counts.stretches})"
            )
    if args.resumen is not None:
        document = summary_document(
            [
                MunicipalRepublicationSummary(
                    i.municipality_code, i.status, i.reason, i.files_written, i.counts
                )
                for i in result.municipalities
            ]
        )
        try:
            args.resumen.parent.mkdir(parents=True, exist_ok=True)
            args.resumen.write_bytes(document)
        except OSError:
            print("ERROR: no se pudo escribir el resumen", file=sys.stderr)
    return 1 if result.failed else 0


def build_publication_git() -> GitWorkspace:
    return SubprocessGitWorkspace(Path("."))


def build_republication_launcher() -> RepublicationLauncher:
    return GhCliRepublicationLauncher(PRIVATE_DATA_REPO)


def _pasada_publicacion(args: argparse.Namespace) -> int:
    """Historia #1096: la pasada de publicación en un solo comando. Solo local: con `CI` o
    `GITHUB_ACTIONS` definidas se niega sin excepción y antes de llamar a `gh` o a git."""
    if _private_data_guard_active():
        print(PRIVATE_UPLOAD_REFUSAL, file=sys.stderr)
        return 1
    published = published_codes()
    codes = tuple(dict.fromkeys(args.municipio)) or published
    if not all(code in published for code in codes):
        print("--municipio: código INE de un municipio publicado esperado", file=sys.stderr)
        return 1
    from parcel_intel.cli.pasada import CliPublicationSteps

    if review_batch_ids():
        print(
            f"AVISO hay tandas en revisión ({', '.join(review_batch_ids())}): no entran en esta "
            "pasada; siguen su runbook (docs/runbook-backoffice.md, «Tanda en revisión»)"
        )
    use_case = PublicationPassUseCase(
        build_publication_git(),
        CliPublicationSteps(),
        build_republication_launcher(),
        report=lambda line: print(line, flush=True),
        report_error=lambda line: print(line, file=sys.stderr, flush=True),
        no_access_message=PRIVATE_UPLOAD_NO_ACCESS,
    )
    return use_case.execute(codes)


def _cuerpo_pr_republicacion(args: argparse.Namespace) -> int:
    """`cuerpo-pr-republicacion` (historia #831): `republicacion@2` (#871) -> cuerpo de la PR. Texto
    fijo y recuentos; sin red ni guarda de entorno."""
    from parcel_intel.domain.republication_summary import (
        InvalidRepublicationSummaryError,
        parse_summary,
        republication_pr_body,
    )

    if not _COMMIT_HEX_RE.fullmatch(args.commit):
        print("--commit: 40 caracteres hexadecimales esperados", file=sys.stderr)
        return 1
    if _under_protected_dir(args.salida) or _under_protected_dir(args.resumen):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    try:
        items = parse_summary(args.resumen.read_bytes())
        body = republication_pr_body(items, args.commit)
    except InvalidRepublicationSummaryError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    except OSError:
        print("ERROR: no se pudo leer el resumen", file=sys.stderr)
        return 1
    try:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(body, encoding="utf-8")
    except OSError:
        print("ERROR: no se pudo escribir el cuerpo", file=sys.stderr)
        return 1
    print(f"cuerpo: {len(body)} caracteres -> {args.salida}")
    return 0


def build_import_decisions(
    curated: Path, candidates_dir: Path | None, packages_dir: Path | None = None
) -> ImportBackofficeDecisionsUseCase:
    """Composition root de `importar-decisiones` (historia #418, ADR 0094)."""
    return ImportBackofficeDecisionsUseCase(
        exports=BackofficeExportFiles(),
        candidates=build_candidate_fingerprints(candidates_dir, packages_dir),
        reviews=CuratedCandidateReviewFiles(curated),
        sink=CuratedReviewerFilesWriter(curated),
    )


def _print_import_result(
    result: ImportResult, curated: Path, stale_policy: StalePolicy = "fallar"
) -> None:
    for failed_entry in result.failed_entries:
        print(f"FALLO entrada {failed_entry.position}: {failed_entry.reason}", file=sys.stderr)
    for failed in result.failed_municipalities:
        print(f"FALLO {failed.municipality_code}: {failed.reason}", file=sys.stderr)
    for item in result.imported:
        counts = item.counts
        directory = curated / item.municipality_code / "revisiones"
        print(
            f"{item.municipality_code}: {item.decisions} decisiones, "
            f"{item.files_written} ficheros -> {directory}/"
        )
        print(
            f"  nuevas={counts.new} actualizadas={counts.updated} "
            f"sin_cambios={counts.unchanged} conservadas={counts.kept}"
        )
        if stale_policy == "informar":
            print(_stale_line(item.stale, item.missing))
        for qualifier, count in item.qualifiers:  # #760 indicios, #839 candidatos
            print(f"  {count} con calificativo {qualifier}")
        for reason, count in item.rejection_reasons:  # #1047: solo indicios y solo los presentes
            print(f"  {count} con motivo de rechazo {reason}")
        for warning in item.warnings:
            print(warning)


def _importar_decisiones(args: argparse.Namespace) -> int:
    if _private_repo_guard_active():
        print(IMPORT_DECISIONS_REFUSAL, file=sys.stderr)
        return 1
    if args.entrada_candidatos is not None and args.paquetes_candidatos is not None:
        print(CANDIDATE_SOURCES_CLASH, file=sys.stderr)
        return 1
    if not args.municipio or not args.entrada:
        print(
            "importar-decisiones necesita al menos un --municipio y una --entrada",
            file=sys.stderr,
        )
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if args.resumen is not None and _under_protected_dir(args.resumen, args.curated):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    use_case = build_import_decisions(
        args.curated, args.entrada_candidatos, args.paquetes_candidatos
    )
    result = use_case.execute(args.municipio, args.entrada, args.caducadas)
    _print_import_result(result, args.curated, args.caducadas)
    _write_import_summary(
        "candidatos",
        args.resumen,
        [
            _municipal_summary(i.municipality_code, i.counts, i.files_written, i.stale, i.missing)
            for i in result.imported
        ],
        [f.municipality_code for f in result.failed_municipalities],
    )
    return 0 if result.ok() else 1


def build_import_indicio_decisions(
    curated: Path,
    roster_path: Path,
    published_dir: Path,
    revisables_dir: Path | None = None,
) -> ImportIndicioDecisionsUseCase:
    """Composition root de `importar-decisiones-indicios` (historia #566, ADR de #513 §9)."""
    return ImportIndicioDecisionsUseCase(
        exports=IndicioExportFiles(),
        published=build_indicio_source(published_dir, revisables_dir),
        reviews=CuratedIndicioReviewFiles(curated, roster_path),
        sink=CuratedIndicioReviewerFilesWriter(curated),
    )


def _importar_decisiones_indicios(args: argparse.Namespace) -> int:
    if _private_repo_guard_active():
        print(IMPORT_INDICIO_DECISIONS_REFUSAL, file=sys.stderr)
        return 1
    if not args.municipio or not args.entrada:
        print(
            "importar-decisiones-indicios necesita al menos un --municipio y una --entrada",
            file=sys.stderr,
        )
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if is_candidates_directory(args.curated):
        print(
            "--curated no puede ser un directorio candidatos ni estar dentro de uno: las "
            "decisiones de indicios no se escriben bajo curated/candidatos/",
            file=sys.stderr,
        )
        return 1
    if args.resumen is not None and _under_protected_dir(args.resumen, args.curated):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    use_case = build_import_indicio_decisions(
        args.curated, args.revisoras, args.publicado, args.revisables
    )
    result = use_case.execute(args.municipio, args.entrada, args.caducadas)
    _print_import_result(result, args.curated, args.caducadas)
    _write_import_summary(
        "indicios",
        args.resumen,
        [
            _municipal_summary(i.municipality_code, i.counts, i.files_written, i.stale, i.missing)
            for i in result.imported
        ],
        [f.municipality_code for f in result.failed_municipalities],
    )
    return 0 if result.ok() else 1


def build_import_strip_decisions(
    curated: Path,
    roster_path: Path,
    packages_dir: Path | None,
    derived_dir: Path = Path("data/derived"),
    width_dir: Path = Path("data/derived/estrechamiento/interno"),
    occupation_dir: Path = Path("data/derived/ocupacion/interno"),
    parcel_strip_dir: Path = Path("data/derived/parcela_franja/interno"),
    withdrawn_dir: Path = DEFAULT_WITHDRAWN_DIR,
    published_dir: Path = DEFAULT_STRIP_PUBLISHED_DIR,
) -> ImportStripDecisionsUseCase:
    """Composition root de `importar-decisiones-franja` (historia #775, ADR de #769): las huellas
    vienen del índice de paquetes si se da `packages_dir`; si no, de los ficheros internos. Desde
    #785 (ADR 0138 §6) las de los trozos retirados vienen del mismo índice o, en local, de
    `withdrawn_dir` y `published_dir` (solo se leen si la exportación trae trozos)."""
    fingerprints: StripFingerprintSource
    withdrawn_fingerprints: StripFingerprintSource | None = None
    if packages_dir is not None:
        fingerprints = StripIndexFingerprints(packages_dir)
    else:
        listing = build_strip_review_use_case(
            curated, roster_path, derived_dir, width_dir, occupation_dir, parcel_strip_dir
        )
        fingerprints = ListedStripFingerprints(listing)
        withdrawn_fingerprints = ListedWithdrawnStripFingerprints(
            listing,
            JsonWithdrawnPiecesReader(withdrawn_dir),
            PublishedIndicioFileReader(published_dir),
            GeoJsonLivestockTrailPiecesReader(derived_dir / "vias_pecuarias"),
            _trail_layer_reader(derived_dir),
        )
    return ImportStripDecisionsUseCase(
        exports=StripExportFiles(),
        fingerprints=fingerprints,
        reviews=CuratedStripReviewFiles(curated, roster_path),
        sink=CuratedStripReviewerFilesWriter(curated),
        withdrawn_reviews=CuratedWithdrawnStripReviewFiles(curated, roster_path),
        withdrawn_fingerprints=withdrawn_fingerprints,
    )


def _importar_decisiones_franja(args: argparse.Namespace) -> int:
    if _private_repo_guard_active():
        print(IMPORT_STRIP_DECISIONS_REFUSAL, file=sys.stderr)
        return 1
    internal = (
        args.capas,
        args.estrechamiento,
        args.ocupacion,
        args.parcela_franja,
        args.retirados,
        args.publicado,
    )
    if args.paquetes_franjas is not None and any(path is not None for path in internal):
        print(STRIP_SOURCES_CLASH, file=sys.stderr)
        return 1
    if not args.municipio or not args.entrada:
        print(
            "importar-decisiones-franja necesita al menos un --municipio y una --entrada",
            file=sys.stderr,
        )
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if is_strip_protected_directory(args.curated):
        print(
            "--curated no puede ser un directorio candidatos, indicios ni campo ni estar dentro "
            "de uno: las decisiones de franjas no se escriben bajo curated/candidatos/, "
            "curated/indicios/ ni campo/",
            file=sys.stderr,
        )
        return 1
    if args.resumen is not None and _under_protected_dir(args.resumen, args.curated):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    use_case = build_import_strip_decisions(
        args.curated,
        args.revisoras,
        args.paquetes_franjas,
        args.capas or Path("data/derived"),
        args.estrechamiento or Path("data/derived/estrechamiento/interno"),
        args.ocupacion or Path("data/derived/ocupacion/interno"),
        args.parcela_franja or Path("data/derived/parcela_franja/interno"),
        args.retirados or DEFAULT_WITHDRAWN_DIR,
        args.publicado or DEFAULT_STRIP_PUBLISHED_DIR,
    )
    result = use_case.execute(args.municipio, args.entrada, args.caducadas)
    _print_import_result(result, args.curated, args.caducadas)
    _write_import_summary(
        "franjas",
        args.resumen,
        [
            _municipal_summary(
                i.municipality_code,
                i.counts,
                i.files_written,
                [f"franjas/{k}" for k in i.stale],
                [f"franjas/{k}" for k in i.missing],
            )
            for i in result.imported
        ],
        [f.municipality_code for f in result.failed_municipalities],
    )
    return 0 if result.ok() else 1


def build_import_field_checks(
    curated: Path,
    published_dir: Path,
    candidates_dir: Path | None,
    packages_dir: Path | None = None,
    revisables_dir: Path | None = None,
) -> ImportFieldChecksUseCase:
    """Composition root de `importar-campo` (historia #658, ADR 0123 §6)."""
    return ImportFieldChecksUseCase(
        exports=FieldCheckExportFiles(),
        published=build_indicio_source(published_dir, revisables_dir),
        candidates=build_candidate_fingerprints(candidates_dir, packages_dir),
        checks=CuratedFieldCheckFiles(curated),
        sink=CuratedFieldCheckFilesWriter(curated),
    )


def _print_field_import_result(
    result: FieldImportResult, curated: Path, stale_policy: StalePolicy = "fallar"
) -> None:
    for failed_entry in result.failed_entries:
        print(f"FALLO entrada {failed_entry.position}: {failed_entry.reason}", file=sys.stderr)
    for failed in result.failed_municipalities:
        print(f"FALLO {failed.municipality_code}: {failed.reason}", file=sys.stderr)
    for item in result.imported:
        counts = item.counts
        print(
            f"{item.municipality_code}: {item.records} registros, "
            f"{item.files_written} ficheros -> {curated / item.municipality_code}/"
        )
        print(
            f"  nuevas={counts.new} actualizadas={counts.updated} "
            f"sin_cambios={counts.unchanged} conservadas={counts.kept}"
        )
        if stale_policy == "informar":
            print(_stale_line(item.stale, item.missing))
        print(
            f"  fotos: {item.with_photos} registros con foto en el registro privado "
            f"(umbral {FIELD_PHOTOS_REVIEW_THRESHOLD}; ADR de #514 §7)"
        )
        if item.with_photos >= FIELD_PHOTOS_REVIEW_THRESHOLD:
            print("  REVISAR el almacenamiento de las fotos (ADR de #514 §7)")
        for warning in item.warnings:
            print(warning)


def _importar_campo(args: argparse.Namespace) -> int:
    if _private_repo_guard_active():
        print(IMPORT_FIELD_CHECKS_REFUSAL, file=sys.stderr)
        return 1
    if args.entrada_candidatos is not None and args.paquetes_candidatos is not None:
        print(CANDIDATE_SOURCES_CLASH, file=sys.stderr)
        return 1
    if not args.municipio or not args.entrada:
        print(
            "importar-campo necesita al menos un --municipio y una --entrada",
            file=sys.stderr,
        )
        return 1
    if not all(MUNICIPALITY_RE.fullmatch(code) for code in args.municipio):
        print("--municipio: código INE de 5 dígitos esperado", file=sys.stderr)
        return 1
    if is_protected_directory(args.curated):
        print(
            "--curated no puede ser un directorio candidatos ni indicios ni estar dentro de "
            "uno: las comprobaciones de campo no se escriben bajo curated/candidatos/ ni "
            "curated/indicios/",
            file=sys.stderr,
        )
        return 1
    if args.resumen is not None and _under_protected_dir(args.resumen, args.curated):
        print(SUMMARY_UNDER_PROTECTED, file=sys.stderr)
        return 1
    use_case = build_import_field_checks(
        args.curated,
        args.publicado,
        args.entrada_candidatos,
        args.paquetes_candidatos,
        args.revisables,
    )
    result = use_case.execute(args.municipio, args.entrada, args.caducadas)
    _print_field_import_result(result, args.curated, args.caducadas)
    _write_import_summary(
        "campo",
        args.resumen,
        [
            _municipal_summary(i.municipality_code, i.counts, i.files_written, i.stale, i.missing)
            for i in result.imported
        ],
        [f.municipality_code for f in result.failed_municipalities],
    )
    return 0 if result.ok() else 1


def _historico_imagen_pdf(args: argparse.Namespace) -> int:
    """`historico imagen-pdf` (historia #537, ADR 0110): coloca en la caché la imagen de una
    página del PDF de Loup o de Aguirre. Sin red ni LLM; la salida solo lleva huellas, la
    página y los píxeles (nunca texto del PDF, rutas ni nada bajo `site/` o `curated/`)."""
    try:
        page = parse_page(args.pagina)
        placed = place_page_image(
            args.pdf, DOCUMENT_OPTIONS[args.documento], page, args.hoja, args.cache
        )
    except (SheetPdfFormatError, SheetSourceUnavailableError, RawImageMismatchError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"unidad: {placed.unit_id}")
    print(f"página: {placed.page}")
    print(f"pdf_sha256: {placed.pdf_sha256}")
    print(f"imagen_sha256: {placed.image_sha256}")
    print(f"imagen: {placed.width_px}x{placed.height_px} px")
    print(f"{'ya estaba' if placed.status == 'ya_estaba' else 'colocada'}: {placed.unit_id}")
    return 0


def _catastro_historico_extraer(args: argparse.Namespace) -> int:
    """`catastro-historico extraer` (historia #307, ADR 0074): saca la imagen de trabajo de un
    PDF de hoja de renovación, tal cual, a `<salida>/<ine>/trabajo/`. Uso interno: nada va a
    `site/` y la salida nunca lleva bytes de imagen."""
    if not is_valid_ine(args.ine):
        print("ERROR: --ine debe ser un código de cinco dígitos", file=sys.stderr)
        return 1
    try:
        info, written = extract_working_image(args.pdf, args.ine, args.salida)
    except (SheetPdfFormatError, SheetSourceUnavailableError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if info.jpeg_dpi is None:
        dpi_text = "ppp no declarados"
    else:
        dpi_text = f"ppp {info.jpeg_dpi[0]:g}x{info.jpeg_dpi[1]:g}"
    print(f"pdf_sha256: {info.pdf_sha256}")
    print(f"imagen_sha256: {info.image_sha256}")
    print(f"imagen: {info.width_px}x{info.height_px} px; {dpi_text}")
    print(f"rotate de la página: {info.page_rotate}")
    print(f"escrito: {written}")
    return 0


def _renovation_sheet_use_case(args: argparse.Namespace) -> FitRenovationSheets:
    """Único punto de construcción del encaje de hojas (lecciones de #139 y #140)."""
    return FitRenovationSheets(
        curated=CuratedSheetFiles(args.curated, args.datos),
        rasters=PdfSheetRasterAdapter(args.datos),
        datum=PyprojDatumTransform(),
        sink=SheetFitFiles(args.salida),
    )


def _fmt(value: float) -> str:
    text = f"{value:.2f}"
    return "0.00" if text == "-0.00" else text


def _renovation_sheet_lines(outcome: SheetOutcome) -> list[str]:
    """Bloque de salida de una unidad (#305 §3, punto decimal y 2 decimales). Nunca imprime
    la `nota` de la aprobación ni nada de la imagen."""
    report = outcome.report
    if report is None:
        return [f"unidad {outcome.unit_id}", f"fallo: {outcome.message}"]
    if isinstance(report, PointFitReport):
        return _point_sheet_lines(outcome, report)
    spec = report.spec
    fit = report.fit
    cross_set = report.cross_set
    loo_limit, max_limit = thresholds_m(spec.scale_denominator)
    scale = f"1:{spec.scale_denominator}"
    lines = [f"unidad {spec.unit_id} ({spec.product}, polígono {spec.polygon}, {scale})"]
    operation = fit.datum if fit is not None else None
    if operation is not None:
        accuracy = "?" if operation.accuracy_m is None else _fmt(operation.accuracy_m)
        lines.append(
            f"crs declarado: {spec.declared_crs} -> EPSG:25830 por {operation.name} (±{accuracy} m)"
        )
    else:
        lines.append(f"crs declarado: {spec.declared_crs} -> EPSG:25830 (sin ajuste)")
    image = f"imagen: {report.image.width_px}x{report.image.height_px} px"
    if fit is not None:
        rx, ry = fit.resolution_m_px
        image += f"; giro {_fmt(fit.rotation_deg)}°; resolución {rx:.4f} x {ry:.4f} m/px"
    lines.append(image)
    lines.append(
        f"cruces: previstos {report.predicted}, encontrados {report.found}, "
        f"retenidos {len(cross_set.retained)}, descartados {cross_set.count('descartado')}, "
        f"cuadrantes {report.quadrants}"
    )
    if fit is None:
        lines.append("rmse: sin ajuste (menos de 4 cruces)")
    else:
        lines.append(
            f"rmse {_fmt(fit.rmse_m)} m; residuo máximo {_fmt(fit.max_residual_m)} m; "
            f"rmse LOO {_fmt(fit.loo_rmse_m)} m; umbrales LOO {_fmt(loo_limit)} m y residuo "
            f"{_fmt(max_limit)} m ({scale})"
        )
    lines.append(f"exactitud: {report.accuracy}")
    if report.verdict.ok:
        lines.append("veredicto: aceptable")
    else:
        lines.append("veredicto: no aceptable: " + "; ".join(report.verdict.reasons))
    for cross in cross_set.crosses:
        x, y = cross.node.declared
        head = f"cruce {cross.label} {cross.source} ({_fmt(x)}, {_fmt(y)})"
        if cross.measurement is not None:
            position = cross.measurement.position
            head += f" píxel ({_fmt(position.col)}, {_fmt(position.row)})"
        else:
            head += " sin píxel"
        if cross.status == "retenido":
            residual = "-" if cross.residual_m is None else _fmt(cross.residual_m)
            loo = "-" if cross.loo_residual_m is None else _fmt(cross.loo_residual_m)
            head += f" retenido residuo {residual} m LOO {loo} m"
        elif cross.status == "descartado":
            head += f" descartado: {cross.discard_reason}"
        else:
            head += " no encontrado"
        lines.append(head)
    for result in report.checks:
        role = "declarado" if result.declared else "alternativa"
        if result.n == 0:
            lines.append(f"comprobación {result.crs} ({role}): sin puntos")
        elif result.rmse_m is None or result.max_m is None:
            lines.append(f"comprobación {result.crs} ({role}): n={result.n}, sin ajuste")
        else:
            lines.append(
                f"comprobación {result.crs} ({role}): n={result.n}, rmse {_fmt(result.rmse_m)} m, "
                f"máximo {_fmt(result.max_m)} m"
            )
    if report.preferred is not None:
        lines.append(f"comprobación: menor residuo con {report.preferred}")
    elif min((r.n for r in report.checks), default=0) < 3 or any(
        r.rmse_m is None for r in report.checks
    ):
        lines.append("comprobación: insuficiente (menos de 3 puntos)")
    else:
        lines.append("comprobación: sin preferencia (empate a 0.01 m)")
    lines.append(f"huella: {report.fingerprint}")
    if report.approval == "caducada":
        lines.append(f"aprobación: caducada (aprobada {report.approved_fingerprint})")
    else:
        lines.append(f"aprobación: {report.approval}")
    if outcome.status == "escrito":
        lines.append(f"escrito: {outcome.written}")
    else:
        lines.append(f"no escrito: {outcome.message}")
    return lines


def _approval_and_outcome_lines(
    outcome: SheetOutcome, approval: str, approved: str | None
) -> list[str]:
    if approval == "caducada":
        lines = [f"aprobación: caducada (aprobada {approved})"]
    else:
        lines = [f"aprobación: {approval}"]
    if outcome.status == "escrito":
        lines.append(f"escrito: {outcome.written}")
    else:
        lines.append(f"no escrito: {outcome.message}")
    return lines


def _point_sheet_lines(outcome: SheetOutcome, report: PointFitReport) -> list[str]:
    """Bloque de salida de una unidad por puntos de control sobre PNOA (#384, mismo estilo que
    #308). Nunca imprime la `nota` de la aprobación ni nada de la imagen."""
    spec = report.spec
    fit = report.fit
    profile = accuracy_profile(report.accuracy, spec.scale_denominator)
    loo_limit, max_limit = profile.loo_m, profile.max_residual_m
    check_rmse_limit = profile.check_rmse_m if profile.check_rmse_m is not None else loo_limit
    check_max_limit = profile.check_max_m if profile.check_max_m is not None else max_limit
    scale = f"1:{spec.scale_denominator}"
    lines = [
        f"unidad {spec.unit_id} ({spec.product}, polígono {spec.polygon}, {scale}, "
        "puntos de control sobre PNOA)"
    ]
    thresholds = (
        f"umbrales: LOO {_fmt(loo_limit)} m, residuo {_fmt(max_limit)} m, comprobación rmse "
        f"{_fmt(check_rmse_limit)} m y máximo {_fmt(check_max_limit)} m, mínimo "
        f"{profile.min_retained} retenidos en {profile.min_quadrants} cuadrantes"
    )
    image = f"imagen: {report.image.width_px}x{report.image.height_px} px"
    if fit is not None:
        rx, ry = fit.resolution_m_px
        image += f"; giro {_fmt(fit.rotation_deg)}°; resolución {rx:.4f} x {ry:.4f} m/px"
    lines.append(image)
    lines.append(
        f"puntos: declarados {len(report.control_points)}, retenidos {len(report.retained)}, "
        f"descartados {report.discarded}, cuadrantes {report.quadrants}, "
        f"reparto {_fmt(report.spread)}"
    )
    if fit is None:
        lines.append(f"rmse: {report.fit_issue}")
        lines.append(f"exactitud: {report.accuracy} (sin ajuste; {thresholds})")
    else:
        lines.append(
            f"rmse {_fmt(fit.rmse_m)} m; residuo máximo {_fmt(fit.max_residual_m)} m; "
            f"rmse LOO {_fmt(fit.loo_rmse_m)} m; umbrales LOO {_fmt(loo_limit)} m y residuo "
            f"{_fmt(max_limit)} m ({profile.label})"
        )
        lines.append(f"exactitud: {report.accuracy} (±{_fmt(fit.loo_rmse_m)} m; {thresholds})")
    if report.verdict.ok:
        lines.append("veredicto: aceptable")
    else:
        lines.append("veredicto: no aceptable: " + "; ".join(report.verdict.reasons))
    residuals = {r.point_id: r for r in fit.residuals} if fit is not None else {}
    for point in report.control_points:
        x, y = point.target_25830
        head = (
            f"punto {point.point_id} {point.detail} píxel ({_fmt(point.pixel.col)}, "
            f"{_fmt(point.pixel.row)}) -> ({_fmt(x)}, {_fmt(y)}) {point.coordinate_source}"
        )
        if point.status == "descartado":
            head += f" descartado: {point.discard_reason}"
        else:
            residual = residuals.get(point.point_id)
            value = "-" if residual is None else _fmt(residual.residual_m)
            loo = (
                "-"
                if residual is None or residual.loo_residual_m is None
                else _fmt(residual.loo_residual_m)
            )
            head += f" retenido residuo {value} m LOO {loo} m"
        lines.append(head)
    check_residuals = {r.point_id: r.residual_m for r in report.check.residuals}
    for check_point in report.check_points:
        residual_m = check_residuals.get(check_point.point_id)
        text = "sin ajuste" if residual_m is None else f"residuo {_fmt(residual_m)} m"
        lines.append(
            f"comprobación {check_point.point_id} píxel ({_fmt(check_point.pixel.col)}, "
            f"{_fmt(check_point.pixel.row)}) {text}"
        )
    check = report.check
    if check.n == 0:
        lines.append("comprobación: sin puntos")
    elif check.rmse_m is None or check.max_m is None:
        lines.append(f"comprobación: n={check.n}, sin ajuste")
    else:
        lines.append(
            f"comprobación: n={check.n}, rmse {_fmt(check.rmse_m)} m, máximo "
            f"{_fmt(check.max_m)} m (umbrales {_fmt(check_rmse_limit)} m y "
            f"{_fmt(check_max_limit)} m)"
        )
    margin = report.margin
    alternative = other_crs(margin.declared_crs)
    readings = {r.reading_id: r for r in report.margin_readings}
    for margin_residual in margin.residuals:
        reading = readings[margin_residual.reading_id]
        lines.append(
            f"margen {margin_residual.reading_id} {margin_residual.axis} {_fmt(reading.value)} "
            f"píxel ({_fmt(reading.pixel.col)}, {_fmt(reading.pixel.row)}) residuo "
            f"{margin.declared_crs} {_fmt(abs(margin_residual.declared_m))} m, "
            f"{alternative} {_fmt(abs(margin_residual.alternative_m))} m"
        )
    tolerance = f"tolerancia {_fmt(margin.tolerance_m)} m"
    if margin.state == "no_comprobada":
        lines.append(f"margen: no comprobada: {margin.reason}")
    elif margin.state == "confirmada":
        lines.append(f"margen: confirmada {margin.declared_crs} ({tolerance})")
    elif margin.state == "contradicha":
        lines.append(
            f"margen: contradicha {margin.declared_crs}, compatible con {alternative} ({tolerance})"
        )
    else:
        lines.append(f"margen: incompatible: {margin.reason} ({tolerance})")
    lines.append(f"huella: {report.fingerprint}")
    lines.extend(_approval_and_outcome_lines(outcome, report.approval, report.approved_fingerprint))
    return lines


def _catastro_historico_encaje(args: argparse.Namespace) -> int:
    """`catastro-historico encaje` (historias #308 y #384, ADR 0074 y 0079): encaja las hojas de
    renovación por su método: la cuadrícula UTM impresa o puntos de control sobre PNOA, según el
    `formato` de `hoja.json`. Uso interno: escribe solo en `--salida`."""
    if bool(args.unit_ids) == bool(args.todas):
        print("ERROR: indica una o más unidades o --todas (no las dos cosas)", file=sys.stderr)
        return 1
    use_case = _renovation_sheet_use_case(args)
    unit_ids = use_case.curated.list_units() if args.todas else tuple(args.unit_ids)
    if not unit_ids:
        print("ERROR: no hay unidades que encajar", file=sys.stderr)
        return 1
    outcomes = use_case.run(unit_ids)
    for outcome in outcomes:
        for line in _renovation_sheet_lines(outcome):
            print(line)
    counts = {
        status: sum(1 for o in outcomes if o.status == status)
        for status in ("escrito", "rechazado", "caducado", "fallo")
    }
    by_accuracy = {
        accuracy: sum(
            1
            for o in outcomes
            if o.status == "escrito" and o.report is not None and o.report.accuracy == accuracy
        )
        for accuracy in ("precisa", "aproximada")
    }
    print(
        f"resumen: escritas {counts['escrito']}, rechazadas {counts['rechazado']}, "
        f"caducadas {counts['caducado']}, fallos {counts['fallo']}; escritas por exactitud: "
        f"precisa {by_accuracy['precisa']}, aproximada {by_accuracy['aproximada']}"
    )
    return 0 if counts["escrito"] == len(outcomes) else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="parcel_intel.cli.main")
    subparsers = parser.add_subparsers(dest="command", required=True)

    author_parser = subparsers.add_parser(
        "author", help="Proponer una regla a partir de texto normativo real"
    )
    author_parser.add_argument(
        "--layer", choices=_LAYER_CHOICES, required=True, help="Capa de evidencia a la que aplica"
    )
    author_parser.add_argument("--text", type=Path, required=True, help="Fichero con el artículo")
    author_parser.set_defaults(func=_author)

    review_parser = subparsers.add_parser("review", help="Revisar propuestas pendientes")
    review_subparsers = review_parser.add_subparsers(dest="review_command", required=True)

    list_parser = review_subparsers.add_parser("list", help="Listar propuestas pendientes")
    list_parser.set_defaults(func=_review_list)

    approve_parser = review_subparsers.add_parser("approve", help="Aprobar una propuesta")
    approve_parser.add_argument("identifier")
    approve_parser.set_defaults(func=_review_approve)

    reject_parser = review_subparsers.add_parser("reject", help="Rechazar una propuesta")
    reject_parser.add_argument("identifier")
    reject_parser.set_defaults(func=_review_reject)

    vias_parser = subparsers.add_parser(
        "vias-pecuarias-municipios",
        help="Capa de vías pecuarias recortada al término de cada municipio del ámbito",
    )
    vias_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    vias_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    vias_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/vias_pecuarias"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    vias_parser.set_defaults(func=_vias_pecuarias_municipios)

    provisionales_parser = subparsers.add_parser(
        "sondear-provisionales",
        help="Sondeo del WMS de ortofotos provisionales del PNOA en los municipios del ámbito",
    )
    provisionales_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    provisionales_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    provisionales_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    provisionales_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    provisionales_parser.add_argument(
        "--anterior",
        type=Path,
        default=None,
        help="estado.json de la comprobación anterior (detecta municipios con cobertura nuevos)",
    )
    provisionales_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/provisionales"),
        help="Directorio de estado.json (y aviso.md si hay municipios nuevos con cobertura)",
    )
    provisionales_parser.set_defaults(func=_sondear_provisionales)

    montes_parser = subparsers.add_parser(
        "montes-utilidad-publica-municipios",
        help="Capa de montes de utilidad pública recortada al término de cada municipio",
    )
    montes_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    montes_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    montes_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    montes_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    montes_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/montes_utilidad_publica"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    montes_parser.set_defaults(func=_montes_utilidad_publica_municipios)

    planeamiento_parser = subparsers.add_parser(
        "planeamiento-municipios",
        help="Capa de planeamiento (clasificación del suelo) recortada a cada término",
    )
    planeamiento_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    planeamiento_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    planeamiento_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    planeamiento_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    planeamiento_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/planeamiento"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    planeamiento_parser.set_defaults(func=_planeamiento_municipios)

    callejero_parser = subparsers.add_parser(
        "callejero-caminos-municipios",
        help="Capa INTERNA de caminos del Callejero de la Comunidad de Madrid (nunca se publica)",
    )
    callejero_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos de uno de los 7 municipios del ámbito (repetible)",
    )
    callejero_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    callejero_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    callejero_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    callejero_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/callejero_caminos"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    callejero_parser.set_defaults(func=_callejero_caminos_municipios)

    sigpac_parser = subparsers.add_parser(
        "sigpac-municipios",
        help="Capa INTERNA de recintos SIGPAC por municipio (nunca se publica)",
    )
    sigpac_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    sigpac_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    sigpac_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    sigpac_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    sigpac_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/sigpac"),
        help="Directorio de los ficheros <codigo_ine>.geojson (capa interna)",
    )
    sigpac_parser.set_defaults(func=_sigpac_municipios)

    servidumbre_parser = subparsers.add_parser(
        "servidumbre-cauces-municipios",
        help="Capa derivada de la zona de servidumbre aproximada de los cauces, por municipio",
    )
    servidumbre_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    servidumbre_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    servidumbre_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    servidumbre_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    servidumbre_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/servidumbre_cauces"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    servidumbre_parser.set_defaults(func=_servidumbre_cauces_municipios)

    ngbe_parser = subparsers.add_parser(
        "nomenclator-ngbe-municipios",
        help=(
            "Capa derivada de fuentes, manantiales, pozos y puentes del NGBE a ≤ 200 m de los "
            "trazados, por municipio (sin nombres)"
        ),
    )
    ngbe_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    ngbe_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    ngbe_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    ngbe_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    ngbe_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Directorio de las capas derivadas (vias_pecuarias y camino_actual)",
    )
    ngbe_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/nomenclator_ngbe"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    ngbe_parser.set_defaults(func=_nomenclator_ngbe_municipios)

    osm_parser = subparsers.add_parser(
        "osm-barreras-municipios",
        help=(
            "Descarga local de cancelas, vallas y accesos cerrados de OpenStreetMap por término "
            "a la caché cruda (solo geometría, sin etiquetas)"
        ),
    )
    osm_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    osm_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    osm_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    osm_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    osm_parser.set_defaults(func=_osm_barreras_municipios)

    osm_roads_parser = subparsers.add_parser(
        "osm-viales-municipios",
        help=(
            "Descarga local de los viales motorizables de OpenStreetMap por término y clase a la "
            "caché cruda propia (solo geometría, sin etiquetas; uso interno, ODbL 1.0)"
        ),
    )
    osm_roads_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    osm_roads_parser.add_argument(
        "--ambito", action="store_true", help="Los municipios de las tandas publicadas"
    )
    osm_roads_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    osm_roads_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    osm_roads_parser.set_defaults(func=_osm_viales_municipios)

    viales_osm_parser = subparsers.add_parser(
        "viales-osm",
        help=(
            "Señal interna vial_osm@1: tramos cuyo eje va en su mayor parte pegado a un vial "
            "motorizable de OSM, con la caché de osm-viales-municipios (no se publica; ODbL)"
        ),
    )
    viales_osm_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    viales_osm_parser.add_argument(
        "--ambito", action="store_true", help="Los municipios de las tandas publicadas"
    )
    viales_osm_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): discrepancias/<ine>.geojson; una tanda en "
        "revisión: data/derived/revision/datos",
    )
    viales_osm_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870). Sin fichero, "
        "solo lo publicado",
    )
    viales_osm_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    viales_osm_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/viales_osm/interno"),
        help="Directorio de salida de los ficheros internos <codigo_ine>.json (nunca bajo site/ "
        "ni curated/)",
    )
    viales_osm_parser.set_defaults(func=_viales_osm)

    sentinel_parser = subparsers.add_parser(
        "sentinel-ndvi-municipios",
        help=(
            "Descarga local de las bandas SCL, red y nir de Sentinel-2 L2A por término y campaña "
            "agrícola a la caché cruda (señal interna de NDVI, ADR 0165)"
        ),
    )
    sentinel_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    sentinel_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    sentinel_parser.add_argument(
        "--campana",
        type=int,
        default=2026,
        help="Campaña agrícola por el año en que acaba (2026 = 2025-10-01..2026-09-30)",
    )
    sentinel_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    sentinel_parser.add_argument(
        "--tope-gb",
        type=float,
        default=10.0,
        help="Tope de disco de la caché de Sentinel-2 en GB (no empieza escenas nuevas por encima)",
    )
    sentinel_parser.set_defaults(func=_sentinel_ndvi_municipios)

    sentinel_signal_parser = subparsers.add_parser(
        "sentinel-ndvi-indicios",
        help=(
            "Señal interna de NDVI de Sentinel-2 por tramo de indicio sobre una vía pecuaria "
            "(solo cachés; no se publica)"
        ),
    )
    sentinel_signal_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    sentinel_signal_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    sentinel_signal_parser.add_argument(
        "--campana",
        type=int,
        default=2026,
        help="Campaña agrícola por el año en que acaba (2026 = 2025-10-01..2026-09-30)",
    )
    sentinel_signal_parser.add_argument(
        "--tramos",
        type=Path,
        default=Path("data/derived/tramos_indicio/interno"),
        help="Directorio de los ficheros internos de tramos de indicio <codigo_ine>.json",
    )
    sentinel_signal_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Directorio de la caché cruda (límites del IGN, vías de IDEM, Catastro y sentinel2/)",
    )
    sentinel_signal_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/sentinel_ndvi/interno"),
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    sentinel_signal_parser.set_defaults(func=_sentinel_ndvi_indicios)

    cruces_cauce_parser = subparsers.add_parser(
        "cruces-cauce",
        help=(
            "Señal interna cruce_cauce@1: tramos cuyo eje va en su mayor parte dentro de un "
            "cauce, con la capa publicada de servidumbre (no se publica)"
        ),
    )
    cruces_cauce_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    cruces_cauce_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    cruces_cauce_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): discrepancias/<ine>.geojson y "
        "servidumbre_cauces/<ine>.geojson",
    )
    cruces_cauce_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870). Sin fichero, "
        "solo lo publicado",
    )
    cruces_cauce_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/cruces_cauce/interno"),
        help="Directorio de salida de los ficheros internos <codigo_ine>.json (nunca bajo site/)",
    )
    cruces_cauce_parser.set_defaults(func=_cruces_cauce)

    camino_parser = subparsers.add_parser(
        "camino-actual-municipios",
        help=(
            "Capa de camino actual (tramos sin asfaltar del IGN) y red asfaltada "
            "(solo contraparte) por municipio, en GeoJSON"
        ),
    )
    camino_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    camino_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    camino_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/camino_actual"),
        help="Directorio de los ficheros <codigo_ine>.geojson",
    )
    camino_parser.add_argument(
        "--salida-asfaltado",
        type=Path,
        default=Path("data/derived/camino_asfaltado"),
        help="Directorio de los ficheros <codigo_ine>.geojson de la red asfaltada (no se publica)",
    )
    camino_parser.set_defaults(func=_camino_actual_municipios)

    caminos_parser = subparsers.add_parser(
        "catastro-caminos",
        help="Capa interna de caminos de Catastro (parcelas >= 9000 de clase VT) de un municipio",
    )
    caminos_parser.add_argument(
        "--provincia",
        default=None,
        help=f"Nombre para Consulta_DNPPP; por defecto {CUT_CANDIDATES_PROVINCE}",
    )
    caminos_parser.add_argument(
        "--municipio",
        default=None,
        help="Nombre para Consulta_DNPPP, p. ej. 'COLMENAR DE OREJA'; por defecto, el nombre de "
        "Catastro de CADASTRE_MUNICIPALITIES",
    )
    caminos_parser.add_argument(
        "--codigo",
        type=_municipality_code,
        required=True,
        help="Código INE del municipio del ámbito; el de Catastro sale de CADASTRE_MUNICIPALITIES",
    )
    caminos_parser.add_argument(
        "--bbox",
        type=_bbox_argument,
        default=None,
        help="MINX,MINY,MAXX,MAXY en EPSG:25830 (E,N); por defecto, el límite del IGN "
        "redondeado hacia fuera (la rejilla que usa candidatos-corte)",
    )
    caminos_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda del límite del IGN (solo sin --bbox)",
    )
    caminos_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/catastro_caminos"),
        help="Directorio de los ficheros <ine>.geojson (uso interno, nunca se publica)",
    )
    caminos_parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("data/raw/catastro"),
        help="Directorio de la caché cruda de Catastro",
    )
    caminos_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    caminos_parser.set_defaults(func=_catastro_caminos)

    poligonos_parser = subparsers.add_parser(
        "catastro-poligonos",
        help="Descarga y cachea los polígonos catastrales (CadastralZoning) de un municipio",
    )
    poligonos_parser.add_argument(
        "--codigo", type=_municipality_code, required=True, help="Código de Catastro, 5 dígitos"
    )
    poligonos_parser.add_argument(
        "--bbox",
        type=_bbox_argument,
        default=None,
        help="MINX,MINY,MAXX,MAXY en EPSG:25830 (E,N); por defecto, el límite del IGN "
        "redondeado hacia fuera (la misma rejilla que catastro-caminos)",
    )
    poligonos_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda del límite del IGN (solo sin --bbox)",
    )
    poligonos_parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("data/raw/catastro"),
        help="Directorio de la caché cruda de Catastro (uso interno, nunca se publica)",
    )
    poligonos_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta una tesela"
    )
    poligonos_parser.set_defaults(func=_catastro_poligonos)

    discrepancias_parser = subparsers.add_parser(
        "discrepancias",
        help="Discrepancias entre las capas de trazados de uno o varios municipios, en GeoJSON",
    )
    discrepancias_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    discrepancias_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    discrepancias_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived"),
        help="Directorio con las capas derivadas (vias_pecuarias/, camino_actual/, ...)",
    )
    discrepancias_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/discrepancias"),
        help="Directorio de salida (interno/ y publicable/)",
    )
    discrepancias_parser.set_defaults(func=_discrepancias)

    candidatos_parser = subparsers.add_parser(
        "candidatos-corte",
        help="Candidatos a corte de uno o varios municipios, en un fichero interno (no se publica)",
    )
    candidatos_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    candidatos_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    candidatos_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo la caché cruda; una tesela que falta deja la señal sin_datos",
    )
    candidatos_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived"),
        help="Directorio con las capas derivadas (discrepancias/interno/)",
    )
    candidatos_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    candidatos_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio de salida de los ficheros internos <codigo_ine>.geojson",
    )
    candidatos_parser.set_defaults(func=_candidatos_corte)

    shapefile_parser = subparsers.add_parser(
        "catastro-shapefile-informe",
        help="Informe agregado de la descarga Shapefile de Catastro (uso interno, solo stdout, "
        "sin red)",
    )
    shapefile_parser.add_argument(
        "--entrada", type=Path, required=True, help="Carpeta o .zip de la descarga"
    )
    shapefile_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código de Catastro de 5 dígitos (repetible): recuentos de PARCELA, ELEMLIN y ELEMTEX",
    )
    shapefile_parser.add_argument(
        "--comparar",
        type=Path,
        default=None,
        help="Caché cruda de Catastro de #37 (p. ej. data/raw/catastro); exige --municipio",
    )
    shapefile_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda del límite del IGN (solo con --comparar)",
    )
    shapefile_parser.set_defaults(func=_catastro_shapefile_informe)

    prioridad_parser = subparsers.add_parser(
        "prioridad-red",
        help="Prioridad de red (conectividad) de los candidatos a corte, en un fichero interno "
        "(no se publica)",
    )
    prioridad_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    prioridad_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    prioridad_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo la caché cruda; un límite que falta deja el municipio sin_datos",
    )
    prioridad_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio de los ficheros internos de candidatos <codigo_ine>.geojson",
    )
    prioridad_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Directorio con las capas derivadas (vias_pecuarias/, camino_actual/, "
        "camino_asfaltado/)",
    )
    prioridad_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    prioridad_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/prioridad_red/interno"),
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    prioridad_parser.set_defaults(func=_prioridad_red)

    barreras_parser = subparsers.add_parser(
        "barreras-osm-candidatos",
        help="Señal interna barrera_osm por candidato a corte (solo caché de OSM; ODbL, "
        "no se publica)",
    )
    barreras_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    barreras_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    barreras_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio de los ficheros internos de candidatos <codigo_ine>.geojson",
    )
    barreras_parser.add_argument(
        "--discrepancias",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio de los informes internos de discrepancias",
    )
    barreras_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    barreras_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/barreras_osm/interno"),
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    barreras_parser.set_defaults(func=_barreras_osm_candidatos)

    zona_parser = subparsers.add_parser(
        "zona-edificada",
        help="Marca interna de zona edificada por trozo de indicio (construcciones de "
        "Catastro), en un fichero interno (no se publica)",
    )
    zona_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    zona_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    zona_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo la caché cruda; una tesela que falta deja sus trozos sin_datos",
    )
    zona_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio de los informes INTERNOS de discrepancias <codigo_ine>.geojson",
    )
    zona_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/zona_edificada/interno"),
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    zona_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    zona_parser.set_defaults(func=_zona_edificada)

    planeamiento_trozos_parser = subparsers.add_parser(
        "planeamiento-trozos",
        help="Metros por categoría de planeamiento de cada trozo de indicio, en un fichero "
        "interno (no se publica); sin red",
    )
    planeamiento_trozos_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    planeamiento_trozos_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    planeamiento_trozos_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio de los informes INTERNOS de discrepancias <codigo_ine>.geojson",
    )
    planeamiento_trozos_parser.add_argument(
        "--capa",
        type=Path,
        default=Path("data/derived/planeamiento"),
        help="Directorio de la capa derivada de planeamiento <codigo_ine>.geojson (#398)",
    )
    planeamiento_trozos_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/planeamiento_trozos/interno"),
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    planeamiento_trozos_parser.set_defaults(func=_planeamiento_trozos)

    red_ign_trozos_parser = subparsers.add_parser(
        "red-ign-trozos",
        help="Isletas de glorieta y cruces cortos con la red asfaltada del IGN por trozo de "
        "indicio, en un fichero interno (no se publica); sin red",
    )
    red_ign_trozos_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    red_ign_trozos_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    red_ign_trozos_parser.add_argument(
        "--entrada",
        type=Path,
        default=DEFAULT_DISCREPANCY_INTERNAL_DIR,
        help="Directorio de los informes INTERNOS de discrepancias <codigo_ine>.geojson",
    )
    red_ign_trozos_parser.add_argument(
        "--capa",
        type=Path,
        default=DEFAULT_PAVED_ROAD_LAYER_DIR,
        help="Directorio de la capa derivada de red asfaltada <codigo_ine>.geojson (#183)",
    )
    red_ign_trozos_parser.add_argument(
        "--salida",
        type=Path,
        default=DEFAULT_ROAD_CROSSING_DIR,
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    red_ign_trozos_parser.set_defaults(func=_red_ign_trozos)

    tramos_parser = subparsers.add_parser(
        "tramos-indicio",
        help="Tramos continuos y ordenados de cada indicio sobre el eje de su vía pecuaria, "
        "en un fichero interno (no se publica); siempre sin red",
    )
    tramos_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    tramos_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    tramos_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio de los informes INTERNOS de discrepancias <codigo_ine>.geojson",
    )
    tramos_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Directorio de la caché cruda de vías pecuarias y límites (#36), sin red",
    )
    tramos_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/tramos_indicio/interno"),
        help="Directorio de salida de los informes internos <codigo_ine>.json",
    )
    tramos_parser.set_defaults(func=_tramos_indicio)

    estrechamiento_parser = subparsers.add_parser(
        "estrechamiento-via-pecuaria",
        help="Vías pecuarias donde la parcela de camino de Catastro es mucho más estrecha que la "
        "franja oficial, en un fichero interno (no se publica)",
    )
    estrechamiento_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    estrechamiento_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    estrechamiento_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo la caché cruda; una tesela que falta deja las piezas afectadas sin_datos",
    )
    estrechamiento_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    estrechamiento_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/estrechamiento/interno"),
        help="Directorio de salida de los ficheros internos <codigo_ine>.geojson",
    )
    estrechamiento_parser.set_defaults(func=_estrechamiento_via_pecuaria)

    anchuras_parser = subparsers.add_parser(
        "anchuras-legales",
        help="Asocia la anchura legal curada (órdenes del BOE) con los tramos de vías "
        "pecuarias de la IDEM y la imprime; no escribe nada",
    )
    anchuras_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno fuera del ámbito falla ese municipio",
    )
    anchuras_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    anchuras_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/vias_pecuarias"),
        help="Directorio del dato curado <ine>/anchuras.json",
    )
    anchuras_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    anchuras_parser.add_argument(
        "--sin-red", action="store_true", help="Solo desde la caché cruda de IGN e IDEM"
    )
    anchuras_parser.set_defaults(func=_anchuras_legales)

    descargas_parser = subparsers.add_parser(
        "descargas-pendientes",
        help="Lista local de descargas manuales (captcha, Cl@ve) que faltan; interno",
    )
    descargas_parser.add_argument(
        "--municipios", default="", help="INE separados por comas (por defecto, todo el ámbito)"
    )
    descargas_parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    descargas_parser.add_argument(
        "--salida", type=Path, default=Path("data/descargas_pendientes.md")
    )
    descargas_parser.set_defaults(func=_descargas_pendientes)

    estado_parser = subparsers.add_parser(
        "estado-juridico-vias",
        help="Asocia el estado jurídico curado (clasificación, deslinde, amojonamiento) con "
        "los tramos de vías pecuarias de la IDEM y lo imprime; no escribe nada",
    )
    estado_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno fuera del ámbito falla ese municipio",
    )
    estado_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    estado_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/vias_pecuarias"),
        help="Directorio del dato curado <ine>/estado_juridico.json y <ine>/anchuras.json",
    )
    estado_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    estado_parser.add_argument(
        "--sin-red", action="store_true", help="Solo desde la caché cruda de IGN e IDEM"
    )
    estado_parser.set_defaults(func=_estado_juridico_vias)

    ocupacion_parser = subparsers.add_parser(
        "ocupacion-franja",
        help="Vías pecuarias cuya franja está en buena parte bajo recintos SIGPAC de uso "
        "agrícola, en un fichero interno (no se publica)",
    )
    ocupacion_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    ocupacion_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    ocupacion_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo la caché cruda; un municipio sin SIGPAC en caché queda sin_datos",
    )
    ocupacion_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    ocupacion_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/ocupacion/interno"),
        help="Directorio de salida de los ficheros internos <codigo_ine>.geojson",
    )
    ocupacion_parser.set_defaults(func=_ocupacion_franja)

    parcela_franja_parser = subparsers.add_parser(
        "parcela-en-franja",
        help="Señal «parcela en la franja»: fracción de la franja de cada vía pecuaria en "
        "parcelas de Catastro que no son camino, tras una banda de tolerancia; indicio a "
        "verificar, en un fichero interno (no se publica)",
    )
    parcela_franja_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    parcela_franja_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    parcela_franja_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo la caché cruda; una tesela que falta deja las piezas afectadas sin_datos",
    )
    parcela_franja_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    parcela_franja_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/parcela_franja/interno"),
        help="Directorio de salida de los ficheros internos <codigo_ine>.geojson",
    )
    parcela_franja_parser.set_defaults(func=_parcela_en_franja)

    revision_parser = subparsers.add_parser(
        "revision-candidatos",
        help="Estado de la revisión humana de los candidatos a corte (sin red; no escribe nada)",
    )
    revision_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    revision_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    revision_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Entrada humana versionada: <ine>/revision.json e <ine>/inventario.json",
    )
    revision_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    revision_parser.add_argument(
        "--comparacion",
        type=Path,
        default=Path("data/derived/comparacion"),
        help="Directorio de los manifiestos <codigo_ine>.json de imágenes de comparación",
    )
    revision_parser.add_argument(
        "--prioridad",
        type=Path,
        default=Path("data/derived/prioridad_red/interno"),
        help="Directorio de los informes internos <codigo_ine>.json de `prioridad-red`: "
        "ordena la cola de revisión (orden, no gravedad); sin fichero, sin prioridad",
    )
    revision_parser.add_argument(
        "--barreras",
        type=Path,
        default=Path("data/derived/barreras_osm/interno"),
        help="Directorio de los informes internos <codigo_ine>.json de `barreras-osm-candidatos`; "
        "solo se lee si la señal está activada (interruptor de dominio apagado por defecto: "
        "no se lee nada y la salida no cambia)",
    )
    revision_parser.add_argument(
        "--calificativo",
        choices=CANDIDATE_QUALIFIERS,
        default=None,
        help="Solo lista los candidatos rechazados con ese calificativo informativo "
        "(#839, ADR 0156); no escribe nada",
    )
    revision_parser.set_defaults(func=_revision_candidatos)

    franja_parser = subparsers.add_parser(
        "revision-franja",
        help="Estado de la revisión humana de los indicios de franja, por pieza y señal "
        "(sin red; no escribe nada)",
    )
    franja_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    franja_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    franja_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/franjas"),
        help="Entrada humana versionada: <ine>/revisiones/<usuario>.json",
    )
    franja_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Revisoras activas (el mismo fichero de los candidatos): fija el régimen",
    )
    franja_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Directorio de las capas derivadas (usa vias_pecuarias/<ine>.geojson)",
    )
    franja_parser.add_argument(
        "--estrechamiento",
        type=Path,
        default=Path("data/derived/estrechamiento/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `estrechamiento-via-pecuaria`",
    )
    franja_parser.add_argument(
        "--ocupacion",
        type=Path,
        default=Path("data/derived/ocupacion/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `ocupacion-franja`",
    )
    franja_parser.add_argument(
        "--parcela-franja",
        type=Path,
        default=Path("data/derived/parcela_franja/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `parcela-en-franja`",
    )
    franja_parser.set_defaults(func=_revision_franja)

    revision_indicios_parser = subparsers.add_parser(
        "revision-indicios",
        help="Estado de la revisión humana de los indicios publicados, por tramo "
        "(sin red; no escribe nada)",
    )
    revision_indicios_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    revision_indicios_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    revision_indicios_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/indicios"),
        help="Entrada humana versionada: <ine>/revisiones/<usuario>.json",
    )
    revision_indicios_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Revisoras activas (el mismo fichero de los candidatos): fija el régimen",
    )
    revision_indicios_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): usa discrepancias/<ine>.geojson",
    )
    revision_indicios_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870): lo publicado "
        "más los tramos retirados por revisión. Sin fichero, solo lo publicado",
    )
    revision_indicios_parser.add_argument(
        "--calificativo",
        choices=INDICIO_QUALIFIERS,
        default=None,
        help="Lista solo los tramos aprobados con ese calificativo vigente (interno; #760)",
    )
    revision_indicios_parser.set_defaults(func=_revision_indicios)

    cierre_parser = subparsers.add_parser(
        "cierre-piloto",
        help="Cifras de cierre del piloto: revisión por municipio y colección y estado de la "
        "validación, solo agregados (interno; sin red; no escribe nada salvo --salida)",
    )
    cierre_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); sin ninguno, los 7 del primer hito",
    )
    cierre_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito (por defecto)"
    )
    cierre_parser.add_argument(
        "--curated-indicios",
        type=Path,
        default=Path("curated/indicios"),
        help="Como en `revision-indicios --curated`",
    )
    cierre_parser.add_argument(
        "--curated-candidatos",
        type=Path,
        default=Path("curated/candidatos"),
        help="Como en `revision-candidatos --curated`",
    )
    cierre_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Revisoras activas: fija el régimen de los indicios",
    )
    cierre_parser.add_argument(
        "--publicado", type=Path, default=Path("site/datos"), help="Capas publicadas (lectura)"
    )
    cierre_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (lectura)",
    )
    cierre_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Ficheros internos <codigo_ine>.geojson de candidatos",
    )
    cierre_parser.add_argument(
        "--comparacion",
        type=Path,
        default=Path("data/derived/comparacion"),
        help="Manifiestos de imágenes de comparación (lectura)",
    )
    cierre_parser.add_argument(
        "--prioridad",
        type=Path,
        default=Path("data/derived/prioridad_red/interno"),
        help="Informes internos de `prioridad-red` (lectura)",
    )
    cierre_parser.add_argument(
        "--barreras",
        type=Path,
        default=Path("data/derived/barreras_osm/interno"),
        help="Como en `revision-candidatos --barreras`",
    )
    cierre_parser.add_argument(
        "--casos",
        type=Path,
        default=Path("docs/validacion/casos.json"),
        help="casos.json; los CONGELADO*.md se buscan en su directorio",
    )
    cierre_parser.add_argument(
        "--medicion",
        type=Path,
        default=Path("data/derived/validacion/medicion.json"),
        help="Informe de `medir-candidatos`",
    )
    cierre_parser.add_argument(
        "--salida", type=Path, default=None, help="Escribe también el Markdown en este fichero"
    )
    cierre_parser.set_defaults(func=_cierre_piloto)

    resumen_parser = subparsers.add_parser(
        "resumen-tanda",
        help="Resumen interno de una tanda del ámbito: fuentes que la cubren y carga de "
        "revisión (sin red; no publica nada)",
    )
    resumen_parser.add_argument(
        "--tanda", type=_scope_batch_id, required=True, help="Tanda del ámbito (ADR 0166)"
    )
    resumen_parser.add_argument(
        "--entrada", type=Path, default=Path("data/derived"), help="Directorio de lo derivado"
    )
    resumen_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    resumen_parser.add_argument("--campana", type=int, default=2026, help="Campaña de Sentinel-2")
    resumen_parser.add_argument(
        "--minutos-por-tramo", type=float, default=None, help="Ritmo de revisión por tramo"
    )
    resumen_parser.add_argument(
        "--fuente-ritmo", default=None, help="Cita del ritmo (obligatoria con --minutos-por-tramo)"
    )
    resumen_parser.add_argument(
        "--indicios-por-hora",
        type=float,
        default=None,
        help="Ritmo declarado por el fundador (no medido), en indicios por hora",
    )
    resumen_parser.add_argument(
        "--salida", type=Path, default=Path("data/derived/tandas"), help="Directorio de salida"
    )
    resumen_parser.set_defaults(func=_resumen_tanda)

    trasladar_parser = subparsers.add_parser(
        "trasladar-revisiones",
        help="Traslada las revisiones y comprobaciones de campo vigentes al tramo o candidato "
        "equivalente tras un cambio de criterio (#847, ADR 0148; solo local; escribe "
        "curated/<colección>/<ine>/traslados/)",
    )
    trasladar_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    trasladar_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    trasladar_parser.add_argument(
        "--anterior-indicios",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas ANTES de regenerar (solo lectura): discrepancias/<ine>.geojson",
    )
    trasladar_parser.add_argument(
        "--anterior-revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna ANTERIOR (#870): lo publicado más lo retirado por "
        "revisión, para que los rechazos de los tramos retirados también se trasladen",
    )
    trasladar_parser.add_argument(
        "--nuevo-indicios",
        type=Path,
        required=True,
        help="Publicación NUEVA en un directorio temporal (publicar-discrepancias --salida)",
    )
    trasladar_parser.add_argument(
        "--nuevo-revisables",
        type=Path,
        required=True,
        help="Colección revisable NUEVA en un temporal (publicar-discrepancias --revisables)",
    )
    trasladar_parser.add_argument(
        "--anterior-candidatos",
        type=Path,
        default=None,
        help="Copia de data/derived/candidatos/interno ANTES de regenerar. Sin ella, no se "
        "trasladan candidatos",
    )
    trasladar_parser.add_argument(
        "--nuevo-candidatos",
        type=Path,
        default=DEFAULT_INTERNAL_CANDIDATES,
        help="Candidatos internos regenerados. Por defecto data/derived/candidatos/interno",
    )
    trasladar_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated"),
        help="Raíz de curated/: lee indicios/, candidatos/ y campo/; escribe solo traslados/",
    )
    trasladar_parser.add_argument(
        "--fecha", default=None, help="Fecha de la pasada AAAA-MM-DD (por defecto, hoy)"
    )
    trasladar_parser.add_argument(
        "--commit-anterior",
        default=None,
        help="Commit de site/datos usado como lado anterior (por defecto, el último que tocó "
        "--anterior-indicios)",
    )
    trasladar_parser.add_argument(
        "--discrepancias",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Informe interno de discrepancias NUEVO: sus ids anteriores cubiertos por la red "
        "asfaltada del IGN dan el motivo cubierto_por_red_ign (#845, ADR 0151)",
    )
    trasladar_parser.add_argument(
        "--cruces",
        type=Path,
        default=DEFAULT_CROSSINGS_DIR,
        help="Ficheros internos cruces_infraestructura@2 NUEVOS: un tramo sin traslado cuyos km "
        "retiró un cruce sale con el motivo retirado_por_cruce (#852, ADR 0150 §6)",
    )
    trasladar_parser.add_argument(
        "--sin-lista",
        action="store_true",
        help="Solo los recuentos, sin la lista de los no trasladados",
    )
    trasladar_parser.set_defaults(func=_trasladar_revisiones)

    trasladar_tanda_parser = subparsers.add_parser(
        "trasladar-tanda",
        help="Calcula qué tramo nuevo corresponde a cada tramo desplegado de una tanda en "
        "revisión y deja traslados_tanda.json junto a los paquetes nuevos (#1043, ADR 0175; "
        "solo local; sin leer decisiones)",
    )
    trasladar_tanda_parser.add_argument(
        "--tanda",
        type=_scope_batch_id,
        required=True,
        help="Tanda en `revision`; una que no lo está sale con 2 (ADR 0168)",
    )
    trasladar_tanda_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos de la tanda (repetible); sin él, todos los de la tanda. "
        "Uno de fuera de la tanda sale con 2",
    )
    trasladar_tanda_parser.add_argument(
        "--anterior",
        type=Path,
        default=DEFAULT_BACKOFFICE_REVIEW_PACKAGES_DIR,
        help="Paquetes de indicios DESPLEGADOS (<ine>/ por municipio), los que deja "
        "`datos-privados sincronizar`",
    )
    trasladar_tanda_parser.add_argument(
        "--paquetes",
        type=Path,
        default=DEFAULT_REVIEW_PACKAGES_DIR,
        help="Paquetes de indicios NUEVOS que dejó `revision-tanda`; aquí se escribe el mapa",
    )
    trasladar_tanda_parser.add_argument(
        "--cruces",
        type=Path,
        default=DEFAULT_REVIEW_OUTPUT_DIR / "cruces",
        help="Ficheros internos cruces_infraestructura@2 NUEVOS (la salida de `revision-tanda`): "
        "motivo retirado_por_cruce (ADR 0150 §6)",
    )
    trasladar_tanda_parser.add_argument(
        "--discrepancias",
        type=Path,
        default=None,
        help="Informe interno de discrepancias NUEVO (opcional): motivo cubierto_por_red_ign "
        "(ADR 0151)",
    )
    trasladar_tanda_parser.add_argument(
        "--ensayo",
        action="store_true",
        help="No escribe nada: solo los recuentos por motivo, sin ids",
    )
    trasladar_tanda_parser.set_defaults(func=_trasladar_tanda)

    cerrar_tanda_parser = subparsers.add_parser(
        "cerrar-tanda",
        help="Lleva a curated/ las decisiones de una tanda en revisión (directas, raíces y el "
        "mapa como traslados) con la cola cerrada (#1081, ADR 0179; solo local o workflow del "
        "repo privado)",
    )
    cerrar_tanda_parser.add_argument(
        "--tanda",
        type=_scope_batch_id,
        required=True,
        help="Tanda en `revision`; una que no lo está sale con 2 (ADR 0168)",
    )
    cerrar_tanda_parser.add_argument(
        "--exportaciones",
        type=Path,
        required=True,
        help="Directorio con exportacion_indicios_<ine>.json y exportacion_campo_<ine>.json de "
        "cada municipio, pedidas con raices_tanda=1",
    )
    cerrar_tanda_parser.add_argument(
        "--paquetes",
        type=Path,
        default=DEFAULT_BACKOFFICE_REVIEW_PACKAGES_DIR,
        help="Paquetes de indicios DESPLEGADOS (<ine>/ por municipio) con su traslados_tanda.json",
    )
    cerrar_tanda_parser.add_argument(
        "--anteriores",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_indicios_revision_sustituidas"),
        help="Índices de despliegues anteriores (<ine>/<entrada>/indice.json), los que baja "
        "`datos-privados sincronizar --sustituidas`",
    )
    cerrar_tanda_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated"),
        help="Raíz de curated/: se escribe en indicios/<ine>/{revisiones,traslados}/ y "
        "campo/<ine>/",
    )
    cerrar_tanda_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Régimen de revisoras (solo se lee)",
    )
    cerrar_tanda_parser.add_argument(
        "--ensayo",
        action="store_true",
        help="No escribe nada: solo los recuentos, sin ids",
    )
    cerrar_tanda_parser.set_defaults(func=_cerrar_tanda)

    revision_campo_parser = subparsers.add_parser(
        "revision-campo",
        help="Estado de las comprobaciones de campo de indicios y candidatos: vigentes, "
        "caducadas y huérfanas (sin red; no escribe nada)",
    )
    revision_campo_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    revision_campo_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    revision_campo_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/campo"),
        help="Entrada humana versionada: <ine>/<alias>.json (formato campo@1)",
    )
    revision_campo_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): usa discrepancias/<ine>.geojson",
    )
    revision_campo_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870): lo publicado "
        "más los tramos retirados por revisión. Sin fichero, solo lo publicado",
    )
    revision_campo_parser.add_argument(
        "--entrada-candidatos",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Ficheros internos de candidatos a corte (solo lectura)",
    )
    revision_campo_parser.set_defaults(func=_revision_campo)

    casos_campo_parser = subparsers.add_parser(
        "casos-campo",
        help="Casos de campo para medir la precisión: deriva curated/validacion/campo/<ine>.json "
        "de las comprobaciones de campo y las revisiones (sin red; no en CI)",
    )
    casos_campo_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    casos_campo_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    casos_campo_parser.add_argument(
        "--comprobar",
        action="store_true",
        help="No escribe: sale con 1 si un fichero difiere byte a byte de lo derivado",
    )
    casos_campo_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("curated/validacion/campo"),
        help="Directorio de los ficheros casos_campo@1 (<ine>.json)",
    )
    casos_campo_parser.add_argument(
        "--campo",
        type=Path,
        default=Path("curated/campo"),
        help="Comprobaciones de campo (solo lectura): <ine>/<alias>.json",
    )
    casos_campo_parser.add_argument(
        "--revisiones-indicios",
        type=Path,
        default=Path("curated/indicios"),
        help="Revisiones de los indicios (solo lectura)",
    )
    casos_campo_parser.add_argument(
        "--revisiones-candidatos",
        type=Path,
        default=Path("curated/candidatos"),
        help="Revisiones de los candidatos a corte (solo lectura)",
    )
    casos_campo_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Revisoras activas (régimen de doble revisión de los indicios)",
    )
    casos_campo_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): usa discrepancias/<ine>.geojson",
    )
    casos_campo_parser.add_argument(
        "--entrada-candidatos",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Ficheros internos de candidatos a corte (solo lectura)",
    )
    casos_campo_parser.set_defaults(func=_casos_campo)

    archivo_parser = subparsers.add_parser(
        "catalogo-archivo",
        help="Citas de archivo de PARES curadas por municipio (sin red; no escribe nada)",
    )
    archivo_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno fuera del ámbito falla solo ese",
    )
    archivo_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    archivo_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/archivo"),
        help="Entrada humana versionada: <ine>/pares.json (catalogo_archivo@1)",
    )
    archivo_parser.set_defaults(func=_catalogo_archivo)

    publicar_franja_parser = subparsers.add_parser(
        "publicar-franja",
        help="Publica en site/datos/franjas/ los indicios de franja aprobados y vigentes "
        "(sin red; todo o nada)",
    )
    publicar_franja_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    publicar_franja_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    publicar_franja_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Directorio de las capas derivadas (usa vias_pecuarias/<ine>.geojson)",
    )
    publicar_franja_parser.add_argument(
        "--estrechamiento",
        type=Path,
        default=Path("data/derived/estrechamiento/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `estrechamiento-via-pecuaria`",
    )
    publicar_franja_parser.add_argument(
        "--ocupacion",
        type=Path,
        default=Path("data/derived/ocupacion/interno"),
        help="Ficheros internos de `ocupacion-franja` (no se leen mientras la licencia de "
        "SIGPAC no esté confirmada)",
    )
    publicar_franja_parser.add_argument(
        "--parcela-franja",
        type=Path,
        default=Path("data/derived/parcela_franja/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `parcela-en-franja`",
    )
    publicar_franja_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/franjas"),
        help="Entrada humana versionada: <ine>/revisiones/<usuario>.json",
    )
    publicar_franja_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Revisoras activas (el mismo fichero de los candidatos): fija el régimen",
    )
    publicar_franja_parser.add_argument(
        "--retirados",
        type=Path,
        default=DEFAULT_WITHDRAWN_DIR,
        help="Ficheros internos <ine>.json de trozos retirados por #416 que deja "
        "publicar-discrepancias (por defecto data/derived/retirada/interno); recortan las piezas",
    )
    publicar_franja_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): discrepancias/<ine>.geojson, con cuya huella "
        "debe casar el fichero de trozos retirados",
    )
    publicar_franja_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("site/datos"),
        help="Directorio del sitio (escribe franjas/<ine>.geojson e indice.json)",
    )
    publicar_franja_parser.set_defaults(func=_publicar_franja)

    observaciones_parser = subparsers.add_parser(
        "observaciones-candidatos",
        help="Serie de vuelos de cada candidato, su huella y el intervalo de desaparición "
        "que sale de lo observado (sin red; no escribe nada)",
    )
    observaciones_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    observaciones_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    observaciones_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Entrada humana versionada: <ine>/revision.json y <ine>/observaciones.json",
    )
    observaciones_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    observaciones_parser.add_argument(
        "--comparacion",
        type=Path,
        default=Path("data/derived/comparacion"),
        help="Directorio de los manifiestos <codigo_ine>.json de imágenes de comparación",
    )
    observaciones_parser.set_defaults(func=_observaciones_candidatos)

    anotaciones_parser = subparsers.add_parser(
        "anotaciones-catastro-historico",
        help="Pares candidato-hoja de la 2.ª y 3.ª renovación del Catastro, recorte interno de "
        "evidencia y estado de las anotaciones «consta / no consta» (sin red; uso interno)",
    )
    anotaciones_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible); uno no válido falla solo ese municipio",
    )
    anotaciones_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/catastro_historico"),
        help="Entrada humana: <unit_id>/hoja.json y <ine>/anotaciones.json",
    )
    anotaciones_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    anotaciones_parser.add_argument(
        "--derivado",
        type=Path,
        default=Path("data/derived/catastro_historico"),
        help="Encajes <ine>/<unit_id>.encaje.json e imágenes de trabajo <ine>/trabajo/; "
        "la evidencia va a <ine>/evidencia_anotaciones/ (interna, nunca site/ ni curated/)",
    )
    anotaciones_parser.add_argument(
        "--datos",
        type=Path,
        default=Path("data/raw/catastro_historico"),
        help="Raíz de las rutas relativas de hoja.json",
    )
    anotaciones_parser.add_argument(
        "--sin-evidencia",
        action="store_true",
        help="Solo lista y valida; no escribe los recortes",
    )
    anotaciones_parser.set_defaults(func=_anotaciones_catastro_historico)

    medir_parser = subparsers.add_parser(
        "medir-candidatos",
        help="Cobertura y precisión de los candidatos a corte frente al conjunto de validación",
    )
    medir_parser.add_argument(
        "--casos",
        type=Path,
        default=Path("docs/validacion/casos.json"),
        help="casos.json; los CONGELADO*.md se buscan en su directorio",
    )
    medir_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    medir_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/validacion/medicion.json"),
        help="Informe agregado en JSON (fichero de datos, no se publica)",
    )
    medir_parser.add_argument(
        "--geometrias",
        type=Path,
        default=Path("curated/validacion/geometrias"),
        help="Geometrías curadas de casos (#540): <ine>.json con línea aprobada y vigente",
    )
    medir_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda; el límite del IGN comprueba que la línea está dentro del término",
    )
    medir_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo desde la caché; sin el límite, las geometrías curadas no se aplican",
    )
    medir_parser.add_argument(
        "--campo",
        type=Path,
        default=Path("curated/validacion/campo"),
        help="Casos de campo casos_campo@1 (<ine>.json) para la precisión de campo (#548)",
    )
    medir_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Indicios publicados de referencia: huella de los casos de indicios (#548)",
    )
    medir_parser.add_argument(
        "--referencia-candidatos",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Candidatos internos de referencia: huella de los casos de candidatos (#548)",
    )
    medir_parser.set_defaults(func=_medir_candidatos)

    barreras_medir_parser = subparsers.add_parser(
        "medir-barreras-osm",
        help="Mide si los candidatos con una barrera de OSM cerca aciertan más que el total "
        "(informe agregado interno; no toca medicion.json)",
    )
    barreras_medir_parser.add_argument(
        "--casos",
        type=Path,
        default=Path("docs/validacion/casos.json"),
        help="casos.json; los CONGELADO*.md se buscan en su directorio",
    )
    barreras_medir_parser.add_argument(
        "--geometrias",
        type=Path,
        default=Path("curated/validacion/geometrias"),
        help="Geometrías curadas de casos (#540): <ine>.json con línea aprobada y vigente",
    )
    barreras_medir_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda; el límite del IGN comprueba que la línea está dentro del término",
    )
    barreras_medir_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo desde la caché; sin el límite, las geometrías curadas no se aplican",
    )
    barreras_medir_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    barreras_medir_parser.add_argument(
        "--barreras",
        type=Path,
        default=Path("data/derived/barreras_osm/interno"),
        help="Directorio de los informes internos <codigo_ine>.json de `barreras-osm-candidatos`",
    )
    barreras_medir_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/validacion/barreras_osm.json"),
        help="Informe agregado en JSON (interno; no se publica ni pisa medicion.json)",
    )
    barreras_medir_parser.set_defaults(func=_medir_barreras_osm)

    calibrar_parser = subparsers.add_parser(
        "calibrar-parcela-franja",
        help="Calibra y mide la señal «parcela en la franja»: histogramas por fracción y "
        "cobertura y precisión (cota inferior) frente al conjunto de validación; interno",
    )
    calibrar_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    calibrar_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    calibrar_parser.add_argument(
        "--casos",
        type=Path,
        default=Path("docs/validacion/casos.json"),
        help="casos.json; los CONGELADO*.md se buscan en su directorio",
    )
    calibrar_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/parcela_franja/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `parcela-en-franja`",
    )
    calibrar_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/validacion/parcela_franja.json"),
        help="Informe agregado en JSON (interno; no se publica ni pisa medicion.json)",
    )
    calibrar_parser.add_argument(
        "--geometrias",
        type=Path,
        default=Path("curated/validacion/geometrias"),
        help="Geometrías curadas de casos (#540): <ine>.json con línea aprobada y vigente",
    )
    calibrar_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda; el límite del IGN comprueba que la línea está dentro del término",
    )
    calibrar_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo desde la caché; sin el límite, las geometrías curadas no se aplican",
    )
    calibrar_parser.add_argument(
        "--campo",
        type=Path,
        default=Path("curated/validacion/campo"),
        help="Casos de campo casos_campo@1 (<ine>.json) para la precisión de campo (#548)",
    )
    calibrar_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Indicios publicados de referencia: huella de los casos de indicios (#548)",
    )
    calibrar_parser.add_argument(
        "--referencia-candidatos",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Candidatos internos de referencia: huella de los casos de candidatos (#548)",
    )
    calibrar_parser.set_defaults(func=_calibrar_parcela_franja)

    congelar_validacion_parser = subparsers.add_parser(
        "congelar-validacion",
        help="Congela la versión siguiente del conjunto de validación con sus tres partes "
        "(casos.json, geometrías curadas y casos de campo); solo en local, nunca en CI",
    )
    congelar_validacion_parser.add_argument(
        "--motivo", required=True, help="Motivo de la versión nueva (obligatorio, no vacío)"
    )
    congelar_validacion_parser.add_argument(
        "--fecha",
        type=date.fromisoformat,
        default=None,
        help="Fecha de la congelación AAAA-MM-DD (por defecto, hoy)",
    )
    congelar_validacion_parser.add_argument(
        "--casos",
        type=Path,
        default=Path("docs/validacion/casos.json"),
        help="casos.json; el CONGELADO-v<N>.md se escribe en su directorio",
    )
    congelar_validacion_parser.add_argument(
        "--geometrias",
        type=Path,
        default=Path("curated/validacion/geometrias"),
        help="Geometrías curadas (#540); todas deben aplicarse",
    )
    congelar_validacion_parser.add_argument(
        "--campo",
        type=Path,
        default=Path("curated/validacion/campo"),
        help="Casos de campo casos_campo@1 (#547); ninguno caducado ni inválido",
    )
    congelar_validacion_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Indicios publicados de referencia para la huella de los casos de indicios",
    )
    congelar_validacion_parser.add_argument(
        "--referencia-candidatos",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Candidatos internos de referencia para la huella de los casos de candidatos",
    )
    congelar_validacion_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda; el límite del IGN comprueba que la línea está dentro del término",
    )
    congelar_validacion_parser.add_argument(
        "--sin-red",
        action="store_true",
        help="Solo desde la caché; sin el límite, las geometrías no se aplican y no se congela",
    )
    congelar_validacion_parser.set_defaults(func=_congelar_validacion)

    comprobar_validacion_parser = subparsers.add_parser(
        "comprobar-validacion",
        help="Dice qué parte del conjunto de validación (casos.json, geometrias, campo) "
        "cambió desde la versión vigente; sin red",
    )
    comprobar_validacion_parser.add_argument(
        "--casos",
        type=Path,
        default=Path("docs/validacion/casos.json"),
        help="casos.json; los CONGELADO*.md se buscan en su directorio",
    )
    comprobar_validacion_parser.add_argument(
        "--geometrias",
        type=Path,
        default=Path("curated/validacion/geometrias"),
        help="Directorio de las geometrías curadas",
    )
    comprobar_validacion_parser.add_argument(
        "--campo",
        type=Path,
        default=Path("curated/validacion/campo"),
        help="Directorio de los casos de campo",
    )
    comprobar_validacion_parser.set_defaults(func=_comprobar_validacion)

    publicar_parser = subparsers.add_parser(
        "publicar-capas",
        help=(
            "Publica vías pecuarias, camino actual, montes de utilidad pública o la zona de "
            "servidumbre aproximada de los cauces o los puntos del NGBE (nomenclator_ngbe) en "
            "site/datos (EPSG:4326, con procedencia)"
        ),
    )
    publicar_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    publicar_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    publicar_parser.add_argument(
        "--capa",
        choices=sorted(PUBLISHABLE_LAYER_IDS),
        action="append",
        default=[],
        help="Capa a publicar (repetible; por defecto, vias_pecuarias y camino_actual)",
    )
    publicar_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived"),
        help=(
            "Directorio con las capas derivadas (vias_pecuarias/, camino_actual/, "
            "montes_utilidad_publica/, servidumbre_cauces/)"
        ),
    )
    publicar_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("site/datos"),
        help="Directorio publicado del sitio",
    )
    publicar_parser.set_defaults(func=_publicar_capas)

    vias_parser = subparsers.add_parser(
        "publicar-vias",
        help="Une las vías pecuarias por CD_VP y publica site/datos/vias.json (siempre sin red)",
    )
    vias_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    vias_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Directorio con las capas ya publicadas (vias_pecuarias/<ine>.geojson)",
    )
    vias_parser.add_argument(
        "--salida", type=Path, default=Path("site/datos"), help="Directorio publicado del sitio"
    )
    vias_parser.add_argument(
        "--curated-vias",
        type=Path,
        default=Path("curated/vias_pecuarias"),
        help="Directorio con la anchura legal curada (<ine>/anchuras.json; historia #469)",
    )
    vias_parser.add_argument(
        "--curated-normativa",
        type=Path,
        default=Path("curated/normativa"),
        help="Directorio del catálogo normativo (catalogo.json; divulgación del tipo, #522)",
    )
    vias_parser.add_argument(
        "--tramos-indicio",
        type=Path,
        default=Path("data/derived/tramos_indicio/interno"),
        help="Ficheros internos <ine>.json de `tramos-indicio`: longitud del eje (#865)",
    )
    vias_parser.set_defaults(func=_publicar_vias)

    cobertura_parser = subparsers.add_parser(
        "publicar-cobertura",
        help="Publica en site/datos los contornos de los municipios cubiertos (visor)",
    )
    cobertura_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    cobertura_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    cobertura_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; falla si falta algo"
    )
    cobertura_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    cobertura_parser.add_argument(
        "--salida", type=Path, default=Path("site/datos"), help="Directorio publicado del sitio"
    )
    cobertura_parser.set_defaults(func=_publicar_cobertura)

    inventario_parser = subparsers.add_parser(
        "publicar-inventario",
        help="Publica en site/datos el estado del inventario de caminos por municipio (visor)",
    )
    inventario_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    inventario_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    inventario_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/inventario/estado.json"),
        help="Fichero curado del estado del inventario",
    )
    inventario_parser.add_argument(
        "--salida", type=Path, default=Path("site/datos"), help="Directorio publicado del sitio"
    )
    inventario_parser.set_defaults(func=_publicar_inventario)

    solicitud_parser = subparsers.add_parser(
        "publicar-solicitud-inventario",
        help="Genera site/modelo-solicitud-inventario.html si la revisión jurídica lo autoriza",
    )
    solicitud_parser.add_argument(
        "--revision",
        type=Path,
        default=Path("curated/inventario/solicitud/revision_juridica.json"),
        help="Fichero curado de la revisión jurídica",
    )
    solicitud_parser.add_argument(
        "--salida", type=Path, default=Path("site"), help="Directorio del sitio"
    )
    solicitud_parser.set_defaults(func=_publicar_solicitud_inventario)

    indicios_parser = subparsers.add_parser(
        "publicar-discrepancias",
        help="Publica los indicios de discrepancia en site/datos (EPSG:4326, con su ficha)",
    )
    indicios_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    indicios_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    indicios_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/discrepancias/publicable"),
        help="Directorio con los ficheros publicables de `discrepancias`",
    )
    indicios_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("site/datos"),
        help="Directorio publicado del sitio",
    )
    indicios_parser.add_argument(
        "--interno",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio con los ficheros internos de `discrepancias` (nunca se publican)",
    )
    indicios_parser.add_argument(
        "--comparacion",
        type=Path,
        default=Path("data/derived/comparacion_indicios"),
        help="Directorio con los manifiestos <ine>.json de `imagenes-comparacion-indicios`",
    )
    indicios_parser.add_argument(
        "--serie",
        type=Path,
        default=Path("data/derived/comparacion_serie_indicios"),
        help="Directorio con los manifiestos v3 <ine>.json de `imagenes-serie-indicios` "
        "(recorrido)",
    )
    indicios_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Capas derivadas de la tabla de convergencia (vias_pecuarias, camino_actual, "
        "camino_asfaltado, catastro_caminos) y de la cita del callejero (callejero_caminos, "
        "de callejero-caminos-municipios; historia #625)",
    )
    indicios_parser.add_argument(
        "--curated-historico",
        type=Path,
        default=Path("curated/historico"),
        help="Unidades históricas georreferenciadas (entrada humana versionada)",
    )
    indicios_parser.add_argument(
        "--cache-historico",
        type=Path,
        default=Path("data/raw/ign_planimetrias"),
        help="Caché de las imágenes de trabajo de las unidades históricas (sin red)",
    )
    indicios_parser.add_argument(
        "--curated-vias",
        type=Path,
        default=Path("curated/vias_pecuarias"),
        help="Estado jurídico curado de las vías pecuarias (<ine>/estado_juridico.json y "
        "anchuras.json; entrada humana versionada)",
    )
    indicios_parser.add_argument(
        "--tramos",
        type=Path,
        default=Path("data/derived/tramos_indicio/interno"),
        help="Directorio con los ficheros internos <ine>.json de `tramos-indicio` "
        "(nunca se publican)",
    )
    indicios_parser.add_argument(
        "--zona-edificada",
        type=Path,
        default=Path("data/derived/zona_edificada/interno"),
        help="Directorio con los ficheros internos <ine>.json de `zona-edificada` "
        "(nunca se publican; historia #416)",
    )
    indicios_parser.add_argument(
        "--planeamiento-trozos",
        type=Path,
        default=Path("data/derived/planeamiento_trozos/interno"),
        help="Directorio con los ficheros internos <ine>.json de `planeamiento-trozos` "
        "(nunca se publican; historia #416)",
    )
    indicios_parser.add_argument(
        "--red-ign-trozos",
        type=Path,
        default=DEFAULT_ROAD_CROSSING_DIR,
        help="Directorio con los ficheros internos <ine>.json de `red-ign-trozos` "
        "(nunca se publican; historia #844)",
    )
    indicios_parser.add_argument(
        "--revisiones-indicios",
        type=Path,
        default=Path("curated/indicios"),
        help="Revisiones de los indicios (solo lectura; <ine>/revisiones/<usuario>.json; #735)",
    )
    indicios_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Régimen de revisión vigente (solo lectura; #735)",
    )
    indicios_parser.add_argument(
        "--campo",
        type=Path,
        default=Path("curated/campo"),
        help="Comprobaciones de campo (solo lectura; <ine>/<usuario>.json; #735)",
    )
    indicios_parser.add_argument(
        "--cruces",
        type=Path,
        default=None,
        help="Directorio del fichero INTERNO <ine>.json con los cruces con suelo de "
        "infraestructuras que recorta el visor (nunca se publica; historia #745). Por defecto "
        "data/derived/cruces_infraestructura/interno",
    )
    indicios_parser.add_argument(
        "--retirados",
        type=Path,
        default=None,
        help="Directorio del fichero INTERNO <ine>.json con los trozos retirados por #416 con "
        "los que publicar-franja recorta las piezas (nunca se publica; historia #772). Por "
        "defecto data/derived/retirada/interno",
    )
    indicios_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Directorio de la colección INTERNA <ine>.geojson de los indicios revisables: lo "
        "que se publicaría sin aplicar decisiones (nunca bajo site/; historia #870, ADR 0153). "
        "Por defecto data/derived/discrepancias/revisables",
    )
    indicios_parser.add_argument(
        "--umbral-aparece",
        # Sin validar aquí: argparse saldría con 2 y el criterio pide 1 (#315, #316).
        type=float,
        default=APPEARS_MIN_FRACTION,
        help="Fracción mínima del tramo para «Aparece», en (0, 1] (por defecto 0,5)",
    )
    indicios_parser.set_defaults(func=_publicar_discrepancias)

    kit_parser = subparsers.add_parser(
        "publicar-kit-campo",
        help="Exporta los tramos publicados de un municipio a GPX y KML en site/datos/kit",
    )
    kit_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    kit_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    kit_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("site/datos"),
        help="Directorio publicado con las capas (site/datos)",
    )
    kit_parser.add_argument(
        "--salida", type=Path, default=Path("site/datos"), help="Directorio publicado del sitio"
    )
    kit_parser.set_defaults(func=_publicar_kit_campo)

    qfield_parser = subparsers.add_parser(
        "publicar-kit-campo-qfield",
        help="Genera el proyecto de QField (GeoPackage, .qgs y ZIP) en site/datos/kit/<ine>/qfield",
    )
    qfield_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    qfield_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    qfield_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("site/datos"),
        help="Directorio publicado con las capas (site/datos)",
    )
    qfield_parser.add_argument(
        "--salida", type=Path, default=Path("site/datos"), help="Directorio publicado del sitio"
    )
    qfield_parser.add_argument(
        "--incluir-en-indice",
        action="store_true",
        help="Añade el proyecto a kit/indice.json (solo tras abrirlo en QField)",
    )
    qfield_parser.set_defaults(func=_publicar_kit_campo_qfield)

    tramos_parser = subparsers.add_parser(
        "publicar-candidatos",
        help="Publica los tramos a verificar aprobados en site/datos (EPSG:4326, con su ficha)",
    )
    tramos_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE (repetible); solo se publican los `verificado` en la tabla de códigos "
        "de Catastro (CADASTRE_MUNICIPALITIES)",
    )
    tramos_parser.add_argument(
        "--medicion",
        type=Path,
        default=Path("data/derived/validacion/medicion.json"),
        help="Informe de `medir-candidatos` de la misma versión del método",
    )
    tramos_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    tramos_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Entrada humana versionada: <ine>/revision.json",
    )
    tramos_parser.add_argument(
        "--comparacion",
        type=Path,
        default=Path("data/derived/comparacion"),
        help="Directorio con los manifiestos <ine>.json de `imagenes-comparacion`",
    )
    tramos_parser.add_argument(
        "--serie",
        type=Path,
        default=Path("data/derived/comparacion_serie"),
        help="Directorio con los manifiestos v3 <ine>.json de `imagenes-serie` (recorrido)",
    )
    tramos_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("site/datos"),
        help="Directorio publicado del sitio",
    )
    tramos_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Capas derivadas de la tabla de convergencia (vias_pecuarias, camino_actual, "
        "camino_asfaltado, catastro_caminos)",
    )
    tramos_parser.add_argument(
        "--curated-historico",
        type=Path,
        default=Path("curated/historico"),
        help="Unidades históricas georreferenciadas (entrada humana versionada)",
    )
    tramos_parser.add_argument(
        "--cache-historico",
        type=Path,
        default=Path("data/raw/ign_planimetrias"),
        help="Caché de las imágenes de trabajo de las unidades históricas (sin red)",
    )
    tramos_parser.add_argument(
        "--umbral-aparece",
        # Sin validar aquí: argparse saldría con 2 y el criterio pide 1 (#315).
        type=float,
        default=APPEARS_MIN_FRACTION,
        help="Fracción mínima del tramo para «Aparece», en (0, 1] (por defecto 0,5)",
    )
    tramos_parser.set_defaults(func=_publicar_candidatos)

    paquete_parser = subparsers.add_parser(
        "paquete-evidencia",
        help="Reúne en local el paquete de evidencia de cada candidato para el backoffice "
        "(interno; nunca en site/)",
    )
    paquete_parser.add_argument(
        "--municipio", action="append", default=[], help="Código INE (repetible)"
    )
    paquete_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    for option, default, text in (
        ("--entrada", "data/derived/candidatos/interno", "Ficheros internos de candidatos"),
        (
            "--discrepancias",
            "data/derived/discrepancias/interno",
            "Informes INTERNOS de discrepancias",
        ),
        ("--capas", "data/derived", "Capas derivadas (vías pecuarias, camino actual, …)"),
        ("--comparacion", "data/derived/comparacion", "Manifiestos de `imagenes-comparacion`"),
        ("--medicion", "data/derived/validacion/medicion.json", "Informe de `medir-candidatos`"),
        ("--prioridad", "data/derived/prioridad_red/interno", "Informes de `prioridad-red`"),
        ("--curated", "curated/candidatos", "Solo <ine>/observaciones.json (nunca revisiones)"),
        ("--curated-anchuras", "curated/vias_pecuarias", "Anchura legal curada (#283)"),
        ("--curated-historico", "curated/historico", "Unidades históricas georreferenciadas"),
        ("--cache-historico", "data/raw/ign_planimetrias", "Imágenes de trabajo históricas"),
        ("--cache", "data/raw", "Caché cruda (vías pecuarias de la IDEM, sin red)"),
        ("--publicado", "site/datos", "Capas publicadas (solo lectura) para las conexiones"),
        (
            "--parcela-franja",
            "data/derived/parcela_franja/interno",
            "Ficheros internos de `parcela-en-franja` (#443)",
        ),
        (
            "--ocupacion",
            "data/derived/ocupacion/interno",
            "Ficheros internos de `ocupacion-franja` (#241)",
        ),
        ("--salida", "data/derived/backoffice/paquetes", "Directorio de salida (nunca site/)"),
    ):
        paquete_parser.add_argument(option, type=Path, default=Path(default), help=text)
    paquete_parser.set_defaults(func=_paquete_evidencia)

    indicios_parser = subparsers.add_parser(
        "paquete-indicios",
        help="Reúne en local el paquete de evidencia de cada indicio publicado para el "
        "backoffice (interno; nunca en site/; solo lee lo publicado)",
    )
    indicios_parser.add_argument(
        "--municipio", action="append", default=[], help="Código INE (repetible)"
    )
    indicios_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    indicios_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (solo lectura): discrepancias, vias_pecuarias y camino_actual",
    )
    indicios_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870): lo publicado "
        "más los tramos retirados por revisión. Sin fichero, solo lo publicado",
    )
    indicios_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_indicios"),
        help="Directorio de salida (nunca site/)",
    )
    indicios_parser.add_argument(
        "--cruces",
        type=Path,
        default=DEFAULT_CROSSINGS_DIR,
        help="Directorio del fichero INTERNO <ine>.json de cruces con infraestructura que "
        "deja publicar-discrepancias (por defecto data/derived/cruces_infraestructura/interno)",
    )
    indicios_parser.set_defaults(func=_paquete_indicios)

    franjas_parser = subparsers.add_parser(
        "paquete-franjas",
        help="Reúne en local el paquete de evidencia de cada indicio de franja pendiente de "
        "revisar, confianza alta o media (interno; nunca en site/; solo ficheros internos)",
    )
    franjas_parser.add_argument(
        "--municipio", action="append", default=[], help="Código INE (repetible)"
    )
    franjas_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    franjas_parser.add_argument(
        "--capas",
        type=Path,
        default=Path("data/derived"),
        help="Directorio de las capas derivadas (usa vias_pecuarias/<ine>.geojson)",
    )
    franjas_parser.add_argument(
        "--estrechamiento",
        type=Path,
        default=Path("data/derived/estrechamiento/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `estrechamiento-via-pecuaria`",
    )
    franjas_parser.add_argument(
        "--parcela-franja",
        type=Path,
        default=Path("data/derived/parcela_franja/interno"),
        help="Ficheros internos <codigo_ine>.geojson de `parcela-en-franja`",
    )
    franjas_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/franjas"),
        help="Revisiones humanas versionadas: <ine>/revisiones/<usuario>.json",
    )
    franjas_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Revisoras activas: fija el régimen",
    )
    franjas_parser.add_argument(
        "--retirados",
        type=Path,
        default=DEFAULT_WITHDRAWN_DIR,
        help="Ficheros internos <ine>.json de trozos retirados por #416 (por defecto "
        "data/derived/retirada/interno); con --publicado añade a la cola los trozos cuya pieza "
        "tiene señal de franja media o alta (ADR 0138). Un municipio sin ninguno de los dos "
        "ficheros sale solo con franjas",
    )
    franjas_parser.add_argument(
        "--publicado",
        type=Path,
        default=DEFAULT_STRIP_PUBLISHED_DIR,
        help="Capas publicadas (solo lectura; por defecto site/datos): "
        "discrepancias/<ine>.geojson, con cuya huella debe casar el fichero de trozos retirados",
    )
    franjas_parser.add_argument(
        "--sin-retirados",
        action="store_true",
        help="No lee los trozos retirados: solo franjas, como antes de #783 (no va con "
        "--retirados ni --publicado)",
    )
    franjas_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_franjas"),
        help="Directorio de salida (nunca site/ ni infra/)",
    )
    franjas_parser.set_defaults(func=_paquete_franjas)

    dossier_parser = subparsers.add_parser(
        "dossier",
        help="Genera en local el dossier HTML de tramos a verificar aprobados a mano",
    )
    dossier_parser.add_argument(
        "--tramo",
        action="append",
        default=[],
        help="candidate_id (16 hexadecimales) de un tramo aprobado vigente (repetible)",
    )
    dossier_parser.add_argument(
        "--municipio",
        default="28043",
        help="Código INE de un municipio `verificado` en la tabla de códigos de Catastro "
        "(por defecto 28043)",
    )
    dossier_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/dossier"),
        help="Directorio de salida: <salida>/<ine>/<candidate_id>.html",
    )
    dossier_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    dossier_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Entrada humana versionada: <ine>/revision.json",
    )
    dossier_parser.add_argument(
        "--comparacion",
        type=Path,
        default=Path("data/derived/comparacion"),
        help="Manifiestos internos <ine>.json de imagenes-comparacion (como --tramos de #168)",
    )
    dossier_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw"),
        help="Caché cruda con las imágenes (solo lectura; el comando nunca descarga)",
    )
    dossier_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Capas publicadas (vias_pecuarias, camino_actual) para la ficha de inventario",
    )
    dossier_parser.add_argument(
        "--curated-anchuras",
        type=Path,
        default=Path("curated/vias_pecuarias"),
        help="Anchuras legales curadas <ine>/anchuras.json (solo lectura)",
    )
    dossier_parser.add_argument(
        "--curated-normativa",
        type=Path,
        default=Path("curated/normativa"),
        help="Catálogo de citas normativas catalogo.json (solo lectura)",
    )
    dossier_parser.add_argument(
        "--fotogramas",
        type=Path,
        default=Path("data/derived/fotogramas"),
        help="Fotogramas históricos encajados de `fotogramas-candidatos` (solo lectura, interno); "
        "la sección solo sale con los textos aprobados por el fundador",
    )
    dossier_parser.set_defaults(func=_dossier)

    informe_parser = subparsers.add_parser(
        "informe",
        help="Genera en local el informe HTML por destinatario y municipio de los tramos "
        "aprobados (interno; nunca en site/)",
    )
    informe_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible, obligatorio)",
    )
    informe_parser.add_argument(
        "--destinatario",
        action="append",
        default=[],
        help="recipient_id del catálogo (repetible); sin él, todos los destinatarios",
    )
    informe_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/informes"),
        help="Directorio de salida: <salida>/<destinatario>/<ine>.html, <ine>-anexos/ e "
        "indice.html (nunca bajo site/ ni curated/)",
    )
    _informe_inputs = (
        ("--entrada", "data/derived/candidatos/interno", "Ficheros internos de candidatos"),
        ("--curated", "curated/candidatos", "Revisiones e inventario: <ine>/revision.json"),
        ("--comparacion", "data/derived/comparacion", "Manifiestos de imagenes-comparacion"),
        ("--cache", "data/raw", "Caché cruda con las imágenes (solo lectura)"),
        ("--publicado", "site/datos", "Capas publicadas para la ficha de inventario"),
        ("--curated-anchuras", "curated/vias_pecuarias", "Anchuras legales curadas"),
        ("--curated-normativa", "curated/normativa", "Catálogo de citas normativas"),
        ("--fotogramas", "data/derived/fotogramas", "Fotogramas históricos encajados"),
        ("--derivado", "data/derived", "Capas derivadas de la tabla de convergencia"),
        ("--curated-historico", "curated/historico", "Unidades históricas georreferenciadas"),
        ("--cache-historico", "data/raw/ign_planimetrias", "Caché de las unidades históricas"),
        ("--curated-destinatarios", "curated/informes", "Catálogo destinatarios.json"),
        ("--curated-vias", "curated/vias_pecuarias", "Estado jurídico curado de las vías"),
        ("--prioridad", "data/derived/prioridad_red/interno", "Informes de prioridad-red"),
    )
    for option, default, text in _informe_inputs:
        informe_parser.add_argument(
            option, type=Path, default=Path(default), help=f"{text} (solo lectura)"
        )
    informe_parser.set_defaults(func=_informe)

    comparacion_parser = subparsers.add_parser(
        "imagenes-comparacion",
        help="Imágenes de comparación de los tramos de un municipio y su manifiesto interno",
    )
    comparacion_parser.add_argument(
        "--municipio", type=_municipality_code, required=True, help="Código INE de 5 dígitos"
    )
    comparacion_parser.add_argument(
        "--tramos", type=Path, required=True, help="GeoJSON de tramos en EPSG:25830, con id opaco"
    )
    comparacion_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; un hueco es un fallo"
    )
    comparacion_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    comparacion_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/comparacion"),
        help="Directorio de los manifiestos <codigo_ine>.json",
    )
    comparacion_parser.set_defaults(func=_imagenes_comparacion)

    indicios_parser = subparsers.add_parser(
        "imagenes-comparacion-indicios",
        help="Imágenes de comparación de los indicios publicables y su manifiesto interno",
    )
    indicios_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    indicios_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    indicios_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio del informe INTERNO de discrepancias (<ine>.geojson)",
    )
    indicios_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; un hueco es un fallo"
    )
    indicios_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    indicios_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/comparacion_indicios"),
        help="Directorio de los manifiestos <codigo_ine>.json (interno, no se publica)",
    )
    indicios_parser.set_defaults(func=_imagenes_comparacion_indicios)

    serie_parser = subparsers.add_parser(
        "imagenes-serie",
        help="Serie completa de vuelos de los tramos de un municipio y su manifiesto interno v3",
    )
    serie_parser.add_argument(
        "--municipio", type=_municipality_code, required=True, help="Código INE de 5 dígitos"
    )
    serie_parser.add_argument(
        "--tramos", type=Path, required=True, help="GeoJSON de tramos en EPSG:25830, con id opaco"
    )
    serie_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; un hueco es un fallo"
    )
    serie_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    serie_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/comparacion_serie"),
        help="Directorio de los manifiestos v3 <codigo_ine>.json (interno, no se publica)",
    )
    serie_parser.set_defaults(func=_imagenes_serie)

    serie_indicios_parser = subparsers.add_parser(
        "imagenes-serie-indicios",
        help="Serie completa de vuelos de los indicios publicables y su manifiesto interno v3",
    )
    serie_indicios_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    serie_indicios_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    serie_indicios_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/discrepancias/interno"),
        help="Directorio del informe INTERNO de discrepancias (<ine>.geojson)",
    )
    serie_indicios_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; un hueco es un fallo"
    )
    serie_indicios_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Directorio de la caché cruda"
    )
    serie_indicios_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/comparacion_serie_indicios"),
        help="Directorio de los manifiestos v3 <codigo_ine>.json (interno, no se publica)",
    )
    serie_indicios_parser.set_defaults(func=_imagenes_serie_indicios)

    fotogramas_parser = subparsers.add_parser(
        "fotogramas-candidatos",
        help="Fotogramas históricos de la Fototeca del CNIG de los candidatos aprobados (interno)",
    )
    fotogramas_subparsers = fotogramas_parser.add_subparsers(
        dest="fotogramas_command", required=True
    )
    preparar_parser = fotogramas_subparsers.add_parser(
        "preparar",
        help="Elegir el fotograma de cada vuelo y guardar su recorte por WMS (solo en local)",
    )
    preparar_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    preparar_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    preparar_parser.add_argument(
        "--sin-red", action="store_true", help="Solo la caché cruda; un hueco es un fallo"
    )
    preparar_parser.add_argument(
        "--cache", type=Path, default=Path("data/raw"), help="Raíz de la caché cruda"
    )
    preparar_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    preparar_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Revisiones humanas de los candidatos",
    )
    preparar_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/fotogramas"),
        help="Directorio de salida interno (nunca bajo site/ ni curated/)",
    )
    preparar_parser.set_defaults(func=_fotogramas_candidatos_preparar)

    encaje_parser = fotogramas_subparsers.add_parser(
        "encaje",
        help="Encajar los fotogramas con puntos de control sobre PNOA y dibujar el trazado (local)",
    )
    encaje_parser.add_argument(
        "--municipio",
        type=_municipality_code,
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    encaje_parser.add_argument(
        "--ambito", action="store_true", help="Los 7 municipios del primer hito"
    )
    encaje_parser.add_argument(
        "--curated-fotogramas",
        type=Path,
        default=Path("curated/fotogramas"),
        help="Puntos de control y aprobaciones humanas (solo lectura)",
    )
    encaje_parser.add_argument(
        "--derivado",
        type=Path,
        default=Path("data/derived/fotogramas"),
        help="Derivado interno de #626 y salida de los encajes (nunca bajo site/ ni curated/)",
    )
    encaje_parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("data/derived/candidatos/interno"),
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos",
    )
    encaje_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Revisiones humanas de los candidatos",
    )
    encaje_parser.set_defaults(func=_fotogramas_candidatos_encaje)

    historico_parser = subparsers.add_parser(
        "historico", help="Trazados históricos georreferenciados de una unidad (ADR 0043)"
    )
    historico_subparsers = historico_parser.add_subparsers(dest="historico_command", required=True)
    for name, helptext, handler in (
        (
            "ajuste",
            "Medir el ajuste de los puntos de control de una unidad (sin base)",
            _historico_ajuste,
        ),
        ("cargar", "Cargar en PostGIS los trazados aprobados de una unidad", _historico_cargar),
    ):
        unit_parser = historico_subparsers.add_parser(name, help=helptext)
        unit_parser.add_argument("unit_id", help="Identificador de la unidad, p. ej. 280075-w1")
        unit_parser.add_argument(
            "--curated",
            type=Path,
            default=Path("curated/historico"),
            help="Directorio con una carpeta por unidad",
        )
        unit_parser.add_argument(
            "--cache",
            type=Path,
            default=Path("data/raw/ign_planimetrias"),
            help="Caché cruda de las imágenes de trabajo",
        )
        unit_parser.add_argument(
            "--sin-red", action="store_true", help="Solo la caché; sin imagen es un error"
        )
        unit_parser.set_defaults(func=handler)
    evidencia_parser = historico_subparsers.add_parser(
        "evidencia",
        help="PNG de dos paneles de cada trazado propuesto de una unidad, para revisarlo",
    )
    evidencia_parser.add_argument("unit_id", help="Unidad, p. ej. 280075-w1")
    evidencia_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/historico"),
        help="Entrada humana versionada; la evidencia se escribe en <unit_id>/evidencia/",
    )
    evidencia_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw/ign_planimetrias"),
        help="Caché cruda de las imágenes de trabajo",
    )
    evidencia_parser.add_argument(
        "--cache-pnoa",
        type=Path,
        default=Path("data/raw/pnoa_ma"),
        help="Caché cruda de las respuestas PNG de PNOA",
    )
    evidencia_parser.add_argument(
        "--sin-red", action="store_true", help="Solo las cachés; un hueco es un fallo"
    )
    evidencia_parser.set_defaults(func=_historico_evidencia)

    imagen_pdf_parser = historico_subparsers.add_parser(
        "imagen-pdf",
        help="Colocar en la caché la imagen de una página del PDF de Loup o de Aguirre (ADR 0110)",
    )
    imagen_pdf_parser.add_argument("--pdf", type=Path, required=True, help="PDF del documento")
    imagen_pdf_parser.add_argument(
        "--pagina", required=True, help="Página del PDF, base 1 (Loup 1..11, Aguirre 1..16)"
    )
    imagen_pdf_parser.add_argument(
        "--documento", required=True, choices=sorted(DOCUMENT_OPTIONS), help="loup o aguirre"
    )
    imagen_pdf_parser.add_argument(
        "--hoja", type=int, default=1, help="Número de la unidad en la página (h<n>); por defecto 1"
    )
    imagen_pdf_parser.add_argument(
        "--cache",
        type=Path,
        default=Path("data/raw/ign_planimetrias"),
        help="Caché cruda de las imágenes de trabajo",
    )
    imagen_pdf_parser.set_defaults(func=_historico_imagen_pdf)

    catastro_historico_parser = subparsers.add_parser(
        "catastro-historico",
        help="Hojas de renovación del Catastro de rústica, solo uso interno (ADR 0074)",
    )
    catastro_historico_subparsers = catastro_historico_parser.add_subparsers(
        dest="catastro_historico_command", required=True
    )
    extraer_parser = catastro_historico_subparsers.add_parser(
        "extraer",
        help="Sacar del PDF la imagen de trabajo de una hoja, tal cual, sin recodificar",
    )
    extraer_parser.add_argument("--pdf", type=Path, required=True, help="PDF de la hoja")
    extraer_parser.add_argument("--ine", required=True, help="Código INE del municipio (5 dígitos)")
    extraer_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/catastro_historico"),
        help="Directorio de salida; la imagen va a <salida>/<ine>/trabajo/<sha256>.jpg",
    )
    extraer_parser.set_defaults(func=_catastro_historico_extraer)
    encaje_parser = catastro_historico_subparsers.add_parser(
        "encaje",
        help=(
            "Encajar hojas de renovación por la cuadrícula UTM impresa o por puntos de control "
            "sobre PNOA, según el formato de hoja.json (uso interno)"
        ),
    )
    encaje_parser.add_argument(
        "unit_ids", nargs="*", metavar="UNIT_ID", help="Unidades (<ine>-<producto>-<hoja>)"
    )
    encaje_parser.add_argument(
        "--todas", action="store_true", help="Todas las unidades del directorio curado"
    )
    encaje_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/catastro_historico"),
        help="Entrada humana de las unidades",
    )
    encaje_parser.add_argument(
        "--datos",
        type=Path,
        default=Path("data/raw/catastro_historico"),
        help="Raíz de los PDF y de su procedencia (rutas de hoja.json)",
    )
    encaje_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/catastro_historico"),
        help="Directorio de salida; el informe va a <salida>/<ine>/<unit_id>.encaje.json",
    )
    encaje_parser.set_defaults(func=_catastro_historico_encaje)

    importar_parser = subparsers.add_parser(
        "importar-decisiones",
        help="Importar a curated/candidatos/<ine>/revisiones/ las decisiones exportadas del "
        "backoffice (historia #418, ADR 0094). Solo en local o en el workflow del repo "
        "privado (ADR 0127). Sin red",
    )
    importar_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (obligatorio, repetible); debe casar con el del fichero",
    )
    importar_parser.add_argument(
        "--entrada",
        action="append",
        default=[],
        help="Fichero exportacion@1 descargado de /api/exportar (obligatorio, repetible), "
        "normalmente en data/raw/backoffice/",
    )
    importar_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/candidatos"),
        help="Entrada humana versionada; solo se escribe en <curated>/<ine>/revisiones/",
    )
    importar_parser.add_argument(
        "--entrada-candidatos",
        type=Path,
        default=None,
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos "
        "(las huellas exportadas deben ser las actuales); por defecto "
        "data/derived/candidatos/interno. Excluyente con --paquetes-candidatos",
    )
    importar_parser.add_argument(
        "--paquetes-candidatos",
        type=Path,
        default=None,
        help="Directorio con <ine>/indice.json de los paquetes de evidencia (tras `datos-privados "
        "sincronizar --fuente backoffice_paquetes`, p. ej. data/derived/backoffice/paquetes): de "
        "ahí salen las huellas, sin el fichero interno (historia #708, ADR 0127)",
    )
    importar_parser.add_argument(
        "--caducadas",
        choices=("fallar", "informar"),
        default="fallar",
        help="Qué hacer con una decisión de huella caducada o de elemento que ya no existe: "
        "fallar el municipio entero (por defecto) o saltarla y listarla (historia #709)",
    )
    importar_parser.add_argument(
        "--resumen",
        type=Path,
        default=None,
        help="Escribe aquí el resumen_importacion@1 (recuentos e ids, nada más); no puede "
        "estar bajo site/ ni curated/ (historia #709)",
    )
    importar_parser.set_defaults(func=_importar_decisiones)

    importar_indicios_parser = subparsers.add_parser(
        "importar-decisiones-indicios",
        help="Importar a curated/indicios/<ine>/revisiones/ las decisiones de indicios "
        "exportadas del backoffice (historia #566, ADR de #513). Solo el fundador, en local; "
        "ningún agente ni workflow lo ejecuta. Sin red",
    )
    importar_indicios_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (obligatorio, repetible); debe casar con el del fichero",
    )
    importar_indicios_parser.add_argument(
        "--entrada",
        action="append",
        default=[],
        help="Fichero exportacion_indicios@1 descargado de /api/indicios/exportar (obligatorio, "
        "repetible), normalmente en data/raw/backoffice/",
    )
    importar_indicios_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/indicios"),
        help="Entrada humana versionada; solo se escribe en <curated>/<ine>/revisiones/ y "
        "retirados/. No puede ser un directorio candidatos ni estar dentro de uno",
    )
    importar_indicios_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Régimen de revisoras (el mismo de los candidatos; solo se lee)",
    )
    importar_indicios_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Directorio con discrepancias/<ine>.geojson publicado (las huellas exportadas "
        "deben ser las de este fichero)",
    )
    importar_indicios_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870): lo publicado "
        "más los tramos retirados por revisión. Sin fichero, solo lo publicado",
    )
    importar_indicios_parser.add_argument(
        "--caducadas",
        choices=("fallar", "informar"),
        default="fallar",
        help="Qué hacer con una decisión de huella caducada o de elemento que ya no existe: "
        "fallar el municipio entero (por defecto) o saltarla y listarla (historia #709)",
    )
    importar_indicios_parser.add_argument(
        "--resumen",
        type=Path,
        default=None,
        help="Escribe aquí el resumen_importacion@1 (recuentos e ids, nada más); no puede "
        "estar bajo site/ ni curated/ (historia #709)",
    )
    importar_indicios_parser.set_defaults(func=_importar_decisiones_indicios)

    importar_franja_parser = subparsers.add_parser(
        "importar-decisiones-franja",
        help="Importar a curated/franjas/<ine>/revisiones/ las decisiones de franjas exportadas "
        "del backoffice, y a retirados/ las de los trozos retirados, un registro interno que no "
        "publica nada (historias #775 y #785, ADR de #769 y 0138). Solo el fundador, en local; "
        "ningún agente ni workflow lo ejecuta. Sin red",
    )
    importar_franja_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (obligatorio, repetible); debe casar con el del fichero",
    )
    importar_franja_parser.add_argument(
        "--entrada",
        action="append",
        default=[],
        help="Fichero exportacion_franjas@1 descargado de /api/franjas/exportar (obligatorio, "
        "repetible), normalmente en data/raw/backoffice/",
    )
    importar_franja_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/franjas"),
        help="Entrada humana versionada; solo se escribe en <curated>/<ine>/revisiones/ y "
        "retirados/. No puede ser un directorio candidatos, indicios ni campo ni estar dentro "
        "de uno",
    )
    importar_franja_parser.add_argument(
        "--revisoras",
        type=Path,
        default=Path("curated/candidatos/revisoras.json"),
        help="Régimen de revisoras (el mismo de los candidatos; solo se lee)",
    )
    importar_franja_parser.add_argument(
        "--paquetes-franjas",
        type=Path,
        default=None,
        help="Directorio con <ine>/indice.json de los paquetes de franjas y trozos retirados (tras "
        "`datos-privados sincronizar`): de él salen las huellas (ADR 0127, repo privado). "
        "Excluyente con los ficheros internos",
    )
    importar_franja_parser.add_argument(
        "--capas",
        type=Path,
        default=None,
        help="Capas derivadas (vias_pecuarias/<ine>.geojson) para las huellas locales "
        "(por defecto data/derived)",
    )
    importar_franja_parser.add_argument(
        "--estrechamiento",
        type=Path,
        default=None,
        help="Ficheros internos de `estrechamiento-via-pecuaria` "
        "(por defecto data/derived/estrechamiento/interno)",
    )
    importar_franja_parser.add_argument(
        "--ocupacion",
        type=Path,
        default=None,
        help="Ficheros internos de `ocupacion-franja` (por defecto data/derived/ocupacion/interno)",
    )
    importar_franja_parser.add_argument(
        "--parcela-franja",
        type=Path,
        default=None,
        help="Ficheros internos de `parcela-en-franja` "
        "(por defecto data/derived/parcela_franja/interno)",
    )
    importar_franja_parser.add_argument(
        "--retirados",
        type=Path,
        default=None,
        help="Ficheros internos <ine>.json de trozos retirados por #416 para las huellas locales "
        "de los ids retirado/<pieza>/<k> (por defecto data/derived/retirada/interno; #785)",
    )
    importar_franja_parser.add_argument(
        "--publicado",
        type=Path,
        default=None,
        help="Capas publicadas (solo lectura; por defecto site/datos) con cuya huella debe "
        "casar el fichero de trozos retirados (#785)",
    )
    importar_franja_parser.add_argument(
        "--caducadas",
        choices=("fallar", "informar"),
        default="fallar",
        help="Qué hacer con una decisión de huella caducada o de franja que ya no existe: "
        "fallar el municipio entero (por defecto) o saltarla y listarla (historia #709)",
    )
    importar_franja_parser.add_argument(
        "--resumen",
        type=Path,
        default=None,
        help="Escribe aquí el resumen_importacion@1 (recuentos e ids, nada más); no puede "
        "estar bajo site/ ni curated/ (historia #709)",
    )
    importar_franja_parser.set_defaults(func=_importar_decisiones_franja)

    republicar_parser = subparsers.add_parser(
        "republicar-decisiones",
        help="Republica en site/datos los tramos a verificar y los indicios de un municipio "
        "desde su entrada de publicación, solo si cambia lo que sale de las decisiones "
        "(historia #831, ADR 0146). Sin red",
    )
    republicar_parser.add_argument(
        "--municipio", type=_municipality_code, action="append", default=[], help="INE (repetible)"
    )
    republicar_parser.add_argument(
        "--entradas",
        type=Path,
        default=Path("data/derived/publicacion_entrada"),
        help="<ine>/ con el espejo de data/derived y su manifiesto.json",
    )
    republicar_parser.add_argument(
        "--cache-historico", type=Path, default=Path("data/raw/ign_planimetrias")
    )
    republicar_parser.add_argument("--publicado", type=Path, default=Path("site/datos"))
    republicar_parser.add_argument("--curated", type=Path, default=Path("curated"))
    republicar_parser.add_argument(
        "--resumen", type=Path, default=None, help="Escribe el republicacion@2 (sin ids ni rutas)"
    )
    republicar_parser.set_defaults(func=_republicar_decisiones)

    cuerpo_rep_parser = subparsers.add_parser(
        "cuerpo-pr-republicacion",
        help="Cuerpo de la PR de republicación desde el republicacion@2 (historias #831 y #871)",
    )
    cuerpo_rep_parser.add_argument("--resumen", type=Path, required=True)
    cuerpo_rep_parser.add_argument("--commit", required=True, help="Commit de main (40 hex)")
    cuerpo_rep_parser.add_argument("--salida", type=Path, required=True)
    cuerpo_rep_parser.set_defaults(func=_cuerpo_pr_republicacion)

    cuerpo_parser = subparsers.add_parser(
        "cuerpo-pr-decisiones",
        help="Componer el cuerpo de la PR de decisiones a partir de los resumen_importacion@1 "
        "(historia #709). Solo recuentos e ids; sin red",
    )
    cuerpo_parser.add_argument(
        "--resumen",
        action="append",
        type=Path,
        default=[],
        help="Fichero resumen_importacion@1 (obligatorio, repetible)",
    )
    cuerpo_parser.add_argument(
        "--commit", required=True, help="Commit de main usado (40 hexadecimales)"
    )
    cuerpo_parser.add_argument(
        "--salida",
        type=Path,
        required=True,
        help="Fichero del cuerpo; no puede estar bajo site/ ni curated/",
    )
    cuerpo_parser.set_defaults(func=_cuerpo_pr_decisiones)

    importar_campo_parser = subparsers.add_parser(
        "importar-campo",
        help="Importar a curated/campo/<ine>/ las comprobaciones de campo exportadas del "
        "backoffice (historia #658, ADR 0123). Solo el fundador, en local; ningún agente ni "
        "workflow lo ejecuta. Sin red. Nunca lleva notas, fotos ni el día",
    )
    importar_campo_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (obligatorio, repetible); debe casar con el del fichero",
    )
    importar_campo_parser.add_argument(
        "--entrada",
        action="append",
        default=[],
        help="Fichero exportacion_campo@1 descargado de /api/campo/exportar (obligatorio, "
        "repetible), normalmente en data/raw/backoffice/",
    )
    importar_campo_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated/campo"),
        help="Entrada humana versionada; solo se escribe en <curated>/<ine>/. No puede ser un "
        "directorio candidatos ni indicios ni estar dentro de uno",
    )
    importar_campo_parser.add_argument(
        "--publicado",
        type=Path,
        default=Path("site/datos"),
        help="Directorio con discrepancias/<ine>.geojson publicado (las huellas de los "
        "indicios deben ser las de este fichero)",
    )
    importar_campo_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870): lo publicado "
        "más los tramos retirados por revisión. Sin fichero, solo lo publicado",
    )
    importar_campo_parser.add_argument(
        "--entrada-candidatos",
        type=Path,
        default=None,
        help="Directorio con los ficheros internos <codigo_ine>.geojson de candidatos "
        "(las huellas de los candidatos deben ser las actuales); por defecto "
        "data/derived/candidatos/interno. Excluyente con --paquetes-candidatos",
    )
    importar_campo_parser.add_argument(
        "--paquetes-candidatos",
        type=Path,
        default=None,
        help="Directorio con <ine>/indice.json de los paquetes de evidencia (tras `datos-privados "
        "sincronizar --fuente backoffice_paquetes`, p. ej. data/derived/backoffice/paquetes): de "
        "ahí salen las huellas, sin el fichero interno (historia #708, ADR 0127)",
    )
    importar_campo_parser.add_argument(
        "--caducadas",
        choices=("fallar", "informar"),
        default="fallar",
        help="Qué hacer con una decisión de huella caducada o de elemento que ya no existe: "
        "fallar el municipio entero (por defecto) o saltarla y listarla (historia #709)",
    )
    importar_campo_parser.add_argument(
        "--resumen",
        type=Path,
        default=None,
        help="Escribe aquí el resumen_importacion@1 (recuentos e ids, nada más); no puede "
        "estar bajo site/ ni curated/ (historia #709)",
    )
    importar_campo_parser.set_defaults(func=_importar_campo)

    armar_parser = subparsers.add_parser(
        "armar-backoffice",
        help="Armar el directorio de despliegue del backoffice: Worker, activos y paquetes de "
        "evidencia (historia #436, ADR 0078 §6). Interno; sin red. Solo lo despliega el fundador",
    )
    armar_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de los paquetes de candidatos (repetible)",
    )
    armar_parser.add_argument(
        "--municipio-indicios",
        action="append",
        default=[],
        help="Código INE de los paquetes de indicios (repetible; basta uno de los dos)",
    )
    armar_parser.add_argument(
        "--municipio-franjas",
        action="append",
        default=[],
        help="Código INE de los paquetes de franjas (repetible; basta uno de los tres). Exige la "
        "marca de los textos de las franjas (historia #774)",
    )
    armar_parser.add_argument(
        "--paquetes-franjas",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_franjas"),
        help="Salida de paquete-franjas",
    )
    armar_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated"),
        help="Raíz de curated/ de la que se leen los traslados de revisiones y de campo "
        "(historia #942, ADR 0164); van a public/traslados/ del despliegue",
    )
    armar_parser.add_argument(
        "--paquetes-indicios",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_indicios"),
        help="Salida de paquete-indicios",
    )
    armar_parser.add_argument(
        "--paquetes",
        type=Path,
        default=Path("data/derived/backoffice/paquetes"),
        help="Salida de paquete-evidencia",
    )
    _add_review_tanda_arguments(armar_parser, repeatable=True)
    armar_parser.add_argument(
        "--worker",
        type=Path,
        default=Path("infra/revision-worker"),
        help="Directorio del Worker (wrangler.toml, package.json, src/ y public/)",
    )
    armar_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/backoffice/despliegue"),
        help="Directorio de despliegue (nunca bajo site/ ni dentro de infra/)",
    )
    armar_parser.set_defaults(func=_armar_backoffice)

    preparar_parser = subparsers.add_parser(
        "preparar-despliegue-backoffice",
        help="Preparar el despliegue del backoffice sin desplegar: paquetes de indicios, armado "
        "y huella (historia #651, ADR de #649). Interno; sin red, Wrangler ni Cloudflare",
    )
    preparar_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de los paquetes de candidatos (repetible)",
    )
    preparar_parser.add_argument(
        "--todos-los-paquetes",
        action="store_true",
        help="Todos los municipios con índice bajo --paquetes (excluye --municipio)",
    )
    preparar_parser.add_argument(
        "--municipio-indicios",
        action="append",
        default=[],
        help="Código INE de los paquetes de indicios a generar (repetible)",
    )
    preparar_parser.add_argument(
        "--indicios-ambito",
        action="store_true",
        help="Los municipios del ámbito del hito (excluye --municipio-indicios)",
    )
    preparar_parser.add_argument(
        "--publicado", type=Path, default=Path("site/datos"), help="Directorio publicado (lectura)"
    )
    preparar_parser.add_argument(
        "--revisables",
        type=Path,
        default=DEFAULT_REVISABLES_DIR,
        help="Colección revisable interna de los indicios (solo lectura; #870): lo publicado "
        "más los tramos retirados por revisión. Sin fichero, solo lo publicado",
    )
    preparar_parser.add_argument(
        "--paquetes", type=Path, default=Path("data/derived/backoffice/paquetes")
    )
    _add_review_tanda_arguments(
        preparar_parser,
        repeatable=True,
        default_packages=DEFAULT_BACKOFFICE_REVIEW_PACKAGES_DIR,
    )
    preparar_parser.add_argument(
        "--tandas-revision",
        action="store_true",
        help="Todas las tandas en `revision` de la tabla del ámbito: sus paquetes de indicios "
        "(de --paquetes-indicios-revision) entran en el despliegue; los INE que no son de una "
        "tanda en revisión se ignoran (historia #988, ADR 0168)",
    )
    preparar_parser.add_argument(
        "--paquetes-indicios",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_indicios"),
    )
    preparar_parser.add_argument(
        "--cruces",
        type=Path,
        default=DEFAULT_BACKOFFICE_CROSSINGS_DIR,
        help="Directorio de los ficheros INTERNOS <ine>.json de cruces con infraestructura "
        "(destino de la sincronización del repo privado, ADR 0131)",
    )
    preparar_parser.add_argument(
        "--paquetes-franjas",
        type=Path,
        default=DEFAULT_BACKOFFICE_STRIP_PACKAGES_DIR,
        help="Directorio de paquetes de franjas (<ine>/ por municipio); entran todos los "
        "municipios con índice (historia #776). Sin el directorio, no hay franjas",
    )
    preparar_parser.add_argument(
        "--curated",
        type=Path,
        default=Path("curated"),
        help="Raíz de curated/ de la que se leen los traslados (historia #942, ADR 0164)",
    )
    preparar_parser.add_argument("--worker", type=Path, default=Path("infra/revision-worker"))
    preparar_parser.add_argument(
        "--salida",
        type=Path,
        default=Path("data/derived/backoffice/despliegue"),
        help="Directorio de despliegue (nunca bajo site/ ni dentro de infra/)",
    )
    preparar_parser.add_argument(
        "--estado",
        type=Path,
        default=None,
        help="estado_backoffice@1 del último despliegue; si falta el fichero, hay cambios",
    )
    preparar_parser.add_argument(
        "--resumen",
        type=Path,
        default=None,
        help="Escribe preparacion_backoffice@1 (nunca bajo site/)",
    )
    preparar_parser.set_defaults(func=_preparar_despliegue_backoffice)

    revision_tanda_parser = subparsers.add_parser(
        "revision-tanda",
        help="Producir en local los paquetes de indicios de una tanda en revisión, sin publicar "
        "ni curar (historia #988, ADR 0168). Interno; todo bajo --salida; sin red ni LLM",
    )
    revision_tanda_parser.add_argument(
        "--tanda",
        type=_scope_batch_id,
        required=True,
        help="Tanda en `revision` de la tabla del ámbito (si no, sale con 2)",
    )
    revision_tanda_parser.add_argument(
        "--salida",
        type=Path,
        default=DEFAULT_REVIEW_OUTPUT_DIR,
        help="Directorio de salida: datos/, revisables/, cruces/, retirados/ y "
        "paquetes_indicios/ (nunca bajo site/, curated/ ni infra/)",
    )
    for review_option, review_default in (
        ("--entrada", Path("data/derived/discrepancias/publicable")),
        ("--interno", Path("data/derived/discrepancias/interno")),
        ("--comparacion", Path("data/derived/comparacion_indicios")),
        ("--serie", Path("data/derived/comparacion_serie_indicios")),
        ("--capas", Path("data/derived")),
        ("--curated-historico", Path("curated/historico")),
        ("--cache-historico", Path("data/raw/ign_planimetrias")),
        ("--curated-vias", Path("curated/vias_pecuarias")),
        ("--tramos", Path("data/derived/tramos_indicio/interno")),
        ("--zona-edificada", Path("data/derived/zona_edificada/interno")),
        ("--planeamiento-trozos", Path("data/derived/planeamiento_trozos/interno")),
        ("--red-ign-trozos", DEFAULT_ROAD_CROSSING_DIR),
        ("--revisiones-indicios", Path("curated/indicios")),
        ("--revisoras", Path("curated/candidatos/revisoras.json")),
        ("--campo", Path("curated/campo")),
    ):
        revision_tanda_parser.add_argument(
            review_option,
            type=Path,
            default=review_default,
            help="Entrada, con el mismo valor por defecto que publicar-discrepancias "
            "(solo lectura)",
        )
    revision_tanda_parser.set_defaults(func=_revision_tanda)

    pasada_parser = subparsers.add_parser(
        "pasada-publicacion",
        help="Publicar, comprobar, subir al repo privado y lanzar la republicación (historia "
        "#1096); solo en local",
    )
    pasada_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE publicado (repetible); sin él, todos los publicados",
    )
    pasada_parser.set_defaults(func=_pasada_publicacion)

    privados_parser = subparsers.add_parser(
        "datos-privados",
        help="Datos internos no publicables del repo privado (ADR 0055); solo el fundador",
    )
    privados_subparsers = privados_parser.add_subparsers(dest="privados_command", required=True)
    sincronizar_parser = privados_subparsers.add_parser(
        "sincronizar",
        help="Bajar a data/ los ficheros del catálogo y comprobar su sha256 (historia #295)",
    )
    sincronizar_parser.add_argument(
        "--datos",
        type=Path,
        default=Path("data"),
        help="Raíz local de los datos; el destino del catálogo es relativo a ella",
    )
    sincronizar_parser.add_argument(
        "--fuente",
        action="append",
        default=[],
        type=_source_argument,
        help="Solo las entradas de esta fuente (repetible); sin ella, todas",
    )
    sincronizar_parser.add_argument(
        "--sustituidas",
        default=None,
        help="Ruta relativa a --datos donde bajar también las versiones sustituidas de las "
        "fuentes de --fuente, en <ruta>/<municipio_ine>/<id_entrada>/ (historia #1079); "
        "exige --fuente",
    )
    sincronizar_parser.set_defaults(func=_datos_privados_sincronizar)
    subir_parser = privados_subparsers.add_parser(
        "subir-paquetes",
        help="Subir al repo privado los paquetes de evidencia de los candidatos (historia #652)",
    )
    subir_parser.add_argument(
        "--municipio",
        action="append",
        required=True,
        help="Código INE de 5 dígitos (repetible)",
    )
    subir_parser.add_argument(
        "--paquetes",
        type=Path,
        default=Path("data/derived/backoffice/paquetes"),
        help="Directorio de paquetes de candidatos (<ine>/ por municipio)",
    )
    subir_parser.add_argument(
        "--fuente",
        choices=("candidatos", "franjas"),
        default="candidatos",
        help="Qué paquetes subir: los de candidatos (por defecto) o los de franjas (#776)",
    )
    subir_parser.add_argument(
        "--paquetes-franjas",
        type=Path,
        default=Path("data/derived/backoffice/paquetes_franjas"),
        help="Directorio de paquetes de franjas (<ine>/ por municipio), con --fuente franjas",
    )
    subir_parser.set_defaults(func=_datos_privados_subir_paquetes)
    subir_revision_parser = privados_subparsers.add_parser(
        "subir-paquetes-revision",
        help="Subir al repo privado los paquetes de indicios de una tanda en revisión, para el "
        "despliegue del backoffice (historia #989, ADR 0168)",
    )
    subir_revision_parser.add_argument(
        "--tanda",
        type=_scope_batch_id,
        action="append",
        required=True,
        help="Tanda en `revision` (repetible); una tanda que no lo está sale con 2",
    )
    subir_revision_parser.add_argument(
        "--paquetes-indicios-revision",
        type=Path,
        default=DEFAULT_REVIEW_PACKAGES_DIR,
        help="Paquetes de indicios que dejó `revision-tanda` (<ine>/ por municipio)",
    )
    subir_revision_parser.add_argument(
        "--anterior",
        type=Path,
        default=DEFAULT_BACKOFFICE_REVIEW_PACKAGES_DIR,
        help="Paquetes de indicios DESPLEGADOS (<ine>/ por municipio): si llevan "
        "traslados_tanda.json y los nuevos no, el municipio falla (#1046)",
    )
    subir_revision_parser.set_defaults(func=_datos_privados_subir_paquetes_revision)
    subir_cruces_parser = privados_subparsers.add_parser(
        "subir-cruces",
        help="Subir al repo privado los cruces con infraestructura de un municipio (historia #748)",
    )
    subir_cruces_parser.add_argument(
        "--municipio",
        action="append",
        required=True,
        help="Código INE de 5 dígitos (repetible)",
    )
    subir_cruces_parser.add_argument(
        "--cruces",
        type=Path,
        default=DEFAULT_CROSSINGS_DIR,
        help="Directorio del fichero INTERNO <ine>.json que deja publicar-discrepancias",
    )
    subir_cruces_parser.set_defaults(func=_datos_privados_subir_cruces)

    subir_entrada_parser = privados_subparsers.add_parser(
        "subir-entrada-publicacion",
        help="Subir al repo privado la entrada de publicación de un municipio (historia #830)",
    )
    subir_entrada_parser.add_argument(
        "--municipio",
        action="append",
        default=[],
        help="Código INE de 5 dígitos (repetible)",
    )
    subir_entrada_parser.add_argument(
        "--historico",
        action="store_true",
        help="Sube también la caché histórica data/raw/ign_planimetrias (sin municipio)",
    )
    subir_entrada_parser.add_argument(
        "--derivados", type=Path, default=Path("data/derived"), help="Raíz de los derivados"
    )
    subir_entrada_parser.add_argument(
        "--publicado", type=Path, default=Path("site/datos"), help="Raíz de lo publicado"
    )
    subir_entrada_parser.add_argument(
        "--cache-historico",
        type=Path,
        default=Path("data/raw/ign_planimetrias"),
        help="Caché de imágenes históricas del IGN",
    )
    subir_entrada_parser.set_defaults(func=_datos_privados_subir_entrada_publicacion)
    comprobar_parser = privados_subparsers.add_parser(
        "comprobar-fuente",
        help="Comprobar sin red que un lote de descarga manual es apto para el repo privado "
        "(historia #981, ADR 0167)",
    )
    comprobar_parser.add_argument(
        "--fuente", required=True, choices=sorted(RAW_SOURCES), help="Fuente cruda"
    )
    comprobar_parser.add_argument(
        "--lote",
        action="append",
        default=[],
        help="Lote (subdirectorio de la fuente; repetible); sin él, todos",
    )
    comprobar_parser.add_argument(
        "--crudos", type=Path, default=Path("data/raw"), help="Raíz de los datos crudos"
    )
    comprobar_parser.set_defaults(func=_datos_privados_comprobar_fuente)

    avisos_parser = subparsers.add_parser(
        "avisos",
        help="Moderación local de avisos ciudadanos (ADR 0099); solo una moderadora, nunca Actions",
    )
    avisos_parser.add_argument("--datos", type=Path, default=Path("data/avisos"))
    avisos_parser.add_argument("--curated", type=Path, default=Path("curated/avisos"))
    avisos_parser.add_argument("--sitio", type=Path, default=Path("site/datos"))
    avisos_subparsers = avisos_parser.add_subparsers(dest="avisos_command", required=True)
    avisos_subparsers.add_parser("listar", help="Avisos pendientes sin decisión")
    caducidad_parser = avisos_subparsers.add_parser(
        "caducidad", help="Lista (o con --aplicar, borra) lo que supera su plazo de conservación"
    )
    caducidad_parser.add_argument(
        "--aplicar", action="store_true", help="Borrar de verdad lo listado"
    )
    borrar_parser = avisos_subparsers.add_parser(
        "borrar", help="Borrado a petición: foto, punto, contacto y copia publicada de un código"
    )
    borrar_parser.add_argument("codigo", help="Código de aviso XXXX-XXXX-XXXX")
    avisos_subparsers.add_parser(
        "verificar", help="Comprueba que nada supera su plazo máximo; sale con 1 si algo lo supera"
    )
    for name, helptext in (
        ("revisar", "Descargar un aviso a data/avisos/ y mostrar la lista de comprobación"),
        ("tapar", "Tapar las zonas marcadas y escribir las copias a publicar"),
        ("aprobar", "Publicar la copia tapada y registrar la decisión"),
        ("rechazar", "Rechazar con un motivo de la lista cerrada"),
    ):
        sub = avisos_subparsers.add_parser(name, help=helptext)
        sub.add_argument("codigo", help="Código de aviso XXXX-XXXX-XXXX")
        if name in ("aprobar", "rechazar"):
            sub.add_argument("--moderador", required=True, help="Usuario de GitHub de quien modera")
        if name == "rechazar":
            sub.add_argument(
                "--motivo",
                required=True,
                choices=[reason.value for reason in RejectionReason],
            )
    avisos_parser.set_defaults(func=_avisos)

    bocm_historico.register(subparsers)
    reglas_candidatas.register(subparsers)
    relatos.register(subparsers)
    vias_pagina.register(subparsers)
    metadatos_sitio.register(subparsers)

    _add_tanda_to_internal(parser)
    _install_scope_guards(parser)
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    exit_code: int = args.func(args)
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
