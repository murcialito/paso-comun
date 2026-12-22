"""Entradas de `publicar-discrepancias` desde la historia #316, para los tests que lo invocan
por la CLI (#94, #96, #170, #183 y #316).

Desde #316 el comando lee, además del informe publicable, el informe INTERNO casado, el
manifiesto de imágenes de los indicios, las capas derivadas y `curated/historico/`. Para no
pasar por accidente con los valores por defecto (lección de #315), cada test pasa todas las
opciones nuevas a `tmp_path` o a la fixture, de forma explícita:

- el informe interno es el que escribió `discrepancias` junto al publicable
  (`<salida de discrepancias>/interno`);
- el manifiesto lo genera el productor real, `imagenes-comparacion-indicios`, con un
  `http_get` falso (`FakeServers` de #208: JPEG «con contenido» del IGN y la tesela real de
  la IDEM) y una caché propia en `tmp_path`;
- `--curated-historico` y `--cache-historico` apuntan a directorios que no existen: la
  cobertura histórica sale vacía («Sin cobertura»);
- `--curated-vias` (historia #399) apunta a un directorio que no existe: ningún test depende
  del estado jurídico curado real, y los indicios sobre vías pecuarias llevan «Sin datos de
  estado jurídico»;
- `--tramos` (historia #459) apunta a un fichero de tramos SINTÉTICO, con todos los indicios
  sin eje (`write_no_axis_stretch_files`): cada indicio sale como antes de #459;
- `--zona-edificada` y `--planeamiento-trozos` (historia #416) apuntan a señales por trozo
  SINTÉTICAS (`write_no_withdrawal_signal_files`): ningún trozo se retira y cada indicio se
  publica como antes de #416;
- `--revisiones-indicios`, `--revisoras` y `--campo` (historia #735) apuntan a rutas que no
  existen: ninguna revisión ni comprobación real marca un tramo (lección de #416);
- `--capas` lleva desde la historia #625 una capa del callejero (`callejero_caminos/<ine>.geojson`)
  SINTÉTICA y vacía, escrita con el escritor real de #624 (`write_empty_street_road_layers`):
  ningún indicio lleva la cita y se publica como antes. En las fixtures versionadas de
  `tests/fixtures/` la capa vacía está versionada (no se escribe nada en el repo).

Nada es real: las imágenes son las respuestas falsas de `FakeServers`.
"""

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.built_zone_files import JsonBuiltZoneWriter
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.indicio_stretch_files.json_writer import JsonIndicioStretchWriter
from parcel_intel.adapters.planning_stretch_files import JsonPlanningStretchWriter
from parcel_intel.adapters.planning_stretch_files.layer_digest import FilePlanningLayerDigest
from parcel_intel.adapters.raw_cache import HttpGet
from parcel_intel.adapters.road_crossing_files.json_writer import JsonRoadCrossingWriter
from parcel_intel.adapters.road_layer_files.paved_road_reader import GeoJsonPavedRoadReader
from parcel_intel.adapters.road_layer_files.street_directory_writer import (
    GeoJsonStreetRoadLayerWriter,
)
from parcel_intel.cli import main
from parcel_intel.domain.built_zone import (
    BUILT_ZONE_METHOD,
    BuiltZoneAssessment,
    MunicipalBuiltZoneReport,
    StretchBuiltZone,
    line_length,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.planning_stretch import (
    PLANNING_STRETCH_METHOD,
    MunicipalPlanningStretchReport,
    StretchPlanning,
    stretch_planning,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_discrepancy import is_publishable_indicio
from parcel_intel.domain.road_crossing import (
    ROAD_CROSSING_METHOD,
    MunicipalRoadCrossingReport,
    stretch_road_crossing,
)
from parcel_intel.domain.street_directory import MunicipalStreetRoadLayer
from tests.convergence_support import no_axis_stretches
from tests.fixtures.candidatos_publicar.generar_idem import FakeServers

DAY = date(2026, 11, 27)
REPO_FIXTURES = Path(__file__).resolve().parent / "fixtures"
SYNTHETIC_STREET_PROVENANCE = Provenance(
    source="callejero_madrid",
    url="https://example.invalid/Callejero_CM.zip",
    retrieved_at=date(2026, 12, 5),
    license="CC BY 4.0 Comunidad de Madrid",
    redistribution=Redistribution.INTERNAL_ONLY,
)
SYNTHETIC_BOUNDARY_PROVENANCE = Provenance(
    source="límite sintético", url="https://example.invalid/limite", retrieved_at=DAY
)


def empty_street_road_layer(code: str) -> MunicipalStreetRoadLayer:
    """Capa del callejero (#624) SINTÉTICA y vacía de un municipio (historia #625)."""
    boundary = MunicipalBoundary(
        code,
        "Municipio sintético",
        Geometry(rings=(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)),), srid=25830),
        SYNTHETIC_BOUNDARY_PROVENANCE,
    )
    return MunicipalStreetRoadLayer(
        municipality=boundary,
        roads=(),
        provenance=SYNTHETIC_STREET_PROVENANCE,
        source_sha256="e" * 64,
        data_date="2026-01-28T15:00:00Z",
        municipality_road_count=0,
        discarded_outside=0,
        degenerate_parts=0,
    )


