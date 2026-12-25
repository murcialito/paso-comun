"""Historia #221: las minutas MTN50 («catastrones») como tipo de documento histórico propio
(ADR 0066). Los docstrings copian el criterio literal.

Todo es SINTÉTICO salvo los literales de REGISTRY.md (#211):
- La unidad de CA6 (`c0606-w1`) se fabrica en `tmp_path` copiando la fixture del MTN50
  `0606-w1` (mismos puntos, misma imagen de recorte, que es un render del MTN50 y no de la
  minuta) y reescribiendo `unidad.json`. No se crea ninguna fixture de minuta en
  `tests/fixtures/caminos/planimetrias/historico/`: la unidad real es de #225.
- CA1 y CA2 son `[integración: PostGIS de CI]`; dejan la base como la encontraron (0007
  aplicada y sin minutas), porque `test_historia_19::test_ca6` revierte sin vaciar tablas.
- CA8 compara con el informe que daba `main` antes del cambio (e830ab8), generado con las
  mismas fixtures de #32: 6 registros con estos ids y criterio `discrepancia_trazados@1`.
  Desde #542 (ADR 0102) el criterio es `@2` y los ids cambian (el criterio está en su hash):
  el test comprueba que los 6 registros, con el criterio anterior, dan los mismos ids de antes
  y fija los ids nuevos (`CA8_RECORD_IDS_V2`). Desde #703 (ADR 0126) el criterio es `@3`: los
  ids @3 son `CA8_RECORD_IDS_V3`, y con @2 y @1 los registros dan los ids anteriores. Desde #846
  (ADR 0147) el criterio es `@4` (`CA8_RECORD_IDS_V4`); las franjas sintéticas no tienen piezas
  movidas, así que con @3 los registros dan los ids `CA8_RECORD_IDS_V3`. Desde #1033 (ADR 0176)
  es `@5` (`CA8_RECORD_IDS_V5`), y con @4 los registros dan `CA8_RECORD_IDS_V4`.
"""

import dataclasses
import hashlib
import json
import math
import re
import shutil
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, get_args

import psycopg
import pytest

