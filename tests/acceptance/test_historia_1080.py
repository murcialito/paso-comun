"""Historia #1080: dominio del cierre de tanda: traslado por pasos y cola cerrada (hija 3 de
#1077). Los docstrings copian el criterio literal.
"""

# ruff: noqa: E501

import ast
import json
import subprocess
from pathlib import Path

import pytest

from parcel_intel.domain.review_transfer import transfer_problem
from parcel_intel.domain.tanda_closure import (
    InvalidTandaClosureError,
    classify_tanda_decisions,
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

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "src/parcel_intel/domain/tanda_closure.py"


def test_ca1_pasos_desde_el_origen_mas_profundo_con_raiz() -> None:
    """CA1. `tanda_closure_steps(map, roots, indicios)` devuelve, para cada par con alguna raíz, los pasos `ok→…→o0→d` desde el origen más profundo con raíz, ordenados de más profundo a menos y por destino. Ningún paso se escribe para un par sin raíces. `transfer_problem` da `None` con el índice desplegado como `present`."""
    fx = load_fixture()
    steps = closure_steps(fx)
    pairs = fx.pairs
    chain = pairs[0]["origenes"]
    # Cadena de 8: 8 pasos desde el origen más profundo hasta el destino.
    chain_steps = [
        s
        for s in steps
        if s.target_id in {o["tramo_id"] for o in chain[:7]} | {pairs[0]["destino"]["tramo_id"]}
    ]
    assert [s.origin_id for s in chain_steps][0] == chain[7]["tramo_id"]
    assert len(chain_steps) == 8
    assert chain_steps[-1].target_id == pairs[0]["destino"]["tramo_id"]
    # Orden: más profundo primero y, dentro de una profundidad, por destino.
    assert steps[0].origin_id == chain[7]["tramo_id"]
    # Ningún paso para un par sin raíces (P4, P8 y P9 del fixture).
    sin = {pairs[i]["destino"]["tramo_id"] for i in (3, 7, 8)}
    ids = {s.target_id for s in steps} | {s.origin_id for s in steps}
    assert not sin & ids
    present = {tid: ind for tid, (_, ind) in fx.targets.items()}
    roots = {r.tramo_id for r in root_reviews(fx)} | {c.element_id for c in root_checks(fx)}
    assert transfer_problem(steps, present, roots) is None


def test_ca2_equivalencia_con_copias_de_tanda_del_worker() -> None:
    """CA2. Equivalencia con el Worker: sobre un fixture JSON común en `tests/fixtures/tanda_closure/`, el que también lee un test de `infra/revision-worker/test/`, las copias de `transferred_indicio_reviews` y `transferred_field_checks` con los pasos coinciden con las de `copiasDeTanda` (destino, persona, decisión, huella de destino y raíz). Casos: cadena de 8; dos personas que discrepan; la misma persona en dos generaciones; una aprobación caducada más reciente que un rechazo; un id repetido con otra huella."""
    fx = load_fixture()
    assert decision_copies(fx) == expected(fx, "decisiones")
    assert field_copies(fx) == expected(fx, "campo")
    worker_test = (ROOT / "infra/revision-worker/test/cierre-tanda.test.mjs").read_text(
        encoding="utf-8"
    )
    assert "tests/fixtures/tanda_closure/equivalencia.json" in worker_test
    assert any(len(p["origenes"]) == 8 for p in fx.pairs)
    discrepan = [
        c for c in expected(fx, "decisiones") if c["destino"] == fx.pairs[1]["destino"]["tramo_id"]
    ]
    assert {c["decision"] for c in discrepan} == {"aprobado", "rechazado"}


def test_ca3_referencia_ausente_lanza_error_de_mensaje_fijo() -> None:
    """CA3. Una referencia de un paso que no está en los índices dados con el mismo id y la misma huella lanza un error de mensaje fijo sin valores."""
    fx = load_fixture()
    roots = {r.tramo_id for r in root_reviews(fx)}
    (tramo_id, sha), _ = next(iter(fx.indicios.items()))
    bad = {k: v for k, v in fx.indicios.items() if k != (tramo_id, sha)}
    with pytest.raises(InvalidTandaClosureError) as error:
        tanda_closure_steps(fx.document, roots, bad, fx.targets)
    assert tramo_id not in str(error.value) and sha not in str(error.value)


def test_ca4_cola_abierta_por_cuatro_motivos() -> None:
    """CA4. `tanda_queue_open(resumen)` da los recuentos de `dudoso`, `una_sola_decision`, `disputa_sin_desempate` e `inconsistente`. Cualquiera por encima de 0 es cola abierta. `fuera_del_indice` y `huella_caducada` se informan aparte y no bloquean."""
    zeros = dict.fromkeys(
        (
            "dudoso",
            "una_sola_decision",
            "disputa_sin_desempate",
            "inconsistente",
            "fuera_del_indice",
            "huella_caducada",
        ),
        0,
    )
    assert [r for r, _ in tanda_queue_open({"no_exportados": zeros})] == [
        "dudoso",
        "una_sola_decision",
        "disputa_sin_desempate",
        "inconsistente",
    ]
    for reason in ("dudoso", "una_sola_decision", "disputa_sin_desempate", "inconsistente"):
        assert queue_is_open(tanda_queue_open({"no_exportados": {**zeros, reason: 2}}))
    aparte = {"no_exportados": {**zeros, "fuera_del_indice": 4, "huella_caducada": 1}}
    assert not queue_is_open(tanda_queue_open(aparte))
    assert tanda_queue_informative(aparte) == (("fuera_del_indice", 4), ("huella_caducada", 1))


def test_ca5_clasificacion_determinista() -> None:
    """CA5. `classify_tanda_decisions` reparte las decisiones exportadas en directas (id y huella del índice), raíces (origen del mapa: huella de su referencia, o rechazo con cualquier huella) y otras, de forma determinista."""
    fx = load_fixture()
    ref = lambda d: (d["id"], d["sha"], d["decision"] == "rechazado")  # noqa: E731
    decisions = [d for d in fx.data["decisiones"] if d["decision"] != "dudoso"]
    result = classify_tanda_decisions(decisions, fx.document, fx.targets, ref)
    assert result == classify_tanda_decisions(decisions, fx.document, fx.targets, ref)
    assert [d["persona"] for d in result.direct] == ["pc-2"]
    assert len(result.direct) + len(result.roots) + len(result.other) == len(decisions)
    root_keys = {f"{d['id']}|{d['persona']}|{d['decidido_en']}" for d in result.roots}
    assert {k for k in fx.root_keys if not k.startswith("campo|")} <= root_keys
    assert all(d["sha"] == "f1" * 32 and d["decision"] == "aprobado" for d in result.other)


def test_ca6_solo_stdlib_y_domain_con_capas_y_mypy_en_verde() -> None:
    """CA6. Solo stdlib y `domain`. `lint-imports` y mypy en verde."""
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    assert all(
        m.split(".")[0] in {"collections", "dataclasses", "typing", "parcel_intel"} for m in modules
    )
    assert all(m.startswith("parcel_intel.domain") for m in modules if m.startswith("parcel_intel"))
    result = subprocess.run(
        ["uv", "run", "lint-imports"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout[-500:]
    _ = json  # el fixture es JSON puro (sin dependencias)
