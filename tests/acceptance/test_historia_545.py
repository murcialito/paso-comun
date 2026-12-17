"""Historia #545: georreferenciar la topografía de Aguirre (1775) y compararla entre fuentes.
Los docstrings copian el criterio literal.

Todo es SINTÉTICO: la unidad de Aguirre se fabrica en `tmp_path` a partir de la fixture
`280075-w1` (mismos puntos y trazados, sin `label`), reescribiendo `unidad.json` como
`aguirre1775-p06-h1`. No
hay ningún PDF ni ninguna página real; la imagen de trabajo la da un doble (`_AguirreImages`).
La pasada real (CA8) es del fundador.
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
    TOPOGRAFIA_GRABADA_ROW_LABEL,
    TOPOGRAFIA_GRABADA_ROW_LABEL_VALIDATION,
    ConvergenceRow,
    ConvergenceTable,
    HistoricRowSource,
    OrthophotoRowSource,
    build_convergence_table,
)
from parcel_intel.domain.digitization import ForbiddenTrailLabelError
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
from parcel_intel.domain.public_card import TOPOGRAFIA_GRABADA_ATTRIBUTION
from parcel_intel.domain.published_convergence import publish_convergence
from parcel_intel.ports.errors import HistoricCoverageError
from tests.convergence_support import empty_coverages, stretch

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
FIXTURE_UNIT = REPO / "tests" / "fixtures" / "caminos" / "planimetrias" / "historico" / "280075-w1"
UNIT_ID = "aguirre1775-p06-h1"
# Filas de trazado (sin las de ortofoto, que piden el manifiesto de imágenes).
TRAIL_SOURCES = tuple(s for s in CONVERGENCE_ROW_SOURCES if not isinstance(s, OrthophotoRowSource))
LABEL = "Camino de la fixture"  # rótulo de T001 en la fixture


# --- Ayudantes ----------------------------------------------------------------------------


def _write_aguirre_unit(
    curated: Path, *, shift_points_m: float = 0.0, keep_labels: bool = False
) -> str:
    """Unidad `topografia_grabada` SINTÉTICA (página 6). Con `shift_points_m`, desplaza dos
    puntos de control para empeorar el ajuste."""
    document = json.loads((FIXTURE_UNIT / "unidad.json").read_text(encoding="utf-8"))
    paged = PAGED_DOCUMENTS["topografia_grabada"]
    document.update(
        {
            "unit_id": UNIT_ID,
            "document_id": "aguirre1775-p06",
            "document_kind": "topografia_grabada",
            "municipality_code": "28013",
            "document_date": "1775-01-01",
            "document_date_precision": "year",
            "scale_denominator": 4100,
            "provenance_source": paged.provenance_source.format(page=6),
        }
    )
    document["image"]["kind"] = "pagina_pdf"
    document["image"]["url"] = paged.catalog_url
    target = curated / UNIT_ID
    shutil.copytree(FIXTURE_UNIT, target)
    (target / "unidad.json").write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    if not keep_labels:
        trails = json.loads((target / "trazados.geojson").read_text(encoding="utf-8"))
        for feature in trails["features"]:
            feature["properties"].pop("label", None)
        (target / "trazados.geojson").write_text(
            json.dumps(trails, ensure_ascii=False), encoding="utf-8"
        )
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


class _AguirreImages:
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
                license=PAGED_DOCUMENTS["topografia_grabada"].license,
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
    source = CuratedHistoricCoverageSource(
        reader, reader, _AguirreImages(), lambda: date(2026, 12, 6)
    )
    return source.get_coverage("topografia_grabada")


def _table(cov: HistoricCoverage, shape: MultiLineGeometry) -> ConvergenceTable:
    historic: dict[HistoricDocumentKind, HistoricCoverage] = {
        **empty_coverages(),
        "topografia_grabada": cov,
    }
    return build_convergence_table(stretch(shape), TRAIL_SOURCES, {}, historic, None)


def _row(table: ConvergenceTable, key: str) -> ConvergenceRow:
    return next(row for row in table.rows if row.source_key == key)


def _run_historico(argv: list[str]) -> int:
    args = main._build_parser().parse_args(["historico", *argv])
    code: int = args.func(args)
    return code


def _shape_of(trail: HistoricTrail) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(trail.geometry.points,), srid=25830)


# --- CA1 ----------------------------------------------------------------------------------


def test_ca1_ajuste_con_el_umbral_absoluto_de_536(tmp_path: Path) -> None:
    """CA1. Dada una unidad de Aguirre (`aguirre1775-p<NN>-h1`, `topografia_grabada`) con datos
    sintéticos de fixture, cuando se ejecuta `historico ajuste`, entonces calcula ajuste, RMSE,
    LOO y veredicto con el umbral absoluto de #536, sin cambiar umbrales."""
    curated = tmp_path / "curated"
    unit_id = _write_aguirre_unit(curated)
    assessment = HistoricUnitUseCase(CuratedHistoricFiles(curated), _AguirreImages()).assess(
        unit_id
    )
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
    assert printed["umbral_rmse_loo_m"] == "20.00"
    assert printed["umbral_residuo_max_m"] == "45.00"
    assert printed["veredicto"] == "aceptable"


