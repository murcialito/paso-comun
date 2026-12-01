"""Fixtures SINTÉTICAS de los paquetes de evidencia del backoffice (historia #393). Nada es real.

Regenera los ficheros de este directorio:

    uv run python -m tests.fixtures.backoffice.generar

Un municipio (28043) con cuatro candidatos, todos con su registro base propio:

- `dos_partes`: vía pecuaria con el tramo en dos piezas (sale `MultiLineString`), prioridad
  `une_partes` (puntuación 3) y confianza 0,45.
- `catastro`: sujeto `catastro_vt` con `trail_id` con forma de referencia catastral sintética
  (prefijo `99999`, inexistente): su discrepancia sale con la zona omitida (CA10).
- `sin_prioridad`: vía pecuaria que no consta en el informe de prioridad (va al final).
- `simple`: vía pecuaria con prioridad `une_partes` (3) y confianza 0,55 (va primero).

Ficheros:

- `candidatos/28043.geojson`: escrito con `GeoJsonCutCandidateWriter`.
- `discrepancias/interno/28043.geojson`: informe INTERNO con un `AUSENTE_EN_FUENTE` por
  candidato, escrito con el writer real de #94.
- `capas/{vias_pecuarias,camino_actual,camino_asfaltado,catastro_caminos}/28043.geojson`:
  capas derivadas en EPSG:25830 (ver `capas_documents`): una vía pecuaria en «U» que entra y
  sale de la ventana de `dos_partes` (recortada sale `MultiPolygon`), una línea del IGN en
  zigzag que sale y vuelve a entrar (recortada sale `MultiLineString`), una vía lejana que no
  toca ninguna ventana y una parcela VT de Catastro con id con forma de referencia sintética.
- `comparacion/28043.json`: manifiesto de `imagenes-comparacion` con el productor real y el
  WMS falso de `tests/fixtures/candidatos_publicar/generar.py`.
- `prioridad/28043.json`: informe de `prioridad-red` escrito con su writer real.
- `publicado/{vias_pecuarias,camino_actual}/28043.geojson` (+ `.procedencia.json`): lo
  «publicado» en EPSG:4326 (con `to_lonlat`) para las conexiones de #292.

La medición se toma de `tests/fixtures/candidatos_publicar/medicion.json` (mide
`candidato_corte@1`, el método de estos candidatos). Un test compara lo versionado con lo que
genera este módulo.
"""

import json
import math
import tempfile
from datetime import date
from pathlib import Path

