"""Historia #839: calificativos informativos en los tramos a verificar del backoffice (ADR 0156).

Un rechazo de tramo puede llevar de 0 a 3 calificativos informativos (`decision@2`). Quedan en
`curated/candidatos/<ine>/revisiones/`, ordenan la cola y se listan con `revision-candidatos
--calificativo`, pero no se publican ni entran en la resolución ni en ninguna huella. Sin red:
el Worker y el front corren con dobles (`node --test`), y la CLI con `tmp_path`.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
from pathlib import Path
from typing import Any, cast

import pytest

from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.adapters.curated_candidates.review_sink import (
    CuratedReviewerFilesWriter,
    serialize_reviewer_file,
)
from parcel_intel.cli import main
from parcel_intel.domain import candidate_review as candidate_review_module
from parcel_intel.domain import republication
from parcel_intel.domain.backoffice_export import ReviewerFile
from parcel_intel.domain.candidate_review import (
    CANDIDATE_QUALIFIERS,
    CandidateQualifier,
    CandidateReview,
    CandidateReviewSet,
    ReviewerRoster,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.indicio_review import INDICIO_QUALIFIERS, INFORMATIVE_QUALIFIERS
from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar as revision
from tests.infra.nodo_revision import (
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    run_node_script,
    written_case_names,
)
from tests.network_guard import no_network

# ruff: noqa: E501  (las docstrings copian el criterio literal)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"
PUBLICAR = ROOT / "tests" / "fixtures" / "candidatos_publicar"
GOLDEN = ROOT / "tests" / "fixtures" / "backoffice_calificativos_839" / "exportaciones_antes.json"
INE = revision.INE
A, B, T = doble.REVIEWER_A, doble.REVIEWER_B, doble.TIEBREAKER
DESPL: CandidateQualifier = "desplazado_transitable"
DIFICIL: CandidateQualifier = "acceso_dificil_sin_ocupacion"
DESDIB: CandidateQualifier = "desdibujado_sin_ocupacion"


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


def _casos(criterio: int, minimo: int) -> None:
    escritos = written_case_names(criterio, 839)
    assert len(escritos) >= minimo, escritos
    assert_node_tests_pass(rf"^H839 CA{criterio}:", len(escritos))


def _cli(*argv: str) -> int:
    args = main._build_parser().parse_args(list(argv))
    with no_network():
        code: int = args.func(args)
    return code


def _import(curated: Path, entrada: Path) -> int:
    return _cli(
        "importar-decisiones",
        "--curated",
        str(curated),
        "--entrada-candidatos",
        str(CANDIDATES),
        "--municipio",
        INE,
        "--entrada",
        str(entrada),
    )


def _listing(curated: Path, tmp_path: Path, *extra: str) -> int:
    return _cli(
        "revision-candidatos",
        "--municipio",
        INE,
        "--curated",
        str(curated),
        "--entrada",
        str(CANDIDATES),
        "--comparacion",
        str(tmp_path / "sin_comparacion"),
        "--prioridad",
        str(tmp_path / "sin_prioridad"),
        *extra,
    )


def _write_json(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _roster(curated: Path) -> None:
    _write_json(curated / "revisoras.json", {"revisoras": [A, B], "vigente_desde": "2026-12-01"})


def _escenarios(con_calificativos: bool) -> dict[str, Any]:
    candidatos = revision.candidates()
    argumento: dict[str, Any] = {
        "candidatos": {
            papel: {"id": c.candidate_id, "sha": candidate_fingerprint(c)}
            for papel, c in candidatos.items()
        },
        "alias": {"a": A, "b": B, "t": T},
    }
    if con_calificativos:
        argumento["con_calificativos"] = True
    salida: dict[str, Any] = json.loads(
        run_node_script(WORKER / "test" / "escenarios-exportacion.mjs", json.dumps(argumento))
    )
    return salida


def _cid(papel: str) -> str:
    return revision.candidates()[papel].candidate_id


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_ficha_del_tramo_con_calificativo_del_rechazo() -> None:
    """CA1. Dada la ficha de un tramo a verificar, cuando se pinta la caja de decisión, entonces aparece el grupo «Calificativo del rechazo», con las tres casillas de la lista cerrada (rótulos de `TEXTOS_NAVEGACION.calificativos`), junto a los motivos rápidos de rechazo. Si se pulsa «Aprobar» o «Dudoso» con alguna casilla marcada, no se envía nada y sale el texto fijo `calificativo_sin_rechazo`. Con «Rechazar», se envían de 0 a 3 calificativos. La ficha de indicio sigue igual: calificativo solo al aprobar, con sus textos de siempre."""
    _casos(1, 2)
    # La ficha de indicio, con sus textos de siempre (#760, #820).
    assert_node_tests_pass(r"^H760 CA20:", 4)


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_el_worker_guarda_decision_2_y_valida_por_coleccion() -> None:
    """CA2. Dada una decisión de tramo, cuando el Worker la registra, entonces el objeto de R2 es `decision@2`, con `calificativos` opcional. Va en el cuerpo y en `customMetadata.calificativos` («a,b»), en el orden de la lista cerrada y sin repetidos. El Worker responde 400 `peticion_no_valida` a un calificativo fuera de la lista, a una lista vacía, a uno repetido o a calificativos con «aprobado» o «dudoso». Los indicios siguen respondiendo 400 a calificativos con «rechazado», y las franjas a cualquier calificativo."""
    _casos(2, 2)


# --- CA3 ------------------------------------------------------------------------------------


def test_ca3_lo_guardado_vale_igual_y_la_exportacion_sin_calificativos_no_cambia() -> None:
    """CA3. Dadas decisiones `decision@1` ya guardadas en R2, cuando se leen (`mis-decisiones`, `mi-nota`, `exportar`), entonces valen igual y sin calificativos. `mi-nota` acepta `decision@1` y `decision@2`, y ningún otro esquema. Una `decision@2` sin `calificativos` sale igual que una `@1`. Una exportación de candidatos sin calificativos es la misma, byte a byte, que antes del cambio (test con los escenarios de `escenarios-exportacion.mjs`)."""
    _casos(3, 1)
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    ahora = json.loads(
        run_node_script(
            WORKER / "test" / "escenarios-exportacion.mjs", json.dumps(golden["argumento"])
        )
    )
    assert set(ahora) == set(golden["exportaciones"])
    for nombre, antes in golden["exportaciones"].items():
        # Mismo orden de claves y mismos valores: la misma serialización.
        assert json.dumps(ahora[nombre]["exportacion"], ensure_ascii=False) == json.dumps(
            antes, ensure_ascii=False
        ), nombre
        assert "calificativ" not in json.dumps(ahora[nombre]["exportacion"])
        assert {d["esquema"] for d in ahora[nombre]["documentos"]} == {"decision@2"}


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_importar_lleva_calificativos_a_curated_y_la_resolucion_no_cambia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada una `exportacion@1` con `calificativos` en una decisión «rechazado», cuando se ejecuta `importar-decisiones`, entonces la entrada de `curated/candidatos/<ine>/revisiones/<usuario>.json` lleva `calificativos`, como última clave. Una entrada sin calificativos se escribe byte a byte como hoy. El lector estricto de la exportación (`backoffice_export/json_file.py`) y el de `curated/` (`curated_candidates/files.py`) aceptan la clave opcional y rechazan, sin repetir el valor: calificativos con «aprobado», fuera de la lista, repetidos, desordenados, lista vacía o (en `curated/`) en `revision.json`. Las exportaciones antiguas de `data/raw/backoffice/` se siguen leyendo. La salida dice «N con calificativo X» por calificativo. La puerta de doble revisión (ADR 0089) y la resolución (#237) tratan igual un rechazo con calificativos y uno sin ellos (dos rechazos, uno con y otro sin, resuelven `rejected` en modalidad `doble`)."""
    escenario = _escenarios(con_calificativos=True)["rechazo_calificado"]["exportacion"]
    con = tmp_path / "con"
    _roster(con)
    assert _import(con, _write_json(tmp_path / "con.json", escenario)) == 0
    out = capsys.readouterr().out
    assert f"  1 con calificativo {DESPL}" in out
    assert "aviso" not in out
    texto_a = (con / INE / "revisiones" / f"{A}.json").read_text(encoding="utf-8")
    (entrada_a,) = json.loads(texto_a)["revisiones"]
    assert list(entrada_a)[-1] == "calificativos"
    assert entrada_a["calificativos"] == [DESPL]

    # Sin calificativos: los mismos bytes que el formato de siempre (sin la clave).
    sin = json.loads(json.dumps(escenario))
    for d in sin["decisiones"]:
        d.pop("calificativos", None)
    plano = tmp_path / "sin"
    _roster(plano)
    assert _import(plano, _write_json(tmp_path / "sin.json", sin)) == 0
    assert f"con calificativo {DESPL}" not in capsys.readouterr().out
    texto_b = (plano / INE / "revisiones" / f"{B}.json").read_text(encoding="utf-8")
    assert texto_b == (con / INE / "revisiones" / f"{B}.json").read_text(encoding="utf-8")
    assert "calificativos" not in (plano / INE / "revisiones" / f"{A}.json").read_text("utf-8")
    reviews = CuratedCandidateReviewFiles(plano).reviews(INE)
    assert (
        serialize_reviewer_file(
            INE, ReviewerFile(B, tuple(r for r in reviews.reviews if r.reviewed_by == B))
        )
        == texto_b
    )

    # Misma resolución, con y sin calificativos: `rejected` en `doble`.
    report = revision.report()
    for curated in (con, plano):
        state = reconcile(report, CuratedCandidateReviewFiles(curated).reviews(INE))
        (item,) = [c for c in state.candidates if c.candidate.candidate_id == _cid("rechazado")]
        assert (item.status, item.mode) == ("rejected", "doble")
    state = reconcile(report, CuratedCandidateReviewFiles(con).reviews(INE))
    assert state.with_qualifier(DESPL) == (_cid("rechazado"),)

    # Los lectores estrictos: lo comprueban los tests unitarios de cada adapter; aquí, un caso.
    hostil = json.loads(json.dumps(escenario))
    hostil["decisiones"][0]["calificativos"] = [DESDIB, DESPL]
    otra = tmp_path / "hostil"
    _roster(otra)
    assert _import(otra, _write_json(tmp_path / "hostil.json", hostil)) == 1
    assert "calificativos fuera de orden" in capsys.readouterr().err
    assert not (otra / INE / "revisiones").exists()