# --- CA2 ----------------------------------------------------------------------------------


def test_ca2_trazado_aprobado_con_1775_y_atribucion_de_trazado(tmp_path: Path) -> None:
    """CA2. Dado un trazado `aprobado` con aprobación vigente de una unidad de Aguirre, cuando
    se carga y se compara entre fuentes, entonces aparece con año 1775 y su atribución de
    trazado literal (signatura Mp.VI/31 y página, ADR 0110 §9), y la tabla de convergencia lo
    trata como fuente histórica con ese año."""
    curated = tmp_path / "curated"
    unit_id = _write_aguirre_unit(curated)
    repository = _Repository()
    outcome = HistoricUnitUseCase(CuratedHistoricFiles(curated), _AguirreImages(), repository).load(
        unit_id
    )
    assert repository.synced == [(f"{unit_id}-T001", f"{unit_id}-T002")]
    assert len(outcome.attributions) == 1
    attribution = outcome.attributions[0]
    assert "Mp.VI/31" in attribution and "página 6" in attribution and "1775" in attribution
    cov = _coverage(curated)
    assert [t.identifier for t in cov.trails] == [f"{unit_id}-T001", f"{unit_id}-T002"]
    for trail in cov.trails:
        assert trail.document_date.year == 1775
        assert derived_work_attribution(trail) == attribution
    row = _row(_table(cov, _shape_of(cov.trails[0])), "topografia_grabada_historica")
    assert row.value == "aparece"
    assert row.years is not None
    assert (row.years.first, row.years.last) == (1775, 1775)


# --- CA3 ----------------------------------------------------------------------------------


def test_ca3_fila_propia_tras_la_de_loup_con_rotulo_validado() -> None:
    """CA3. Dada la tabla de convergencia calculada con una unidad de Aguirre utilizable,
    entonces `topografia_grabada` tiene fila propia con el rótulo «Topografía del Real Sitio de
    Aranjuez (Aguirre, 1775)», aprobado por el fundador el 2026-12-12, colocada justo después
    de la fila de Loup, sin mover las demás; `topografia_grabada` sale de
    `HISTORIC_KINDS_WITHOUT_ROW` (queda vacío) y el rótulo es una constante con marca de
    validación del fundador (`TextValidation`). Sin unidad aceptada la fila sale «Sin
    cobertura»."""
    sources = list(CONVERGENCE_ROW_SOURCES)
    position = sources.index(HistoricRowSource("plano_real_sitio"))
    assert sources[position + 1] == HistoricRowSource("topografia_grabada")
    assert sources[3:position] == [
        HistoricRowSource("planimetria"),
        HistoricRowSource("mtn50"),
        HistoricRowSource("minuta_mtn50"),
    ]
    assert not HISTORIC_KINDS_WITHOUT_ROW
    assert TOPOGRAFIA_GRABADA_ROW_LABEL == "Topografía del Real Sitio de Aranjuez (Aguirre, 1775)"
    assert LAYER_ROW_LABEL["topografia_grabada_historica"] == TOPOGRAFIA_GRABADA_ROW_LABEL
    validation = TOPOGRAFIA_GRABADA_ROW_LABEL_VALIDATION
    assert validation.validated_by_founder == date(2026, 12, 12)
    assert validation.text_hash == hashlib.sha256(TOPOGRAFIA_GRABADA_ROW_LABEL.encode()).hexdigest()
    assert set(get_args(HistoricDocumentKind)) == {
        s.document_kind for s in sources if isinstance(s, HistoricRowSource)
    }

    shape = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    table = build_convergence_table(stretch(shape), TRAIL_SOURCES, {}, empty_coverages(), None)
    keys = [r.source_key for r in table.rows]
    index = keys.index("plano_real_sitio_historico")
    assert keys[index + 1] == "topografia_grabada_historica"
    row = _row(table, "topografia_grabada_historica")
    assert row.label == TOPOGRAFIA_GRABADA_ROW_LABEL
    assert row.value == "sin_cobertura"