from parcel_intel.adapters.cut_candidate_files.geojson_writer import report_to_geojson_text
from parcel_intel.adapters.discrepancy_files.geojson_writer import (
    report_to_geojson_text as discrepancy_text,
)
from parcel_intel.adapters.network_priority_files.json_writer import report_to_json_text
from parcel_intel.adapters.parcel_strip_files.geojson_writer import (
    report_to_geojson_text as parcel_strip_text,
)
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.adapters.strip_occupation_files.geojson_writer import (
    report_to_geojson_text as occupation_text,
)
from parcel_intel.domain.cut_candidate import (
    CutCandidate,
    MunicipalCutCandidateReport,
    SignalRunSummary,
    SignalSupport,
)
from parcel_intel.domain.cut_method import _candidate_id
from parcel_intel.domain.cut_signal_parcel import PARCEL_SIGNAL
from parcel_intel.domain.discrepancy import Discrepancy, Measurement, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION, CriterionRef
from parcel_intel.domain.discrepancy_report import (
    DiscrepancyRecord,
    LayerStatus,
    LayerSummary,
    MunicipalDiscrepancyReport,
    TrailEvidence,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_METHOD,
    NETWORK_PRIORITY_WEIGHTS,
    AppliedWeight,
    IsolatedPart,
    MunicipalNetworkPriorityReport,
    NetworkLayerSummary,
    NetworkPriority,
    NetworkTrailRef,
)
from parcel_intel.domain.parcel_strip import (
    PARCEL_STRIP_METHOD,
    MunicipalParcelStripReport,
    ParcelStripAssessment,
    PieceParcelStripResult,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.strip_occupation import (
    OCCUPATION_METHOD,
    MunicipalOccupationReport,
    OccupationAssessment,
    PieceOccupationResult,
    SigpacVersion,
    UseShare,
)
from parcel_intel.domain.trail import SourceKind
from tests.fixtures.candidatos_publicar.generar import manifest_text_for

DIRECTORY = Path(__file__).resolve().parent
INE = "28043"
X0, Y0 = 460000.0, 4436000.0
CATASTRO_TRAIL_ID = "99999A00109101"  # forma de referencia catastral, sintética (prefijo 99999)
CATASTRO_LAYER_TRAIL_ID = "99999A00109102"
FIXTURE_METHOD = CriterionRef("candidato_corte", 1)
MEASUREMENT = DIRECTORY.parent / "candidatos_publicar" / "medicion.json"
LAYER_DATE = "2026-11-26"

VIA_PROVENANCE = Provenance(
    "idem_vias_pecuarias (sintético)",
    "https://example.invalid/idem",
    date(2026, 11, 26),
    "licencia sintética",
    Redistribution.PUBLIC,
)
IGN_PROVENANCE = Provenance(
    "ign_roadlink (sintético)",
    "https://example.invalid/ign",
    date(2026, 11, 26),
    "licencia sintética",
    Redistribution.PUBLIC,
)
CATASTRO_PROVENANCE = Provenance(
    "catastro_wfs_cp (sintético)",
    "https://example.invalid/catastro",
    date(2026, 11, 26),
    "licencia sintética",
    Redistribution.INTERNAL_ONLY,
)
RECORD_IDS = {
    "dos_partes": "a1a1a1a1a1a1a1a1",
    "catastro": "b2b2b2b2b2b2b2b2",
    "sin_prioridad": "c3c3c3c3c3c3c3c3",
    "simple": "d4d4d4d4d4d4d4d4",
}


def _line(x: float, y: float, length: float) -> tuple[tuple[float, float], ...]:
    return ((X0 + x, Y0 + y), (X0 + x + length, Y0 + y))


def _length(lines: tuple[tuple[tuple[float, float], ...], ...]) -> float:
    return math.fsum(
        ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
        for line in lines
        for a, b in zip(line, line[1:], strict=False)
    )


def make_candidate(
    role: str,
    kind: SourceKind,
    trail_id: str,
    lines: tuple[tuple[tuple[float, float], ...], ...],
    support: float,
    confidence: float,
) -> CutCandidate:
    stretch = MultiLineGeometry(lines, 25830)
    data_date = date(2026, 11, 1) if kind == "catastro_vt" else None
    source = VIA_PROVENANCE if kind == "via_pecuaria_oficial" else CATASTRO_PROVENANCE
    length = round(_length(lines), 3)
    return CutCandidate(
        candidate_id=_candidate_id(INE, kind, trail_id, stretch),
        municipality_code=INE,
        subject=TrailRef(trail_id, SourceRef(kind, source, data_date)),
        discrepancy_ids=(RECORD_IDS[role],),
        stretch=stretch,
        conditions=("dentro_de_cierre",),
        signals=(SignalSupport(PARCEL_SIGNAL, support, 0.0, (CATASTRO_PROVENANCE,)),),
        confidence=confidence,
        evidence=(
            Measurement("longitud_tramo_m", length, "m"),
            Measurement("longitud_base_m", length, "m"),
            Measurement("confianza_base", 0.9, "fraccion"),
        ),
        method=FIXTURE_METHOD,
    )


def candidates() -> dict[str, CutCandidate]:
    """Los cuatro candidatos, por papel en la fixture."""
    return {
        "dos_partes": make_candidate(
            "dos_partes",
            "via_pecuaria_oficial",
            "VP-BO-1",
            (_line(0, 0, 100), _line(130, 0, 60)),
            0.7,
            0.45,
        ),
        "catastro": make_candidate(
            "catastro", "catastro_vt", CATASTRO_TRAIL_ID, (_line(0, 1000, 120),), 0.6, 0.4
        ),
        "sin_prioridad": make_candidate(
            "sin_prioridad", "via_pecuaria_oficial", "VP-BO-3", (_line(0, 2000, 150),), 0.8, 0.95
        ),
        "simple": make_candidate(
            "simple", "via_pecuaria_oficial", "VP-BO-4", (_line(0, 3000, 90),), 0.9, 0.55
        ),
    }


def report(found: dict[str, CutCandidate] | None = None) -> MunicipalCutCandidateReport:
    found = candidates() if found is None else found
    return MunicipalCutCandidateReport(
        municipality_code=INE,
        method=FIXTURE_METHOD,
        discrepancy_criterion_id="discrepancia_trazados@1",
        base_record_ids=tuple(sorted(RECORD_IDS.values())),
        signals=(SignalRunSummary(PARCEL_SIGNAL, "ejecutada", None, (CATASTRO_PROVENANCE,)),),
        candidates=tuple(sorted(found.values(), key=lambda c: c.candidate_id)),
    )


# --- Informe interno de discrepancias ------------------------------------------------------
def _record(role: str, candidate: CutCandidate) -> DiscrepancyRecord:
    counterpart = SourceRef("ign_red_transporte", IGN_PROVENANCE, date(2024, 5, 1))
    discrepancy = Discrepancy(
        kind="AUSENTE_EN_FUENTE",
        zone=candidate.stretch,
        subject=candidate.subject,
        counterpart_source=counterpart,
        counterpart_trails=(),
        confidence=0.691,
        evidence=(
            Measurement("longitud_m", round(_length(candidate.stretch.lines), 3), "m"),
            Measurement("radio_busqueda_m", 25.0, "m"),
        ),
        criterion=CRITERION,
    )
    subject = candidate.subject
    return DiscrepancyRecord(
        record_id=RECORD_IDS[role],
        discrepancy=discrepancy,
        trails=(
            TrailEvidence(
                subject.trail_id,
                subject.source.kind,
                subject.source.provenance,
                subject.source.data_date,
                candidate.stretch,
            ),
        ),
        zone_redacted=False,
    )


def discrepancy_report() -> MunicipalDiscrepancyReport:
    found = candidates()
    records = tuple(
        sorted((_record(role, c) for role, c in found.items()), key=lambda r: r.record_id)
    )
    layers = (
        LayerSummary("catastro_vt", LayerStatus.DISPONIBLE, CATASTRO_PROVENANCE, 1, (), None),
        LayerSummary("ign_red_transporte", LayerStatus.DISPONIBLE, IGN_PROVENANCE, 1, (), None),
        LayerSummary("via_pecuaria_oficial", LayerStatus.DISPONIBLE, VIA_PROVENANCE, 3, (), None),
    )
    return MunicipalDiscrepancyReport(
        municipality_code=INE,
        criterion_id="discrepancia_trazados@1",
        layers=layers,
        records=records,
        redacted=False,
        municipality_name="Colmenar de Oreja",
    )


# --- Prioridad de red ----------------------------------------------------------------------
def _evidence(stretch_m: float, isolated_m: float) -> tuple[Measurement, ...]:
    return (
        Measurement("distancia_bloqueo_m", 5.0, "m"),
        Measurement("pieza_m", 5.0, "m"),
        Measurement("parte_minima_m", 25.0, "m"),
        Measurement("longitud_tramo_m", round(stretch_m, 3), "m"),
        Measurement("longitud_aislada_m", round(isolated_m, 3), "m"),
    )


def _une_partes(candidate: CutCandidate) -> NetworkPriority:
    part = IsolatedPart(
        length_m=320.0,
        has_exit=False,
        dead_end=True,
        trails=(NetworkTrailRef("ign_red_transporte", "IGN-BO-AISLADO"),),
        nodes=((X0 + 5.0, Y0 + 5.0),),
    )
    return NetworkPriority(
        candidate_id=candidate.candidate_id,
        municipality_code=INE,
        method=NETWORK_PRIORITY_METHOD,
        status="calculada",
        outcome="une_partes",
        score=3,
        weights=(
            AppliedWeight("une_partes", NETWORK_PRIORITY_WEIGHTS["une_partes"], 1),
            AppliedWeight("fondo_de_saco", NETWORK_PRIORITY_WEIGHTS["fondo_de_saco"], 1),
        ),
        main_part_length_m=900.0,
        isolated_parts=(part,),
        discarded_parts=0,
        evidence=_evidence(_length(candidate.stretch.lines), 320.0),
        reason=None,
    )


def _alternativa(candidate: CutCandidate) -> NetworkPriority:
    return NetworkPriority(
        candidate_id=candidate.candidate_id,
        municipality_code=INE,
        method=NETWORK_PRIORITY_METHOD,
        status="calculada",
        outcome="alternativa",
        score=0,
        weights=(),
        main_part_length_m=None,
        isolated_parts=(),
        discarded_parts=0,
        evidence=_evidence(_length(candidate.stretch.lines), 0.0),
        reason=None,
    )


def priority_report() -> MunicipalNetworkPriorityReport:
    found = candidates()
    priorities = [
        _une_partes(found["dos_partes"]),
        _une_partes(found["simple"]),
        _alternativa(found["catastro"]),
    ]
    return MunicipalNetworkPriorityReport(
        municipality_code=INE,
        method=NETWORK_PRIORITY_METHOD,
        candidates_method=FIXTURE_METHOD,
        status="calculada",
        reason=None,
        layers=(
            NetworkLayerSummary("ign_red_transporte", 2, IGN_PROVENANCE),
            NetworkLayerSummary("via_pecuaria_oficial", 3, VIA_PROVENANCE),
        ),
        boundary_provenance=IGN_PROVENANCE,
        priorities=tuple(sorted(priorities, key=lambda p: p.candidate_id)),
    )


# --- Capas derivadas (EPSG:25830) ----------------------------------------------------------
_CRS = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}}


