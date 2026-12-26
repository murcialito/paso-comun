"""Unitarios del cierre de tanda (#1080)."""

import copy
from typing import Any

import pytest

from parcel_intel.domain.review_transfer import transfer_problem
from parcel_intel.domain.tanda_closure import (
    InvalidTandaClosureError,
    classify_tanda_decisions,
    closure_transfer_file,
    queue_is_open,
    tanda_closure_steps,
    tanda_queue_informative,
    tanda_queue_open,
)
from tests.tanda_closure_support import (
    closure_steps,
    decision_copies,
    expected,
    field_copies,
    load_fixture,
    root_checks,
    root_reviews,
)


def test_los_pasos_dan_las_copias_del_worker() -> None:
    fx = load_fixture()
    assert decision_copies(fx) == expected(fx, "decisiones")
    assert field_copies(fx) == expected(fx, "campo")


def test_pasos_validos_ante_transfer_problem_y_orden_por_profundidad() -> None:
    fx = load_fixture()
    steps = closure_steps(fx)
    present = {tid: ind for tid, (_, ind) in fx.targets.items()}
    roots = {r.tramo_id for r in root_reviews(fx)} | {c.element_id for c in root_checks(fx)}
    assert transfer_problem(steps, present, roots) is None
    # La cadena de 8 arranca en el origen más profundo con raíz (índice 7).
    chain = fx.pairs[0]["origenes"]
    assert steps[0].origin_id == chain[7]["tramo_id"]
    assert steps[0].target_id == chain[6]["tramo_id"]
    # Los pares sin raíces no escriben pasos.
    sin_raices = {fx.pairs[i]["destino"]["tramo_id"] for i in (3, 7, 8)}
    assert not sin_raices & {s.target_id for s in steps}


def test_orden_estable_por_destino_dentro_de_cada_profundidad() -> None:
    fx = load_fixture()
    steps = closure_steps(fx)
    assert steps == closure_steps(fx)
    assert len({s.target_id for s in steps}) == len(steps)


def test_referencia_desconocida_lanza_error_fijo_sin_valores() -> None:
    fx = load_fixture()
    roots = {r.tramo_id for r in root_reviews(fx)}
    bad = dict(fx.indicios)
    key = next(iter(bad))
    del bad[key]
    with pytest.raises(InvalidTandaClosureError) as e1:
        tanda_closure_steps(fx.document, roots, bad, fx.targets)
    assert key[0] not in str(e1.value) and key[1] not in str(e1.value)
    # Misma id, otra huella.
    other = {(i, "0" * 64 if (i, s) == key else s): v for (i, s), v in fx.indicios.items()}
    with pytest.raises(InvalidTandaClosureError):
        tanda_closure_steps(fx.document, roots, other, fx.targets)
    # Destino con otra huella o ausente.
    moved = {k: ("0" * 64, v[1]) for k, v in fx.targets.items()}
    with pytest.raises(InvalidTandaClosureError):
        tanda_closure_steps(fx.document, roots, fx.indicios, moved)
    with pytest.raises(InvalidTandaClosureError):
        tanda_closure_steps(fx.document, roots, fx.indicios, {})


def test_documento_mal_formado() -> None:
    with pytest.raises(InvalidTandaClosureError):
        tanda_closure_steps({}, set(), {}, {})
    with pytest.raises(InvalidTandaClosureError):
        tanda_closure_steps({"pares": [{"origenes": 3}]}, set(), {}, {})


def test_sin_raices_no_hay_pasos() -> None:
    fx = load_fixture()
    assert tanda_closure_steps(fx.document, set(), fx.indicios, fx.targets) == ()


def test_fichero_de_traslado() -> None:
    fx = load_fixture()
    steps = closure_steps(fx)
    file = closure_transfer_file("28043", "2027-02-01", fx.document, steps)
    assert (file.collection, file.municipality_code, file.date) == (
        "indicios",
        "28043",
        "2027-02-01",
    )
    assert file.origin_criterion == "discrepancia_trazados@4"
    assert file.target_criterion == "discrepancia_trazados@5"
    assert file.threshold == 0.5
    assert file.commit is None and file.previous_candidates is None
    assert file.no_transfers == () and file.transfers == steps
    with pytest.raises(InvalidTandaClosureError):
        closure_transfer_file("28043", "2027-02-01", {}, steps)


