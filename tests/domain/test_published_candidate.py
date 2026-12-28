"""Dominio de la publicación de tramos a verificar (historia #170). Datos sintéticos."""

import dataclasses
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewState,
    StaleCandidateApprovalError,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.comparison_image import ComparisonManifest
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.domain.public_candidate_card import MissingCatastroDateError
from parcel_intel.domain.publication import NotRedistributableError
from parcel_intel.domain.published_candidate import (
    CANDIDATE_PUBLISHABLE_MUNICIPALITIES,
    MEASUREMENT_COVERAGE,
    MEASUREMENT_DATE,
    MEASUREMENT_PRECISION,
    MEASUREMENT_SCOPE,
    MEASUREMENT_SCOPE_ONE,
    NO_CONVERGENCE_TABLE,
    NOT_COMPUTABLE,
    REVIEWED_BY_HAND,
    CandidateConvergenceMissingError,
    CandidateLayerBuild,
    CandidatesNotPublishableError,
    MeasurementNotUsableError,
    MeasurementReport,
    MeasurementSummary,
    build_candidate_layer,
    check_approved_publishable,
    public_candidate_id,
    public_candidate_ids,
    summarize_measurement,
)
from parcel_intel.domain.published_comparison import ComparisonManifestNotUsableError
from parcel_intel.domain.published_convergence import ConvergenceNotPublishableError
from tests.convergence_support import candidate_tables
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")

# El método de los candidatos de la fixture (#168), anterior a #218 (ADR 0062).
FIXTURE_METHOD = generar.FIXTURE_METHOD

REVIEWED_AT = generar.REVIEWED_AT


def _report(**changes: Any) -> MeasurementReport:
    base = MeasurementReport(
        label="validacion-v1",
        frozen=True,
        run_date=date(2026, 11, 27),
        candidate_methods=("candidato_corte@1",),
        total_cases=6,
        out_of_scope_cases=4,
        evaluable_cases=2,
        flagged_cases=1,
        coverage=0.5,
        evaluable_candidates=8,
        hit_candidates=1,
        precision=0.125,
        precision_bound="inferior",
    )
    return dataclasses.replace(base, **changes)


def _approved(candidate: CutCandidate) -> CandidateReview:
    from datetime import datetime

    return CandidateReview(
        candidate_id=candidate.candidate_id,
        status="approved",
        reviewed_by=generar.REVIEWER,
        reviewed_at=datetime.fromisoformat(REVIEWED_AT),
        candidate_sha256=candidate_fingerprint(candidate),
    )


def _layer(
    candidates: list[CutCandidate], approve: list[CutCandidate] | None = None
) -> CandidateLayerBuild:
    report = dataclasses.replace(
        generar.report(), candidates=tuple(sorted(candidates, key=lambda c: c.candidate_id))
    )
    state = reconcile(report, [_approved(c) for c in (approve or candidates)])
    summary = summarize_measurement(_report(), FIXTURE_METHOD)
    manifest = publicar.manifest_for(candidates)
    return _build(state, manifest, "Colmenar de Oreja", summary)


def _build(
    state: CandidateReviewState,
    manifest: ComparisonManifest,
    name: str = "x",
    summary: MeasurementSummary | None = None,
) -> CandidateLayerBuild:
    """`build_candidate_layer` con las tablas de convergencia (#315) de los aprobados,
    calculadas como el caso de uso (sin capas ni cobertura histórica)."""
    tables, failures = candidate_tables(state.approved(), manifest)
    return build_candidate_layer(
        state,
        summary or summarize_measurement(_report(), FIXTURE_METHOD),
        name,
        manifest,
        tables,
        failures,
    )


def _manifest() -> ComparisonManifest:
    return publicar.manifest_for(list(generar.candidates().values()))


# --- summarize_measurement -------------------------------------------------------------


def test_resumen_redondea_a_entero_desde_los_recuentos() -> None:
    summary = summarize_measurement(_report(), FIXTURE_METHOD)
    assert summary.coverage_text == "50 %"
    assert summary.precision_text == "13 %"  # 12,5 % redondeado mitad hacia arriba
    assert summary.cases_in_scope == 2
    assert summary.method == "candidato_corte v1"
    assert summary.texts == (
        "Casos de validación señalados: 1 de 2 evaluables (50 %).",
        "Tramos que casan con un caso: 1 de 8 evaluables; precisión como cota inferior: 13 %.",
        "Solo 2 casos en el ámbito, no es una estadística.",
        "Medición del 27/11/2026 con el conjunto validacion-v1 y el método candidato_corte v1.",
    )