def write_empty_street_road_layers(capas: Path, codes: Sequence[str]) -> None:
    """Escribe con el escritor real de #624 una capa del callejero vacía en
    `capas/callejero_caminos/<ine>.geojson` para cada municipio que no la tenga. Nunca escribe
    dentro de `tests/fixtures/`: allí la capa vacía está versionada (si falta, falla)."""
    directory = capas / "callejero_caminos"
    writer = GeoJsonStreetRoadLayerWriter(directory)
    inside_fixtures = capas.resolve().is_relative_to(REPO_FIXTURES)
    for code in codes:
        if (directory / f"{code}.geojson").is_file():
            continue
        assert not inside_fixtures, f"versiona la capa vacía del callejero en {directory}"
        writer.write(empty_street_road_layer(code))


def write_indicio_manifests(
    internal: Path,
    comparison: Path,
    cache: Path,
    codes: Sequence[str],
    http: HttpGet | None = None,
) -> None:
    """Ejecuta `imagenes-comparacion-indicios` (CLI) sobre `internal` con un `http_get`
    falso. Falla si el comando no sale con 0."""
    if not codes:
        return
    servers: HttpGet = http or FakeServers()
    real = main.build_indicio_comparison_use_case

    def build(input_dir: Path, cache_dir: Path, output_dir: Path, offline: bool) -> object:
        return real(
            input_dir,
            cache_dir,
            output_dir,
            offline,
            http_get=servers,
            today=lambda: DAY,
            sleep=lambda seconds: None,
        )

    args = ["imagenes-comparacion-indicios"]
    for code in codes:
        args += ["--municipio", code]
    args += ["--entrada", str(internal), "--cache", str(cache), "--salida", str(comparison)]
    parsed = main._build_parser().parse_args(args)
    main.build_indicio_comparison_use_case = build  # type: ignore[assignment]
    try:
        exit_code = parsed.func(parsed)
    finally:
        main.build_indicio_comparison_use_case = real
    assert exit_code == 0, f"imagenes-comparacion-indicios salió con {exit_code}"