def _xy(x: float, y: float) -> list[float]:
    return [X0 + x, Y0 + y]


def _ring(points: list[tuple[float, float]]) -> list[list[float]]:
    ring = [_xy(x, y) for x, y in points]
    return [*ring, ring[0]]


def _provenance(source: str, redistribution: str) -> dict[str, object]:
    return {
        "fuente": f"{source} (sintético)",
        "url": "https://example.invalid/capas",
        "fecha_descarga": LAYER_DATE,
        "licencia": "licencia sintética",
        "redistribucion": redistribution,
    }


def _layer(
    source: str,
    features: list[dict[str, object]],
    redistribution: str = "publicable",
    surface: str | None = None,
) -> dict[str, object]:
    properties: dict[str, object] = {
        "fuente": source,
        "municipio": INE,
        "nombre_municipio": "Colmenar de Oreja",
        "procedencia": _provenance(source, redistribution),
        "aviso": "Capa SINTÉTICA de la fixture de #393.",
    }
    if surface is not None:
        properties["superficie"] = surface
    return {
        "type": "FeatureCollection",
        "crs": _CRS,
        "properties": properties,
        "features": features,
    }


def trail_code(piece_id: str) -> str:
    """`CD_VP` sintético de una pieza: distinto del id de pieza (que es el `trail_id` del
    informe de discrepancias) para que un test pueda comprobar que el id no sale."""
    return piece_id.replace("VP-BO-", "CD-BO-")


