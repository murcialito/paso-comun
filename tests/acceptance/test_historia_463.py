"""Historia #463: API de decisiones del backoffice (registrar, mis decisiones y exportar con doble
revisión; ADR 0078 §4 y §5, ADR 0089).

La API es JavaScript (`infra/revision-worker/src/`). Cada criterio lanza sus casos de Node
(`H463 CA<n>: …`) con `node --test`, sin red, y exige que pase cada nombre escrito (lección de
#208). CA6 y CA7 comparan además el Worker con el dominio de Python: la exportación se convierte en
`CandidateReview` y `reconcile` da el estado esperado; las constantes y las notas de prueba pasan
por las dos implementaciones.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

import pytest

from parcel_intel.domain.candidate_review import (
    CANDIDATE_TIEBREAKERS,
    MAX_NOTE_LENGTH,
    TRANSITION,
    CandidateReview,
    CandidateReviewSet,
    ReviewerRoster,
    candidate_fingerprint,
    note_problem,
    reconcile,
)
from parcel_intel.domain.human_review import GITHUB_USER_RE
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar as revision
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    run_node_script,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 463
ADR = next((ROOT / "docs" / "adr").glob("0089-*.md"))
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"

# Casos de Node escritos hoy por criterio (CA6 es solo de Python).
CASOS = {1: 2, 2: 2, 3: 2, 4: 4, 5: 5, 7: 3, 8: 6, 9: 3, 10: 4, 11: 3}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def test_ca1_una_decision_valida_se_registra_con_alias_y_huella() -> None:
    """CA1. Dada una revisora de `REVISORAS` con rol `revisora`, cuando hace `POST /api/decisiones`
    con `{municipio, candidate_id, candidate_sha256, decision, nota?}` válido y la huella del
    índice desplegado, entonces responde `201 {"decision_id", "decidido_en"}` y en R2 queda un
    objeto `decision@1` nuevo con el alias (nunca el correo, la IP ni el agente de usuario)."""
    _casos(1)


def test_ca2_huella_caducada_409_y_nada_escrito() -> None:
    """CA2. Con una huella que no es la de `/paquetes/<ine>/indice.json` desplegado,
    `409 {"error":"huella_caducada"}` y no se escribe nada en R2."""
    _casos(2)


def test_ca3_sin_rol_de_revisora_no_se_decide() -> None:
    """CA3. Una persona sin rol `revisora` ni `desempate`, o sin entrada en `REVISORAS`, no puede
    decidir: `403` y nada escrito. Sin JWT válido, `403` vacío como en #417."""
    _casos(3)


def test_ca4_revision_ciega_y_cierre_de_la_doble_revision() -> None:
    """CA4. `GET /api/mis-decisiones` devuelve solo las decisiones de quien llama, los `cerrados`
    y, solo al desempatador, las `disputas`; con dos decisiones vigentes de otras dos personas,
    una tercera sin rol de desempate recibe `409 {"error":"revision_completa"}`."""
    _casos(4)


def test_ca5_exportacion_segun_el_regimen() -> None:
    """CA5. `GET /api/exportar` (solo rol `exportar`) devuelve `exportacion@1`: acuerdo de dos →
    las dos; disputa con desempate válido → las tres; el resto no sale y se cuenta en `resumen`.
    Sin `nota`."""
    _casos(5)


def _revisiones(documento: dict[str, Any]) -> tuple[CandidateReview, ...]:
    """`exportacion@1` → `CandidateReview(origin="por_revisora")`, con el texto fijo del ADR 0078 §5
    en las notas obligatorias (la nota real no sale del bucket)."""
    resultado = []
    for d in documento["decisiones"]:
        aprobado = d["decision"] == "aprobado"
        necesita_nota = not aprobado or d["modalidad"] == "desempate"
        nota = (
            f"Motivo en el registro privado del backoffice (decisión {d['decision_id']})."
            if necesita_nota
            else None
        )
        resultado.append(
            CandidateReview(
                d["candidate_id"],
                "approved" if aprobado else "rejected",
                reviewed_by=d["revisora"],
                reviewed_at=datetime.fromisoformat(d["decidido_en"]),
                review_note=nota,
                candidate_sha256=d["candidate_sha256"],
                origin="por_revisora",
            )
        )
    return tuple(resultado)