# --- CA5 ------------------------------------------------------------------------------------


def _publicar(base: Path, curated: Path) -> int:
    return _cli(
        "publicar-candidatos",
        "--municipio",
        INE,
        "--medicion",
        str(PUBLICAR / "medicion.json"),
        "--entrada",
        str(PUBLICAR / "candidatos"),
        "--curated",
        str(curated),
        "--comparacion",
        str(PUBLICAR / "comparacion"),
        "--salida",
        str(base / "site"),
        "--capas",
        str(PUBLICAR / "capas"),
        "--curated-historico",
        str(base / "sin_curated_historico"),
        "--cache-historico",
        str(base / "sin_cache_historico"),
    )


def _tree(directory: Path) -> dict[str, bytes]:
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


def test_ca5_publicar_no_cambia_ni_un_byte(tmp_path: Path) -> None:
    """CA5. Dado un municipio con un tramo rechazado con calificativos, cuando se corre `publicar-candidatos` (y `publicar-discrepancias`), entonces `site/` sale idéntico byte a byte al de la misma pasada con el rechazo sin calificativos. Ningún fichero publicado contiene «calificativ» ni el id de un calificativo, y la capa informativa del ADR 0145 no cambia. La huella del candidato (`candidate_fingerprint`) no cambia, y la lista blanca de la guarda de republicación (ADR 0146) tampoco."""
    rejected_id = "12b804770c6c38bd"  # el candidato de la fixture de #170 sin revisión
    salidas = []
    for nombre, qualifiers in (("sin", ()), ("con", tuple(CANDIDATE_QUALIFIERS))):
        base = tmp_path / nombre
        curated = base / "curated"
        shutil.copytree(PUBLICAR / "curated", curated)
        review = CandidateReview(
            rejected_id,
            "rejected",
            reviewed_by="revisora-sintetica-b",
            reviewed_at=_when(),
            review_note="Motivo en el registro privado del backoffice (decisión d000000000000001).",
            candidate_sha256="a" * 64,
            origin="por_revisora",
            qualifiers=qualifiers,
        )
        CuratedReviewerFilesWriter(curated).write_reviewer_files(
            INE, [ReviewerFile("revisora-sintetica-b", (review,))]
        )
        assert _publicar(base, curated) == 0
        salidas.append(_tree(base / "site"))
    assert salidas[0] == salidas[1] and salidas[0]
    for contenido in salidas[1].values():
        texto = contenido.decode("utf-8", errors="ignore")
        assert "calificativ" not in texto
        assert not any(q in texto for q in INDICIO_QUALIFIERS)

    # `publicar-discrepancias` no lee las revisiones de `curated/candidatos/` (solo `revisoras.json`
    # para el régimen): nada de esto le llega.
    parser = main._build_parser()
    acciones: Any = cast(Any, parser._subparsers)._group_actions[0].choices
    defaults = [str(a.default) for a in acciones["publicar-discrepancias"]._actions]
    leidos = [d for d in defaults if d.startswith("curated/candidatos")]
    assert leidos == ["curated/candidatos/revisoras.json"]

    # Ni la huella ni la lista blanca de la republicación tocan los calificativos.
    assert "qualif" not in _source(candidate_review_module.candidate_fingerprint)
    assert republication.BLOCKS_OUT_OF_REVIEW == ("revision_indicios", "indicios_informativos")
    assert republication.INDEX_LAYERS_OUT == ("candidatos", "discrepancias")