from parcel_intel.adapters.curated_historic import CuratedHistoricFiles
from parcel_intel.adapters.curated_historic.files import (
    _UNIT_ID_RE as CURATED_UNIT_ID_RE,
)
from parcel_intel.adapters.cut_candidate_files import (
    GeoJsonCutCandidateReader,
    GeoJsonCutCandidateWriter,
)
from parcel_intel.adapters.cut_candidate_files.models import SubjectModel
from parcel_intel.adapters.discrepancy_files import (
    GeoJsonDiscrepancyReportReader,
    GeoJsonDiscrepancyWriter,
)
from parcel_intel.adapters.discrepancy_files.geojson_reader import read_report
from parcel_intel.adapters.discrepancy_files.models import TrailModel
from parcel_intel.adapters.postgis import migrate
from parcel_intel.adapters.postgis.georeference_repository import PostgisGeoreferenceRepository
from parcel_intel.adapters.postgis.historic_trail_repository import (
    PostgisHistoricTrailRepository,
)
from parcel_intel.application.cut_signals import PARCEL_SIGNAL_SOURCES
from parcel_intel.cli import main
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    Measurement,
    SourceRef,
    TrailRef,
    compare_trail,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    CRITERION,
    PREVIOUS_CRITERION,
    SOURCE_LABEL,
    SOURCE_PRECISION,
    pair_tolerance_m,
    search_radius_m,
)
from parcel_intel.domain.discrepancy_detection import (
    detect_municipal_discrepancies,
    record_id,
)
from parcel_intel.domain.discrepancy_policy import (
    ABSENCE_PAIRS,
    REDISTRIBUTABLE_SOURCES,
    kinds_kept,
)
from parcel_intel.domain.geometry import LineGeometry, MultiLineGeometry
from parcel_intel.domain.georeferencing import (
    IGN_HISTORIC_LICENSE,
    MINUTA_WMS_URL,
    UNIT_ID_PREFIX,
    ControlPoint,
    ControlPointSet,
    GeoreferenceUnit,
    UnitSpec,
    WorkingImage,
    fit_affine,
    thresholds_m,
)
from parcel_intel.domain.historic_trail import (
    HISTORIC_SOURCE_KIND,
    HistoricDocumentKind,
    HistoricTrail,
    approve,
    derived_work_attribution,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_candidate_card import (
    CANDIDATE_VALIDATION,
    compute_candidate_text_hash,
)
from parcel_intel.domain.public_card import (
    MINUTA_MTN50_ATTRIBUTION,
    SOURCE_POLICY,
    VALIDATION,
    banned_words_in,
    build_card,
    compute_text_hash,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.domain.trail_evidence import (
    _LAYER_ATTRIBUTIONS,
    PNOA_EVIDENCE_ATTRIBUTION,
    layer_attributions,
)
from tests.adapters.cut_candidate_files.support import sample_report
from tests.trail_factories import line_shape, make_layer, make_trail

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
NOTICE = REPO / "NOTICE"
PLANIMETRIAS = REPO / "tests" / "fixtures" / "caminos" / "planimetrias"
MTN50_UNIT = PLANIMETRIAS / "historico" / "0606-w1"
RECORTE = PLANIMETRIAS / "mtn50_0606_chinchon_recorte_casco_2mpx.png"
DISCREPANCIAS = REPO / "tests" / "fixtures" / "discrepancias" / "entrada"

MINUTA: SourceKind = "minuta_mtn50_historica"
MTN50: SourceKind = "mtn50_historico"
PLANIMETRIA: SourceKind = "planimetria_historica"
IGN: SourceKind = "ign_red_transporte"
CATASTRO: SourceKind = "catastro_vt"
VIA: SourceKind = "via_pecuaria_oficial"

UNIT = "c0606-w1"
MINUTA_SOURCE = "Minuta MTN50, IGN, hoja 0606"
MINUTA_URL = (
    "https://www.ign.es/wms/primera-edicion-mtn?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap"
    "&LAYERS=catastrones&STYLES=&CRS=EPSG:25830"
    "&BBOX=466000.00,4439000.00,467000.00,4440000.00&WIDTH=500&HEIGHT=500&FORMAT=image/png"
)
_NOW = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)

# Oráculo de CA8: `discrepancias --municipio 28043` sobre las fixtures de #32 en `main`
# (e830ab8), antes de este cambio.
CA8_RECORD_IDS = frozenset(
    {
        "30ecb00c02f4edd0",
        "79616470f97b5563",
        "7eb24ba0e582dff1",
        "9edc9009a046b2dd",
        "aed4bff93b425691",
        "b91bb43af1301643",
    }
)


# Los mismos 6 registros con el criterio @3 (historia #703, ADR 0126).
CA8_RECORD_IDS_V3 = frozenset(
    {
        "16ea9da8b44c250d",
        "18f1ab87c00272cf",
        "521ea76f84bc0d6f",
        "6dae8dd69cd4cb2a",
        "8cc4a0ced3ede949",
        "fab1d2f389705b66",
    }
)


# Los mismos 6 registros con el criterio @2 (historia #542, ADR 0102).
CA8_RECORD_IDS_V4 = frozenset(
    {
        "4ad210afd119f9b6",
        "65f4e882168c125e",
        "6e76722ea2a5e572",
        "96e7a2e7ccf99cbe",
        "a5a72ff11d10e723",
        "af12d1100535b651",
    }
)

# Los mismos 6 registros con el criterio @5 (historia #1033, ADR 0176): sin DESPLAZAMIENTO de
# menos de 50 m, los mismos registros con otra etiqueta.
CA8_RECORD_IDS_V5 = frozenset(
    {
        "2869c771ba74139d",
        "2b6ad67ca749897e",
        "66963d7a65780479",
        "95320e0d2e981011",
        "9d94de830ef10efe",
        "d4db593d52b4866a",
    }
)

CA8_RECORD_IDS_V2 = frozenset(
    {
        "01a65c29642cbb8d",
        "208b028e8ffe8a02",
        "6db2f697bc8b3748",
        "b4f44f915c831431",
        "c301bca76620c87a",
        "e839ae2e0e09cfb0",
    }
)


# --- Ayudantes ----------------------------------------------------------------


def _provenance(source: str = MINUTA_SOURCE, url: str = MINUTA_URL) -> Provenance:
    return Provenance(
        source=source,
        url=url,
        retrieved_at=date(2026, 11, 27),
        license=IGN_HISTORIC_LICENSE,
        redistribution=Redistribution.PUBLIC,
    )


def _minuta_trail(identifier: str = f"{UNIT}-T001", **overrides: Any) -> HistoricTrail:
    values: dict[str, Any] = {
        "identifier": identifier,
        "municipality_code": "28043",
        "document_kind": "minuta_mtn50",
        "document_id": "0606",
        "document_date": date(1963, 1, 1),
        "document_date_precision": "year",
        "geometry": LineGeometry(((467400.25, 4441800.5), (467520.75, 4441910.25)), 25830),
        "georeferencing_error_m": 7.5,
        "provenance": _provenance(),
    }
    values.update(overrides)
    return HistoricTrail(**values)


def _spec(**overrides: Any) -> UnitSpec:
    values: dict[str, Any] = {
        "unit_id": UNIT,
        "document_id": "0606",
        "document_kind": "minuta_mtn50",
        "municipality_code": "28052",
        "document_date": date(1963, 1, 1),
        "document_date_precision": "year",
        "scale_denominator": 25000,
        "image_kind": "wms_render",
        "image_url": MINUTA_URL,
        "image_sha256": "a" * 64,
        "image_width_px": 1000,
        "image_height_px": 800,
        "image_retrieved_at": date(2026, 11, 27),
        "provenance_source": MINUTA_SOURCE,
        "georeferenced_by": "murcialito",
        "georeferenced_at": _NOW,
    }
    values.update(overrides)
    return UnitSpec(**values)


def _unit(spec: UnitSpec) -> GeoreferenceUnit:
    """Unidad SINTÉTICA: afín exacta con ruido pequeño, ocho puntos en cuatro cuadrantes."""
    pixels = [
        (100.0, 100.0),
        (900.0, 150.0),
        (500.0, 400.0),
        (150.0, 700.0),
        (850.0, 650.0),
        (300.0, 300.0),
        (700.0, 500.0),
        (420.0, 90.0),
    ]
    noise = [(0.4, -0.3), (-0.2, 0.5), (0.1, 0.1), (-0.5, -0.2)] * 2
    points = [
        ControlPoint(
            point_id=f"P{i + 1:02d}",
            col=col,
            row=row,
            target=(455000.0 + 2.0 * col + dx, 4445000.0 - 2.0 * row + dy),
            coordinate_source="PNOA 1:1.000",
            description="cruce de caminos",
            retained=True,
            discard_reason=None,
        )
        for i, ((col, row), (dx, dy)) in enumerate(zip(pixels, noise, strict=True))
    ]
    image = WorkingImage(
        kind=spec.image_kind,
        sha256=spec.image_sha256,
        width_px=spec.image_width_px,
        height_px=spec.image_height_px,
        format="image/png",
        provenance=_provenance(spec.provenance_source, spec.image_url),
    )
    return GeoreferenceUnit(
        spec=spec,
        image=image,
        control_points=ControlPointSet(tuple(points), "c" * 64),
        fit=fit_affine(points),
    )


def _registry_attribution() -> str:
    """Atribución literal de los catastrones en REGISTRY.md (historia #211, CA3)."""
    text = REGISTRY.read_text(encoding="utf-8")
    match = re.search(
        r"\*\*Atribución literal propuesta\*\* para lo que salga de catastrones: «([^»]+)»", text
    )
    assert match, "REGISTRY.md debe llevar la atribución literal de los catastrones (#211)"
    return match.group(1)


def _source_ref(kind: SourceKind, year: int | None = None) -> SourceRef:
    return SourceRef(
        kind=kind,
        provenance=Provenance(
            source=f"fuente sintética {kind}",
            url=f"https://example.invalid/{kind}",
            retrieved_at=date(2026, 11, 27),
            license="CC BY 4.0",
        ),
        data_date=date(year, 1, 1) if year is not None else None,
    )


def _line(offset_y: float) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(((0.0, offset_y), (200.0, offset_y)),), srid=25830)


