"""Caso de uso del listado de revisiones de candidatos (historia #168). Dobles en memoria."""

from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from parcel_intel.application.list_candidate_reviews import ListCandidateReviewsUseCase
from parcel_intel.domain.barrier_signal import BarrierReading
from parcel_intel.domain.candidate_inventory import InventoryCode
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewSet,
    ManifestImageState,
    candidate_fingerprint,
)
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.network_priority import MunicipalNetworkPriorityReport
from parcel_intel.ports.errors import (
    CandidateInventoryFileError,
    CandidateReviewFileError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    NetworkPriorityFileError,
)
from tests import priority_queue_support as ps
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
CANDIDATES = generar.candidates()
APPROVED = CANDIDATES["aprobado"]
WHEN = datetime(2026, 11, 28, tzinfo=UTC)


class Candidates:
    def __init__(self, reports: Mapping[str, MunicipalCutCandidateReport | Exception]) -> None:
        self._reports = reports
        self.calls: list[str] = []

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        self.calls.append(municipality_code)
        found = self._reports.get(municipality_code)
        if isinstance(found, Exception):
            raise found
        return found


class Reviews:
    def __init__(self, reviews: Mapping[str, tuple[CandidateReview, ...] | Exception]) -> None:
        self._reviews = reviews

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        found = self._reviews.get(municipality_code, ())
        if isinstance(found, Exception):
            raise found
        return CandidateReviewSet(found)


class Images:
    def __init__(self, manifests: Mapping[str, Mapping[str, ManifestImageState] | Exception]):
        self._manifests = manifests

    def availability(self, municipality_code: str) -> Mapping[str, ManifestImageState] | None:
        found = self._manifests.get(municipality_code)
        if isinstance(found, Exception):
            raise found
        return found


def _approval() -> CandidateReview:
    return CandidateReview(
        APPROVED.candidate_id,
        "approved",
        reviewed_by="r",
        reviewed_at=WHEN,
        candidate_sha256=candidate_fingerprint(APPROVED),
    )


def _use_case(
    reports: Mapping[str, MunicipalCutCandidateReport | Exception],
    reviews: Mapping[str, tuple[CandidateReview, ...] | Exception] | None = None,
    manifests: Mapping[str, Mapping[str, ManifestImageState] | Exception] | None = None,
) -> ListCandidateReviewsUseCase:
    return ListCandidateReviewsUseCase(
        Candidates(reports), Reviews(reviews or {}), Images(manifests or {})
    )


def test_listado_vigente_con_imagenes_y_sin_manifiesto() -> None:
    manifest: dict[str, ManifestImageState] = {APPROVED.candidate_id: "con_imagenes"}
    use_case = _use_case(
        {INE: generar.report(), "28013": generar.report()},
        {INE: (_approval(),)},
        {INE: manifest},
    )
    listed, without = use_case.execute([INE, "28013"])
    assert listed.outcome == "listado" and not listed.failed and listed.has_manifest
    assert listed.state is not None and listed.state.approved() == (APPROVED,)
    assert listed.images[APPROVED.candidate_id] == "con_imagenes"
    assert listed.images[CANDIDATES["propuesto"].candidate_id] == "no_en_manifiesto"
    assert not without.has_manifest
    assert set(without.images.values()) == {"sin_manifiesto"}


def test_caducadas_y_huerfanas_hacen_fallar_el_listado() -> None:
    orphan = CandidateReview("0" * 16, "proposed")
    (listing,) = _use_case({INE: generar.report()}, {INE: (orphan,)}).execute([INE])
    assert listing.outcome == "listado" and listing.failed


def test_en_disputa_no_hace_fallar_el_listado() -> None:
    """Historia #237: una disputa no caduca, así que el listado no falla por ella."""
    rejection = CandidateReview(
        APPROVED.candidate_id,
        "rejected",
        reviewed_by="otra",
        reviewed_at=WHEN,
        review_note="Se ve.",
        origin="por_revisora",
    )
    (listing,) = _use_case({INE: generar.report()}, {INE: (_approval(), rejection)}).execute([INE])
    assert listing.outcome == "listado" and not listing.failed
    assert listing.state is not None
    assert listing.state.disputed_ids() == (APPROVED.candidate_id,)
    assert listing.state.approved() == ()


def test_sin_candidatos_cuenta_revisiones_sin_comprobar() -> None:
    orphan = CandidateReview("0" * 16, "proposed")
    (listing,) = _use_case({}, {INE: (orphan, _approval())}).execute([INE])
    assert listing.outcome == "sin_candidatos"
    assert listing.unchecked_reviews == 2 and not listing.failed


def test_codigo_no_valido_falla_sin_leer_nada() -> None:
    candidates = Candidates({})
    use_case = ListCandidateReviewsUseCase(candidates, Reviews({}), Images({}))
    (listing,) = use_case.execute(["2804X"])
    assert listing.outcome == "fallo" and listing.failed
    assert listing.error is not None and "2804X" not in listing.error
    assert candidates.calls == []