def write_no_axis_stretch_files(internal: Path, output: Path, codes: Sequence[str]) -> None:
    """Fichero de tramos SINTÉTICO de #458 (historia #459) para cada municipio de `codes`: cada
    indicio publicable del informe interno sale sin eje (`no_axis_stretches`), con el escritor
    real. Así el indicio se publica como antes de #459 (una feature con su zona). Lo usan las
    historias cuyas vías pecuarias de prueba no casan con la caché de la IDEM; las de #459
    ejecutan `tramos-indicio` de verdad."""
    reader = GeoJsonDiscrepancyReportReader(internal)
    writer = JsonIndicioStretchWriter(output)
    for code in codes:
        report = reader.get_report(code)
        stretches = no_axis_stretches(report)
        writer.write(
            MunicipalIndicioStretchReport(
                municipality_code=code,
                discrepancy_criterion_id=report.criterion_id,
                indicios=tuple(
                    stretches[r.record_id]
                    for r in report.records
                    if r.record_id in stretches and is_publishable_indicio(r.discrepancy)
                ),
                axes=(),
                livestock_provenance=(),
            )
        )


SYNTHETIC_CONSTRUCTION_PROVENANCE = Provenance(
    source="catastro_inspire_bu",
    url="https://example.invalid/wfsBU",
    retrieved_at=date(2026, 12, 1),
    license="Catastro INSPIRE (sintética)",
    redistribution=Redistribution.INTERNAL_ONLY,
)


def no_withdrawal_signal_reports(
    report: MunicipalDiscrepancyReport, layer_sha256: str | None
) -> tuple[MunicipalBuiltZoneReport, MunicipalPlanningStretchReport]:
    """Señales por trozo SINTÉTICAS (historia #416) de cada indicio publicable de `report`
    (informe interno): todos los trozos `no` en zona edificada y `sin_clasificar` en el
    planeamiento, así que ninguno se retira y el indicio se publica como antes de #416. La
    capa de planeamiento sale `disponible` con `layer_sha256` (el de la capa derivada de
    hoy) o `sin_datos` si es None."""
    built: list[StretchBuiltZone] = []
    planning: list[StretchPlanning] = []
    indicios = [r for r in report.records if is_publishable_indicio(r.discrepancy)]
    for record in indicios:
        for k, piece in enumerate(indicio_pieces(record.discrepancy.zone)):
            length = line_length(piece)
            built.append(
                StretchBuiltZone(record.record_id, k, BuiltZoneAssessment("no", length, 0.0, None))
            )
            planning.append(stretch_planning(record.record_id, k, length, {}))
    built_report = MunicipalBuiltZoneReport(
        municipality_code=report.municipality_code,
        method=BUILT_ZONE_METHOD,
        discrepancy_criterion_id=report.criterion_id,
        indicio_count=len(indicios),
        construction_provenance=(SYNTHETIC_CONSTRUCTION_PROVENANCE,),
        tiles_requested=1,
        tiles_failed=0,
        stretches=tuple(built),
    )
    planning_report = MunicipalPlanningStretchReport(
        municipality_code=report.municipality_code,
        method=PLANNING_STRETCH_METHOD,
        discrepancy_criterion_id=report.criterion_id,
        indicio_count=len(indicios),
        layer_status="disponible" if layer_sha256 is not None else "sin_datos",
        layer_reason=None if layer_sha256 is not None else "sin capa (sintética)",
        layer_polygon_count=0,
        layer_sha256=layer_sha256,
        layer_provenance=SYNTHETIC_BOUNDARY_PROVENANCE if layer_sha256 is not None else None,
        stretches=tuple(planning),
    )
    return built_report, planning_report


def no_road_signal_report(
    report: MunicipalDiscrepancyReport, layer_sha256: str | None
) -> MunicipalRoadCrossingReport:
    """Señal de la red del IGN SINTÉTICA (historia #844): ningún trozo con isleta ni cruce
    corto, así que no cambia nada. `layer_sha256` es el de la capa `camino_asfaltado` de hoy
    (None si no hay)."""
    stretches = []
    for record in (r for r in report.records if is_publishable_indicio(r.discrepancy)):
        for k, piece in enumerate(indicio_pieces(record.discrepancy.zone)):
            stretches.append(
                stretch_road_crossing(record.record_id, k, line_length(piece), (), False)
            )
    return MunicipalRoadCrossingReport(
        method=ROAD_CROSSING_METHOD,
        municipality_code=report.municipality_code,
        discrepancy_criterion_id=report.criterion_id,
        layer_sha256=layer_sha256,
        layer_provenance=SYNTHETIC_BOUNDARY_PROVENANCE if layer_sha256 is not None else None,
        islands_by_radius=(("0-20", 0), ("20-40", 0), ("40-60", 0)),
        stretches=tuple(stretches),
    )


