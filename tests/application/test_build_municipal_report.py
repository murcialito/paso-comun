"""Caso de uso del informe por destinatario (historia #570). Dobles en memoria."""

from parcel_intel.application.build_municipal_report import BuildMunicipalReportUseCase
from parcel_intel.ports.errors import RecipientCatalogFileError
from tests import municipal_report_support as s


def _run(
    tables: dict[str, object] | None = None,
    **kwargs: object,
) -> tuple[str, object]:
    via = s.via_candidate()
    found = {via.candidate_id: s.table(via.candidate_id, appears=("via_pecuaria_oficial",))}
    found.update(tables or {})  # type: ignore[arg-type]
    use_case = s.use_case(
        {s.INE: s.candidates_report(via)},
        {s.INE: (s.approval(via),)},
        found,
        **kwargs,  # type: ignore[arg-type]
    )
    outcome = use_case.execute([s.INE]).outcomes[0]
    return outcome.status, outcome


def test_sin_fichero_de_prioridad_el_tramo_lleva_motivo_y_va_al_final() -> None:
    status, outcome = _run()
    assert status == "informes"
    stretch = outcome.reports[0].stretches[0]  # type: ignore[attr-defined]
    assert stretch.priority_score is None
    assert stretch.priority_reason == "sin fichero de prioridad"


def test_catalogo_ilegible_falla_el_municipio_sin_valores() -> None:
    status, outcome = _run(recipients=RecipientCatalogFileError("destinatarios.json", "roto"))
    assert status == "fallo"
    assert "catálogo de destinatarios" in str(outcome.error)  # type: ignore[attr-defined]


def test_tabla_de_convergencia_no_calculable_falla_el_municipio() -> None:
    via = s.via_candidate()
    status, outcome = _run({via.candidate_id: "sin manifiesto de imágenes"})
    assert status == "fallo"
    assert "tabla de convergencia" in str(outcome.error)  # type: ignore[attr-defined]


def test_sin_fichero_de_candidatos_es_sin_tramos_aprobados() -> None:
    result = s.use_case({}, {}, {}).execute([s.INE])
    assert [o.status for o in result.outcomes] == ["sin_tramos_aprobados"]
    assert not result.failed and result.indexes == ()


def test_el_catalogo_se_lee_una_sola_vez_por_lote() -> None:
    via = s.via_candidate()
    recipients = s.Recipients(s.catalog())
    use_case = BuildMunicipalReportUseCase(
        s.Candidates({s.INE: s.candidates_report(via)}),
        s.Reviews({s.INE: (s.approval(via),)}),
        s.Priorities({}),
        recipients,
        s.Convergence(
            {via.candidate_id: s.table(via.candidate_id, appears=("via_pecuaria_oficial",))}
        ),
        s.LegalStatuses({}),
    )
    use_case.execute([s.INE, "28002"])
    assert recipients.calls == 1