@pytest.mark.parametrize(
    ("reports", "reviews", "manifests"),
    [
        ({}, {INE: CandidateReviewFileError("r.json", "roto")}, {}),
        ({INE: CutCandidateFileError("c.geojson", "roto")}, {}, {}),
        ({INE: generar.report()}, {}, {INE: ComparisonManifestFileError("m.json", "roto")}),
        ({INE: generar.report()}, {INE: (_approval(), _approval())}, {}),
    ],
)
def test_errores_de_port_son_fallo_del_municipio_sin_frenar_el_lote(
    reports: dict[str, MunicipalCutCandidateReport | Exception],
    reviews: dict[str, tuple[CandidateReview, ...] | Exception],
    manifests: dict[str, Mapping[str, ManifestImageState] | Exception],
) -> None:
    reports = {**reports, "28013": generar.report()}
    failed, other = _use_case(reports, reviews, manifests).execute([INE, "28013"])
    assert failed.outcome == "fallo" and failed.failed and failed.error
    assert failed.state is None
    assert other.outcome == "listado"


def test_un_fichero_de_revision_invalido_falla_aunque_no_haya_candidatos() -> None:
    (listing,) = _use_case({}, {INE: CandidateReviewFileError("r.json", "roto")}).execute([INE])
    assert listing.outcome == "fallo"


def test_otros_errores_se_propagan() -> None:
    with pytest.raises(RuntimeError):
        _use_case({INE: RuntimeError("inesperado")}).execute([INE])


class Inventory:
    def __init__(self, codes: Mapping[str, tuple[InventoryCode, ...] | Exception]) -> None:
        self._codes = codes

    def codes(self, municipality_code: str) -> tuple[InventoryCode, ...]:
        found = self._codes.get(municipality_code, ())
        if isinstance(found, Exception):
            raise found
        return found


def _with_inventory(
    codes: Mapping[str, tuple[InventoryCode, ...] | Exception],
    reports: Mapping[str, MunicipalCutCandidateReport | Exception] | None = None,
) -> ListCandidateReviewsUseCase:
    return ListCandidateReviewsUseCase(
        Candidates(generar_reports if reports is None else reports),
        Reviews({INE: (_approval(),)}),
        Images({}),
        Inventory(codes),
    )


generar_reports: Mapping[str, MunicipalCutCandidateReport | Exception] = {INE: generar.report()}


def test_inventario_sin_codigo_se_informa_y_no_falla() -> None:
    (listing,) = _with_inventory({}).execute([INE])
    assert listing.inventory is not None
    assert listing.inventory.without_code == (APPROVED.candidate_id,)
    assert not listing.failed


def test_inventario_asignado() -> None:
    code = InventoryCode(APPROVED.candidate_id, "COL", 1)
    (listing,) = _with_inventory({INE: (code,)}).execute([INE])
    assert listing.inventory is not None and listing.inventory.assigned == (code,)
    assert not listing.failed


def test_codigo_sobre_no_aprobado_o_huerfano_hace_fallar() -> None:
    on_proposed = InventoryCode(CANDIDATES["propuesto"].candidate_id, "COL", 1)
    orphan = InventoryCode("f" * 16, "COL", 2)
    (a,) = _with_inventory({INE: (on_proposed,)}).execute([INE])
    (b,) = _with_inventory({INE: (orphan,)}).execute([INE])
    assert a.failed and a.inventory is not None and a.inventory.on_unapproved == (on_proposed,)
    assert b.failed and b.inventory is not None and b.inventory.orphans == (orphan,)


def test_error_de_inventario_es_fallo_del_municipio() -> None:
    error = CandidateInventoryFileError("x", "motivo")
    (listing,) = _with_inventory({INE: error}).execute([INE])
    assert listing.outcome == "fallo" and listing.failed


def test_sin_candidatos_cuenta_codigos_sin_comprobar() -> None:
    code = InventoryCode("f" * 16, "COL", 1)
    (listing,) = _with_inventory({INE: (code,)}, {}).execute([INE])
    assert listing.outcome == "sin_candidatos" and listing.unchecked_codes == 1


def test_sin_port_de_inventario_no_hay_estado_de_inventario() -> None:
    (listing,) = _use_case({INE: generar.report()}).execute([INE])
    assert listing.inventory is None


# --- Prioridad de red (historia #215) ---------------------------------------------


class Priorities:
    def __init__(self, found: MunicipalNetworkPriorityReport | Exception | None) -> None:
        self._found = found

    def get_report(self, municipality_code: str) -> MunicipalNetworkPriorityReport | None:
        if isinstance(self._found, Exception):
            raise self._found
        return self._found


