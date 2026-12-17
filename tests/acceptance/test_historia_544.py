"""Historia #544: georreferenciar el plano general de Loup (1810) y compararlo entre fuentes.
Los docstrings copian el criterio literal.

Todo es SINTÉTICO: la unidad de Loup se fabrica en `tmp_path` a partir de la fixture
`280075-w1` (mismos puntos y trazados), reescribiendo `unidad.json` como `loup1810-p03-h1`. No
hay ningún PDF ni ninguna página real; la imagen de trabajo la da un doble (`_LoupImages`).
La pasada real (CA7) es del fundador.
"""

import hashlib
import json
import shutil
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import get_args

import pytest

from parcel_intel.adapters.curated_historic import CuratedHistoricFiles
from parcel_intel.application.historic_coverage import CuratedHistoricCoverageSource
from parcel_intel.application.load_historic_trails import HistoricUnitUseCase
from parcel_intel.cli import main
from parcel_intel.domain.convergence import (
    CONVERGENCE_ROW_SOURCES,
    HISTORIC_KINDS_WITHOUT_ROW,
    LAYER_ROW_LABEL,
    PLANO_REAL_SITIO_ROW_LABEL,
    PLANO_REAL_SITIO_ROW_LABEL_VALIDATION,
    ConvergenceRow,
    ConvergenceTable,
    HistoricRowSource,
    OrthophotoRowSource,
    build_convergence_table,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.georeferencing import (
    DRAWN_DOCUMENT_THRESHOLDS,
    GeoreferenceRejectedError,
    GeoreferenceUnit,
    SyncOutcome,
    UnitSpec,
    WorkingImage,
)
from parcel_intel.domain.historic_coverage import HistoricCoverage
from parcel_intel.domain.historic_trail import (
    PAGED_DOCUMENTS,
    HistoricDocumentKind,
    HistoricTrail,
    derived_work_attribution,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import PLANO_REAL_SITIO_ATTRIBUTION
from parcel_intel.domain.published_convergence import publish_convergence
from parcel_intel.ports.errors import HistoricCoverageError
from tests.convergence_support import empty_coverages, stretch

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURE_UNIT = REPO / "tests" / "fixtures" / "caminos" / "planimetrias" / "historico" / "280075-w1"
UNIT_ID = "loup1810-p03-h1"
# Filas de trazado (sin las de ortofoto, que piden el manifiesto de imágenes).
TRAIL_SOURCES = tuple(s for s in CONVERGENCE_ROW_SOURCES if not isinstance(s, OrthophotoRowSource))
LABEL = "Camino de la fixture"  # rótulo de T001 en la fixture


# --- Ayudantes ----------------------------------------------------------------------------


def _write_loup_unit(curated: Path, *, shift_points_m: float = 0.0) -> str:
    """Unidad `plano_real_sitio` SINTÉTICA (página 3). Con `shift_points_m`, desplaza dos
    puntos de control para empeorar el ajuste."""
    document = json.loads((FIXTURE_UNIT / "unidad.json").read_text(encoding="utf-8"))
    paged = PAGED_DOCUMENTS["plano_real_sitio"]
    document.update(
        {
            "unit_id": UNIT_ID,
            "document_id": "loup1810-p03",
            "document_kind": "plano_real_sitio",
            "municipality_code": "28013",
            "document_date": "1810-01-01",
            "document_date_precision": "year",
            "scale_denominator": None,
            "provenance_source": paged.provenance_source.format(page=3),
        }
    )
    document["image"]["kind"] = "pagina_pdf"
    document["image"]["url"] = paged.catalog_url
    target = curated / UNIT_ID
    shutil.copytree(FIXTURE_UNIT, target)
    (target / "unidad.json").write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    if shift_points_m:
        path = target / "puntos_control.csv"
        rows = path.read_text(encoding="utf-8").splitlines()
        out = [rows[0]]
        for row in rows[1:]:
            cells = row.split(",")
            if cells[0] in ("P03", "P04"):
                cells[3] = str(float(cells[3]) + shift_points_m)
            out.append(",".join(cells))
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return UNIT_ID


class _LoupImages:
    """Doble de `WorkingImagePort`: la página de PDF ya extraída (#537)."""

    def fetch(self, spec: UnitSpec) -> WorkingImage:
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
                license=PAGED_DOCUMENTS["plano_real_sitio"].license,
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


def _coverage(curated: Path) -> HistoricCoverage:
    reader = CuratedHistoricFiles(curated)
    source = CuratedHistoricCoverageSource(reader, reader, _LoupImages(), lambda: date(2026, 12, 6))
    return source.get_coverage("plano_real_sitio")


def _table(cov: HistoricCoverage, shape: MultiLineGeometry) -> ConvergenceTable:
    historic: dict[HistoricDocumentKind, HistoricCoverage] = {
        **empty_coverages(),
        "plano_real_sitio": cov,
    }
    return build_convergence_table(stretch(shape), TRAIL_SOURCES, {}, historic, None)


def _row(table: ConvergenceTable, key: str) -> ConvergenceRow:
    return next(row for row in table.rows if row.source_key == key)


def _shape_of(trail: HistoricTrail) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(trail.geometry.points,), srid=25830)


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_ajuste_con_el_umbral_absoluto_de_536(tmp_path: Path) -> None:
    """CA1. Dada la unidad del plano general de Loup con la estructura de #536 y datos
    sintéticos de fixture, cuando se ejecuta `historico ajuste`, entonces calcula el ajuste,
    RMSE y LOO y el veredicto con el umbral absoluto de #536, sin cambiar sus umbrales."""
    curated = tmp_path / "curated"
    unit_id = _write_loup_unit(curated)
    assessment = HistoricUnitUseCase(CuratedHistoricFiles(curated), _LoupImages()).assess(unit_id)
    assert assessment.verdict.ok
    assert assessment.fit.loo_rmse_m <= DRAWN_DOCUMENT_THRESHOLDS.loo_m
    assert (DRAWN_DOCUMENT_THRESHOLDS.loo_m, DRAWN_DOCUMENT_THRESHOLDS.max_residual_m) == (
        20.0,
        45.0,
    )
    lines = main._format_fit(
        assessment.spec,
        assessment.image,
        assessment.control_points,
        assessment.fit,
        assessment.verdict,
    )
    printed = dict(line.partition(": ")[::2] for line in lines)
    assert printed["escala"] == "indeterminada"
    assert printed["umbral_rmse_loo_m"] == "20.00"
    assert printed["umbral_residuo_max_m"] == "45.00"
    assert printed["veredicto"] == "aceptable"


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_trazado_aprobado_con_1810_y_atribucion_de_trazado(tmp_path: Path) -> None:
    """CA2. Dado un trazado `aprobado` de una unidad de Loup, cuando se carga y se compara
    entre fuentes, entonces aparece con año 1810 y su atribución de trazado literal de #536
    (con signatura y página), y la tabla de convergencia lo trata como fuente histórica con
    ese año."""
    curated = tmp_path / "curated"
    unit_id = _write_loup_unit(curated)
    repository = _Repository()
    outcome = HistoricUnitUseCase(CuratedHistoricFiles(curated), _LoupImages(), repository).load(
        unit_id
    )
    assert repository.synced == [(f"{unit_id}-T001", f"{unit_id}-T002")]
    assert outcome.attributions == (
        "Obra derivada de Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, "
        "signatura G-10-1, página 3 1810 CC-BY 4.0 ign.es",
    )
    cov = _coverage(curated)
    assert [t.identifier for t in cov.trails] == [f"{unit_id}-T001", f"{unit_id}-T002"]
    for trail in cov.trails:
        assert trail.document_date.year == 1810
        assert derived_work_attribution(trail) == outcome.attributions[0]
    row = _row(_table(cov, _shape_of(cov.trails[0])), "plano_real_sitio_historico")
    assert row.value == "aparece"
    assert row.years is not None
    assert (row.years.first, row.years.last) == (1810, 1810)


# --- CA3 ----------------------------------------------------------------------------------


def test_ca3_fila_propia_tras_la_minuta_con_rotulo_validado() -> None:
    """CA3. Dada la tabla de convergencia, cuando se calcula con una unidad de Loup
    utilizable, entonces `plano_real_sitio` tiene fila propia con el rótulo «Plano del Real
    Sitio de Aranjuez (Loup, 1810)» colocada justo después de la fila de la minuta del MTN50,
    sin mover las demás, con la atribución de capa «Obra derivada de Biblioteca del Instituto
    Geográfico Nacional CC-BY 4.0 ign.es»; `plano_real_sitio` sale de
    `HISTORIC_KINDS_WITHOUT_ROW` (#545 vació la lista) y el rótulo es una constante con
    marca de validación del fundador (2026-12-05), como los demás textos públicos."""
    sources = list(CONVERGENCE_ROW_SOURCES)
    position = sources.index(HistoricRowSource("minuta_mtn50"))
    assert sources[position + 1] == HistoricRowSource("plano_real_sitio")
    assert sources[3:position] == [HistoricRowSource("planimetria"), HistoricRowSource("mtn50")]
    assert not HISTORIC_KINDS_WITHOUT_ROW  # #545: Aguirre ya tiene fila
    assert PLANO_REAL_SITIO_ROW_LABEL == "Plano del Real Sitio de Aranjuez (Loup, 1810)"
    assert LAYER_ROW_LABEL["plano_real_sitio_historico"] == PLANO_REAL_SITIO_ROW_LABEL
    validation = PLANO_REAL_SITIO_ROW_LABEL_VALIDATION
    assert validation.validated_by_founder == date(2026, 12, 5)
    assert validation.text_hash == hashlib.sha256(PLANO_REAL_SITIO_ROW_LABEL.encode()).hexdigest()
    assert set(get_args(HistoricDocumentKind)) == {
        s.document_kind for s in sources if isinstance(s, HistoricRowSource)
    } | set(HISTORIC_KINDS_WITHOUT_ROW)

    # Sin unidad aceptada la fila sale «Sin cobertura», justo tras la minuta.
    shape = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    table = build_convergence_table(stretch(shape), TRAIL_SOURCES, {}, empty_coverages(), None)
    keys = [r.source_key for r in table.rows]
    index = keys.index("minuta_mtn50_historica")
    assert keys[index + 1] == "plano_real_sitio_historico"
    row = _row(table, "plano_real_sitio_historico")
    assert row.label == PLANO_REAL_SITIO_ROW_LABEL
    assert row.value == "sin_cobertura"


def test_ca3_atribucion_de_capa_en_la_fila(tmp_path: Path) -> None:
    """CA3 (atribución de capa con una unidad de Loup utilizable)."""
    curated = tmp_path / "curated"
    _write_loup_unit(curated)
    cov = _coverage(curated)
    row = _row(_table(cov, _shape_of(cov.trails[0])), "plano_real_sitio_historico")
    assert row.label == PLANO_REAL_SITIO_ROW_LABEL
    assert row.attributions == (PLANO_REAL_SITIO_ATTRIBUTION,)
    assert PLANO_REAL_SITIO_ATTRIBUTION == (
        "Obra derivada de Biblioteca del Instituto Geográfico Nacional CC-BY 4.0 ign.es"
    )


# --- CA4 ----------------------------------------------------------------------------------


def test_ca4_propuestos_rechazados_y_caducados_no_entran(tmp_path: Path) -> None:
    """CA4. Dado un trazado propuesto o rechazado, o con aprobación caducada, cuando se
    compara, entonces no entra (revisión humana, ADR 0047; ningún agente aprueba)."""
    curated = tmp_path / "curated"
    unit_id = _write_loup_unit(curated)
    cov = _coverage(curated)
    ids = {t.identifier for t in cov.trails}
    assert f"{unit_id}-T003" not in ids  # propuesto
    assert f"{unit_id}-T004" not in ids  # rechazado
    assert all(t.status == "approved" for t in cov.trails)

    # Aprobación caducada: cambian los puntos de control tras aprobar -> falla, no se cuela.
    stale = tmp_path / "stale"
    _write_loup_unit(stale)
    path = stale / UNIT_ID / "puntos_control.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("466323.0", "466324.0"))
    with pytest.raises(HistoricCoverageError):
        _coverage(stale)


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_sin_imagenes_ni_nombres_y_nada_en_site(tmp_path: Path) -> None:
    """CA5. Dado lo derivado de esta unidad que se publica en la tabla de convergencia, cuando
    se inspecciona, entonces no contiene imágenes del plano ni nombres de propietarios, y esta
    historia no añade nada a `site/` (la capa pública de trazados históricos es otra
    historia)."""
    curated = tmp_path / "curated"
    _write_loup_unit(curated)
    cov = _coverage(curated)
    published = publish_convergence(_table(cov, _shape_of(cov.trails[0])))
    text = repr(published)
    assert LABEL not in text
    for marker in (".jpg", ".png", "data:image", "pagina_pdf", "loup1810-p03"):
        assert marker not in text, marker
    # La fila de convergencia del plano (solo fuente y atribución, ADR 0110) puede llegar a los
    # indicios y a los tramos a verificar publicados al republicar un municipio; ninguna otra
    # parte de `site/` la cita, y
    # ninguna parte de `site/` lleva páginas ni recortes del plano.
    con_convergencia = (
        REPO / "site" / "datos" / "discrepancias",
        REPO / "site" / "datos" / "candidatos",
    )
    for path in (REPO / "site").rglob("*"):
        if path.is_file() and path.suffix in {".json", ".geojson"}:
            content = path.read_text(encoding="utf-8")
            for marker in ("pagina_pdf", "loup1810-p03"):
                assert marker not in content, (path, marker)
            if not any(capa in path.parents for capa in con_convergencia):
                assert "plano_real_sitio" not in content, path


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_veredicto_negativo_no_carga_nada(tmp_path: Path) -> None:
    """CA6. Dado un ajuste con veredicto negativo, cuando se intenta cargar, entonces sale con
    1 sin escribir nada (comportamiento de #139)."""
    curated = tmp_path / "curated"
    unit_id = _write_loup_unit(curated, shift_points_m=300.0)
    repository = _Repository()
    use_case = HistoricUnitUseCase(CuratedHistoricFiles(curated), _LoupImages(), repository)
    verdict = use_case.assess(unit_id).verdict
    assert not verdict.ok
    with pytest.raises(GeoreferenceRejectedError) as error:
        use_case.load(unit_id)
    assert repository.synced == []
    # El comando lo traduce a «ERROR …; no se ha escrito nada» y salida 1.
    assert main._historic_failure(error.value) is not None


# --- CA7 ----------------------------------------------------------------------------------


def test_ca7_pendiente_local_documentado_y_sin_datos_reales() -> None:
    """CA7. [pendiente-local] La pasada real la hace el fundador en su equipo: coloca la
    imagen con #537, pone los puntos de control y los trazados en `curated/historico/<unit_id>/`,
    ejecuta `ajuste` y `evidencia` y anota en la issue RMSE, LOO y veredicto. No bloquea el
    cierre de esta historia.

    Aquí se comprueba que el comando exacto consta en REGISTRY.md y que, si ya hay una unidad
    real de Loup (la pasada del 2026-12-09), cada trazado aprobado lo aprobó un CODEOWNER de
    `curated/` con la huella vigente de los puntos: nunca un agente por su cuenta."""
    registry = REGISTRY.read_text(encoding="utf-8")
    for command in (
        "historico imagen-pdf --pdf <ruta.pdf> --pagina 3 --documento loup",
        "historico ajuste loup1810-p03-h1",
        "historico evidencia loup1810-p03-h1",
    ):
        assert command in registry
    owners = {
        word.lstrip("@")
        for line in (REPO / ".github" / "CODEOWNERS").read_text(encoding="utf-8").splitlines()
        if line.startswith("curated/")
        for word in line.split()[1:]
    }
    for unit_dir in (REPO / "curated" / "historico").glob("loup1810*"):
        points_sha = hashlib.sha256((unit_dir / "puntos_control.csv").read_bytes()).hexdigest()
        trails = json.loads((unit_dir / "trazados.geojson").read_text(encoding="utf-8"))
        for feature in trails["features"]:
            properties = feature["properties"]
            if properties["review"] == "aprobado":
                assert properties["reviewed_by"] in owners
                assert properties["control_points_sha256"] == points_sha