def test_resumen_no_calculable_y_un_solo_caso() -> None:
    report = _report(
        total_cases=5,
        evaluable_cases=0,
        flagged_cases=0,
        coverage=None,
        evaluable_candidates=0,
        hit_candidates=0,
        precision=None,
    )
    summary = summarize_measurement(report, FIXTURE_METHOD)
    assert summary.coverage_text == NOT_COMPUTABLE
    assert summary.precision_text == NOT_COMPUTABLE
    assert summary.texts[2] == "Solo 1 caso en el ámbito, no es una estadística."


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"frozen": False}, "no es de un conjunto congelado"),
        ({"label": None}, "etiqueta"),
        ({"label": ""}, "etiqueta"),
        ({"candidate_methods": ()}, "ningún método"),
        ({"candidate_methods": ("candidato_corte@2",)}, "mide candidato_corte@2"),
        (
            {"candidate_methods": ("candidato_corte@1", "candidato_corte@2")},
            "mide candidato_corte@1, candidato_corte@2",
        ),
        ({"precision_bound": "exacta"}, "cota inferior"),
        ({"hit_candidates": -1}, "negativos"),
        ({"flagged_cases": 3}, "más casos"),
        ({"hit_candidates": 9}, "más aciertos"),
        ({"out_of_scope_cases": 7}, "fuera del ámbito"),
        ({"coverage": 0.4}, "cobertura"),
        ({"coverage": None}, "cobertura"),
        ({"precision": 0.2}, "precisión"),
        (
            {"evaluable_cases": 0, "flagged_cases": 0, "coverage": 0.0},
            "cobertura con 0 evaluables",
        ),
    ],
)
def test_resumen_rechaza_informes_no_utilizables(changes: dict[str, object], fragment: str) -> None:
    with pytest.raises(MeasurementNotUsableError) as error:
        summarize_measurement(_report(**changes), FIXTURE_METHOD)
    assert fragment in error.value.reason


def test_resumen_exige_el_metodo_de_los_candidatos() -> None:
    with pytest.raises(MeasurementNotUsableError):
        summarize_measurement(_report(), CriterionRef("candidato_corte", 2))


# --- public_candidate_id ---------------------------------------------------------------


def test_id_publico_no_depende_del_trazado_ni_de_la_confianza() -> None:
    base = generar.candidates()["aprobado"]
    other_trail = dataclasses.replace(
        base, subject=dataclasses.replace(base.subject, trail_id="OTRO"), confidence=0.1
    )
    assert public_candidate_id(other_trail) == public_candidate_id(base)
    assert len(public_candidate_id(base)) == 16
    assert public_candidate_id(base) != base.candidate_id


def test_id_publico_redondea_a_decimetro_y_cambia_con_el_tramo() -> None:
    base = generar.candidates()["aprobado"]

    def moved(dx: float) -> CutCandidate:
        lines = tuple(tuple((x + dx, y) for x, y in line) for line in base.stretch.lines)
        return dataclasses.replace(base, stretch=MultiLineGeometry(lines, 25830))

    assert public_candidate_id(moved(0.04)) == public_candidate_id(base)
    assert public_candidate_id(moved(0.2)) != public_candidate_id(base)
    other_municipality = dataclasses.replace(base, municipality_code="28013")
    assert public_candidate_id(other_municipality) != public_candidate_id(base)


# --- build_candidate_layer -------------------------------------------------------------


def test_capa_con_aprobados_y_recuentos() -> None:
    found = generar.candidates()
    build = _layer(list(found.values()), approve=[found["aprobado"], found["propuesto"]])
    items = build.publication.content.items
    assert [item.public_id for item in items] == [
        public_candidate_id(c)
        for c in sorted([found["aprobado"], found["propuesto"]], key=lambda c: c.candidate_id)
    ]
    assert (build.approved, build.proposed, build.rejected) == (2, 3, 0)
    assert build.publication.content.name == "candidatos/28043"
    assert build.publication.method == "candidato_corte v1"
    assert items[0].stretch.srid == 25830