def _when() -> Any:
    from datetime import UTC, datetime

    return datetime(2026, 12, 1, 9, tzinfo=UTC)


def _source(function: Any) -> str:
    import inspect

    return inspect.getsource(function)


# --- CA6 ------------------------------------------------------------------------------------


def test_ca6_cola_con_calificativo_al_final_filtro_y_rotulo() -> None:
    """CA6. Dada la cola de tramos (página del municipio y `pagina-cola`), cuando la persona tiene rechazos propios vigentes con calificativo, entonces esos tramos van al final, en partición estable (`posicion` sigue siendo la del índice, lección de #820). El resumen dice «N con calificativo», el filtro «Solo con calificativo» los deja solos, y la fila y el estado de «Tu decisión» en la ficha añaden el rótulo corto (`calificativos_cortos`). No hay textos públicos nuevos ni cambio en el glosario."""
    _casos(6, 2)
    # Sin textos públicos nuevos: `GLOSARIO` y `TEXTOS_GUIA` no nombran nada de #839.
    textos: Any = node_eval_json(
        "import * as c from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify({ glosario: c.GLOSARIO ?? null, guia: c.TEXTOS_GUIA ?? null }));"
    )
    volcado = json.dumps(textos, ensure_ascii=False)
    assert "Calificativo del rechazo" not in volcado
    assert "rechazos provisionales" not in volcado