def _snapshot(conn: psycopg.Connection) -> dict[str, list[tuple[Any, ...]]]:
    tables = {}
    with conn.cursor() as cur:
        for table, key in (("historic_georeference", "unit_id"), ("historic_trail", "identifier")):
            cur.execute(f"SELECT * FROM {table} ORDER BY {key}")  # noqa: S608 -- nombres fijos
            tables[table] = [tuple(row) for row in cur.fetchall()]
    conn.commit()
    return tables


def _applied(conn: psycopg.Connection) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT version FROM schema_migrations")
        versions = {str(row[0]) for row in cur.fetchall()}
    conn.commit()
    return versions


def _constraints(conn: psycopg.Connection, table: str) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT conname FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'c'",
            (table,),
        )
        names = {str(row[0]) for row in cur.fetchall()}
    conn.commit()
    return names


def _delete_minutas(conn: psycopg.Connection) -> None:
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM historic_trail WHERE document_kind = 'minuta_mtn50'")
        cur.execute("DELETE FROM historic_georeference WHERE document_kind = 'minuta_mtn50'")
    conn.commit()


# --- CA1 -----------------------------------------------------------------------


def test_ca1_correspondencia_unica_de_tipos_historicos() -> None:
    """CA1 (parte sin base). Dado un trazado histórico de una minuta, cuando se guarda y se
    lee, entonces conserva su tipo de documento, su año y su procedencia, y no se confunde
    con `mtn50` ni con `planimetria`."""
    assert set(HISTORIC_SOURCE_KIND) == set(get_args(HistoricDocumentKind))
    assert HISTORIC_SOURCE_KIND["minuta_mtn50"] == MINUTA
    values = list(HISTORIC_SOURCE_KIND.values())
    # biyectiva; los dos paginados llegan con #536 (ADR 0110)
    assert sorted(values) == sorted(
        {MINUTA, MTN50, PLANIMETRIA, "plano_real_sitio_historico", "topografia_grabada_historica"}
    )
    assert MINUTA not in (HISTORIC_SOURCE_KIND["mtn50"], HISTORIC_SOURCE_KIND["planimetria"])

    trail = _minuta_trail()
    assert derived_work_attribution(trail) == (
        "Obra derivada de Minuta MTN50, IGN, hoja 0606 1963 CC-BY 4.0 "
        "© Instituto Geográfico Nacional de España"
    )


@pytest.mark.integration
def test_ca1_trazado_de_minuta_ida_y_vuelta_en_postgis(db_connection: psycopg.Connection) -> None:
    """CA1. Dado un trazado histórico de una minuta, cuando se guarda y se lee, entonces
    conserva su tipo de documento, su año y su procedencia, y no se confunde con `mtn50` ni
    con `planimetria`. [integración: PostGIS de CI]"""
    repository = PostgisHistoricTrailRepository(db_connection)
    # La tabla `historic_trail` de #19 no guarda la marca de redistribución: al leer sale
    # la de por defecto (`INTERNAL_ONLY`, ADR 0036), como en `test_historia_19`. La ida y
    # vuelta se compara con esa marca; la del resto de la procedencia, campo a campo.
    trail = _minuta_trail(
        provenance=Provenance(
            source=MINUTA_SOURCE,
            url=MINUTA_URL,
            retrieved_at=date(2026, 11, 27),
            license=IGN_HISTORIC_LICENSE,
        )
    )
    try:
        repository.save_proposal(trail)
        read = repository.get(trail.identifier)
        assert read == trail
        assert read.document_kind == "minuta_mtn50"
        assert read.document_date.year == 1963
        assert read.provenance.source == MINUTA_SOURCE
        assert read.provenance.license == IGN_HISTORIC_LICENSE
        assert derived_work_attribution(read) == (
            f"Obra derivada de {MINUTA_SOURCE} 1963 {IGN_HISTORIC_LICENSE}"
        )
    finally:
        _delete_minutas(db_connection)


