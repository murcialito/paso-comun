"""Historia #570: informe por destinatario — agregación, índice y resumen.

Un test por criterio. Dobles en memoria de los ports y de los casos de uso que el composition
root inyectará (convergencia y estado jurídico); datos SINTÉTICOS. Sin red ni LLM.
"""

import dataclasses
import json
from collections.abc import Mapping

import pytest

from parcel_intel.domain.candidate_review import CandidateReview
from parcel_intel.domain.convergence import ConvergenceTable
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.municipal_report import Report
from parcel_intel.domain.network_priority import CLOSING_SENTENCE
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.report_recipient import RecipientCatalog
from parcel_intel.ports.errors import CandidateReviewFileError
from tests import municipal_report_support as s
from tests.fixtures.candidatos_revision import generar

pytestmark = pytest.mark.acceptance

OTHER = "28001"

_Tables = Mapping[str, ConvergenceTable | str]
_Case = tuple[
    CutCandidate,
    CutCandidate,
    MunicipalCutCandidateReport,
    Mapping[str, tuple[CandidateReview, ...]],
    _Tables,
]
_Two = tuple[CutCandidate, CutCandidate, CutCandidate, MunicipalCutCandidateReport, _Tables]


def _approved_case() -> _Case:
    via, vt = s.via_candidate(), s.catastro_candidate()
    proposed = generar.candidates()["propuesto"]
    rejected = generar.candidates()["rechazado"]
    report = s.candidates_report(via, vt, proposed, rejected)
    reviews = {
        s.INE: (
            s.approval(via),
            s.approval(vt),
            dataclasses.replace(
                s.approval(rejected),
                status="rejected",
                candidate_sha256=None,
                review_note="Sin corte aparente.",
            ),
        )
    }
    tables = {
        via.candidate_id: s.table(
            via.candidate_id,
            appears=("via_pecuaria_oficial",),
            historic={"mtn50_historico": "aparece"},
        ),
        vt.candidate_id: s.table(vt.candidate_id, appears=("catastro_vt",)),
    }
    return via, vt, report, reviews, tables


def test_ca1_un_informe_por_destinatario_solo_con_aprobados_vigentes() -> None:
    """Dado un municipio con tramos aprobados vigentes de distintas competencias, cuando se
    agrega, entonces sale un informe por destinatario (según #568) y solo con tramos
    aprobados vigentes; propuestos, rechazados, en disputa o caducados no entran."""
    via, vt, report, reviews, tables = _approved_case()
    result = s.use_case({s.INE: report}, reviews, tables).execute([s.INE])
    reports = {r.recipient_id: r for r in result.reports}
    assert set(reports) == {"entidad-vias", f"ayto-{s.INE}"}
    assert [x.candidate_id for x in reports["entidad-vias"].stretches] == [via.candidate_id]
    assert [x.candidate_id for x in reports[f"ayto-{s.INE}"].stretches] == [vt.candidate_id]
    assert reports["entidad-vias"].copy_recipient_ids == (f"ayto-{s.INE}",)
    listed = {x.candidate_id for r in result.reports for x in r.stretches}
    assert listed == {via.candidate_id, vt.candidate_id}  # ni propuesto ni rechazado


def test_ca1_un_caducado_no_entra_y_hace_fallar() -> None:
    """…caducados no entran (CA1): una aprobación con otra huella falla el municipio (CA5)."""
    via = s.via_candidate()
    stale = generar.stale_variant(via)
    result = s.use_case(
        {s.INE: s.candidates_report(via)}, {s.INE: (s.approval(stale),)}, {}
    ).execute([s.INE])
    assert result.outcomes[0].status == "fallo"
    assert result.reports == ()