# --- CA7 ------------------------------------------------------------------------------------


def test_ca7_buscar_mis_rechazos_provisionales() -> None:
    """CA7. Dada la cola de tramos de un municipio, cuando el revisor pulsa «Buscar mis rechazos provisionales», entonces el front pide `GET /api/mi-nota` solo para sus rechazos propios sin calificativos (como mucho 3 a la vez). Marca los que tienen una nota con «desplazado» y «transitable», sin distinguir mayúsculas ni tildes. Pinta su recuento y activa el filtro «Solo rechazos provisionales». Nunca pinta la nota en la cola, no escribe nada (ni en R2 ni en `localStorage`) y no pide la nota de nadie más. Si falla una petición, lo dice con un texto fijo y cuenta solo lo leído."""
    _casos(7, 3)


# --- CA8 ------------------------------------------------------------------------------------


def test_ca8_revision_candidatos_lista_por_calificativo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado `curated/candidatos/` con rechazos con calificativos, cuando se corre `revision-candidatos --municipio <ine> --calificativo desplazado_transitable`, entonces lista los `candidate_id` con estado efectivo `rejected` cuyas revisiones que fijan el estado (`used`) llevan ese calificativo. El resumen de `revision-candidatos` cuenta cada calificativo. No escribe nada."""
    curated = tmp_path / "curated"
    when = _when()

    def rechazo(papel: str, qualifiers: tuple[CandidateQualifier, ...]) -> CandidateReview:
        return CandidateReview(
            _cid(papel),
            "rejected",
            reviewed_by=A,
            reviewed_at=when,
            review_note="Motivo en el registro privado del backoffice (decisión d000000000000001).",
            candidate_sha256=candidate_fingerprint(revision.candidates()[papel]),
            origin="por_revisora",
            qualifiers=qualifiers,
        )

    reviews = (
        rechazo("rechazado", (DESPL, DESDIB)),
        rechazo("propuesto", (DIFICIL,)),
        rechazo("sin_revision", ()),
    )
    ordered = tuple(sorted(reviews, key=lambda r: r.candidate_id))
    CuratedReviewerFilesWriter(curated).write_reviewer_files(INE, [ReviewerFile(A, ordered)])
    antes = _tree(curated)
    capsys.readouterr()
    assert _listing(curated, tmp_path, "--calificativo", DESPL) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [
        f"municipio {INE}: 1 con calificativo {DESPL}",
        f"  {_cid('rechazado')}",
    ]
    assert _listing(curated, tmp_path) == 0
    out = capsys.readouterr().out
    assert f"calificativos {INE}: {DESPL}=1 {DIFICIL}=1 {DESDIB}=1" in out
    assert _tree(curated) == antes
    # Sin calificativos, el listado de siempre (sin la línea).
    plano = tmp_path / "plano"
    CuratedReviewerFilesWriter(plano).write_reviewer_files(
        INE, [ReviewerFile(A, (rechazo("sin_revision", ()),))]
    )
    assert _listing(plano, tmp_path) == 0
    assert "calificativos" not in capsys.readouterr().out


# --- CA9 ------------------------------------------------------------------------------------


def test_ca9_las_tres_constantes_son_iguales() -> None:
    """CA9. Dadas las constantes de calificativos de tramos (`CANDIDATE_QUALIFIERS` en Python, `CALIFICATIVOS_CANDIDATOS` en `colecciones.js` y en `public/js/config.js`), cuando corren los tests, entonces las tres son iguales e iguales a `INFORMATIVE_QUALIFIERS`, en el orden de `INDICIO_QUALIFIERS`."""
    listas: Any = node_eval_json(
        "import { CALIFICATIVOS_CANDIDATOS as front } from './public/js/config.js';\n"
        "import { CALIFICATIVOS_CANDIDATOS as worker } from './src/colecciones.js';\n"
        "process.stdout.write(JSON.stringify({ front, worker }));"
    )
    esperado = [q for q in INDICIO_QUALIFIERS if q in INFORMATIVE_QUALIFIERS]
    assert list(CANDIDATE_QUALIFIERS) == esperado == listas["front"] == listas["worker"]
    assert frozenset(CANDIDATE_QUALIFIERS) == INFORMATIVE_QUALIFIERS
    _casos(9, 1)


# --- CA10 -----------------------------------------------------------------------------------


def test_ca10_un_traslado_conserva_los_calificativos() -> None:
    """CA10. Si #847 (`trasladar-revisiones`) ya está en main al desarrollar esta historia, entonces un test comprueba que el traslado de un rechazo de candidato conserva `qualifiers`. Si no lo está, se anota en #847 como requisito."""
    # #847 ya está en main: el traslado resuelve la revisión original entera sobre el candidato
    # nuevo (`dataclasses.replace`, solo cambian id y huella) y conserva los calificativos.
    from parcel_intel.domain.candidate_review import candidate_fingerprint, reconcile
    from parcel_intel.domain.review_transfer import ReviewTransfer

    original = CandidateReview(
        "f000000000000001",
        "rejected",
        reviewed_by=A,
        reviewed_at=_when(),
        review_note="Motivo en el registro privado del backoffice (decisión d000000000000001).",
        candidate_sha256="a" * 64,
        origin="por_revisora",
        qualifiers=(DESPL,),
    )
    target = revision.candidates()["propuesto"]
    transfer = ReviewTransfer(
        "candidatos", original.candidate_id, None, "a" * 64, target.candidate_id, None,
        candidate_fingerprint(target), 1.0,
    )  # fmt: skip
    state = reconcile(revision.report(), CandidateReviewSet((original,), transfers=(transfer,)))
    (moved,) = (c for c in state.candidates if c.candidate.candidate_id == target.candidate_id)
    assert moved.status == "rejected" and state.orphans == ()
    (used,) = moved.used
    assert used.qualifiers == (DESPL,)
    assert used == dataclasses.replace(
        original, candidate_id=target.candidate_id, candidate_sha256=candidate_fingerprint(target)
    )