def test_ca3_atribucion_de_capa_en_la_fila(tmp_path: Path) -> None:
    """CA3 (atribución de capa con una unidad de Aguirre utilizable)."""
    curated = tmp_path / "curated"
    _write_aguirre_unit(curated)
    cov = _coverage(curated)
    row = _row(_table(cov, _shape_of(cov.trails[0])), "topografia_grabada_historica")
    assert row.label == TOPOGRAFIA_GRABADA_ROW_LABEL
    assert row.attributions == (TOPOGRAFIA_GRABADA_ATTRIBUTION,)
    assert TOPOGRAFIA_GRABADA_ATTRIBUTION == (
        "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez (1775), Biblioteca Regional "
        "de Madrid, Public Domain Mark 1.0"
    )


# --- CA4 ----------------------------------------------------------------------------------


def test_ca4_propuestos_rechazados_y_caducados_no_entran(tmp_path: Path) -> None:
    """CA4. Dado un trazado propuesto o rechazado, o con aprobación caducada, cuando se
    compara, entonces no entra (ADR 0047; ningún agente aprueba)."""
    curated = tmp_path / "curated"
    unit_id = _write_aguirre_unit(curated)
    cov = _coverage(curated)
    ids = {t.identifier for t in cov.trails}
    assert f"{unit_id}-T003" not in ids  # propuesto
    assert f"{unit_id}-T004" not in ids  # rechazado
    assert all(t.status == "approved" for t in cov.trails)

    stale = tmp_path / "stale"
    _write_aguirre_unit(stale)
    path = stale / UNIT_ID / "puntos_control.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("466323.0", "466324.0"))
    with pytest.raises(HistoricCoverageError):
        _coverage(stale)


# --- CA5 ----------------------------------------------------------------------------------


def test_ca5_label_rechaza_la_unidad_entera(tmp_path: Path) -> None:
    """CA5. Dada una unidad de Aguirre cuyo `trazados.geojson` lleva un `label` (posible
    nombre de propietario), cuando se ejecuta `ajuste`, `evidencia` o `cargar`, entonces la
    unidad se rechaza (regla de #536, comprobada aquí con fixture)."""
    rule = "rótulo no admitido en topografia_grabada"
    curated, cache = tmp_path / "curated", tmp_path / "cache"
    unit_id = _write_aguirre_unit(curated, keep_labels=True)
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
    repository = _Repository()
    with pytest.raises(ForbiddenTrailLabelError) as error:
        HistoricUnitUseCase(CuratedHistoricFiles(curated), _AguirreImages(), repository).load(
            unit_id
        )
    assert LABEL not in str(error.value)
    assert repository.synced == []
    with pytest.raises(HistoricCoverageError) as coverage_error:
        _coverage(curated)
    assert rule in str(coverage_error.value)
    assert LABEL not in str(coverage_error.value)


# --- CA6 ----------------------------------------------------------------------------------