def _with_priorities(
    found: MunicipalNetworkPriorityReport | Exception | None,
) -> ListCandidateReviewsUseCase:
    return ListCandidateReviewsUseCase(
        Candidates({INE: generar.report()}),
        Reviews({}),
        Images({}),
        priorities=Priorities(found),
    )


def test_prioridad_ordena_por_score_confianza_e_id_y_sin_prioridad_al_final() -> None:
    kinds = {
        CANDIDATES["rechazado"].candidate_id: "alt",
        CANDIDATES["propuesto"].candidate_id: "dead",
        CANDIDATES["sin_revision"].candidate_id: "dead",
        CANDIDATES["aprobado"].candidate_id: "joins",
    }
    (listing,) = _with_priorities(ps.report(INE, kinds)).execute([INE])
    ranked = [c.candidate.candidate_id for c in listing.ranked_candidates]
    assert ranked == [
        CANDIDATES["sin_revision"].candidate_id,  # 3, confianza 0,55
        CANDIDATES["propuesto"].candidate_id,  # 3, confianza 0,45
        CANDIDATES["aprobado"].candidate_id,  # 2
        CANDIDATES["rechazado"].candidate_id,  # 0 sigue siendo calculada
        CANDIDATES["caducado"].candidate_id,  # ausente del informe: al final
    ]
    missing = listing.priorities[CANDIDATES["caducado"].candidate_id]
    assert missing.priority is None and missing.reason == "no consta en el informe de prioridad"
    assert listing.priorities[CANDIDATES["rechazado"].candidate_id].score == 0


def test_sin_fichero_de_prioridad_todos_sin_prioridad() -> None:
    (listing,) = _with_priorities(None).execute([INE])
    assert listing.outcome == "listado"
    assert {p.reason for p in listing.priorities.values()} == {"sin fichero de prioridad"}
    assert all(p.score is None for p in listing.priorities.values())


def test_fichero_roto_de_prioridad_falla_el_municipio() -> None:
    (listing,) = _with_priorities(NetworkPriorityFileError("x.json", "roto")).execute([INE])
    assert listing.outcome == "fallo" and listing.failed
    assert listing.state is None and listing.ranked_candidates == ()


def test_la_prioridad_no_cambia_state() -> None:
    kinds = {c.candidate_id: "dead" for c in CANDIDATES.values()}
    (with_priority,) = _with_priorities(ps.report(INE, kinds)).execute([INE])
    (without,) = _use_case({INE: generar.report()}).execute([INE])
    assert with_priority.state == without.state
    assert without.priorities == {}


class Barriers:
    def __init__(self, report: object) -> None:
        self._report = report

    def get_report(self, municipality_code: str):  # type: ignore[no-untyped-def]
        if isinstance(self._report, Exception):
            raise self._report
        return self._report


def _reading(candidate_id: str, status: str, confidence: float, review: float) -> BarrierReading:
    return BarrierReading(
        candidate_id,
        status,  # type: ignore[arg-type]
        None,
        confidence,
        0.9,
        review,
        0.0,
        (),
    )


def test_senal_inyectada_ordena_por_confianza_de_revision() -> None:
    from parcel_intel.domain.barrier_signal import BARRIER_SIGNAL_METHOD, MunicipalBarrierReport

    low = CANDIDATES["propuesto"]
    readings = tuple(
        _reading(c.candidate_id, "con_barrera", c.confidence, 0.99 if c is low else c.confidence)
        for c in CANDIDATES.values()
    )
    report = MunicipalBarrierReport(INE, BARRIER_SIGNAL_METHOD, readings, ())
    base = _use_case({INE: generar.report()}).execute([INE])[0]
    with_signal = ListCandidateReviewsUseCase(
        Candidates({INE: generar.report()}),
        Reviews({}),
        Images({}),
        barriers=Barriers(report),
    ).execute([INE])[0]
    assert with_signal.ranked_candidates[0].candidate == low
    assert base.ranked_candidates[0].candidate != low
    assert with_signal.state == base.state  # estados y huellas no cambian


def test_senal_sin_fichero_usa_confidence_y_motivo() -> None:
    base = _use_case({INE: generar.report()}).execute([INE])[0]
    no_file = ListCandidateReviewsUseCase(
        Candidates({INE: generar.report()}), Reviews({}), Images({}), barriers=Barriers(None)
    ).execute([INE])[0]
    assert no_file.ranked_candidates == base.ranked_candidates
    assert set(no_file.barrier_reasons.values()) == {"sin fichero de la señal"}
    assert no_file.barrier_review == {}


def test_fichero_de_senal_roto_falla_el_municipio() -> None:
    from parcel_intel.ports.errors import BarrierSignalFileError

    (listing,) = ListCandidateReviewsUseCase(
        Candidates({INE: generar.report()}),
        Reviews({}),
        Images({}),
        barriers=Barriers(BarrierSignalFileError("x.json", "roto")),
    ).execute([INE])
    assert listing.outcome == "fallo" and listing.failed