# --- CA11 -----------------------------------------------------------------------------------


@pytest.mark.integration
def test_ca11_ciclo_completo_en_local(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA11. [integración] Ciclo completo en local con el Worker (`wrangler dev` o el arnés de `escenarios-exportacion.mjs`): rechazar con calificativo en la ficha, exportar, importar con `importar-decisiones` y ver la revisión con `calificativos` en `curated/` y en `revision-candidatos --calificativo`."""
    # Rechazar con calificativo (el POST de la ficha) y exportar: el arnés del Worker real.
    escenario = _escenarios(con_calificativos=True)["rechazo_calificado"]
    (doc_a,) = [d for d in escenario["documentos"] if d["revisora"] == A]
    assert doc_a["esquema"] == "decision@2" and doc_a["calificativos"] == [DESPL]
    exportada = escenario["exportacion"]
    assert exportada["esquema"] == "exportacion@1"
    curated = tmp_path / "curated"
    _roster(curated)
    assert _import(curated, _write_json(tmp_path / "exportacion.json", exportada)) == 0
    entradas = json.loads((curated / INE / "revisiones" / f"{A}.json").read_text("utf-8"))
    assert entradas["revisiones"][0]["calificativos"] == [DESPL]
    capsys.readouterr()
    assert _listing(curated, tmp_path, "--calificativo", DESPL) == 0
    assert f"  {_cid('rechazado')}" in capsys.readouterr().out.splitlines()
    # La revisión doble resuelve igual que sin calificativo.
    state = reconcile(
        revision.report(),
        CuratedCandidateReviewFiles(curated).reviews(INE),
    )
    (item,) = [c for c in state.candidates if c.candidate.candidate_id == _cid("rechazado")]
    assert (item.status, item.mode, item.qualifiers) == ("rejected", "doble", (DESPL,))
    assert ReviewerRoster((A, B)).double_required()