# --- CA2 -----------------------------------------------------------------------


def _planimetria_unit() -> tuple[GeoreferenceUnit, HistoricTrail]:
    spec = _spec(
        unit_id="280075-w1",
        document_id="280075",
        document_kind="planimetria",
        municipality_code="28043",
        document_date=date(1875, 8, 6),
        document_date_precision="day",
        image_url="https://www.ign.es/wms/minutas-cartograficas?x=1",
        provenance_source="Planimetría de Colmenar de Oreja, IGN, documento 280075",
    )
    trail = _minuta_trail(
        "280075-w1-T001",
        document_kind="planimetria",
        document_id="280075",
        document_date=date(1875, 8, 6),
        document_date_precision="day",
        provenance=_provenance(spec.provenance_source, spec.image_url),
    )
    return _unit(spec), approve(trail, "murcialito", _NOW)


def _mtn50_unit() -> tuple[GeoreferenceUnit, HistoricTrail]:
    spec = _spec(
        unit_id="0606-w1",
        document_kind="mtn50",
        document_date=date(1881, 1, 1),
        scale_denominator=50000,
        image_url=MINUTA_URL.replace("LAYERS=catastrones", "LAYERS=MTN50"),
        provenance_source="Primera edición MTN50, IGN, hoja 0606",
    )
    trail = _minuta_trail(
        "0606-w1-T001",
        document_kind="mtn50",
        document_date=date(1881, 1, 1),
        provenance=_provenance(spec.provenance_source, spec.image_url),
    )
    return _unit(spec), approve(trail, "murcialito", _NOW)


@pytest.mark.integration
def test_ca2_migracion_0007_no_cambia_lo_existente_y_no_borra_minutas(
    db_connection: psycopg.Connection,
) -> None:
    """CA2. Dada la base ya migrada, cuando se aplica la migración y se revierte, entonces
    los trazados existentes de planimetría y MTN50 no cambian. [integración: PostGIS de CI]"""
    conn = db_connection
    migrate.up(conn)
    assert "0007_historic_document_kind_minuta" in _applied(conn)
    assert {
        "historic_trail_document_kind_check",
        "historic_trail_unit_prefix_check",
    } <= _constraints(conn, "historic_trail")
    assert {
        "historic_georeference_document_kind_check",
        "historic_georeference_unit_id_check",
        "historic_georeference_unit_prefix_check",
    } <= _constraints(conn, "historic_georeference")

    georeference = PostgisGeoreferenceRepository(conn)
    historic = PostgisHistoricTrailRepository(conn)
    for unit, trail in (_planimetria_unit(), _mtn50_unit()):
        georeference.sync_unit(unit, [trail])
    before = _snapshot(conn)
    assert len(before["historic_trail"]) == 2
    assert len(before["historic_georeference"]) == 2

    try:
        migrate.down(conn)  # revierte 0008 (#536), que va después
        migrate.down(conn)  # revierte 0007
        assert "0007_historic_document_kind_minuta" not in _applied(conn)
        assert "historic_trail_unit_prefix_check" not in _constraints(conn, "historic_trail")
        assert _snapshot(conn) == before
        with pytest.raises(psycopg.errors.CheckViolation):
            historic.save_proposal(_minuta_trail())  # sin 0007, el CHECK antiguo la rechaza

        migrate.up(conn)
        assert _snapshot(conn) == before

        # Con 0007 aplicada y una minuta guardada, revertir falla y no toca nada (antes se
        # revierte la 0008 de #536, que no tiene minutas que proteger).
        historic.save_proposal(_minuta_trail())
        migrate.down(conn)  # revierte 0008
        with pytest.raises(psycopg.errors.RaiseException, match="minuta_mtn50"):
            migrate.down(conn)
        conn.rollback()
        assert "0007_historic_document_kind_minuta" in _applied(conn)
        assert "historic_trail_unit_prefix_check" in _constraints(conn, "historic_trail")
        assert historic.get(f"{UNIT}-T001").document_kind == "minuta_mtn50"

        # Coherencia prefijo-tipo en la base: un MTN50 con prefijo `c` se rechaza.
        with pytest.raises(psycopg.errors.CheckViolation), conn.cursor() as cur:
            cur.execute(
                "UPDATE historic_georeference SET unit_id = 'c0606-w1' WHERE unit_id = '0606-w1'"
            )
        conn.rollback()
    finally:
        _delete_minutas(conn)
        migrate.up(conn)
    assert "0007_historic_document_kind_minuta" in _applied(conn)


# --- CA3 -----------------------------------------------------------------------