def _desde_documentos(documentos: list[dict[str, Any]]) -> tuple[CandidateReview, ...]:
    resultado = []
    for d in documentos:
        aprobado = d["decision"] == "aprobado"
        resultado.append(
            CandidateReview(
                d["candidate_id"],
                "approved" if aprobado else "rejected",
                reviewed_by=d["revisora"],
                reviewed_at=datetime.fromisoformat(d["decidido_en"]),
                review_note=None if aprobado else "Se ve.",
                candidate_sha256=d["candidate_sha256"],
                origin="por_revisora",
            )
        )
    return tuple(resultado)


def test_ca6_cada_exportacion_se_convierte_en_revisiones_que_reconcile_acepta() -> None:
    """CA6. Un test de aceptación en Python convierte cada `exportacion@1` de los escenarios
    (acuerdo, rechazo doble, disputa, desempate, transición) en `CandidateReview(origin=
    "por_revisora")` y `reconcile` da el estado esperado (`approved`/`rejected`/`en_disputa`, modo
    `simple`/`doble`/`desempate`), sin `InvalidCandidateReviewError`."""
    candidatos = revision.candidates()
    a, b, t = doble.REVIEWER_A, doble.REVIEWER_B, doble.TIEBREAKER
    argumento = {
        "candidatos": {
            papel: {"id": c.candidate_id, "sha": candidate_fingerprint(c)}
            for papel, c in candidatos.items()
        },
        "alias": {"a": a, "b": b, "t": t},
    }
    escenarios = json.loads(
        run_node_script(WORKER / "test" / "escenarios-exportacion.mjs", json.dumps(argumento))
    )
    doble_roster = ReviewerRoster((a, b))
    informe = revision.report()

    def estado(nombre: str, papel: str, roster: ReviewerRoster) -> tuple[str, str | None]:
        revisiones = _revisiones(escenarios[nombre]["exportacion"])
        conjunto = CandidateReviewSet(revisiones, roster)
        item = next(
            c
            for c in reconcile(informe, conjunto).candidates
            if c.candidate.candidate_id == candidatos[papel].candidate_id
        )
        return item.status, item.mode

    assert estado("acuerdo", "aprobado", doble_roster) == ("approved", "doble")
    assert estado("rechazo_doble", "rechazado", doble_roster) == ("rejected", "doble")
    assert estado("desempate", "caducado", doble_roster) == ("rejected", "desempate")
    assert estado("transicion", "sin_revision", TRANSITION) == ("approved", "simple")

    # La disputa no sale en la exportación (no hay nada que importar); con las dos decisiones
    # guardadas, `reconcile` la deja en disputa, que es lo que el Worker se niega a exportar.
    disputa = escenarios["disputa"]
    assert disputa["exportacion"]["decisiones"] == []
    assert disputa["exportacion"]["resumen"]["no_exportados"]["disputa_sin_desempate"] == 1
    conjunto = CandidateReviewSet(_desde_documentos(disputa["documentos"]), doble_roster)
    en_disputa = next(
        c
        for c in reconcile(informe, conjunto).candidates
        if c.candidate.candidate_id == candidatos["propuesto"].candidate_id
    )
    assert (en_disputa.status, en_disputa.mode) == ("en_disputa", None)

    for nombre, escenario in escenarios.items():
        assert escenario["exportacion"]["esquema"] == "exportacion@1", nombre
        assert "nota" not in json.dumps(escenario["exportacion"]), nombre


NOTAS = [
    "Se ve el trazado en 1956.",
    "ver 28043A00100012 en el plano",
    "ver 1234567AB1234C en el plano",
    "mirar http://x/?parcela=12",
    "mirar http://x/?polígono=3",
    "mirar x?REFCAT=1",
    "indicio de usurpación",
    "USURPACION",
    "El Propietario cerró",
    "titularidad dudosa",
    "dueño",
    "invasión",
    "x" * MAX_NOTE_LENGTH,
    "x" * (MAX_NOTE_LENGTH + 1),
    "",
    "   ",
]


