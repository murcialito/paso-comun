"""Decisiones trasladadas del despliegue del backoffice (historia #942, ADR 0164). Sintético."""

import json
from copy import deepcopy

import pytest

from parcel_intel.domain.backoffice_transfers import (
    BACKOFFICE_TRANSFERS_MAX_BYTES,
    BackofficeTransfers,
    InvalidBackofficeTransferError,
    backoffice_transfers_document,
    backoffice_transfers_problem,
    backoffice_transfers_problems,
    carried_candidate_decisions,
    carried_field_checks,
    carried_indicio_decisions,
    index_fingerprints,
)
from parcel_intel.domain.candidate_review import CandidateReviewSet
from parcel_intel.domain.field_check import FieldCheckSet
from parcel_intel.domain.review_transfer import ORIGIN_WITHOUT_REVIEW
from tests.fixtures import backoffice_transfers as t

PRESENT = {TARGET: 1 for TARGET in (t.TARGET, t.SAME_ID, t.SECOND, t.UNCOPIED)}


def _decisions() -> tuple[object, ...]:
    reviews, _ = t.indicio_scenario()
    return carried_indicio_decisions(reviews, PRESENT)


def test_cadena_mismo_id_rechazo_viejo_y_aprobacion_caducada() -> None:
    found = {(d.element_id, d.reviewer): d for d in carried_indicio_decisions(
        t.indicio_scenario()[0], PRESENT
    )}  # fmt: skip
    # A -> B -> C: solo sale el destino presente, con la huella del traslado y la raíz A.
    chain = found[(t.TARGET, "Ana-Rev")]
    assert (chain.fingerprint, chain.origin_id, chain.origin_fingerprint) == (
        t.SHA_NEW, t.ORIGIN_A, t.SHA_OLD,
    )  # fmt: skip
    assert chain.decision == "aprobado"
    assert chain.qualifiers == ("estrechamiento_requiere_deslinde",)
    # Mismo id con huella nueva: origen y destino son el mismo id.
    same = found[(t.SAME_ID, "ana-rev")]
    assert (same.fingerprint, same.origin_id, same.origin_fingerprint) == (
        t.SHA_NEW, t.SAME_ID, t.SHA_OLD,
    )  # fmt: skip
    # Un rechazo viaja aunque su huella sea la vieja (la raíz no la lleva: la del traslado).
    rejected = found[(t.SECOND, "Luis")]
    assert rejected.decision == "rechazado"
    assert rejected.origin_fingerprint == t.SHA_MID
    # La aprobación caducada no viaja y el intermedio de la cadena no sale.
    assert not [k for k in found if k[0] in (t.UNCOPIED, t.ORIGIN_B)]
    assert len(found) == 3


def test_solo_los_destinos_presentes_y_orden_estable() -> None:
    reviews, _ = t.indicio_scenario()
    assert carried_indicio_decisions(reviews, [t.SAME_ID]) == tuple(
        d for d in carried_indicio_decisions(reviews, PRESENT) if d.element_id == t.SAME_ID
    )
    ordered = carried_indicio_decisions(reviews, PRESENT)
    assert [d.element_id for d in ordered] == sorted(d.element_id for d in ordered)
    assert carried_indicio_decisions(reviews, []) == ()


def test_el_instante_va_en_utc_al_segundo() -> None:
    reviews, _ = t.indicio_scenario()
    document = backoffice_transfers_document(
        BackofficeTransfers("indicios", t.INE, carried_indicio_decisions(reviews, PRESENT), ())
    )
    assert {d["decidido_en"] for d in document["decisiones"]} <= {  # type: ignore[attr-defined]
        "2026-12-01T10:00:00Z", "2026-12-01T10:05:00Z", "2026-12-01T10:10:00Z",
    }  # fmt: skip


def test_comprobaciones_de_campo_con_la_cadena() -> None:
    _, checks = t.indicio_scenario()
    found = carried_field_checks(checks, "indicios", PRESENT)
    assert [(c.element_id, c.origin_id, c.origin_fingerprint) for c in found] == [
        (t.TARGET, t.ORIGIN_A, t.SHA_OLD)
    ]
    assert found[0].fingerprint == t.SHA_NEW
    assert carried_field_checks(checks, "candidatos", PRESENT) == ()
    assert carried_field_checks(FieldCheckSet(), "indicios", PRESENT) == ()