def test_colision_de_id_publico_lleva_sufijo() -> None:
    base = generar.candidates()["aprobado"]
    twin = generar.make_candidate("via_pecuaria_oficial", "VP-GEMELO", base.stretch.lines, 0.8, 0.5)
    third = generar.make_candidate(
        "via_pecuaria_oficial", "VP-TERCERO", base.stretch.lines, 0.8, 0.5
    )
    build = _layer([base, twin, third])
    ids = [item.public_id for item in build.publication.content.items]
    root = public_candidate_id(base)
    assert ids == [root, f"{root}-2", f"{root}-3"]


def test_sin_aprobados_falla() -> None:
    found = generar.candidates()
    report = generar.report()
    state = reconcile(report, [])
    with pytest.raises(CandidatesNotPublishableError) as error:
        _build(state, _manifest())
    assert error.value.reason == "ningún candidato aprobado"
    assert found  # la fixture tiene candidatos: el fallo es por la revisión


def test_aprobacion_caducada_se_propaga() -> None:
    found = generar.candidates()
    stale = dataclasses.replace(_approved(found["aprobado"]), candidate_sha256="0" * 64)
    state = reconcile(generar.report(), [stale])
    with pytest.raises(StaleCandidateApprovalError) as error:
        _build(state, _manifest())
    assert error.value.stale_ids == (found["aprobado"].candidate_id,)


def test_sujeto_no_redistribuible_falla_el_municipio() -> None:
    rejected = generar.candidates()["rechazado"]  # sujeto catastro_vt
    with pytest.raises(CandidatesNotPublishableError) as error:
        _layer([rejected])
    assert "no redistribuible" in error.value.reason
    assert generar.CATASTRO_TRAIL_ID not in str(error.value)


def test_sujeto_sin_licencia_declarada_falla_el_municipio() -> None:
    base = generar.candidates()["aprobado"]
    provenance = dataclasses.replace(base.subject.source.provenance, license=None)
    source = dataclasses.replace(base.subject.source, provenance=provenance)
    candidate = dataclasses.replace(base, subject=dataclasses.replace(base.subject, source=source))
    with pytest.raises(CandidatesNotPublishableError) as error:
        _layer([candidate])
    assert "sin licencia declarada" in error.value.reason


def test_procedencia_interna_no_pasa_la_puerta() -> None:
    base = generar.candidates()["aprobado"]
    provenance = dataclasses.replace(
        base.subject.source.provenance, redistribution=Redistribution.INTERNAL_ONLY
    )
    source = dataclasses.replace(base.subject.source, provenance=provenance)
    candidate = dataclasses.replace(base, subject=dataclasses.replace(base.subject, source=source))
    with pytest.raises(NotRedistributableError):
        _layer([candidate])


def test_senal_de_catastro_sin_fecha_falla() -> None:
    base = generar.candidates()["aprobado"]
    signal = dataclasses.replace(base.signals[0], provenance=(base.subject.source.provenance,))
    with pytest.raises(MissingCatastroDateError):
        _layer([dataclasses.replace(base, signals=(signal,))])


def test_los_siete_del_piloto_son_publicables() -> None:
    """Desde el 2026-12-10 los siete municipios del piloto están `verificado` (CA6 de #511)."""
    assert {
        "28043": "Colmenar de Oreja",
        "28013": "Aranjuez",
        "28052": "Chinchón",
        "28019": "Belmonte de Tajo",
        "28170": "Villaconejos",
        "28180": "Villarejo de Salvanés",
        "28157": "Valdelaguna",
    }.items() <= dict(CANDIDATE_PUBLISHABLE_MUNICIPALITIES).items()


def test_los_textos_de_la_medicion_son_los_del_adr() -> None:
    """Las frases del resumen son literales del ADR 0048 §3: si cambian en un sitio y no en el
    otro, este test falla."""
    adr = next((Path(__file__).resolve().parents[2] / "docs" / "adr").glob("0048-*.md")).read_text(
        encoding="utf-8"
    )
    for text in (
        MEASUREMENT_COVERAGE,
        MEASUREMENT_PRECISION,
        MEASUREMENT_SCOPE,
        MEASUREMENT_SCOPE_ONE,
        MEASUREMENT_DATE,
        REVIEWED_BY_HAND,
    ):
        assert f"«{text}»" in adr, text


