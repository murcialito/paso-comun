"""Historia #536: tipos de documento «plano del Real Sitio» (Loup 1810) y «topografía grabada»
(Aguirre 1775) en el modelo histórico (ADR 0110). Los docstrings copian el criterio literal.

Todo es SINTÉTICO salvo los literales de las fuentes (REGISTRY.md): las unidades paginadas de
CA5 y CA8 se fabrican en `tmp_path` a partir de la fixture `280075-w1` (mismos puntos, mismos
trazados), reescribiendo `unidad.json` como `aguirre1775-p07-h1`. No hay ningún PDF ni ninguna
página real: la imagen de trabajo la da un doble (`_PagedImages`), porque leerla de la caché
es de #537. CA3 es `[integración]` (PostGIS) y deja la base como la encontró.
"""

import dataclasses
import hashlib
import json
import re
import shutil
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, get_args

import psycopg
import pytest

from parcel_intel.adapters.curated_historic import CuratedHistoricFiles
from parcel_intel.adapters.cut_candidate_files.models import SubjectModel
from parcel_intel.adapters.discrepancy_files.models import SourceKindModel
from parcel_intel.adapters.ign_historic.adapter import IgnHistoricImageAdapter
from parcel_intel.adapters.postgis import migrate
from parcel_intel.adapters.postgis.georeference_repository import PostgisGeoreferenceRepository
from parcel_intel.adapters.postgis.historic_trail_repository import (
    PostgisHistoricTrailRepository,
)
from parcel_intel.application.cut_signals import PARCEL_SIGNAL_SOURCES, ZONING_SIGNAL_SOURCES
from parcel_intel.application.historic_coverage import CuratedHistoricCoverageSource
from parcel_intel.application.load_historic_trails import HistoricUnitUseCase
from parcel_intel.cli import main
from parcel_intel.domain.convergence import (
    CONVERGENCE_ROW_SOURCES,
    HISTORIC_KINDS_WITHOUT_ROW,
    LAYER_ROW_LABEL,
    HistoricRowSource,
)
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.digitization import (
    DigitizedTrail,
    ForbiddenTrailLabelError,
    InvalidDigitizationError,
    to_historic_trail,
)
from parcel_intel.domain.discrepancy_criterion import (
    CRITERION,
    SOURCE_LABEL,
    SOURCE_PRECISION,
)
from parcel_intel.domain.discrepancy_policy import (
    ABSENCE_PAIRS,
    PARTIAL_COVERAGE_HISTORICAL,
    REDISTRIBUTABLE_SOURCES,
    VP_EXPECTED_HISTORICAL,
    kinds_kept,
)
from parcel_intel.domain.georeferencing import (
    _PROVENANCE_SOURCE_PATTERNS,
    DRAWN_DOCUMENT_THRESHOLDS,
    THRESHOLD_POLICY,
    UNIT_ID_PREFIX,
    ControlPointSet,
    GeoreferenceUnit,
    SyncOutcome,
    UnitSpec,
    Verdict,
    WorkingImage,
    check_acceptable,
    fit_affine,
    unit_thresholds,
)
from parcel_intel.domain.historic_trail import (
    HISTORIC_SOURCE_KIND,
    PAGED_DOCUMENTS,
    UNIT_ID_PATTERN,
    HistoricDocumentKind,
    HistoricTrail,
    approve,
    derived_work_attribution,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import (
    PLANO_REAL_SITIO_ATTRIBUTION,
    SOURCE_POLICY,
    TOPOGRAFIA_GRABADA_ATTRIBUTION,
)
from parcel_intel.domain.report_recipient import SOURCE_COMPETENCE
from parcel_intel.domain.trail import SourceKind
from parcel_intel.domain.trail_evidence import _LAYER_ATTRIBUTIONS
from parcel_intel.ports.errors import HistoricCoverageError, WorkingImageUnavailableError
from tests.domain.test_historic_document_kinds_aranjuez import (
    aguirre_spec,
    loup_spec,
    points_with_loo,
    sheet_spec,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
NOTICE = REPO / "NOTICE"
PLANIMETRIAS = REPO / "tests" / "fixtures" / "caminos" / "planimetrias"
FIXTURE_UNIT = PLANIMETRIAS / "historico" / "280075-w1"

PAGED_KINDS: tuple[HistoricDocumentKind, ...] = ("plano_real_sitio", "topografia_grabada")
PAGED_SOURCES: tuple[SourceKind, ...] = (
    "plano_real_sitio_historico",
    "topografia_grabada_historica",
)
LOUP: SourceKind = "plano_real_sitio_historico"
AGUIRRE: SourceKind = "topografia_grabada_historica"
VIA: SourceKind = "via_pecuaria_oficial"
CATASTRO: SourceKind = "catastro_vt"
IGN: SourceKind = "ign_red_transporte"

AGUIRRE_UNIT = "aguirre1775-p07-h1"
FIXTURE_LABEL = "Camino de la fixture"  # rótulo de T001 en la fixture 280075-w1
_NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


# --- Ayudantes ----------------------------------------------------------------------------


def _write_aguirre_unit(curated: Path, *, keep_labels: bool) -> str:
    """Unidad `topografia_grabada` SINTÉTICA, derivada de la fixture `280075-w1`."""
    document = json.loads((FIXTURE_UNIT / "unidad.json").read_text(encoding="utf-8"))
    document.update(
        {
            "unit_id": AGUIRRE_UNIT,
            "document_id": "aguirre1775-p07",
            "document_kind": "topografia_grabada",
            "municipality_code": "28013",
            "document_date": "1775-01-01",
            "document_date_precision": "year",
            "scale_denominator": 4100,
            "provenance_source": PAGED_DOCUMENTS["topografia_grabada"].provenance_source.format(
                page=7
            ),
        }
    )
    document["image"]["kind"] = "pagina_pdf"
    document["image"]["url"] = PAGED_DOCUMENTS["topografia_grabada"].catalog_url
    target = curated / AGUIRRE_UNIT
    shutil.copytree(FIXTURE_UNIT, target)
    (target / "unidad.json").write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    if not keep_labels:
        trails = json.loads((target / "trazados.geojson").read_text(encoding="utf-8"))
        for feature in trails["features"]:
            feature["properties"].pop("label", None)
        (target / "trazados.geojson").write_text(
            json.dumps(trails, ensure_ascii=False), encoding="utf-8"
        )
    return AGUIRRE_UNIT


class _PagedImages:
    """Doble de `WorkingImagePort`: la página de PDF ya extraída (#537), en JPEG."""

    def __init__(self) -> None:
        self.calls = 0

    def fetch(self, spec: UnitSpec) -> WorkingImage:
        self.calls += 1
        kind = spec.document_kind
        assert kind == "plano_real_sitio" or kind == "topografia_grabada"
        return WorkingImage(
            kind=spec.image_kind,
            sha256=spec.image_sha256,
            width_px=spec.image_width_px,
            height_px=spec.image_height_px,
            format="image/jpeg",
            provenance=Provenance(
                source=spec.provenance_source,
                url=spec.image_url,
                retrieved_at=date(2026, 12, 1),
                license=PAGED_DOCUMENTS[kind].license,
                # ADR 0110 §7: las dos fuentes son redistribuibles; el registro lo exige.
                redistribution=Redistribution.PUBLIC,
            ),
        )


class _Repository:
    def __init__(self) -> None:
        self.synced: list[tuple[str, ...]] = []

    def sync_unit(self, unit: GeoreferenceUnit, approved: Sequence[HistoricTrail]) -> SyncOutcome:
        self.synced.append(tuple(t.identifier for t in approved))
        return SyncOutcome(tuple(t.identifier for t in approved), (), (), ())

    def get_unit(self, unit_id: str) -> GeoreferenceUnit:
        raise AssertionError

    def list_unit_trail_ids(self, unit_id: str) -> tuple[str, ...]:
        raise AssertionError


def _run_historico(argv: list[str]) -> int:
    args = main._build_parser().parse_args(["historico", *argv])
    code: int = args.func(args)
    return code


def _fields(stdout: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in stdout.splitlines():
        key, _, value = line.partition(": ")
        fields.setdefault(key, value)
    return fields


def _paged_unit(spec: UnitSpec) -> GeoreferenceUnit:
    curated = CuratedHistoricFiles(PLANIMETRIAS / "historico")
    points = curated.read_control_points("280075-w1")
    return GeoreferenceUnit(
        spec=spec,
        image=_PagedImages().fetch(spec),
        control_points=points,
        fit=fit_affine(points.points),
    )


def _digitized_approved(control_points_sha256: str) -> DigitizedTrail:
    return DigitizedTrail(
        trail_id="T001",
        pixels=((100.0, 100.0), (180.0, 160.0)),
        kind="camino",
        label=None,
        status="approved",
        reviewed_by="murcialito",
        reviewed_at=_NOW,
        control_points_sha256=control_points_sha256,
    )


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_invariantes_y_mensajes_sin_el_valor() -> None:
    """CA1. Dado un `HistoricDocument` de tipo `plano_real_sitio` o `topografia_grabada`,
    cuando se construye con sus invariantes (identificador de documento y página, fecha 1810 o
    1775, escala o «sin escala»), entonces se acepta; y con un dato incoherente falla con un
    mensaje que no repite el valor."""
    loup = loup_spec()
    assert (loup.document_id, loup.document_date.year, loup.scale_denominator) == (
        "loup1810-p03",
        1810,
        None,
    )
    aguirre = aguirre_spec()
    assert (aguirre.document_id, aguirre.document_date.year, aguirre.scale_denominator) == (
        "aguirre1775-p07",
        1775,
        4100,
    )
    # Última página de cada PDF.
    assert loup_spec(
        unit_id="loup1810-p11-h2",
        document_id="loup1810-p11",
        provenance_source=PAGED_DOCUMENTS["plano_real_sitio"].provenance_source.format(page=11),
    ).unit_id == ("loup1810-p11-h2")

    incoherent: list[tuple[UnitSpec | None, dict[str, Any], str]] = [
        (None, {"document_date": date(1812, 5, 4)}, "1812"),
        (None, {"scale_denominator": 9876}, "9876"),
        (None, {"unit_id": "loup1810-p12-h1", "document_id": "loup1810-p12"}, "loup1810-p12"),
        (None, {"image_url": "https://example.invalid/zzz"}, "example.invalid"),
        (None, {"provenance_source": "Plano cualquiera xyz"}, "xyz"),
    ]
    for _, overrides, value in incoherent:
        for builder in (loup_spec, aguirre_spec):
            with pytest.raises(ValueError) as error:
                builder(**overrides)
            assert value not in str(error.value)
            assert re.match(
                r"(document_id|document_date|scale_denominator|image_url|"
                r"provenance_source|unit_id) de ",
                str(error.value),
            )


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_prefijo_sin_choques_y_cita_con_la_atribucion_literal() -> None:
    """CA2. Dado cada tipo nuevo, cuando se forma su `unit_id` y su cita de procedencia,
    entonces el prefijo no choca con planimetría, `mtn50` ni minuta, y la cita lleva la
    atribución literal («Obra derivada de Biblioteca del Instituto Geográfico Nacional CC-BY
    4.0 ign.es» para Loup; Public Domain Mark y Biblioteca Regional de Madrid para Aguirre)."""
    sheet_re = re.compile(r"c?[0-9]{4,6}-[wh][0-9]+")
    for kind in PAGED_KINDS:
        unit_id = f"{PAGED_DOCUMENTS[kind].slug}-p03-h1"  # type: ignore[index]
        assert re.fullmatch(UNIT_ID_PATTERN, unit_id)
        assert not sheet_re.fullmatch(unit_id)  # nunca casa el patrón de los tipos de hoja
        assert not re.match(r"c?[0-9]", unit_id)
        assert UNIT_ID_PREFIX[kind] == ""
    for sheet_id in ("280075-w1", "0606-w1", "c0606-w1"):
        assert not re.match(r"(loup1810|aguirre1775)", sheet_id)
    # Los dos slugs no se pisan entre sí.
    assert not PAGED_DOCUMENTS["plano_real_sitio"].slug.startswith(
        PAGED_DOCUMENTS["topografia_grabada"].slug
    )

    assert PLANO_REAL_SITIO_ATTRIBUTION == (
        "Obra derivada de Biblioteca del Instituto Geográfico Nacional CC-BY 4.0 ign.es"
    )
    assert "Public Domain Mark" in TOPOGRAFIA_GRABADA_ATTRIBUTION
    assert "Biblioteca Regional de Madrid" in TOPOGRAFIA_GRABADA_ATTRIBUTION
    assert SOURCE_POLICY[LOUP].attribution == PLANO_REAL_SITIO_ATTRIBUTION
    assert SOURCE_POLICY[AGUIRRE].attribution == TOPOGRAFIA_GRABADA_ATTRIBUTION
    assert _LAYER_ATTRIBUTIONS["plano_real_sitio"] == PLANO_REAL_SITIO_ATTRIBUTION
    assert _LAYER_ATTRIBUTIONS["topografia_grabada"] == TOPOGRAFIA_GRABADA_ATTRIBUTION
    notice = NOTICE.read_text(encoding="utf-8")
    assert PLANO_REAL_SITIO_ATTRIBUTION in notice
    assert TOPOGRAFIA_GRABADA_ATTRIBUTION in notice

    loup_trail = to_historic_trail(
        _paged_unit(loup_spec(image_width_px=500, image_height_px=500)),
        _digitized_approved("c" * 64),
    )
    assert derived_work_attribution(loup_trail) == (
        "Obra derivada de Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, "
        "signatura G-10-1, página 3 1810 CC-BY 4.0 ign.es"
    )
    aguirre_trail = to_historic_trail(
        _paged_unit(aguirre_spec(image_width_px=500, image_height_px=500)),
        _digitized_approved("c" * 64),
    )
    attribution = derived_work_attribution(aguirre_trail)
    assert "Biblioteca Regional de Madrid" in attribution
    assert attribution.endswith("1775 Public Domain Mark 1.0")


# --- CA3 ----------------------------------------------------------------------------------


def _applied(conn: psycopg.Connection) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT version FROM schema_migrations")
        versions = {str(row[0]) for row in cur.fetchall()}
    conn.commit()
    return versions


def _snapshot(conn: psycopg.Connection) -> dict[str, list[tuple[Any, ...]]]:
    tables = {}
    with conn.cursor() as cur:
        for table, key in (("historic_georeference", "unit_id"), ("historic_trail", "identifier")):
            cur.execute(f"SELECT * FROM {table} ORDER BY {key}")  # noqa: S608 -- nombres fijos
            tables[table] = [tuple(row) for row in cur.fetchall()]
    conn.commit()
    return tables


def _delete_paged(conn: psycopg.Connection) -> None:
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM historic_trail "
            "WHERE document_kind IN ('plano_real_sitio', 'topografia_grabada')"
        )
        cur.execute(
            "DELETE FROM historic_georeference "
            "WHERE document_kind IN ('plano_real_sitio', 'topografia_grabada')"
        )
    conn.commit()


def _approved_trail(unit: GeoreferenceUnit) -> HistoricTrail:
    return to_historic_trail(unit, _digitized_approved(unit.control_points.sha256))


@pytest.mark.integration
def test_ca3_migracion_0008_up_down_up(db_connection: psycopg.Connection) -> None:
    """CA3. Dada la migración de esquema, cuando se aplica y se revierte (`up`/`down`),
    entonces los tipos nuevos son válidos y el resto sigue igual [integración]."""
    conn = db_connection
    migrate.up(conn)
    assert "0008_historic_document_kind_aranjuez" in _applied(conn)

    georeference = PostgisGeoreferenceRepository(conn)
    historic = PostgisHistoricTrailRepository(conn)
    sheet = _sheet_unit()
    georeference.sync_unit(sheet, [_approved_trail(sheet)])
    before = _snapshot(conn)
    assert len(before["historic_georeference"]) == 1

    loup = _paged_unit(loup_spec(image_width_px=500, image_height_px=500))
    aguirre = _paged_unit(aguirre_spec(image_width_px=500, image_height_px=500))
    try:
        # Con 0008, los tipos nuevos (y la escala nula de Loup) son válidos e ida y vuelta.
        for unit in (loup, aguirre):
            georeference.sync_unit(unit, [_approved_trail(unit)])
        read = georeference.get_unit(loup.spec.unit_id)
        assert read.spec.scale_denominator is None
        assert read.spec.document_kind == "plano_real_sitio"
        assert read.image.kind == "pagina_pdf"
        assert georeference.get_unit(aguirre.spec.unit_id).spec.scale_denominator == 4100

        # Coherencias en la base: tipo ↔ prefijo, imagen ↔ tipo y escala nula solo en Loup.
        for statement in (
            "UPDATE historic_georeference SET document_kind = 'planimetria' "
            "WHERE unit_id = 'loup1810-p03-h1'",
            "UPDATE historic_georeference SET scale_denominator = NULL "
            "WHERE unit_id = 'aguirre1775-p07-h1'",
            "UPDATE historic_georeference SET image_kind = 'pagina_pdf' "
            "WHERE unit_id = '280075-w1'",
            "UPDATE historic_georeference SET unit_id = 'loup1810-p03-w1' "
            "WHERE unit_id = 'loup1810-p03-h1'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), conn.cursor() as cur:
                cur.execute(statement)
            conn.rollback()

        # Con filas de los tipos nuevos, revertir falla y no toca nada.
        with pytest.raises(psycopg.errors.RaiseException, match="plano_real_sitio"):
            migrate.down(conn)
        conn.rollback()
        assert "0008_historic_document_kind_aranjuez" in _applied(conn)

        # Sin ellas, revierte; lo existente no cambia y los tipos nuevos dejan de valer.
        _delete_paged(conn)
        migrate.down(conn)
        assert "0008_historic_document_kind_aranjuez" not in _applied(conn)
        assert _snapshot(conn) == before
        with pytest.raises(psycopg.errors.CheckViolation):
            historic.save_proposal(_proposal(aguirre))
        conn.rollback()

        migrate.up(conn)
        assert _snapshot(conn) == before
        historic.save_proposal(_proposal(aguirre))
        assert historic.get(_proposal(aguirre).identifier).document_kind == "topografia_grabada"
    finally:
        _delete_paged(conn)
        migrate.up(conn)
    assert "0008_historic_document_kind_aranjuez" in _applied(conn)


def _sheet_unit() -> GeoreferenceUnit:
    curated = CuratedHistoricFiles(PLANIMETRIAS / "historico")
    spec = curated.read_unit("280075-w1")
    points = curated.read_control_points("280075-w1")
    image = WorkingImage(
        kind=spec.image_kind,
        sha256=spec.image_sha256,
        width_px=spec.image_width_px,
        height_px=spec.image_height_px,
        format="image/png",
        provenance=Provenance(
            source=spec.provenance_source,
            url=spec.image_url,
            retrieved_at=date(2026, 11, 26),
            license="CC-BY 4.0 © Instituto Geográfico Nacional de España",
            redistribution=Redistribution.PUBLIC,
        ),
    )
    return GeoreferenceUnit(spec, image, points, fit_affine(points.points))


def _proposal(unit: GeoreferenceUnit) -> HistoricTrail:
    approved = _approved_trail(unit)
    return HistoricTrail(
        identifier=f"{approved.identifier}-propuesto",
        municipality_code=approved.municipality_code,
        document_kind=approved.document_kind,
        document_id=approved.document_id,
        document_date=approved.document_date,
        document_date_precision=approved.document_date_precision,
        geometry=approved.geometry,
        georeferencing_error_m=approved.georeferencing_error_m,
        provenance=Provenance(
            source=approved.provenance.source,
            url=approved.provenance.url,
            retrieved_at=approved.provenance.retrieved_at,
            license=approved.provenance.license,
        ),
    )


# --- CA4 ----------------------------------------------------------------------------------


def _registry_section() -> str:
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("## Cartografía histórica del Real Sitio de Aranjuez (historia #536)")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _subsection(section: str, title: str) -> str:
    start = section.index(f"### {title}")
    end = section.find("\n### ", start + 1)
    return section[start : end if end != -1 else len(section)]


def _pending_or_value(block: str, label: str, pattern: str) -> None:
    match = re.search(rf"^- {label}: `([^`]+)`", block, flags=re.MULTILINE)
    assert match, f"falta «{label}» en REGISTRY.md"
    value = match.group(1)
    assert value == "pendiente-local" or re.fullmatch(pattern, value), value


def test_ca4_registry_una_entrada_por_documento() -> None:
    """CA4. Dado `REGISTRY.md`, entonces tiene una entrada por documento con URL, licencia
    literal, fecha de descarga, sha256 y la nota «la toponimia de Aguirre incluye nombres de
    propietarios de 1775: no se reproducen». La URL, la licencia y la nota las escribe la
    historia; fecha de descarga y sha256 los aporta el fundador en local (`pendiente-local`,
    marcados como tales hasta entonces)."""
    section = _registry_section()
    loup = _subsection(section, "Planos del Real Sitio de Aranjuez (Santiago Loup, 1810)")
    aguirre = _subsection(section, "Topografía del Real Sitio de Aranjuez (Domingo de Aguirre")
    for block, kind, prefix in (
        (loup, "plano_real_sitio", "6da1336d"),
        (aguirre, "topografia_grabada", "b075ba8a"),
    ):
        document = PAGED_DOCUMENTS[kind]  # type: ignore[index]
        assert f"URL de la ficha: {document.catalog_url}" in block
        assert f"Licencia literal: `{document.license}`" in block
        assert document.layer_attribution in block
        assert "G-10-1" in block or "Mp.VI/31" in block
        _pending_or_value(block, "Fecha de descarga", r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
        _pending_or_value(block, "sha256", rf"{prefix}[0-9a-f]{{56}}")
        assert "solo_uso_interno" in block  # la imagen de la página
    assert "estado **`asumido`**" in loup
    assert "estado **`confirmado`**" in aguirre
    assert "https://creativecommons.org/publicdomain/mark/1.0/" in aguirre
    assert (
        "la toponimia de Aguirre incluye nombres de propietarios de 1775: no se reproducen"
        in aguirre
    )


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_fecha_del_documento_y_sin_aprobacion_de_agente(tmp_path: Path) -> None:
    """CA5. Dado cualquier trazado propuesto sobre estos tipos, entonces su fecha es la del
    documento (1775 o 1810) y nunca lo aprueba un agente."""
    curated = tmp_path / "curated"
    unit_id = _write_aguirre_unit(curated, keep_labels=False)
    repository = _Repository()
    outcome = HistoricUnitUseCase(CuratedHistoricFiles(curated), _PagedImages(), repository).load(
        unit_id
    )
    assert repository.synced == [(f"{unit_id}-T001", f"{unit_id}-T002")]
    assert outcome.proposed == ("T003",)  # el propuesto sigue propuesto: nadie lo aprueba
    for trail in (to_historic_trail(outcome.unit, t) for t in _approved(curated, unit_id)):
        assert trail.document_date == date(1775, 1, 1)
        assert trail.document_date_precision == "year"
        assert trail.reviewer == "fixture-sintetica"  # quien firmó en curated/, no el código
    loup = _paged_unit(loup_spec(image_width_px=500, image_height_px=500))
    assert to_historic_trail(loup, _digitized_approved("c" * 64)).document_date.year == 1810

    # Una unidad con otro año no se construye.
    for builder, year in ((loup_spec, 1775), (aguirre_spec, 1810)):
        with pytest.raises(ValueError, match="document_date"):
            builder(document_date=date(year, 1, 1))

    # Aprobar exige firma humana y la huella de los puntos (reglas de #139).
    for missing in ("reviewed_by", "control_points_sha256"):
        values: dict[str, Any] = {
            "trail_id": "T009",
            "pixels": ((1.0, 1.0), (5.0, 5.0)),
            "kind": "camino",
            "label": None,
            "status": "approved",
            "reviewed_by": "murcialito",
            "reviewed_at": _NOW,
            "control_points_sha256": "c" * 64,
        }
        values[missing] = None
        with pytest.raises(InvalidDigitizationError):
            DigitizedTrail(**values)
    proposal = _proposal(loup)
    assert proposal.status == "proposed" and proposal.reviewer is None
    with pytest.raises(ValueError, match="reviewer"):
        dataclasses.replace(proposal, status="approved")
    assert approve(proposal, "murcialito", _NOW).document_date.year == 1810


def _approved(curated: Path, unit_id: str) -> list[DigitizedTrail]:
    trails = CuratedHistoricFiles(curated).read_trails(unit_id)
    return [t for t in trails if t.status == "approved"]


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_ninguna_tabla_trata_un_tipo_por_omision() -> None:
    """CA6. Dado un tipo de documento nuevo en cualquier punto donde hoy se enumeran los tipos
    (consumidores listados arriba), cuando se recorre exhaustivamente, entonces ninguno lo
    trata por omisión como otro tipo (mypy estricto y un test que falla ante un tipo sin
    tratar)."""
    kinds = set(get_args(HistoricDocumentKind))
    assert len(kinds) == 5
    for table in (
        UNIT_ID_PREFIX,
        HISTORIC_SOURCE_KIND,
        _LAYER_ATTRIBUTIONS,
        THRESHOLD_POLICY,
        _PROVENANCE_SOURCE_PATTERNS,
    ):
        assert set(table) == kinds
    rows = {s.document_kind for s in CONVERGENCE_ROW_SOURCES if isinstance(s, HistoricRowSource)}
    assert rows | set(HISTORIC_KINDS_WITHOUT_ROW) == kinds
    assert not rows & set(HISTORIC_KINDS_WITHOUT_ROW)

    sources = set(get_args(SourceKind))
    assert set(HISTORIC_SOURCE_KIND.values()) <= sources
    for source_table in (SOURCE_PRECISION, SOURCE_LABEL, SOURCE_POLICY, SOURCE_COMPETENCE):
        assert set(source_table) == sources
    # Los modelos de los ficheros derivados admiten exactamente el vocabulario.
    assert set(get_args(SourceKindModel)) == sources
    assert set(get_args(SubjectModel.model_fields["fuente"].annotation)) == sources
    # Toda fuente histórica, en exactamente una partición de la política.
    historic_sources = set(HISTORIC_SOURCE_KIND.values())
    for source in sorted(sources):
        in_vp = source in VP_EXPECTED_HISTORICAL
        in_partial = source in PARTIAL_COVERAGE_HISTORICAL
        assert (in_vp + in_partial) == (1 if source in historic_sources else 0), source
    # Las nuevas, cada una con su valor (no una copia de otro tipo).
    assert SOURCE_LABEL[LOUP] != SOURCE_LABEL[AGUIRRE]
    assert SOURCE_POLICY[LOUP].attribution != SOURCE_POLICY[AGUIRRE].attribution


# --- CA7 ----------------------------------------------------------------------------------


def test_ca7_lote_de_publicacion_sin_cambios() -> None:
    """CA7. Dado el lote de publicación actual (`publicar-discrepancias`, `publicar-candidatos`,
    `paquete-evidencia`), cuando se ejecutan los tests tras el cambio, entonces sus salidas no
    cambian: la tabla de convergencia conserva sus filas (los tipos nuevos están en
    `HISTORIC_KINDS_WITHOUT_ROW`, no en `CONVERGENCE_ROW_SOURCES`), y las fixtures esperadas de
    #456 y del backoffice (`tests/fixtures/historia_456/esperado/`,
    `tests/fixtures/backoffice_ficha/`) no se tocan. El test CA8 de #240 pasa a exigir
    `filas ∪ sin_fila == todos los tipos` con intersección vacía, y que cada tipo sin fila
    lleve su motivo (no se relaja: un tipo que no esté en ninguno de los dos sigue fallando).

    Las salidas byte a byte las comprueban los tests de #456, #316, #170 y #393 sobre esas
    fixtures, que esta historia no toca; aquí se fijan las filas y los rótulos."""
    rows = [s.document_kind for s in CONVERGENCE_ROW_SOURCES if isinstance(s, HistoricRowSource)]
    assert rows == [
        "planimetria",
        "mtn50",
        "minuta_mtn50",
        "plano_real_sitio",  # #544
        "topografia_grabada",  # #545
    ]
    assert not HISTORIC_KINDS_WITHOUT_ROW  # #545: ya todos tienen fila
    assert set(LAYER_ROW_LABEL) == {
        VIA,
        IGN,
        CATASTRO,
        "planimetria_historica",
        "mtn50_historico",
        "minuta_mtn50_historica",
        "plano_real_sitio_historico",  # historia #544
        "topografia_grabada_historica",  # historia #545
    }
    for directory in ("historia_456/esperado", "backoffice_ficha"):
        assert (REPO / "tests" / "fixtures" / directory).is_dir()


# --- CA8 ----------------------------------------------------------------------------------


def test_ca8_rotulo_en_topografia_grabada_rechaza_la_unidad(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado un trazado de una unidad `topografia_grabada` con `label` no nulo, cuando se
    lee la unidad (`historico ajuste|evidencia|cargar` y la cobertura de #313), entonces se
    rechaza el fichero entero nombrando el `trail_id` y la regla, sin repetir el rótulo ni
    cargar nada. Con `label` nulo se acepta. (La toponimia de Aguirre trae nombres de personas
    de 1775.)"""
    rule = "rótulo no admitido en topografia_grabada"
    curated, cache = tmp_path / "con_rotulo", tmp_path / "cache"
    unit_id = _write_aguirre_unit(curated, keep_labels=True)

    # historico ajuste y historico evidencia: ERROR con trail_id y regla, nada más.
    assert (
        _run_historico(
            ["ajuste", unit_id, "--curated", str(curated), "--cache", str(cache), "--sin-red"]
        )
        == 1
    )
    assert (
        _run_historico(
            [
                "evidencia",
                unit_id,
                "--curated",
                str(curated),
                "--cache",
                str(cache),
                "--cache-pnoa",
                str(tmp_path / "pnoa"),
                "--sin-red",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    errors = captured.err.splitlines()
    assert len(errors) == 2
    for line in errors:
        assert line.startswith(f"ERROR {unit_id}: {rule}")
        assert "T001" in line
    assert FIXTURE_LABEL not in captured.err
    assert not (curated / unit_id / "evidencia").exists()
    assert not cache.exists() or not any(cache.iterdir())

    # historico cargar (caso de uso): se rechaza antes de pedir la imagen y sin sincronizar.
    images, repository = _PagedImages(), _Repository()
    with pytest.raises(ForbiddenTrailLabelError) as error:
        HistoricUnitUseCase(CuratedHistoricFiles(curated), images, repository).load(unit_id)
    assert error.value.trail_ids == ("T001",)
    assert FIXTURE_LABEL not in str(error.value)
    assert images.calls == 0 and repository.synced == []

    # Cobertura de la tabla de convergencia (#313): la unidad no es utilizable.
    reader = CuratedHistoricFiles(curated)
    source = CuratedHistoricCoverageSource(
        reader, reader, _PagedImages(), lambda: date(2026, 12, 5)
    )
    with pytest.raises(HistoricCoverageError) as coverage_error:
        source.get_coverage("topografia_grabada")
    assert rule in str(coverage_error.value) and "T001" in str(coverage_error.value)
    assert FIXTURE_LABEL not in str(coverage_error.value)

    # Con label nulo se acepta (assess, load y cobertura).
    clean = tmp_path / "sin_rotulo"
    _write_aguirre_unit(clean, keep_labels=False)
    reader = CuratedHistoricFiles(clean)
    use_case = HistoricUnitUseCase(reader, _PagedImages(), _Repository())
    assert use_case.assess(unit_id).verdict.ok
    assert use_case.load(unit_id).sync.inserted == (f"{unit_id}-T001", f"{unit_id}-T002")
    coverage = CuratedHistoricCoverageSource(
        reader, reader, _PagedImages(), lambda: date(2026, 12, 5)
    ).get_coverage("topografia_grabada")
    assert [u.unit_id for u in coverage.units] == [unit_id]
    assert {t.document_date.year for t in coverage.trails} == {1775}

    # Una planimetría con rótulo sigue igual (la regla es solo de Aguirre).
    assert (
        HistoricUnitUseCase(
            CuratedHistoricFiles(PLANIMETRIAS / "historico"), _SheetImages(), _Repository()
        )
        .load("280075-w1")
        .sync.inserted
    )


class _SheetImages:
    def fetch(self, spec: UnitSpec) -> WorkingImage:
        return _sheet_unit().image


# --- CA9 ----------------------------------------------------------------------------------


def test_ca9_politica_de_comparacion() -> None:
    """CA9. Dada la política de comparación (ADR 0030), entonces: los tipos nuevos son pares
    de ausencia frente a `catastro_vt` e `ign_red_transporte`; **no** hay par
    `(via_pecuaria_oficial, <tipo nuevo>)` (estos documentos no dibujan la red fuera de las
    fincas de la Corona o del núcleo, y una ausencia no significaría nada); son
    redistribuibles; les aplican `parcela_no_camino` y `limite_poligono_catastral`; su
    tolerancia es 45 m. Un test recorre `SourceKind` y comprueba que cada fuente histórica está
    en exactamente uno de `VP_EXPECTED_HISTORICAL` o `PARTIAL_COVERAGE_HISTORICAL`.
    `CRITERION.version` y `CUT_METHOD.version` no suben."""
    for source in PAGED_SOURCES:
        assert (source, CATASTRO) in ABSENCE_PAIRS
        assert (source, IGN) in ABSENCE_PAIRS
        assert (VIA, source) not in ABSENCE_PAIRS
        assert kinds_kept(source, CATASTRO) >= {"AUSENTE_EN_FUENTE", "SOLAPE"}
        assert "AUSENTE_EN_FUENTE" not in kinds_kept(VIA, source)
        assert source in REDISTRIBUTABLE_SOURCES
        assert source in PARCEL_SIGNAL_SOURCES
        assert source in ZONING_SIGNAL_SOURCES
        assert SOURCE_PRECISION[source].positional_tolerance_m == 45.0
        assert source in PARTIAL_COVERAGE_HISTORICAL
    historic = set(HISTORIC_SOURCE_KIND.values())
    for source in get_args(SourceKind):
        count = (source in VP_EXPECTED_HISTORICAL) + (source in PARTIAL_COVERAGE_HISTORICAL)
        assert count == (1 if source in historic else 0), source
    assert set(VP_EXPECTED_HISTORICAL) == {
        "planimetria_historica",
        "mtn50_historico",
        "minuta_mtn50_historica",
    }
    # Los pares de antes siguen; solo se añaden los cuatro nuevos.
    new_pairs = {(s, b) for s in PAGED_SOURCES for b in (CATASTRO, IGN)}
    assert new_pairs <= ABSENCE_PAIRS
    assert len(ABSENCE_PAIRS) == 12 + 4
    assert CRITERION.version == 5  # #703, #846, #1033
    assert CUT_METHOD.version == 2


# --- CA10 ---------------------------------------------------------------------------------


def test_ca10_imagen_de_una_pagina_de_pdf_no_se_descarga(tmp_path: Path) -> None:
    """CA10. Dada una unidad de tipo nuevo, cuando se pide su imagen de trabajo a
    `IgnHistoricImageAdapter` sin entrada en la caché, entonces lanza
    `WorkingImageUnavailableError` con el motivo fijo «imagen de una página de PDF: se extrae en
    local, no se descarga» y no llama a `http_get` (doble que lo cuenta). Una unidad
    `planimetria`, `mtn50` o `minuta_mtn50` con `image_kind = pagina_pdf`, o una de tipo nuevo
    con otro `image_kind`, se rechaza en `UnitSpec`."""
    calls: list[str] = []

    def http_get(url: str, headers: Mapping[str, str]) -> bytes:
        calls.append(url)
        raise AssertionError("no debe llamar a la red")

    for offline in (False, True):
        adapter = IgnHistoricImageAdapter(
            tmp_path / "cache", http_get, lambda: date(2026, 12, 5), offline=offline
        )
        for spec in (loup_spec(), aguirre_spec()):
            with pytest.raises(WorkingImageUnavailableError) as error:
                adapter.fetch(spec)
            assert error.value.detail == (
                "imagen de una página de PDF: se extrae en local, no se descarga"
            )
    assert calls == []

    sheets: dict[str, dict[str, Any]] = {
        "planimetria": {},
        "mtn50": {
            "unit_id": "0606-w1",
            "document_id": "0606",
            "scale_denominator": 50000,
            "provenance_source": "Primera edición MTN50, IGN, hoja 0606",
        },
        "minuta_mtn50": {
            "unit_id": "c0606-w1",
            "document_id": "0606",
            "image_kind": "original_cnig",
            "provenance_source": "Minuta MTN50, IGN, hoja 0606",
        },
    }
    for kind, overrides in sheets.items():
        with pytest.raises(ValueError, match="pagina_pdf"):
            sheet_spec(document_kind=kind, **{**overrides, "image_kind": "pagina_pdf"})
    for builder in (loup_spec, aguirre_spec):
        for other in ("wms_render", "original_cnig"):
            with pytest.raises(ValueError, match="image_kind de"):
                builder(image_kind=other)


# --- CA11 ---------------------------------------------------------------------------------


def test_ca11_umbrales_por_tipo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA11. Dados los umbrales de georreferenciación, cuando se evalúa una unidad, entonces
    los tipos `planimetria`, `mtn50` y `minuta_mtn50` siguen con `thresholds_m(escala)` y las
    mismas líneas de `historico ajuste` (oráculo: 1:25.000 → 15,00 / 35,00 y 1:50.000 → 30,00 /
    70,00, con el rótulo `1:25000`), y los tipos nuevos con el umbral absoluto
    `DRAWN_DOCUMENT_THRESHOLDS` (RMSE LOO ≤ 20 m, residuo máximo ≤ 45 m), también Aguirre
    aunque tenga escala nominal. Caso no trivial: un ajuste con LOO de 18 m es aceptable en
    `plano_real_sitio` y rechazado en `planimetria` 1:25.000 con los mismos puntos."""
    # `historico ajuste` sobre la fixture de planimetría 1:25.000: mismas líneas que antes.
    fixture = PLANIMETRIAS / "historico"
    cache = tmp_path / "cache"
    cache.mkdir()
    body = (PLANIMETRIAS / "planimetria_colmenar_280075_recorte_casco_2mpx.png").read_bytes()
    spec = CuratedHistoricFiles(fixture).read_unit("280075-w1")
    (cache / "280075-w1.png").write_bytes(body)
    (cache / "280075-w1.provenance.json").write_text(
        json.dumps(
            {
                "fuente": spec.provenance_source,
                "url": spec.image_url,
                "fecha_descarga": "2026-11-26",
                "licencia": "CC-BY 4.0 © Instituto Geográfico Nacional de España",
                "sha256": hashlib.sha256(body).hexdigest(),
                "formato": "image/png",
                "ancho_px": 500,
                "alto_px": 500,
                "crs": "EPSG:25830",
            }
        ),
        encoding="utf-8",
    )
    code = _run_historico(
        ["ajuste", "280075-w1", "--curated", str(fixture), "--cache", str(cache), "--sin-red"]
    )
    fields = _fields(capsys.readouterr().out)
    assert code == 0
    assert fields["umbral_rmse_loo_m"] == "15.00"
    assert fields["umbral_residuo_max_m"] == "35.00"
    assert "escala" not in fields
    assert unit_thresholds(sheet_spec(scale_denominator=50000)).loo_m == 30.0
    assert unit_thresholds(sheet_spec(scale_denominator=50000)).max_residual_m == 70.0

    # Mismos puntos con LOO de 18 m: aceptable en Loup (y Aguirre), rechazado en planimetría.
    pts = points_with_loo(18.0)
    fit = fit_affine(pts)
    assert fit.loo_rmse_m == pytest.approx(18.0)
    assert check_acceptable(pts, fit, loup_spec()) == Verdict(ok=True, reasons=())
    assert check_acceptable(pts, fit, aguirre_spec()).ok
    rejected = check_acceptable(pts, fit, sheet_spec())
    assert rejected.reasons == ("rmse_loo 18.00 m > umbral 15.00 m (1:25000)",)
    assert unit_thresholds(aguirre_spec()) == DRAWN_DOCUMENT_THRESHOLDS
    assert (DRAWN_DOCUMENT_THRESHOLDS.loo_m, DRAWN_DOCUMENT_THRESHOLDS.max_residual_m) == (
        20.0,
        45.0,
    )

    # Las líneas de `historico ajuste` de una unidad paginada: umbral absoluto y escala.
    lines = main._format_fit(
        loup_spec(),
        _PagedImages().fetch(loup_spec()),
        ControlPointSet(pts, "c" * 64),
        fit,
        check_acceptable(pts, fit, loup_spec()),
    )
    printed = _fields("\n".join(lines))
    assert printed["escala"] == "indeterminada"
    assert printed["umbral_rmse_loo_m"] == "20.00"
    assert printed["umbral_residuo_max_m"] == "45.00"
    assert printed["veredicto"] == "aceptable"
    aguirre_lines = main._format_fit(
        aguirre_spec(),
        _PagedImages().fetch(aguirre_spec()),
        ControlPointSet(pts, "c" * 64),
        fit,
        check_acceptable(pts, fit, aguirre_spec()),
    )
    assert "escala: indeterminada" not in aguirre_lines
    assert "umbral_rmse_loo_m: 20.00" in aguirre_lines