def _polygon(identifier: str, ring: list[tuple[float, float]], name: str) -> dict[str, object]:
    return {
        "type": "Feature",
        "id": identifier,
        "geometry": {"type": "Polygon", "coordinates": [_ring(ring)]},
        "properties": {
            "papel": "via",
            "nombre": name,
            "tipo": "Vereda",
            "codigo_via": trail_code(identifier),
            "municipio_tramo": INE,
        },
    }


def _band(y: float, x0: float, x1: float) -> list[tuple[float, float]]:
    return [(x0, y - 10), (x1, y - 10), (x1, y + 10), (x0, y + 10)]


U_SHAPE = [
    (250.0, 500.0),
    (250.0, -400.0),
    (360.0, -400.0),
    (360.0, 500.0),
    (340.0, 500.0),
    (340.0, -380.0),
    (270.0, -380.0),
    (270.0, 500.0),
]
"""«U» invertida de 20 m de brazo con la base en y = -400, fuera de la ventana de
`dos_partes` (x de -200 a 390, y de -200 a 200): recortada salen los dos brazos
(`MultiPolygon`)."""

ZIGZAG = [(-300.0, 50.0), (0.0, 50.0), (0.0, 300.0), (200.0, 300.0), (200.0, 50.0), (300.0, 50.0)]
"""Línea del IGN que sube por encima de la ventana de `dos_partes` (y = 300 > 200) y vuelve:
recortada salen dos partes (`MultiLineString`)."""