def _summary(**counts: int) -> dict[str, Any]:
    base = {
        "dudoso": 0,
        "una_sola_decision": 0,
        "disputa_sin_desempate": 0,
        "huella_caducada": 0,
        "fuera_del_indice": 0,
        "inconsistente": 0,
    }
    return {"no_exportados": {**base, **counts}}


def test_cola_cerrada_y_abierta() -> None:
    assert tanda_queue_open(_summary()) == (
        ("dudoso", 0),
        ("una_sola_decision", 0),
        ("disputa_sin_desempate", 0),
        ("inconsistente", 0),
    )
    assert not queue_is_open(tanda_queue_open(_summary(fuera_del_indice=5, huella_caducada=2)))
    for reason in ("dudoso", "una_sola_decision", "disputa_sin_desempate", "inconsistente"):
        counts = tanda_queue_open(_summary(**{reason: 1}))
        assert queue_is_open(counts) and dict(counts)[reason] == 1
    assert tanda_queue_informative(_summary(fuera_del_indice=5, huella_caducada=2)) == (
        ("fuera_del_indice", 5),
        ("huella_caducada", 2),
    )


def test_cola_regimen_como_parametro_y_resumen_invalido() -> None:
    summary = _summary(una_sola_decision=3)
    assert not queue_is_open(tanda_queue_open(summary, blocking=("dudoso",)))
    assert queue_is_open(tanda_queue_open(summary, blocking=("una_sola_decision",)))
    with pytest.raises(InvalidTandaClosureError):
        tanda_queue_open(summary, blocking=("otro",))
    for bad in ({}, {"no_exportados": 1}, _summary(dudoso=-1), {"no_exportados": {"dudoso": "1"}}):
        with pytest.raises(InvalidTandaClosureError):
            tanda_queue_open(bad)
    broken = copy.deepcopy(summary)
    broken["no_exportados"]["dudoso"] = True
    with pytest.raises(InvalidTandaClosureError):
        tanda_queue_open(broken)


def test_clasificacion_directas_raices_y_otras() -> None:
    fx = load_fixture()
    ref = lambda d: (d["id"], d["sha"], d["decision"] == "rechazado")  # noqa: E731
    decisions = [d for d in fx.data["decisiones"] if d["decision"] != "dudoso"]
    first = classify_tanda_decisions(decisions, fx.document, fx.targets, ref)
    assert first == classify_tanda_decisions(list(decisions), fx.document, fx.targets, ref)
    assert [d["persona"] for d in first.direct] == ["pc-2"]  # la directa sobre el id de P6
    # Las aprobaciones caducadas no son raíz; los rechazos de origen lo son con cualquier huella.
    stale = [d for d in decisions if d["decision"] == "aprobado" and d["sha"] == "f1" * 32]
    assert stale and all(s in first.other for s in stale)
    roots_keys = {f"{d['id']}|{d['persona']}|{d['decidido_en']}" for d in first.roots}
    assert fx.root_keys - {k for k in fx.root_keys if k.startswith("campo|")} <= roots_keys
    assert len(first.direct) + len(first.roots) + len(first.other) == len(decisions)
    rejected_stale = {"id": decisions[0]["id"], "sha": "0" * 64, "decision": "rechazado"}
    assert rejected_stale["id"] in {o["tramo_id"] for p in fx.pairs for o in p["origenes"]}
    assert classify_tanda_decisions([rejected_stale], fx.document, fx.targets, ref).roots == (
        rejected_stale,
    )
    ajena = {"id": "9" * 16, "sha": "0" * 64, "decision": "rechazado"}
    assert classify_tanda_decisions([ajena], fx.document, fx.targets, ref).other == (ajena,)