def test_ca3_tolerancia_propia_de_la_escala_1_25000() -> None:
    """CA3. Dado el criterio de discrepancia, cuando se compara un trazado de minuta con otra
    fuente, entonces usa la precisión y la tolerancia propias de 1:25.000 documentadas en el
    ADR."""
    assert SOURCE_PRECISION[MINUTA].positional_tolerance_m == 30.0
    old = {CATASTRO: 5.0, IGN: 5.0, VIA: 10.0, PLANIMETRIA: 40.0, MTN50: 50.0}
    for kind, tolerance in old.items():
        assert SOURCE_PRECISION[kind].positional_tolerance_m == tolerance
    assert CRITERION.version == 5  # #542, #703, #846 y #1033 la subieron, sin tocar las tolerancias

    oracles: dict[SourceKind, tuple[float, float]] = {
        CATASTRO: (30.41381265149110, 91.2414379544733),
        IGN: (30.41381265149110, 91.2414379544733),
        VIA: (31.622776601683793, 94.86832980505138),
        PLANIMETRIA: (50.0, 150.0),
        MTN50: (58.309518948453004, 174.92855684535903),
        MINUTA: (42.42640687119285, 127.27922061357855),
    }
    for other, (tolerance, radius) in oracles.items():
        assert pair_tolerance_m(MINUTA, other) == pytest.approx(tolerance, abs=1e-9)
        assert pair_tolerance_m(other, MINUTA) == pytest.approx(tolerance, abs=1e-9)
        assert search_radius_m(pair_tolerance_m(MINUTA, other)) == pytest.approx(radius, abs=1e-9)

    # Mismo trazado del IGN y misma contraparte a 40 m: con la minuta es desplazamiento, con
    # el MTN50 (tolerancia 50,25 m) no; a 20 m, tampoco con la minuta.
    subject = ComparableTrail(TrailRef("IGN-1", _source_ref(IGN, 2025)), _line(0.0))

    def against(kind: SourceKind, offset: float) -> Discrepancy | None:
        source = _source_ref(kind, 1963)
        return compare_trail(
            subject, source, [ComparableTrail(TrailRef("H-1", source), _line(offset))]
        )

    found = against(MINUTA, 40.0)
    assert found is not None
    assert found.kind == "DESPLAZAMIENTO"
    assert found.measurement("tolerancia_par_m") == pytest.approx(30.414, abs=1e-9)
    assert against(MTN50, 40.0) is None
    assert against(MINUTA, 20.0) is None


def test_ca3_politica_de_la_minuta_como_fuente_historica() -> None:
    """CA3 (política, ADR 0066 §6). La minuta es par de ausencia frente a Catastro y a la red
    del IGN, las vías pecuarias esperan aparecer en ella, es redistribuible y le aplica la
    señal `parcela_no_camino`; no se compara como ausencia con las otras históricas."""
    for pair in ((MINUTA, CATASTRO), (MINUTA, IGN), (VIA, MINUTA)):
        assert pair in ABSENCE_PAIRS
    for other in (PLANIMETRIA, MTN50):
        assert (MINUTA, other) not in ABSENCE_PAIRS
        assert (other, MINUTA) not in ABSENCE_PAIRS
    assert MINUTA in REDISTRIBUTABLE_SOURCES
    assert MINUTA in PARCEL_SIGNAL_SOURCES
    assert CUT_METHOD.version >= 1  # no la sube esta historia (ADR 0066 §5)
    assert kinds_kept(MINUTA, MTN50, subject_is_anejo=False) == frozenset({"DESPLAZAMIENTO"})
    assert kinds_kept(MTN50, MINUTA, subject_is_anejo=False) == frozenset()


# --- CA4 -----------------------------------------------------------------------


def _minuta_absence() -> Discrepancy:
    return Discrepancy(
        kind="AUSENTE_EN_FUENTE",
        zone=_line(0.0),
        subject=TrailRef("c0606-w1-T001", _source_ref(MINUTA, 1963)),
        counterpart_source=_source_ref(IGN, 2025),
        counterpart_trails=(),
        confidence=0.6,
        evidence=(Measurement("radio_busqueda_m", 91.241, "m"),),
        criterion=CRITERION,
    )


def test_ca4_la_ficha_cita_la_minuta_con_su_atribucion_y_su_fecha() -> None:
    """CA4. Dada la ficha pública, cuando cita una minuta, entonces lleva la atribución literal
    fijada en #211 y la fecha de la hoja, sin texto que atribuya intención a nadie."""
    literal = _registry_attribution()
    assert literal == MINUTA_MTN50_ATTRIBUTION
    assert SOURCE_LABEL[MINUTA] == "minuta del MTN50 del IGN"
    assert SOURCE_POLICY[MINUTA].attribution == MINUTA_MTN50_ATTRIBUTION

    card = build_card(_minuta_absence())
    assert "según minuta del MTN50 del IGN, 1963" in card.text
    subject = card.sources[0]
    assert subject.role == "sujeto"
    assert subject.attribution == literal
    assert subject.data_year == 1963
    assert banned_words_in(card.as_text()) == ()

    unit = _unit(_spec())
    assert layer_attributions(unit) == (literal, PNOA_EVIDENCE_ATTRIBUTION)
    assert literal in NOTICE.read_text(encoding="utf-8")


# --- CA5 -----------------------------------------------------------------------