# --- imágenes de comparación (#172) ----------------------------------------------------


def test_cada_aprobado_lleva_sus_imagenes_y_la_capa_sus_notas() -> None:
    found = generar.candidates()
    build = _layer(list(found.values()), approve=[found["aprobado"], found["propuesto"]])
    for item in build.publication.content.items:
        assert len(item.comparison.windows) == 1
        assert len(item.comparison.images()) == 4  # 1975 y 1991 omitidas en la fixture
    assert build.publication.comparison_notes.policy == "imagenes_comparacion v2"


def test_aprobado_sin_imagenes_falla_nombrando_su_id() -> None:
    found = generar.candidates()
    aprobado = found["aprobado"]
    report = dataclasses.replace(generar.report(), candidates=(aprobado,))
    state = reconcile(report, [_approved(aprobado)])
    manifest = publicar.manifest_for([found["propuesto"]])
    with pytest.raises(CandidatesNotPublishableError) as error:
        _build(state, manifest)
    assert error.value.reason == (
        f"el candidato {aprobado.candidate_id}: no está en el manifiesto de imágenes de "
        "comparación; ejecuta imagenes-comparacion"
    )


def test_manifiesto_de_otra_politica_se_propaga() -> None:
    found = generar.candidates()
    state = reconcile(generar.report(), [_approved(found["aprobado"])])
    manifest = dataclasses.replace(_manifest(), policy=CriterionRef("imagenes_comparacion", 1))
    with pytest.raises(ComparisonManifestNotUsableError):
        _build(state, manifest)


def test_licencia_del_trazado_se_comprueba_antes_que_las_imagenes() -> None:
    """Un sujeto no redistribuible falla por eso aunque falten sus imágenes."""
    rejected = generar.candidates()["rechazado"]
    report = dataclasses.replace(generar.report(), candidates=(rejected,))
    state = reconcile(report, [_approved(rejected)])
    empty = dataclasses.replace(_manifest(), stretches=())
    with pytest.raises(CandidatesNotPublishableError) as error:
        _build(state, empty)
    assert "no redistribuible" in error.value.reason


# --- tabla de convergencia (#315) --------------------------------------------------------


def test_cada_aprobado_lleva_su_tabla_sin_id_y_la_capa_sus_notas() -> None:
    found = generar.candidates()
    build = _layer(list(found.values()), approve=[found["aprobado"], found["propuesto"]])
    for item in build.publication.content.items:
        assert item.convergence.method == "convergencia_fuentes v2"
        assert item.convergence.criterion == "discrepancia_trazados v5"
        assert item.convergence.images_note is None
        assert len(item.convergence.rows) == 15  # #221, #544, #545
    notes = build.publication.convergence_notes
    assert notes.appears_min_fraction == 0.5
    assert [key for key, _, _ in notes.sources][:3] == [
        "via_pecuaria_oficial",
        "ign_red_transporte",
        "catastro_vt",
    ]


def test_aprobado_sin_tabla_falla_con_su_motivo_despues_de_lo_de_172() -> None:
    found = generar.candidates()
    aprobado = found["aprobado"]
    report = dataclasses.replace(generar.report(), candidates=(aprobado,))
    state = reconcile(report, [_approved(aprobado)])
    summary = summarize_measurement(_report(), FIXTURE_METHOD)
    with pytest.raises(CandidateConvergenceMissingError) as error:
        build_candidate_layer(
            state, summary, "x", _manifest(), {}, {aprobado.candidate_id: "motivo fijo"}
        )
    assert (error.value.code, error.value.candidate_id, error.value.reason) == (
        "28043",
        aprobado.candidate_id,
        "motivo fijo",
    )
    with pytest.raises(CandidateConvergenceMissingError) as error:
        build_candidate_layer(state, summary, "x", _manifest(), {}, {})
    assert error.value.reason == NO_CONVERGENCE_TABLE
    # Sin imágenes del aprobado, sale el mensaje de #172 aunque tampoco haya tabla.
    with pytest.raises(CandidatesNotPublishableError):
        build_candidate_layer(
            state, summary, "x", publicar.manifest_for([found["propuesto"]]), {}, {}
        )