def test_candidatos_rechazo_con_calificativo_y_propuestas_sin_viajar() -> None:
    transfers = (
        t.transfer("candidatos", t.CAND_OLD, t.SHA_OLD, t.CAND_MID, t.SHA_MID),
        t.transfer("candidatos", t.CAND_MID, t.SHA_MID, t.CAND_NEW, t.SHA_NEW),
    )
    reviews = CandidateReviewSet(
        reviews=(
            t.candidate_review(
                t.CAND_OLD, "rejected", SHA := t.SHA_OLD, "Luis", 3, ("desplazado_transitable",)
            ),
        ),
        transfers=transfers,
    )
    assert SHA == t.SHA_OLD
    (found,) = carried_candidate_decisions(reviews, [t.CAND_NEW])
    assert (found.element_id, found.fingerprint, found.decision) == (
        t.CAND_NEW, t.SHA_NEW, "rechazado",
    )  # fmt: skip
    assert found.qualifiers == ("desplazado_transitable",)
    assert (found.origin_id, found.origin_fingerprint) == (t.CAND_OLD, t.SHA_OLD)


def test_destino_con_otra_huella_se_escribe_con_la_del_traslado() -> None:
    reviews, _ = t.indicio_scenario()
    index = {
        "indicios": [{"tramo_id": t.TARGET, "tramo_sha256": t.SHA_OTHER, "indicio": t.INDICIO_C}]
    }
    present = index_fingerprints(index, "indicios")
    assert present == {t.TARGET: (t.SHA_OTHER, t.INDICIO_C)}
    (found,) = carried_indicio_decisions(reviews, present)
    assert found.fingerprint == t.SHA_NEW


def test_index_fingerprints_ignora_lo_mal_formado() -> None:
    assert index_fingerprints({}, "candidatos") == {}
    assert index_fingerprints({"candidatos": ["x", {"candidate_id": 1}]}, "candidatos") == {}
    index = {"candidatos": [{"candidate_id": t.CAND_NEW, "candidate_sha256": t.SHA_NEW}]}
    assert index_fingerprints(index, "candidatos") == {t.CAND_NEW: (t.SHA_NEW, None)}


def test_copia_sin_instante_o_estado_raro_es_un_fallo_fijo() -> None:
    transfers = (t.transfer("candidatos", t.CAND_OLD, t.SHA_OLD, t.CAND_NEW, t.SHA_NEW),)
    review = t.candidate_review(t.CAND_OLD, "approved", t.SHA_OLD, "Luis", 1)
    object.__setattr__(review, "reviewed_at", None)  # `__post_init__` no lo admite: a mano
    with pytest.raises(InvalidBackofficeTransferError, match="no es válida") as error:
        carried_candidate_decisions(
            CandidateReviewSet((review,), transfers=transfers), [t.CAND_NEW]
        )
    assert "Luis" not in str(error.value) and t.CAND_NEW not in str(error.value)


def test_el_motivo_es_el_de_transfer_problem() -> None:
    transfers = (
        t.transfer(
            "indicios", t.ORIGIN_A, t.SHA_OLD, t.TARGET, t.SHA_NEW, t.INDICIO_C, t.INDICIO_C
        ),
    )
    assert backoffice_transfers_problem(transfers, {t.TARGET: t.INDICIO_C}, [t.ORIGIN_A]) is None
    assert (
        backoffice_transfers_problem(transfers, {t.TARGET: t.INDICIO_C}, [])
        == ORIGIN_WITHOUT_REVIEW
    )


# --- Barrera -------------------------------------------------------------------------------


def _document() -> dict[str, object]:
    reviews, checks = t.indicio_scenario()
    return backoffice_transfers_document(
        BackofficeTransfers(
            "indicios", t.INE,
            carried_indicio_decisions(reviews, PRESENT),
            carried_field_checks(checks, "indicios", PRESENT),
        )
    )  # fmt: skip