def test_ca6_sin_imagenes_ni_nombres_y_nada_en_site(tmp_path: Path) -> None:
    """CA6. Dado lo derivado de Aguirre que llega a la tabla de convergencia, cuando se
    inspecciona, entonces no contiene imágenes ni nombres de propietarios, y la historia no
    añade nada a `site/` (la capa pública de trazados históricos es otra historia)."""
    curated = tmp_path / "curated"
    _write_aguirre_unit(curated, keep_labels=False)
    cov = _coverage(curated)
    published = publish_convergence(_table(cov, _shape_of(cov.trails[0])))
    text = repr(published)
    assert LABEL not in text
    for marker in (".jpg", ".png", "data:image", "pagina_pdf", "aguirre1775-p06"):
        assert marker not in text, marker
    # Los indicios y los tramos a verificar llevan la fila de convergencia (fuente y atribución).
    con_convergencia = (
        REPO / "site" / "datos" / "discrepancias",
        REPO / "site" / "datos" / "candidatos",
    )
    for path in (REPO / "site").rglob("*"):
        if path.is_file() and path.suffix in {".json", ".geojson"}:
            content = path.read_text(encoding="utf-8")
            for marker in ("pagina_pdf", "aguirre1775-p"):
                assert marker not in content, (path, marker)
            if not any(capa in path.parents for capa in con_convergencia):
                assert "topografia_grabada" not in content, path


# --- CA7 ----------------------------------------------------------------------------------


def test_ca7_veredicto_negativo_no_carga_nada(tmp_path: Path) -> None:
    """CA7. Dado un ajuste con veredicto negativo, cuando se intenta cargar, entonces sale con
    1 sin escribir nada (comportamiento de #139)."""
    curated = tmp_path / "curated"
    unit_id = _write_aguirre_unit(curated, shift_points_m=300.0)
    repository = _Repository()
    use_case = HistoricUnitUseCase(CuratedHistoricFiles(curated), _AguirreImages(), repository)
    assert not use_case.assess(unit_id).verdict.ok
    with pytest.raises(GeoreferenceRejectedError) as error:
        use_case.load(unit_id)
    assert repository.synced == []
    assert main._historic_failure(error.value) is not None


# --- CA8 ----------------------------------------------------------------------------------


def test_ca8_pendiente_local_documentado_y_sin_datos_reales() -> None:
    """CA8. [pendiente-local] La pasada real la hace el fundador en su equipo, hoja por hoja
    (`historico imagen-pdf --documento aguirre --pagina N`, puntos y trazados sin `label`,
    `ajuste`, `evidencia`) y anota RMSE, LOO, residuo máximo y veredicto de cada hoja. No
    bloquea el cierre.

    Aquí se comprueba que el comando exacto consta en REGISTRY.md y que, si ya hay unidades
    reales de Aguirre, cada trazado aprobado lo aprobó un CODEOWNER de `curated/` con la huella
    vigente de los puntos: nunca un agente por su cuenta."""
    registry = REGISTRY.read_text(encoding="utf-8")
    for command in (
        "historico imagen-pdf --pdf <ruta.pdf> --pagina 6 --documento aguirre",
        "historico ajuste aguirre1775-p06-h1",
        "historico evidencia aguirre1775-p06-h1",
    ):
        assert command in registry
    owners = {
        word.lstrip("@")
        for line in (REPO / ".github" / "CODEOWNERS").read_text(encoding="utf-8").splitlines()
        if line.startswith("curated/")
        for word in line.split()[1:]
    }
    for unit_dir in (REPO / "curated" / "historico").glob("aguirre1775*"):
        points_sha = hashlib.sha256((unit_dir / "puntos_control.csv").read_bytes()).hexdigest()
        trails = json.loads((unit_dir / "trazados.geojson").read_text(encoding="utf-8"))
        for feature in trails["features"]:
            properties = feature["properties"]
            assert properties.get("label") is None
            if properties["review"] == "aprobado":
                assert properties["reviewed_by"] in owners
                assert properties["control_points_sha256"] == points_sha