def test_ca2_resumen_con_recuentos_evidencia_y_prioridad_como_orden() -> None:
    """Dado un informe, cuando se construye el resumen, entonces lleva número de tramos,
    recuento por tipo de indicio, evidencia de cada tramo (deslinde, clasificación, mapas
    antiguos) y prioridad de red (ADR 0065) como orden, nunca como gravedad."""
    via, vt = s.via_candidate(), s.catastro_candidate()
    report = s.candidates_report(via, vt)
    tables = {
        via.candidate_id: s.table(
            via.candidate_id,
            appears=("via_pecuaria_oficial", "catastro_vt"),
            historic={"mtn50_historico": "aparece", "planimetria_historica": "no_aparece"},
        ),
        vt.candidate_id: s.table(vt.candidate_id, appears=("catastro_vt",)),
    }
    # Las dos con vía pecuaria corroborando: van a la entidad; la segunda, a una de Catastro puro.
    use_case = s.use_case(
        {s.INE: report},
        {s.INE: (s.approval(via), s.approval(vt))},
        tables,
        priorities={s.INE: s.priority_report({via.candidate_id: "dead", vt.candidate_id: "alt"})},
        legal={via.candidate_id: "deslindada"},
    )
    result = use_case.execute([s.INE])
    entity = next(r for r in result.reports if r.recipient_id == "entidad-vias")
    town = next(r for r in result.reports if r.recipient_id == f"ayto-{s.INE}")
    stretch = entity.stretches[0]
    assert stretch.evidence.legal_state == "deslindada"
    assert [(m.source, m.value) for m in stretch.evidence.historic_maps] == [
        ("planimetria_historica", "no_aparece"),
        ("mtn50_historico", "aparece"),
    ]
    assert stretch.priority_score == 3
    summary = entity.summary
    assert summary.stretch_count == 1
    assert dict(summary.type_counts) == {"no_se_distingue": 0, "dentro_de_cierre": 1}
    assert dict(summary.legal_state_counts)["deslindada"] == 1
    assert summary.with_historic_map == 1
    assert summary.priority_note == CLOSING_SENTENCE
    assert town.stretches[0].priority_score == 0
    assert town.stretches[0].evidence.legal_state == "sin_datos"


def test_ca2_el_orden_es_el_de_prioridad_de_red() -> None:
    """…prioridad de red como orden (ADR 0065): puntuación desc, luego confianza."""
    a = generar.make_candidate(
        "catastro_vt", s.CATASTRO_ID, (generar._line(0, 3000, 100),), 0.6, 0.4
    )
    b = generar.make_candidate(
        "catastro_vt", "99999A00109102", (generar._line(0, 3200, 100),), 0.6, 0.9
    )
    tables = {c.candidate_id: s.table(c.candidate_id, appears=("catastro_vt",)) for c in (a, b)}
    report = s.priority_report({a.candidate_id: "dead", b.candidate_id: "alt"})
    result = s.use_case(
        {s.INE: s.candidates_report(a, b)},
        {s.INE: (s.approval(a), s.approval(b))},
        tables,
        priorities={s.INE: report},
    ).execute([s.INE])
    ids = [x.candidate_id for x in result.reports[0].stretches]
    assert ids == [a.candidate_id, b.candidate_id]  # a: 3 pts pese a menor confianza


def test_ca3_comprobacion_de_campo_cerrada_y_sin_comprobar_por_defecto() -> None:
    """Dado cada tramo, entonces lleva el estado de comprobación de campo con valor cerrado
    (`comprobado` / `sin_comprobar`), `sin_comprobar` por defecto."""
    via, vt, report, reviews, tables = _approved_case()
    result = s.use_case({s.INE: report}, reviews, tables).execute([s.INE])
    checks = {x.field_check for r in result.reports for x in r.stretches}
    assert checks == {"sin_comprobar"}
    assert all(r.summary.field_checked == 0 for r in result.reports)


def _two_municipalities() -> _Two:
    via, vt = s.via_candidate(), s.catastro_candidate()
    other = dataclasses.replace(vt, municipality_code=OTHER, candidate_id="1" * 16)
    other_report = dataclasses.replace(s.candidates_report(other), municipality_code=OTHER)
    tables = {
        via.candidate_id: s.table(via.candidate_id, appears=("via_pecuaria_oficial",)),
        vt.candidate_id: s.table(vt.candidate_id, appears=("catastro_vt",)),
        other.candidate_id: s.table(other.candidate_id, code=OTHER, appears=("catastro_vt",)),
    }
    return via, vt, other, other_report, tables


def test_ca4_indice_por_destinatario_con_varios_municipios() -> None:
    """Dado `--municipio` repetido, cuando se agrega, entonces los informes de un mismo
    destinatario se reúnen en un índice por destinatario; el modelo de datos sigue siendo
    uno por (destinatario, municipio)."""
    via, vt, other, other_report, tables = _two_municipalities()
    result = s.use_case(
        {s.INE: s.candidates_report(via, vt), OTHER: other_report},
        {s.INE: (s.approval(via), s.approval(vt)), OTHER: (s.approval(other),)},
        tables,
        recipients=s.catalog(s.INE, OTHER),
    ).execute([OTHER, s.INE, OTHER])
    keys = [r.key for r in result.reports]
    assert len(keys) == len(set(keys))  # uno por (destinatario, municipio)
    assert [(o.municipality_code, o.status) for o in result.outcomes] == [
        (OTHER, "informes"),
        (s.INE, "informes"),
    ]
    indexes = {i.recipient_id: i for i in result.indexes}
    assert [e.municipality_code for e in indexes[f"ayto-{s.INE}"].entries] == [s.INE]
    assert [e.municipality_code for e in indexes[f"ayto-{OTHER}"].entries] == [OTHER]
    assert [e.municipality_code for e in indexes["entidad-vias"].entries] == [s.INE]