def capas_documents() -> dict[str, dict[str, object]]:
    vias = [
        _polygon("VP-BO-1", _band(0, -10, 200), "Vereda sintética de dos partes"),
        _polygon("VP-BO-U", U_SHAPE, "Vereda sintética en U"),
        _polygon("VP-BO-3", _band(2000, -10, 160), "Vereda sintética sin prioridad"),
        _polygon("VP-BO-4", _band(3000, -10, 100), "Vereda sintética simple"),
        _polygon("VP-BO-LEJOS", _band(6000, 5000, 5200), "Vereda sintética lejana"),
    ]
    camino: list[dict[str, object]] = [
        {
            "type": "Feature",
            "id": "IGN-BO-ZIGZAG",
            "geometry": {"type": "LineString", "coordinates": [_xy(x, y) for x, y in ZIGZAG]},
            "properties": {
                "papel": "via",
                "tipo": "camino",
                "fecha_dato": "2024-05-01",
                "superficie": "unpaved",
            },
        }
    ]
    asfaltado: list[dict[str, object]] = [
        {
            "type": "Feature",
            "id": "IGN-BO-ASF-1",
            "geometry": {"type": "LineString", "coordinates": [_xy(-150, -100), _xy(250, -100)]},
            "properties": {
                "papel": "via",
                "tipo": "carretera",
                "fecha_dato": "2024-05-01",
                "superficie": "paved",
            },
        }
    ]
    catastro: list[dict[str, object]] = [
        {
            "type": "Feature",
            "id": CATASTRO_LAYER_TRAIL_ID,
            "geometry": {"type": "MultiPolygon", "coordinates": [[_ring(_band(1000, -5, 125))]]},
            "properties": {
                "papel": "via",
                "tipo": "camino de Catastro (VT)",
                "fecha_dato": "2026-11-01",
                "area_m2": 2600.0,
                "clases": ["VT"],
            },
        }
    ]
    return {
        "vias_pecuarias": _layer("via_pecuaria_oficial", vias),
        "camino_actual": _layer("ign_red_transporte", camino, surface="unpaved"),
        "camino_asfaltado": _layer("ign_red_transporte", asfaltado, surface="paved"),
        "catastro_caminos": _layer("catastro_vt", catastro, redistribution="solo_uso_interno"),
    }


# --- Señales internas de parcela en la franja (#443 y #241) --------------------------------
SIGPAC_PROVENANCE = Provenance(
    "sigpac",
    "https://example.invalid/sigpac",
    date(2026, 11, 29),
    "asumido",
    Redistribution.INTERNAL_ONLY,
)
STRIP_CATASTRO_PROVENANCE = Provenance(
    "catastro_wfs_cp (sintético)",
    "https://example.invalid/catastro",
    date(2026, 11, 26),
    "licencia sintética",
    Redistribution.INTERNAL_ONLY,
)
STRIP_PIECES: tuple[tuple[str, str], ...] = (
    ("VP-BO-1", "Vereda sintética de dos partes"),
    ("VP-BO-3", "Vereda sintética sin prioridad"),
    ("VP-BO-4", "Vereda sintética simple"),
    ("VP-BO-LEJOS", "Vereda sintética lejana"),
    ("VP-BO-U", "Vereda sintética en U"),
)


def _piece_square() -> Geometry:
    ring = ((X0, Y0), (X0 + 100.0, Y0), (X0 + 100.0, Y0 + 10.0), (X0, Y0 + 10.0), (X0, Y0))
    return Geometry(rings=(ring,), srid=25830)


def _catastro_assessment(code: str) -> ParcelStripAssessment:
    if code in ("VP-BO-1", "VP-BO-4"):
        return ParcelStripAssessment("indicio", 1000.0, 0.1, 0.7, 0.1, 0.1, 0.4, 300.0, 2, "media")
    if code == "VP-BO-3":
        return ParcelStripAssessment("sin_datos", reason="falta una tesela de Catastro")
    return ParcelStripAssessment("sin_indicio", 1000.0, 0.9, 0.05, 0.0, 0.05, 0.0, 0.0, 0)