def test_ca7_notas_y_constantes_coinciden_con_las_de_python() -> None:
    """CA7. Una nota con forma de referencia catastral, localizador de parcela, palabra vetada,
    más de 500 caracteres, o vacía en un `rechazado` o en un desempate, da `422
    {"error":"nota_no_valida"}` sin repetir la nota y no se escribe. Las constantes JS se comparan
    por test con las de Python, con cadenas de prueba pasadas por las dos."""
    _casos(7)
    js: Any = node_eval_json(
        """
        import * as d from "./src/decisiones.js";
        const casos = JSON.parse(process.argv[1]);
        process.stdout.write(JSON.stringify({
          max: d.MAX_NOTA,
          referencia: [d.REFERENCIA_RE.source, d.REFERENCIA_RE.flags],
          localizador: [d.LOCALIZADOR_RE.source, d.LOCALIZADOR_RE.flags],
          vetadas: d.PALABRAS_VETADAS,
          alias: d.ALIAS_RE.source,
          desempatadores: d.DESEMPATADORES,
          problemas: casos.map((c) => d.notaProblema(c)),
        }));
        """.replace("process.argv[1]", json.dumps(json.dumps(NOTAS)))
    )
    assert js["max"] == MAX_NOTE_LENGTH
    assert js["referencia"] == [CADASTRAL_REFERENCE_RE.pattern, ""]
    assert js["localizador"][0] == PARCEL_LOCATOR_RE.pattern
    assert "i" in js["localizador"][1]
    assert list(js["vetadas"]) == list(BANNED_WORDS)
    assert js["alias"] == f"^{GITHUB_USER_RE.pattern}$"
    assert {x.lower() for x in js["desempatadores"]} == {x.lower() for x in CANDIDATE_TIEBREAKERS}
    for nota, problema in zip(NOTAS, js["problemas"], strict=True):
        assert (problema is None) == (note_problem(nota) is None), nota[:30]
    assert sum(p is None for p in js["problemas"]) == 2  # la normal y la de 500 caracteres


def test_ca8_peticiones_mal_formadas_con_codigo_fijo() -> None:
    """CA8. Un `POST` sin `Content-Type: application/json`, con `Origin` distinto del de la
    petición, con cuerpo de más de 4096 bytes, JSON no válido o claves fuera de la lista responde
    `415`/`403`/`413`/`400` con código fijo y no escribe. Un `put` que no se completa porque el
    objeto ya existe da `409 {"error":"conflicto"}`."""
    _casos(8)


def test_ca9_cambio_de_opinion_crea_otro_objeto() -> None:
    """CA9. Una segunda decisión de la misma persona crea otro objeto (el primero sigue en R2) y
    cuenta la última por (`decidido_en`, clave). Un «dudoso» posterior a un `aprobado` deja a esa
    persona sin decisión decisiva."""
    _casos(9)


def test_ca10_cabeceras_sin_red_y_con_tope_de_operaciones() -> None:
    """CA10. Toda respuesta de la API lleva las cabeceras comunes de #417, ningún `console.` y
    ninguna llamada a red fuera de `ASSETS` y `DECISIONES`; cada petición hace como mucho 20
    operaciones de R2/ASSETS, con un caso de 300 candidatos y 900 decisiones."""
    _casos(10)
    for nombre in ("api.js", "decisiones.js"):
        texto = (WORKER / "src" / nombre).read_text(encoding="utf-8")
        assert "console." not in texto, nombre
        codigo = re.sub(r"(?m)^\s*//.*$", "", texto)
        assert re.search(r"(?<![.\w])fetch\s*\(", codigo) is None, nombre
        for permitido in re.findall(r"env\.([A-Z_]+)", texto):
            assert permitido in {"ASSETS", "DECISIONES", "REVISION_DOBLE"}, (nombre, permitido)


def test_ca11_configuracion_no_valida_cierra_el_acceso() -> None:
    """CA11. Con `REVISION_DOBLE` distinto de `"0"` y `"1"` (o ausente) la API responde `403`
    vacío, y con `REVISORAS` con dos alias iguales sin distinguir mayúsculas se cierra el
    acceso: la doble revisión no se rebaja en silencio."""
    _casos(11)


def test_el_adr_0089_documenta_la_api() -> None:
    texto = ADR.read_text(encoding="utf-8")
    claves = ("exportacion@1", "mis_decisiones@1", "REVISION_DOBLE", "customMetadata")
    for clave in (*claves, "20 operaciones"):
        assert clave in texto, clave
    assert "#463" in texto


def test_el_runbook_recoge_la_api_y_la_variable() -> None:
    texto = RUNBOOK.read_text(encoding="utf-8")
    assert "REVISION_DOBLE" in texto
    assert "/api/exportar" in texto