def write_no_withdrawal_signal_files(
    internal: Path,
    built_zone: Path,
    planning_stretches: Path,
    capas: Path,
    codes: Sequence[str],
    road_crossings: Path | None = None,
) -> None:
    """Escribe con los escritores reales de #414 y #415 las señales SINTÉTICAS de
    `no_withdrawal_signal_reports` de cada municipio de `codes` (historia #416). El sha256 de
    la capa de planeamiento es el de `capas/planeamiento/<ine>.geojson` si existe."""
    reader = GeoJsonDiscrepancyReportReader(internal)
    digest = FilePlanningLayerDigest(capas / "planeamiento")
    for code in codes:
        built, planning = no_withdrawal_signal_reports(reader.get_report(code), digest.sha256(code))
        JsonBuiltZoneWriter(built_zone).write(built)
        JsonPlanningStretchWriter(planning_stretches).write(planning)
        road_dir = road_crossings or planning_stretches.parent / "red_ign_trozos"
        road_sha = GeoJsonPavedRoadReader(capas / "camino_asfaltado").sha256(code)
        JsonRoadCrossingWriter(road_dir).write(
            no_road_signal_report(reader.get_report(code), road_sha)
        )


def indicio_publication_options(
    publicable: Path,
    capas: Path,
    codes: Sequence[str] | None = None,
    http: HttpGet | None = None,
    work: Path | None = None,
) -> list[str]:
    """Opciones nuevas de `publicar-discrepancias` para un informe publicable en
    `publicable` (normalmente `<salida de discrepancias>/publicable`).

    Si existe el interno hermano (`<padre>/interno`), genera antes el manifiesto de sus
    municipios (`codes`, o todos los que tengan informe interno) con el productor real. Si no
    existe, las opciones apuntan igual a `<padre>/interno` (el comando dirá que falta). El
    manifiesto, su caché y los directorios históricos vacíos van a `work` (por defecto, el
    padre de `publicable`; con datos reales, un `tmp_path`, para no escribir en `data/`)."""
    internal = publicable.parent / "interno"
    base = work or publicable.parent
    comparison = base / "comparacion_indicios"
    if internal.is_dir():
        found = sorted(path.name.removesuffix(".geojson") for path in internal.glob("*.geojson"))
        wanted = [code for code in (codes if codes is not None else found) if code in found]
        write_indicio_manifests(internal, comparison, base / "cache_indicios", wanted, http)
        write_no_axis_stretch_files(internal, base / "tramos_indicio", wanted)
        write_empty_street_road_layers(capas, wanted)
        write_no_withdrawal_signal_files(
            internal, base / "zona_edificada", base / "planeamiento_trozos", capas, wanted
        )
    return [
        "--interno",
        str(internal),
        "--comparacion",
        str(comparison),
        "--capas",
        str(capas),
        "--curated-historico",
        str(base / "sin_curated_historico"),
        "--cache-historico",
        str(base / "sin_cache_historico"),
        "--curated-vias",
        str(base / "sin_curated_vias"),
        "--tramos",
        str(base / "tramos_indicio"),
        "--zona-edificada",
        str(base / "zona_edificada"),
        "--planeamiento-trozos",
        str(base / "planeamiento_trozos"),
        "--red-ign-trozos",
        str(base / "red_ign_trozos"),
        # Historia #735: ni revisiones, ni régimen, ni comprobaciones de campo reales.
        "--revisiones-indicios",
        str(base / "sin_revisiones_indicios"),
        "--revisoras",
        str(base / "sin_revisoras.json"),
        "--campo",
        str(base / "sin_campo"),
    ]