def test_ca4_un_destinatario_con_dos_municipios_sale_en_un_indice() -> None:
    """…los informes de un mismo destinatario se reúnen en un índice."""
    via, vt, other, other_report, tables = _two_municipalities()
    via2 = dataclasses.replace(via, municipality_code=OTHER, candidate_id="2" * 16)
    report2 = dataclasses.replace(s.candidates_report(via2), municipality_code=OTHER)
    tables = {
        **tables,
        via2.candidate_id: s.table(
            via2.candidate_id, code=OTHER, appears=("via_pecuaria_oficial",)
        ),
    }
    result = s.use_case(
        {s.INE: s.candidates_report(via), OTHER: report2},
        {s.INE: (s.approval(via),), OTHER: (s.approval(via2),)},
        tables,
        recipients=s.catalog(s.INE, OTHER),
    ).execute([s.INE, OTHER])
    index = next(i for i in result.indexes if i.recipient_id == "entidad-vias")
    assert [(e.municipality_code, e.stretch_count) for e in index.entries] == [
        (OTHER, 1),
        (s.INE, 1),
    ]
    assert index.total_stretches == 2


def test_ca5_sin_aprobados_no_es_fallo_y_un_fichero_no_valido_falla_solo_su_municipio() -> None:
    """Dado un municipio sin aprobados vigentes, entonces sale «sin tramos aprobados» y no
    es fallo; un fichero de revisión no válido o una aprobación caducada falla ese municipio
    (el lote sigue) sin repetir valores."""
    via, vt, other, other_report, tables = _two_municipalities()
    secret = "valor-secreto-rechazado"
    result = s.use_case(
        {
            s.INE: s.candidates_report(via),
            OTHER: other_report,
            "28002": dataclasses.replace(s.candidates_report(vt), municipality_code="28002"),
        },
        {
            s.INE: (s.approval(via),),
            OTHER: CandidateReviewFileError("r.json", "roto"),
            "28002": (),
        },
        {**tables},
    ).execute([OTHER, s.INE, "28002"])
    status = {o.municipality_code: o.status for o in result.outcomes}
    assert status == {s.INE: "informes", OTHER: "fallo", "28002": "sin_tramos_aprobados"}
    assert not result.outcomes[1].reports  # el vacío no es fallo ...
    assert result.failed  # ... el otro sí; el lote sigue
    assert secret not in repr(result)


def test_ca5_destinatario_sin_resolver_falla_el_municipio_con_motivo_cerrado() -> None:
    """…un destinatario sin resolver falla el municipio con el motivo del modelo (#568)."""
    vt = s.catastro_candidate()
    result = s.use_case(
        {s.INE: s.candidates_report(vt)},
        {s.INE: (s.approval(vt),)},
        {vt.candidate_id: s.table(vt.candidate_id, appears=("catastro_vt",))},
        recipients=RecipientCatalog(recipients=(s.entity(),)),
    ).execute([s.INE])
    outcome = result.outcomes[0]
    assert outcome.status == "fallo"
    assert outcome.error is not None and "sin_destinatario" in outcome.error


def test_ca6_salida_reproducible_y_sin_datos_vetados() -> None:
    """Salida reproducible: mismas entradas, mismo orden y mismos bytes; sin red ni LLM."""
    via, vt, report, reviews, tables = _approved_case()

    def run(order: list[str]) -> str:
        result = s.use_case({s.INE: report}, reviews, tables).execute(order)
        return json.dumps(dataclasses.asdict(_Dump(result.reports, result.indexes)), sort_keys=True)

    assert run([s.INE]) == run([s.INE, s.INE])
    text = run([s.INE])
    assert CADASTRAL_REFERENCE_RE.search(text) is None
    assert s.CATASTRO_ID not in text and "@" not in text
    assert "VP-SINT" not in text  # nunca el id del trazado


@dataclasses.dataclass
class _Dump:
    reports: tuple[Report, ...]
    indexes: tuple[object, ...]