def test_tablas_con_umbrales_distintos_no_se_publican_juntas() -> None:
    found = generar.candidates()
    approved = [found["aprobado"], found["propuesto"]]
    report = dataclasses.replace(
        generar.report(), candidates=tuple(sorted(approved, key=lambda c: c.candidate_id))
    )
    state = reconcile(report, [_approved(c) for c in approved])
    manifest = _manifest()
    tables, _ = candidate_tables(approved, manifest)
    other, _ = candidate_tables([found["propuesto"]], manifest, appears_min_fraction=0.8)
    tables.update(other)
    with pytest.raises(ConvergenceNotPublishableError):
        build_candidate_layer(
            state, summarize_measurement(_report(), FIXTURE_METHOD), "x", manifest, tables, {}
        )


def test_comprobacion_previa_repite_los_errores_de_170_y_172() -> None:
    found = generar.candidates()
    with pytest.raises(CandidatesNotPublishableError) as error:
        check_approved_publishable(reconcile(generar.report(), []), _manifest())
    assert error.value.reason == "ningún candidato aprobado"
    rejected = found["rechazado"]
    report = dataclasses.replace(generar.report(), candidates=(rejected,))
    with pytest.raises(CandidatesNotPublishableError) as error:
        check_approved_publishable(reconcile(report, [_approved(rejected)]), _manifest())
    assert "no redistribuible" in error.value.reason
    state = reconcile(generar.report(), [_approved(found["aprobado"])])
    check_approved_publishable(state, _manifest())  # sin error


def test_public_candidate_ids_sufijo_de_colision_por_orden() -> None:
    first = generar.candidates()["aprobado"]
    twin = dataclasses.replace(first, candidate_id="f" * 16)
    ids = public_candidate_ids([first, twin])
    base = public_candidate_id(first)
    assert ids == {first.candidate_id: base, twin.candidate_id: f"{base}-2"}


def test_la_transicion_publica_en_simple_y_cuenta_por_modalidad() -> None:
    build = _layer(list(generar.candidates().values()), [generar.candidates()["aprobado"]])
    assert [i.review_mode for i in build.publication.content.items] == ["simple"]
    assert build.count_by_mode() == (1, 0, 0)
    assert (build.pending_second, build.disputed) == (0, 0)


def test_modalidad_de_revision_fuera_del_conjunto_no_se_construye() -> None:
    build = _layer([generar.candidates()["aprobado"]])
    item = build.publication.content.items[0]
    with pytest.raises(ValueError, match="modalidad"):
        dataclasses.replace(item, review_mode="otra")  # type: ignore[arg-type]


# --- recorrido (historia #879, ADR 0155) -----------------------------------------------


def test_publicacion_exige_recorrido_y_notas_juntos_y_alineados() -> None:
    from parcel_intel.domain.published_series import PublishedRecorrido
    from tests.series_support import derive_series

    roles = generar.candidates()
    candidates = [roles["aprobado"], roles["propuesto"]]
    report = dataclasses.replace(
        generar.report(), candidates=tuple(sorted(candidates, key=lambda c: c.candidate_id))
    )
    state = reconcile(report, [_approved(c) for c in candidates])
    summary = summarize_measurement(_report(), FIXTURE_METHOD)
    manifest = publicar.manifest_for(candidates)
    tables, failures = candidate_tables(state.approved(), manifest)
    publication = build_candidate_layer(
        state, summary, "x", manifest, tables, failures, series=derive_series(manifest)
    ).publication
    assert publication.recorrido_notes is not None
    assert all(item.recorrido is not None for item in publication.content.items)
    plain = build_candidate_layer(state, summary, "x", manifest, tables, failures).publication
    assert plain.recorrido_notes is None
    assert all(item.recorrido is None for item in plain.content.items)
    with pytest.raises(ValueError, match="van juntos"):
        dataclasses.replace(publication, recorrido_notes=None)
    short = dataclasses.replace(
        publication.content.items[0], recorrido=PublishedRecorrido(windows=())
    )
    content = dataclasses.replace(publication.content, items=(short,))
    with pytest.raises(ValueError, match="tantas ventanas"):
        dataclasses.replace(publication, content=content)