def parcel_strip_report() -> MunicipalParcelStripReport:
    """#443: `VP-BO-1` y `VP-BO-4` con indicio, `VP-BO-3` sin datos, el resto sin indicio."""
    return MunicipalParcelStripReport(
        municipality_code=INE,
        outcome="evaluado",
        method=PARCEL_STRIP_METHOD,
        strip_source="idem_vias_pecuarias (sintético)",
        trail_provenance=(VIA_PROVENANCE,),
        cadastral_provenance=(STRIP_CATASTRO_PROVENANCE,),
        pieces=tuple(
            PieceParcelStripResult(
                code, trail_code(code), name, _piece_square(), _catastro_assessment(code)
            )
            for code, name in STRIP_PIECES
        ),
    )


def occupation_report() -> MunicipalOccupationReport:
    """#241: solo `VP-BO-1` con indicio (el fichero lista solo indicios)."""
    code, name = STRIP_PIECES[0]
    assessment = OccupationAssessment(
        "indicio", 0.6, 0.2, 0.1, 0.1, (UseShare("TA", 0.6),), "media"
    )
    return MunicipalOccupationReport(
        municipality_code=INE,
        outcome="evaluado",
        method=OCCUPATION_METHOD,
        trail_provenance=(VIA_PROVENANCE,),
        sigpac=SigpacVersion(SIGPAC_PROVENANCE, "2025-12-15T15:00:00Z", "a" * 64),
        pieces=(PieceOccupationResult(code, trail_code(code), name, _piece_square(), assessment),),
    )


# --- Lo «publicado» (EPSG:4326) para las conexiones ----------------------------------------
def _sidecar(layer: str) -> dict[str, object]:
    return {
        "atribucion": "atribución sintética",
        "aviso": "Capa SINTÉTICA de la fixture de #393.",
        "capa": layer,
        "fecha_descarga": LAYER_DATE,
        "fuente": "sintetico",
        "licencia": "licencia sintética",
        "municipio": INE,
        "redistribucion": "publicable",
        "url": "https://example.invalid/sintetico",
    }


def publicado_documents() -> dict[str, dict[str, object]]:
    vias: dict[str, object] = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": f"{INE}-01",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [to_lonlat(tuple((X0 + x, Y0 + y) for x, y in ring))],
                },
                "properties": {"nombre": "Vereda sintética simple", "tipo": "Vereda"},
            }
            for ring in [[*_band(3000, -10, 100), (-10.0, 2990.0)]]
        ],
    }
    camino_doc: dict[str, object] = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": f"{INE}-L1",
                "geometry": {
                    "type": "LineString",
                    "coordinates": to_lonlat(((X0 + 90.0, Y0 + 3000.0), (X0 + 90.0, Y0 + 3400.0))),
                },
                "properties": {"tipo": None},
            }
        ],
    }
    return {"vias_pecuarias": vias, "camino_actual": camino_doc}


def _json(document: object) -> str:
    return json.dumps(document, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def texts() -> dict[Path, str]:
    """Texto de cada fichero de la fixture, por ruta relativa a este directorio."""
    candidates_text = report_to_geojson_text(report())
    with tempfile.TemporaryDirectory() as tmp:
        candidates_file = Path(tmp) / f"{INE}.geojson"
        candidates_file.write_text(candidates_text, encoding="utf-8")
        manifest = manifest_text_for(candidates_file)
    files: dict[Path, str] = {
        Path("candidatos") / f"{INE}.geojson": candidates_text,
        Path("discrepancias") / "interno" / f"{INE}.geojson": discrepancy_text(
            discrepancy_report()
        ),
        Path("comparacion") / f"{INE}.json": manifest,
        Path("prioridad") / f"{INE}.json": report_to_json_text(priority_report()),
        Path("parcela_franja") / f"{INE}.geojson": parcel_strip_text(parcel_strip_report()),
        Path("ocupacion") / f"{INE}.geojson": occupation_text(occupation_report()),
    }
    for directory, document in capas_documents().items():
        files[Path("capas") / directory / f"{INE}.geojson"] = _json(document)
    for layer, document in publicado_documents().items():
        files[Path("publicado") / layer / f"{INE}.geojson"] = _json(document)
        files[Path("publicado") / layer / f"{INE}.geojson.procedencia.json"] = _json(
            _sidecar(layer)
        )
    return files


def main() -> None:
    for relative, text in texts().items():
        path = DIRECTORY / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