def test_documento_valido_y_reproducible() -> None:
    document = _document()
    assert document["esquema"] == "traslados_backoffice@1"
    assert backoffice_transfers_problems(document) == []
    assert json.dumps(document, sort_keys=True) == json.dumps(_document(), sort_keys=True)
    assert set(document["campo"][0]) == {  # type: ignore[index]
        "id", "sha", "revisora", "resultado", "mes", "registrado_en", "origen",
    }  # fmt: skip


def _mutated(path: list[str | int], value: object) -> dict[str, object]:
    document = deepcopy(_document())
    node: object = document
    for key in path[:-1]:
        node = node[key]  # type: ignore[index]
    node[path[-1]] = value  # type: ignore[index]
    return document


@pytest.mark.parametrize(
    ("path", "value", "where"),
    [
        (["esquema"], "traslados_backoffice@2", "$.esquema"),
        (["municipio"], "2804", "$.municipio"),
        (["coleccion"], "franjas", "$.coleccion"),
        (["decisiones", 0, "id"], "ZZ", "$.decisiones[0].id"),
        (["decisiones", 0, "sha"], "ab", "$.decisiones[0].sha"),
        (["decisiones", 0, "revisora"], "-x", "$.decisiones[0].revisora"),
        (["decisiones", 0, "decision"], "propuesto", "$.decisiones[0].decision"),
        (["decisiones", 0, "decidido_en"], "2026-12-01 10:00", "$.decisiones[0].decidido_en"),
        (["decisiones", 0, "calificativos"], ["raro"], "$.decisiones[0].calificativos[0]"),
        (["decisiones", 0, "origen", "sha"], "x", "$.decisiones[0].origen.sha"),
        (["decisiones", 0, "nota"], "texto", "$.decisiones[0].nota"),
        (["decisiones", 0, "origen", "extra"], 1, "$.decisiones[0].origen.extra"),
        (["campo", 0, "resultado"], "otro", "$.campo[0].resultado"),
        (["campo", 0, "mes"], "2026-13", "$.campo[0].mes"),
        (["campo", 0, "registrado_en"], 5, "$.campo[0].registrado_en"),
        (["extra"], 1, "$.extra"),
    ],
)
def test_la_barrera_nombra_la_ruta_y_nunca_el_valor(
    path: list[str | int], value: object, where: str
) -> None:
    problems = backoffice_transfers_problems(_mutated(path, value))
    assert any(p.startswith(where) for p in problems), problems
    assert not any(str(value) in p for p in problems if isinstance(value, str) and len(value) > 2)


def test_la_barrera_rechaza_arroba_referencia_y_localizador() -> None:
    arroba = backoffice_transfers_problems(_mutated(["decisiones", 0, "revisora"], "a@b"))
    assert any("arroba" in p for p in arroba)
    refcat = backoffice_transfers_problems(
        _mutated(["decisiones", 0, "revisora"], "28043A00100001")
    )
    assert any("referencia catastral" in p for p in refcat)
    locator = _mutated(["decisiones", 0, "decidido_en"], "x?parcela=1")
    assert any("localizador" in p for p in backoffice_transfers_problems(locator))


def test_la_barrera_rechaza_vacio_y_tope_de_bytes() -> None:
    empty = _document() | {"decisiones": [], "campo": []}
    assert any("sin copias" in p for p in backoffice_transfers_problems(empty))
    big = deepcopy(_document())
    big["decisiones"] = big["decisiones"] * 8000  # type: ignore[operator]
    assert any(str(BACKOFFICE_TRANSFERS_MAX_BYTES) in p for p in backoffice_transfers_problems(big))


def test_calificativos_de_candidatos_son_su_lista_cerrada() -> None:
    document = _document() | {"coleccion": "candidatos"}
    document["campo"] = []
    document["decisiones"] = [
        {**deepcopy(_document()["decisiones"][0]),  # type: ignore[index]
         "calificativos": ["estrechamiento_requiere_deslinde"]}
    ]  # fmt: skip
    problems = backoffice_transfers_problems(document)
    assert any("calificativos[0]" in p for p in problems)