def test_ca5_sin_titularidad_ni_referencias_catastrales(tmp_path: Path) -> None:
    """CA5. `lint-imports`, `mypy` y `ruff` en verde; ningún dato de titularidad.

    Los tres comandos se ejecutan literalmente en el cierre de la PR (y en CI); aquí se
    comprueba la segunda parte sobre la ficha y el fichero de CA7."""
    text = build_card(_minuta_absence()).as_text()
    assert not CADASTRAL_REFERENCE_RE.search(text)
    assert banned_words_in(text) == ()

    _write_minuta_discrepancies(tmp_path)
    written = (tmp_path / "28043.geojson").read_text(encoding="utf-8")
    assert MINUTA in written
    assert not CADASTRAL_REFERENCE_RE.search(written)
    assert not re.search(r"titular|propietari|owner", written, flags=re.IGNORECASE)


# --- CA6 -----------------------------------------------------------------------


def _write_unit(curated: Path, cache: Path, **overrides: Any) -> str:
    """Unidad de minuta SINTÉTICA en `tmp_path`, derivada de la fixture `0606-w1`."""
    document = json.loads((MTN50_UNIT / "unidad.json").read_text(encoding="utf-8"))
    document.update(
        {
            "unit_id": UNIT,
            "document_kind": "minuta_mtn50",
            "scale_denominator": 25000,
            "document_date": "1963-01-01",
            "document_date_precision": "year",
            "provenance_source": MINUTA_SOURCE,
        }
    )
    document["image"]["url"] = MINUTA_URL
    image_overrides = overrides.pop("image", {})
    document.update(overrides)
    document["image"].update(image_overrides)
    unit_id = str(document["unit_id"])
    target = curated / unit_id
    shutil.copytree(MTN50_UNIT, target)
    (target / "unidad.json").write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    body = RECORTE.read_bytes()
    cache.mkdir(parents=True, exist_ok=True)
    (cache / f"{unit_id}.png").write_bytes(body)
    (cache / f"{unit_id}.provenance.json").write_text(
        json.dumps(
            {
                "fuente": document["provenance_source"],
                "url": document["image"]["url"],
                "fecha_descarga": "2026-11-27",
                "licencia": IGN_HISTORIC_LICENSE,
                "sha256": hashlib.sha256(body).hexdigest(),
                "formato": "image/png",
                "ancho_px": 500,
                "alto_px": 500,
                "crs": "EPSG:25830",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return unit_id


def _run_ajuste(curated: Path, cache: Path, unit_id: str) -> int:
    args = main._build_parser().parse_args(
        [
            "historico",
            "ajuste",
            unit_id,
            "--curated",
            str(curated),
            "--cache",
            str(cache),
            "--sin-red",
        ]
    )
    code: int = args.func(args)
    return code


def _fields(stdout: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in stdout.splitlines():
        key, _, value = line.partition(": ")
        fields.setdefault(key, value)
    return fields


def test_ca6_unidad_de_minuta_valida_con_prefijo_c(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6 (añadido por el arquitecto). Dada una unidad de minuta, cuando se valida su
    `unidad.json`, entonces su `unit_id` es `c<hoja>-w<n>` (o `-h<n>`), su escala es 25.000 y su
    imagen de trabajo `wms_render` sale de la capa `catastrones`; una minuta con `unit_id` sin
    prefijo, con escala 50.000 o con `LAYERS=MTN50` se rechaza, y un `mtn50` o una
    `planimetria` con prefijo `c` también."""
    curated, cache = tmp_path / "curated", tmp_path / "cache"
    _write_unit(curated, cache)

    reader = CuratedHistoricFiles(curated)
    assert reader.unit_ids() == (UNIT,)
    spec = reader.read_unit(UNIT)
    assert spec.document_kind == "minuta_mtn50"
    assert spec.scale_denominator == 25000
    assert thresholds_m(spec.scale_denominator) == (15.0, 35.0)
    assert CURATED_UNIT_ID_RE.fullmatch("c0583-h1")
    assert _spec(unit_id="c0606-h2").unit_id == "c0606-h2"
    # La clave LAYERS se reconoce sin distinguir mayúsculas.
    assert _spec(image_url=MINUTA_URL.replace("LAYERS=", "layers=")).image_url

    code = _run_ajuste(curated, cache, UNIT)
    fields = _fields(capsys.readouterr().out)
    assert fields["umbral_rmse_loo_m"] == "15.00"
    assert fields["umbral_residuo_max_m"] == "35.00"
    assert fields["veredicto"]  # lo da el código, no se fija a mano
    assert code == (0 if fields["veredicto"] == "aceptable" else 1)


_REJECTED: dict[str, dict[str, Any]] = {
    "minuta sin prefijo": {"unit_id": "0606-w1"},
    "mtn50 con prefijo c": {"document_kind": "mtn50"},
    "planimetria con prefijo c": {
        "document_kind": "planimetria",
        "document_id": "0606",
        "provenance_source": "Planimetría de Chinchón, IGN, documento 0606",
    },
    "escala 50000": {"scale_denominator": 50000},
    "LAYERS=MTN50": {"image_url": MINUTA_URL.replace("LAYERS=catastrones", "LAYERS=MTN50")},
    "otro servicio": {
        "image_url": MINUTA_URL.replace("primera-edicion-mtn", "minutas-cartograficas")
    },
    "procedencia del MTN50": {"provenance_source": "Primera edición MTN50, IGN, hoja 0606"},
    "hoja de 6 dígitos": {
        "unit_id": "c280075-w1",
        "document_id": "280075",
        "provenance_source": "Minuta MTN50, IGN, hoja 280075",
    },
}


@pytest.mark.parametrize("case", sorted(_REJECTED))
def test_ca6_variantes_rechazadas_en_el_dominio(case: str) -> None:
    """CA6 (añadido por el arquitecto). … una minuta con `unit_id` sin prefijo, con escala
    50.000 o con `LAYERS=MTN50` se rechaza, y un `mtn50` o una `planimetria` con prefijo `c`
    también."""
    with pytest.raises(ValueError):
        _spec(**_REJECTED[case])


@pytest.mark.parametrize(
    ("case", "overrides"),
    [
        ("minuta sin prefijo", {"unit_id": "0606-w2"}),
        ("mtn50 con prefijo c", {"document_kind": "mtn50", "scale_denominator": 50000}),
        ("escala 50000", {"scale_denominator": 50000}),
        ("LAYERS=MTN50", {"image": {"url": MINUTA_URL.replace("catastrones", "MTN50")}}),
    ],
)
def test_ca6_variantes_rechazadas_por_el_lector_curado(
    tmp_path: Path, case: str, overrides: dict[str, Any]
) -> None:
    """CA6 (añadido por el arquitecto), en el lector de `curated/historico/`: las variantes
    se rechazan al leer `unidad.json`."""
    unit_id = _write_unit(tmp_path / "curated", tmp_path / "cache", **overrides)
    with pytest.raises(ValueError):
        CuratedHistoricFiles(tmp_path / "curated").read_unit(unit_id)


def test_ca6_cada_tipo_tiene_prefijo_patron_y_atribucion() -> None:
    """Un tipo histórico futuro sin prefijo, fuente, atribución o patrón de procedencia hace
    fallar este test (ADR 0066, Consecuencias)."""
    kinds = set(get_args(HistoricDocumentKind))
    assert set(UNIT_ID_PREFIX) == kinds
    assert set(HISTORIC_SOURCE_KIND) == kinds
    assert set(_LAYER_ATTRIBUTIONS) == kinds
    examples: dict[str, dict[str, Any]] = {
        "planimetria": {
            "unit_id": "280075-w1",
            "document_id": "280075",
            "image_url": "https://www.ign.es/wms/minutas-cartograficas?x=1",
            "provenance_source": "Planimetría de Colmenar de Oreja, IGN, documento 280075",
        },
        "mtn50": {
            "unit_id": "0606-w1",
            "scale_denominator": 50000,
            "provenance_source": "Primera edición MTN50, IGN, hoja 0606",
        },
        "minuta_mtn50": {},
        # Historia #536, ADR 0110: documentos paginados.
        "plano_real_sitio": {
            "unit_id": "loup1810-p03-h1",
            "document_id": "loup1810-p03",
            "document_date": date(1810, 1, 1),
            "scale_denominator": None,
            "image_kind": "pagina_pdf",
            "image_url": "https://www.ign.es/web/catalogo-cartoteca/resources/html/009572.html",
            "provenance_source": (
                "Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, "
                "signatura G-10-1, página 3"
            ),
        },
        "topografia_grabada": {
            "unit_id": "aguirre1775-p07-h1",
            "document_id": "aguirre1775-p07",
            "document_date": date(1775, 1, 1),
            "scale_denominator": 4100,
            "image_kind": "pagina_pdf",
            "image_url": (
                "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/"
                "consulta/registro.do?id=23827"
            ),
            "provenance_source": (
                "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca Regional "
                "de Madrid, signatura Mp.VI/31, página 7"
            ),
        },
    }
    assert set(examples) == kinds
    for kind in kinds:
        assert _spec(document_kind=kind, **examples[kind]).document_kind == kind
    sources = set(get_args(SourceKind))
    assert set(SOURCE_PRECISION) == sources
    assert set(SOURCE_LABEL) == sources
    assert set(SOURCE_POLICY) == sources


# --- CA7 -----------------------------------------------------------------------


def _write_minuta_discrepancies(directory: Path) -> None:
    minuta = make_trail(
        "c0606-w1-T001", MINUTA, line_shape((0.0, 0.0), (200.0, 0.0)), data_date=date(1963, 1, 1)
    )
    ign = make_trail("IGN-1", IGN, line_shape((0.0, 500.0), (200.0, 500.0)))
    report = detect_municipal_discrepancies(
        "28043", [make_layer(MINUTA, [minuta]), make_layer(IGN, [ign])], []
    )
    assert any(r.discrepancy.subject.source.kind == MINUTA for r in report.records)
    GeoJsonDiscrepancyWriter(directory, publishable=False).write(report)


def test_ca7_ficheros_derivados_con_fuente_minuta_sin_perdida(tmp_path: Path) -> None:
    """CA7 (añadido). Dados los ficheros derivados de discrepancias (#31) y de candidatos
    (#128), cuando llevan `fuente` = `minuta_mtn50_historica`, entonces se escriben y se leen
    sin pérdida; un valor desconocido (`minuta`) se rechaza."""
    first, second = tmp_path / "d1", tmp_path / "d2"
    _write_minuta_discrepancies(first)
    report = GeoJsonDiscrepancyReportReader(first).get_report("28043")
    GeoJsonDiscrepancyWriter(second, publishable=False).write(report)
    assert (first / "28043.geojson").read_bytes() == (second / "28043.geojson").read_bytes()
    assert report.records[0].discrepancy.subject.source.kind == MINUTA

    base = sample_report()
    candidate = base.candidates[0]
    subject = TrailRef(candidate.subject.trail_id, _source_ref(MINUTA, 1963))
    candidates = dataclasses.replace(
        base, candidates=(dataclasses.replace(candidate, subject=subject), *base.candidates[1:])
    )
    c1, c2 = tmp_path / "c1", tmp_path / "c2"
    GeoJsonCutCandidateWriter(c1).write(candidates)
    read = GeoJsonCutCandidateReader(c1).get_report("28043")
    assert read is not None
    assert read.candidates[0].subject.source.kind == MINUTA
    GeoJsonCutCandidateWriter(c2).write(read)
    assert (c1 / "28043.geojson").read_bytes() == (c2 / "28043.geojson").read_bytes()

    provenance = {
        "fuente": "x",
        "url": "https://example.invalid",
        "fecha_descarga": "2026-11-27",
        "licencia": None,
        "redistribucion": "publicable",
    }
    subject_doc = {"id": "T", "fuente": MINUTA, "procedencia": provenance, "fecha_dato": None}
    trail_doc = {**subject_doc, "lado": "A", "geometria": None}
    assert SubjectModel.model_validate(subject_doc).fuente == MINUTA
    assert TrailModel.model_validate(trail_doc).fuente == MINUTA
    for bad in ("minuta", "catastrones"):
        with pytest.raises(ValueError, match="fuente"):
            SubjectModel.model_validate({**subject_doc, "fuente": bad})
        with pytest.raises(ValueError, match="fuente"):
            TrailModel.model_validate({**trail_doc, "fuente": bad})


# --- CA8 -----------------------------------------------------------------------


def _run_cli(argv: list[str]) -> int:
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with pytest.raises(SystemExit) as exit_info:
            main.main()
    finally:
        sys.argv = old
    code = exit_info.value.code
    assert isinstance(code, int)
    return code


def test_ca8_lote_sin_capa_de_minutas_igual_que_antes(tmp_path: Path) -> None:
    """CA8 (añadido). Dado el lote de discrepancias de un municipio sin capa de minutas,
    cuando se ejecuta, entonces la capa `minuta_mtn50_historica` sale como ausente y los
    registros de los demás pares no cambian (mismo número, mismos ids,
    `discrepancia_trazados@1`)."""
    out = tmp_path / "salida"
    argv = ["discrepancias", "--municipio", "28043", "--entrada", str(DISCREPANCIAS)]
    assert _run_cli([*argv, "--salida", str(out)]) == 0

    for variant in ("interno", "publicable"):
        document = json.loads((out / variant / "28043.geojson").read_text(encoding="utf-8"))
        layers = {layer["fuente"]: layer for layer in document["properties"]["capas"]}
        assert layers[MINUTA]["estado"] == "ausente"
        assert layers[MINUTA]["motivo_ausencia"]
        assert layers[MINUTA]["procedencia"] is None
        features = document["features"]
        assert len(features) == len(CA8_RECORD_IDS)
        assert {feature["id"] for feature in features} == CA8_RECORD_IDS_V5
        assert {feature["properties"]["criterio"] for feature in features} == {
            "discrepancia_trazados@5"
        }
        if variant == "publicable":
            continue  # la zona redactada no permite recalcular el id (se calculó antes)
        # #542, #703, #846 y #1033: con los criterios anteriores, los mismos registros dan los
        # ids de antes.
        report = read_report(out / variant / "28043.geojson")
        assert {
            record_id(dataclasses.replace(r.discrepancy, criterion=PREVIOUS_CRITERION))  # @4
            for r in report.records
        } == CA8_RECORD_IDS_V4
        assert {
            record_id(dataclasses.replace(r.discrepancy, criterion=ANCESTOR_CRITERIA[0]))  # @3
            for r in report.records
        } == CA8_RECORD_IDS_V3
        assert {
            record_id(dataclasses.replace(r.discrepancy, criterion=ANCESTOR_CRITERIA[1]))  # @2
            for r in report.records
        } == CA8_RECORD_IDS_V2
        assert {
            record_id(dataclasses.replace(r.discrepancy, criterion=ANCESTOR_CRITERIA[-1]))  # @1
            for r in report.records
        } == CA8_RECORD_IDS
        assert all(MINUTA not in json.dumps(feature) for feature in features)


# --- CA9 -----------------------------------------------------------------------


def test_ca9_las_marcas_de_validacion_siguen_valiendo() -> None:
    """CA9 (añadido). Las marcas de validación de los textos públicos (`VALIDATION` de #16 y
    `CANDIDATE_VALIDATION` de #103) siguen valiendo sin tocarlas."""
    assert compute_text_hash() == VALIDATION.text_hash
    assert compute_candidate_text_hash() == CANDIDATE_VALIDATION.text_hash
    assert math.isfinite(SOURCE_PRECISION[MINUTA].positional_tolerance_m)
    assert MINUTA_WMS_URL == "https://www.ign.es/wms/primera-edicion-mtn"
