"""Historia #418: importar a `curated/candidatos/<ine>/revisiones/<alias>.json` las decisiones
exportadas del backoffice (`exportacion@1`, ADR 0089 §5; ADR 0078 §5; ADR 0094).

Todo por la CLI, con `--curated` y `--entrada-candidatos` en `tmp_path` o en las fixtures
(lección de #315: nunca los valores por defecto), sin red (`no_network`) y sin las variables
de la guarda de entorno (lección de #295). Las exportaciones salen del generador sintético de
`tests/fixtures/backoffice/exportaciones/` y, en CA5, del propio Worker.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles, review_sink
from parcel_intel.cli import main
from parcel_intel.domain.backoffice_export import BACKOFFICE_NOTE_TEMPLATE
from parcel_intel.domain.candidate_review import (
    candidate_fingerprint,
    reconcile,
)
from tests.fixtures.backoffice.exportaciones import generar_exportaciones as gen
from tests.fixtures.candidatos_revision import generar as revision
from tests.infra.nodo_revision import WORKER, run_node_script
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"
EXPORTS = ROOT / "tests" / "fixtures" / "backoffice" / "exportaciones"
INE = gen.INE
A, B, T = gen.REVIEWER_A, gen.REVIEWER_B, gen.TIEBREAKER
SENTINEL = "CENTINELA418"


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


def _run(curated: Path, *extra: str, candidates: Path = CANDIDATES) -> int:
    parsed = main._build_parser().parse_args(
        [
            "importar-decisiones",
            "--curated",
            str(curated),
            "--entrada-candidatos",
            str(candidates),
            *extra,
        ]
    )
    with no_network():
        code: int = parsed.func(parsed)
    return code


def _import(curated: Path, *entries: Path, municipios: tuple[str, ...] = (INE,)) -> int:
    args: list[str] = []
    for code in municipios:
        args += ["--municipio", code]
    for entry in entries:
        args += ["--entrada", str(entry)]
    return _run(curated, *args)


def _tree(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


def _write_json(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _reviewer_file(curated: Path, alias: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (curated / INE / "revisiones" / f"{alias}.json").read_text(encoding="utf-8")
    )
    return data


def _cid(role: str) -> str:
    return revision.candidates()[role].candidate_id


def _sha(role: str) -> str:
    return candidate_fingerprint(revision.candidates()[role])


def _roster(curated: Path, *reviewers: str) -> None:
    _write_json(
        curated / "revisoras.json", {"revisoras": list(reviewers), "vigente_desde": "2026-12-01"}
    )


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_cada_decision_queda_en_revisiones_y_la_reimportacion_da_los_mismos_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un fichero `exportacion@1` válido, cuando se importa, entonces cada decisión
    queda como entrada de `curated/candidatos/<ine>/revisiones/<alias>.json` con `review` =
    `aprobado`/`rechazado`, `reviewed_by` = alias, `reviewed_at` = `decidido_en` (el mismo
    instante, escrito con `+00:00`: ver Diseño §1) y `candidate_sha256` = la huella exportada, y
    dos importaciones del mismo fichero dan los mismos bytes (orden por `candidate_id`, sin
    fecha de importación; la segunda no reescribe nada: `M = 0` ficheros y todo
    `sin_cambios`)."""
    curated = tmp_path / "curated"
    entrada = EXPORTS / "doble.json"
    exported = json.loads(entrada.read_text(encoding="utf-8"))["decisiones"]
    _roster(curated, A, B)
    assert _import(curated, entrada) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [
        f"{INE}: 7 decisiones, 3 ficheros -> {curated / INE / 'revisiones'}/",
        "  nuevas=7 actualizadas=0 sin_cambios=0 conservadas=0",
    ]
    assert sorted(p.name for p in (curated / INE / "revisiones").iterdir()) == [
        f"{T}.json",
        f"{A}.json",
        f"{B}.json",
    ]
    for d in exported:
        document = _reviewer_file(curated, d["revisora"])
        assert document["municipio"] == INE
        ids = [e["candidate_id"] for e in document["revisiones"]]
        assert ids == sorted(ids)
        (entry,) = [e for e in document["revisiones"] if e["candidate_id"] == d["candidate_id"]]
        assert entry["review"] == d["decision"]
        assert entry["reviewed_by"] == d["revisora"]
        assert entry["reviewed_at"] == d["decidido_en"].replace("Z", "+00:00")
        assert entry["candidate_sha256"] == d["candidate_sha256"]
    first = _tree(curated)
    assert _import(curated, entrada) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [
        f"{INE}: 7 decisiones, 0 ficheros -> {curated / INE / 'revisiones'}/",
        "  nuevas=0 actualizadas=0 sin_cambios=7 conservadas=0",
    ]
    assert _tree(curated) == first
    assert "2026-12-01T12" not in "".join(v.decode() for v in first.values())


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_nota_fija_en_rechazos_y_desempates_y_en_nada_mas(tmp_path: Path) -> None:
    """CA2. Dado un `rechazado` o la decisión de un `desempate`, cuando se importa, entonces
    `review_note` es exactamente el texto fijo del ADR 0078 §5 con su `decision_id`; las demás
    entradas no llevan `review_note`. Ninguna nota real llega a `curated/` (el fichero no la
    trae; una clave `nota` es CA4)."""
    curated = tmp_path / "curated"
    _roster(curated, A, B)
    assert _import(curated, EXPORTS / "doble.json", EXPORTS / "transicion.json") == 1
    # Dos exportaciones del mismo municipio fallan (CA7): se importan por separado.
    assert _import(curated, EXPORTS / "doble.json") == 0
    other = tmp_path / "otro"
    assert _import(other, EXPORTS / "transicion.json") == 0
    adr = next((ROOT / "docs" / "adr").glob("0078-*.md")).read_text(encoding="utf-8")
    assert BACKOFFICE_NOTE_TEMPLATE.replace("{decision_id}", "<decision_id>") in adr
    for root, name in ((curated, "doble"), (other, "transicion")):
        exported = json.loads((EXPORTS / f"{name}.json").read_text(encoding="utf-8"))
        for d in exported["decisiones"]:
            (entry,) = [
                e
                for e in _reviewer_file(root, d["revisora"])["revisiones"]
                if e["candidate_id"] == d["candidate_id"]
            ]
            if d["decision"] == "rechazado" or d["modalidad"] == "desempate":
                assert entry["review_note"] == (
                    f"Motivo en el registro privado del backoffice (decisión {d['decision_id']})."
                )
            else:
                assert "review_note" not in entry
        for path in (root / INE / "revisiones").iterdir():
            assert '"nota"' not in path.read_text(encoding="utf-8")


# --- CA3 ------------------------------------------------------------------------------------


def _doble_document() -> dict[str, Any]:
    return copy.deepcopy(gen.documents()["doble"])


def test_ca3_huella_distinta_o_candidato_ausente_fallan_el_municipio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dada una huella distinta de la de `candidate_fingerprint` del fichero interno actual
    de candidatos, un candidato que ya no existe, o un fichero interno ausente, cuando se
    importa, entonces ese municipio falla sin escribir nada y el mensaje nombra el
    `candidate_id` (todos los afectados, ordenados) pero no repite huellas ni otros valores del
    fichero."""
    curated = tmp_path / "curated"
    curated.mkdir()
    document = _doble_document()
    stale_sha = "e" * 64
    for d in document["decisiones"]:
        if d["candidate_id"] in (_cid("rechazado"), _cid("aprobado")):
            d["candidate_sha256"] = stale_sha
    entrada = _write_json(tmp_path / "huella.json", document)
    assert _import(curated, entrada) == 1
    captured = capsys.readouterr()
    affected = ", ".join(sorted((_cid("rechazado"), _cid("aprobado"))))
    assert f"FALLO {INE}: huella distinta de la del fichero interno de candidatos: {affected}" in (
        captured.err
    )
    assert stale_sha not in captured.err + captured.out
    assert captured.out == ""
    assert _tree(curated) == {}

    document = _doble_document()
    orphan = revision.orphan_id()
    for d in document["decisiones"]:
        if d["candidate_id"] == _cid("aprobado"):
            d["candidate_id"] = orphan
    entrada = _write_json(tmp_path / "huerfano.json", document)
    assert _import(curated, entrada) == 1
    captured = capsys.readouterr()
    assert f"FALLO {INE}: candidatos que ya no existen: {orphan}" in captured.err
    assert _tree(curated) == {}

    assert (
        _run(
            curated,
            "--municipio",
            INE,
            "--entrada",
            str(EXPORTS / "doble.json"),
            candidates=tmp_path / "vacio",
        )
        == 1
    )
    assert f"FALLO {INE}: sin huellas de candidatos" in capsys.readouterr().err
    assert _tree(curated) == {}


# --- CA4 ------------------------------------------------------------------------------------

Mutation = Callable[[dict[str, Any]], None]


def _set_top(key: str, value: object) -> Mutation:
    def mutate(document: dict[str, Any]) -> None:
        document[key] = value

    return mutate


def _set_decision(key: str, value: object, position: int = 0) -> Mutation:
    def mutate(document: dict[str, Any]) -> None:
        document["decisiones"][position][key] = value

    return mutate


def _repeat_decision(document: dict[str, Any]) -> None:
    repeated = dict(document["decisiones"][0])
    repeated["revisora"] = "Revisora-Sintetica-A"
    repeated["decision_id"] = "f" * 16
    document["decisiones"].append(repeated)


def _incoherent_mode(document: dict[str, Any]) -> None:
    for d in document["decisiones"]:
        if d["candidate_id"] == _cid("aprobado"):
            d["modalidad"] = "desempate"


def _summary(document: dict[str, Any]) -> None:
    document["resumen"]["decisiones_exportadas"] = 987654


def _bytes(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


HOSTILE: dict[str, tuple[Mutation | None, Callable[[bytes], bytes] | None, str]] = {
    "clave_desconocida": (_set_top(SENTINEL, 1), None, SENTINEL),
    "nota": (_set_decision("nota", SENTINEL), None, SENTINEL),
    "clave_duplicada": (
        None,
        lambda b: b.replace(
            b'"regimen": "doble"', f'"regimen": "{SENTINEL}", "regimen": "doble"'.encode()
        ),
        SENTINEL,
    ),
    "dudoso": (_set_decision("decision", "dudoso"), None, "dudoso"),
    "correo": (_set_decision("revisora", f"{SENTINEL}@ejemplo.test"), None, SENTINEL),
    "referencia_catastral": (_set_decision("revisora", "99999A00109101"), None, "99999A00109101"),
    "localizador": (_set_decision("revisora", f"x?parcela={SENTINEL}"), None, SENTINEL),
    "alias_no_valido": (_set_decision("revisora", f"{SENTINEL}_x"), None, SENTINEL),
    "esquema": (_set_top("esquema", f"exportacion-{SENTINEL}"), None, SENTINEL),
    "municipio_distinto": (_set_top("municipio", "28044"), None, "28044"),
    "decision_repetida": (_repeat_decision, None, "Revisora-Sintetica-A"),
    # La modalidad es un valor cerrado: el motivo puede nombrarla («desempate sin …»).
    "modalidad_incoherente": (_incoherent_mode, None, SENTINEL),
    "resumen_no_cuadra": (_summary, None, "987654"),
    "instante": (_set_decision("decidido_en", "2026-12-01T09:00:00.418418Z"), None, "418418"),
    "instante_con_desplazamiento": (
        _set_decision("decidido_en", "2026-12-01T09:00:00+04:18"),
        None,
        "+04:18",
    ),
    "no_utf8": (None, lambda b: b.replace(b"doble", b"\xff" + SENTINEL.encode(), 1), SENTINEL),
    "demasiado_grande": (
        None,
        lambda b: b[:-2] + b" " * 2_000_000 + SENTINEL.encode() + b"}\n",
        SENTINEL,
    ),
}


@pytest.mark.parametrize("case", sorted(HOSTILE))
def test_ca4_entrada_hostil_se_rechaza_entera_sin_repetir_el_valor(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un fichero con una clave fuera de la lista cerrada (incluida `nota`) o una clave
    JSON duplicada, un `dudoso`, un correo (cualquier `@`), algo con forma de referencia
    catastral o de localizador de parcela, un alias que no sea un usuario válido de GitHub o
    `pc-<n>`, un `esquema` distinto de `exportacion@1`, un `municipio` que no coincida con
    `--municipio`, una decisión repetida (mismo alias, sin distinguir mayúsculas, y candidato),
    una `modalidad` incoherente con las decisiones de su candidato (Diseño §1), un `resumen` que
    no cuadra con `decisiones`, un instante que no tiene la forma `AAAA-MM-DDTHH:MM:SSZ`, un
    fichero que no es UTF-8 o que pasa de 2.000.000 bytes, cuando se importa, entonces se
    rechaza entero, sin escribir nada y sin repetir el valor rechazado (test con entradas
    hostiles que lleven un centinela y comprueben que no sale ni en stdout ni en stderr)."""
    mutation, raw, sentinel = HOSTILE[case]
    document = _doble_document()
    if mutation is not None:
        mutation(document)
    data = _bytes(document)
    if raw is not None:
        data = raw(data)
        assert data != _bytes(document), case
    entrada = tmp_path / "hostil.json"
    entrada.write_bytes(data)
    curated = tmp_path / "curated"
    _roster(curated, A, B)
    before = _tree(curated)
    assert _import(curated, entrada) == 1
    captured = capsys.readouterr()
    if case == "modalidad_incoherente":
        # #944 (ADR 0164): un grupo menor que su modalidad puede completarlo una copia trasladada
        # de `curated/`, así que el fichero solo no lo puede rechazar; lo rechaza el caso de uso
        # (el municipio, antes de escribir nada) con el mismo motivo y sin valores.
        assert captured.err.startswith(f"FALLO {INE}: "), captured.err
        assert "desempate sin exactamente tres decisiones" in captured.err
    else:
        assert captured.err.startswith("FALLO entrada 1: "), captured.err
        assert f"FALLO {INE}: sin exportación válida" in captured.err
    assert captured.out == ""
    assert sentinel not in captured.out + captured.err
    assert str(entrada) not in captured.err
    assert _tree(curated) == before


def test_ca4_un_dudoso_dice_decision_no_reconocida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4 (detalle del motivo de un `dudoso`, Diseño §3)."""
    document = _doble_document()
    document["decisiones"][2]["decision"] = "dudoso"
    entrada = _write_json(tmp_path / "x.json", document)
    assert _import(tmp_path / "curated", entrada) == 1
    assert "FALLO entrada 1: decisión 3: decision no reconocida" in capsys.readouterr().err


# --- CA5 ------------------------------------------------------------------------------------


def test_ca5_revision_candidatos_lee_lo_importado_con_el_estado_de_la_exportacion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado el resultado de importar, cuando se ejecuta `revision-candidatos` (ADR 0047 y
    0068), entonces lo lee sin cambios en ese comando ni en `publicar-candidatos`: el estado por
    candidato (`aprobado`, `rechazado`, `en_disputa`, modalidad `simple`/`doble`/`desempate`)
    coincide con el de la exportación. El test de aceptación genera las exportaciones con el
    propio Worker (`infra/revision-worker/test/escenarios-exportacion.mjs`, como el CA6 de
    #463), las escribe en `tmp_path`, las importa con el comando y lee el resultado con
    `CuratedCandidateReviewFiles` + `reconcile`."""
    candidates = revision.candidates()
    argument = {
        "candidatos": {
            role: {"id": c.candidate_id, "sha": candidate_fingerprint(c)}
            for role, c in candidates.items()
        },
        "alias": {"a": A, "b": B, "t": T},
    }
    scenarios = json.loads(
        run_node_script(WORKER / "test" / "escenarios-exportacion.mjs", json.dumps(argument))
    )
    expected = {
        "acuerdo": ("aprobado", "approved", "doble", True),
        "rechazo_doble": ("rechazado", "rejected", "doble", True),
        "desempate": ("caducado", "rejected", "desempate", True),
        "transicion": ("sin_revision", "approved", "simple", False),
        "disputa": ("propuesto", "proposed", None, True),
    }
    assert set(scenarios) == set(expected)
    report = revision.report()
    for name, (role, status, mode, double) in expected.items():
        curated = tmp_path / name
        curated.mkdir()
        if double:
            _roster(curated, A, B)
        entrada = _write_json(tmp_path / f"{name}.json", scenarios[name]["exportacion"])
        assert _import(curated, entrada) == 0, name
        out = capsys.readouterr().out
        assert "aviso" not in out, (name, out)
        state = reconcile(report, CuratedCandidateReviewFiles(curated).reviews(INE))
        (item,) = [c for c in state.candidates if c.candidate.candidate_id == _cid(role)]
        assert (item.status, item.mode) == (status, mode), name
        others = [c for c in state.candidates if c.candidate.candidate_id != _cid(role)]
        assert all(c.status == "proposed" for c in others), name
        assert not state.orphans

    # Las fixtures versionadas también se leen con el estado que dice su oráculo.
    for name, oracle in gen.EXPECTED.items():
        curated = tmp_path / f"fixture-{name}"
        curated.mkdir()
        if name == "doble":
            _roster(curated, A, B)
        assert _import(curated, EXPORTS / f"{name}.json") == 0
        assert "aviso" not in capsys.readouterr().out
        state = reconcile(report, CuratedCandidateReviewFiles(curated).reviews(INE))
        for role, (status, mode) in oracle.items():
            (item,) = [c for c in state.candidates if c.candidate.candidate_id == _cid(role)]
            assert (item.status, item.mode) == (status, mode), (name, role)


# --- CA6 ------------------------------------------------------------------------------------


def test_ca6_reimportacion_fusiona_por_instante_y_conserva_lo_demas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado un `revisiones/<alias>.json` que ya existe, cuando se reimporta, entonces se
    actualizan solo las entradas de los candidatos de la exportación y se conservan las demás
    byte a byte en su contenido; por cada par (alias, candidato) de la exportación: sin entrada →
    `nuevas`; entrada igual (estado, instante, huella y nota) → `sin_cambios`; entrada distinta
    y anterior a `decidido_en` → se sustituye, `actualizadas`; entrada distinta y **posterior** →
    se conserva, `conservadas`, con una línea `aviso <ine>: <candidate_id>:
    revisiones/<alias>.json tiene una entrada posterior a la exportada; se conserva`; entrada
    distinta con el **mismo** instante → el municipio falla. Un fichero existente no válido
    (cualquier fichero de `revision.json`, `revisiones/` o `revisoras.json` que rechace el
    lector de #237) hace fallar el municipio sin escribir."""
    curated = tmp_path / "curated"
    assert _import(curated, EXPORTS / "transicion.json") == 0
    capsys.readouterr()
    path = curated / INE / "revisiones" / f"{A}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    manual_other = {
        "candidate_id": _cid("caducado"),
        "review": "aprobado",
        "reviewed_by": A,
        "reviewed_at": "2026-11-30T10:00:00+01:00",
        "candidate_sha256": _sha("caducado"),
        "review_note": "Revisado a mano en la PR.",
    }
    manual_later = {
        "candidate_id": _cid("sin_revision"),
        "review": "aprobado",
        "reviewed_by": A,
        "reviewed_at": "2026-12-01T11:00:00+01:00",  # 10:00Z, posterior a la exportada
        "candidate_sha256": _sha("sin_revision"),
    }
    document["revisiones"] += [manual_other, manual_later]
    _write_json(path, document)
    other_file = _write_json(
        curated / INE / "revisiones" / "otra-revisora.json",
        {
            "municipio": INE,
            "revisiones": [
                {
                    "candidate_id": _cid("propuesto"),
                    "review": "rechazado",
                    "reviewed_by": "otra-revisora",
                    "reviewed_at": "2026-11-29T10:00:00+01:00",
                    "review_note": "Se ve el camino.",
                }
            ],
        },
    )
    other_bytes = other_file.read_bytes()

    export = gen.export(
        "transicion",
        [
            gen.decision("aprobado", A, "aprobado", gen.AT_9, "a000000000000011", "simple"),
            gen.decision(
                "rechazado", A, "aprobado", "2026-12-01T09:30:00Z", "a0000000000000aa", "simple"
            ),
            gen.decision("propuesto", B, "aprobado", gen.AT_9, "b0000000000000aa", "simple"),
            gen.decision("sin_revision", A, "rechazado", gen.AT_9, "a0000000000000bb", "simple"),
        ],
    )
    entrada = _write_json(tmp_path / "segunda.json", export)
    assert _import(curated, entrada) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [
        f"{INE}: 4 decisiones, 2 ficheros -> {curated / INE / 'revisiones'}/",
        "  nuevas=1 actualizadas=1 sin_cambios=1 conservadas=1",
    ]
    assert (
        f"aviso {INE}: {_cid('sin_revision')}: revisiones/{A}.json tiene una entrada posterior "
        "a la exportada; se conserva"
    ) in out
    assert other_file.read_bytes() == other_bytes
    entries = {e["candidate_id"]: e for e in _reviewer_file(curated, A)["revisiones"]}
    assert entries[_cid("caducado")] == manual_other
    assert entries[_cid("sin_revision")] == manual_later
    assert entries[_cid("rechazado")]["review"] == "aprobado"
    assert entries[_cid("rechazado")]["reviewed_at"] == "2026-12-01T09:30:00+00:00"
    assert _reviewer_file(curated, B)["revisiones"][0]["candidate_id"] == _cid("propuesto")

    # Mismo instante y distinta: el municipio falla sin escribir.
    before = _tree(curated)
    same = gen.export(
        "transicion",
        [
            gen.decision(
                "sin_revision", A, "rechazado", "2026-12-01T10:00:00Z", "a0000000000000cc", "simple"
            )
        ],
    )
    assert _import(curated, _write_json(tmp_path / "mismo.json", same)) == 1
    err = capsys.readouterr().err
    assert (
        f"FALLO {INE}: {_cid('sin_revision')}: entrada de revisiones/ distinta con el mismo "
        "instante que la exportada"
    ) in err
    assert _tree(curated) == before

    # Un fichero existente no válido (aquí revisoras.json) hace fallar el municipio.
    (curated / "revisoras.json").write_text(f'{{"revisoras": "{SENTINEL}"}}\n', encoding="utf-8")
    before = _tree(curated)
    assert _import(curated, entrada) == 1
    err = capsys.readouterr().err
    assert f"FALLO {INE}: fichero de revisión no válido: " in err
    assert SENTINEL not in err
    assert _tree(curated) == before


# --- CA7 ------------------------------------------------------------------------------------


def test_ca7_lote_con_fallos_parciales_y_mensajes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado un lote (`--entrada` repetible y `--municipio` repetible), cuando falla uno,
    entonces los demás se importan y el comando sale con 1; por municipio es todo o nada
    (Diseño §3: sustitución del directorio `revisiones/` entero, con vuelta atrás). Fallos:
    `FALLO entrada <k>: <motivo>` (k = posición de `--entrada`, empezando en 1; nunca la ruta ni
    un valor del fichero) y `FALLO <ine>: <motivo>`. Sin `--entrada` o sin `--municipio` sale con
    1. Un `--municipio` sin exportación válida o con dos → `FALLO <ine>`. Una línea por
    municipio importado: `<ine>: N decisiones, M ficheros -> <curated>/<ine>/revisiones/`
    seguida de `  nuevas=… actualizadas=… sin_cambios=… conservadas=…`."""
    curated = tmp_path / "curated"
    roto = tmp_path / f"{SENTINEL}.json"
    roto.write_text("{", encoding="utf-8")
    assert _import(curated, roto, EXPORTS / "transicion.json", municipios=("28044", INE)) == 1
    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        "FALLO entrada 1: no es JSON válido (línea 1, columna 2)",
        "FALLO 28044: sin exportación válida",
    ]
    assert SENTINEL not in captured.err
    assert captured.out.splitlines() == [
        f"{INE}: 2 decisiones, 1 ficheros -> {curated / INE / 'revisiones'}/",
        "  nuevas=2 actualizadas=0 sin_cambios=0 conservadas=0",
    ]
    assert (curated / INE / "revisiones" / f"{A}.json").is_file()

    before = _tree(curated)
    assert _import(curated, EXPORTS / "transicion.json", EXPORTS / "doble.json") == 1
    assert capsys.readouterr().err.splitlines() == [
        f"FALLO {INE}: más de una exportación del municipio"
    ]
    assert _tree(curated) == before

    assert _run(curated, "--municipio", INE) == 1
    assert _run(curated, "--entrada", str(EXPORTS / "doble.json")) == 1
    assert _run(curated, "--municipio", "2804", "--entrada", str(EXPORTS / "doble.json")) == 1
    assert _tree(curated) == before
    no_file = tmp_path / "no-existe.json"
    assert _import(curated, no_file) == 1
    err = capsys.readouterr().err
    assert "FALLO entrada 1: el fichero no existe" in err
    assert str(no_file) not in err


# --- CA8 ------------------------------------------------------------------------------------


def test_ca8_solo_escribe_en_revisiones_y_limpia_la_zona_de_preparacion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. El comando no escribe nada fuera de `<curated>/<ine>/revisiones/` (la zona de
    preparación hermana del §3 se borra siempre, con éxito o con fallo; un test lo comprueba
    listando el árbol antes y después, también con un fallo inyectado en el `os.replace`), se
    niega con un texto fijo y sale con 1 sin leer nada si `CI` o `GITHUB_ACTIONS` están
    definidas (aunque vacías), y no hace red (`network_guard`)."""
    curated = tmp_path / "curated"
    _write_json(curated / INE / "revision.json", {"municipio": INE, "revisiones": []})
    _roster(curated, A, B)
    old = _write_json(
        curated / INE / "revisiones" / "otra-revisora.json",
        {"municipio": INE, "revisiones": []},
    )
    before = _tree(tmp_path)
    assert _import(curated, EXPORTS / "doble.json") == 0  # dentro de no_network()
    after = _tree(tmp_path)
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    assert changed and all(k.startswith(f"curated/{INE}/revisiones/") for k in changed)
    assert old.read_bytes() == before[f"curated/{INE}/revisiones/otra-revisora.json"]
    assert not any(".revisiones-" in k for k in after)
    capsys.readouterr()

    # Fallo inyectado en el segundo os.replace (preparación → revisiones/): vuelta atrás.
    real_replace = os.replace
    calls: list[str] = []

    def failing(src: Any, dst: Any) -> None:
        calls.append(Path(src).name)
        if Path(src).name == review_sink.STAGING_DIRECTORY:
            raise OSError("fallo inyectado")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing)
    before_failure = _tree(tmp_path)
    assert _import(curated, EXPORTS / "transicion.json") == 1
    assert calls == ["revisiones", review_sink.STAGING_DIRECTORY, review_sink.PREVIOUS_DIRECTORY]
    assert "FALLO 28043: no se pudo escribir revisiones/ (OSError)" in capsys.readouterr().err
    assert _tree(tmp_path) == before_failure


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
@pytest.mark.parametrize("value", ["", "true"])
def test_ca8_guarda_de_entorno(
    variable: str,
    value: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA8 (guarda de entorno): con `CI` o `GITHUB_ACTIONS` definidas, texto fijo, sale con 1 y
    no lee nada (no se construye el caso de uso)."""
    built: list[Path] = []

    def build(curated: Path, candidates: Path) -> Any:
        built.append(curated)
        raise AssertionError("no debía construirse")

    monkeypatch.setattr(main, "build_import_decisions", build)
    monkeypatch.setenv(variable, value)
    curated = tmp_path / "curated"
    assert _import(curated, EXPORTS / "doble.json") == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "la importación de decisiones del backoffice solo la lanza el fundador desde su terminal\n"
    )
    assert built == []
    assert not curated.exists()


# --- CA9 ------------------------------------------------------------------------------------


def _case_sensitive(directory: Path) -> bool:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "x").write_text("x", encoding="utf-8")
    sensitive = not (directory / "X").exists()
    (directory / "x").unlink()
    return sensitive


def test_ca9_choque_con_una_revision_heredada_de_la_misma_persona(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado un candidato de la exportación que ya tiene una revisión de la misma persona en
    `revision.json` (heredada), cuando se importa, entonces el municipio falla sin escribir y el
    mensaje nombra el `candidate_id` y pide retirar a mano la heredada; nunca se edita
    `revision.json`. Lo mismo si el alias coincide sin distinguir mayúsculas con un fichero de
    `revisiones/` de otro nombre (`Ana.json` frente a `ana`), que el lector de #237 rechazaría
    como «dos ficheros de la misma revisora» (el test se salta con su motivo en un disco que no
    distingue mayúsculas, lección de 2026-11-29)."""
    curated = tmp_path / "curated"
    _roster(curated, A, B)
    _write_json(
        curated / INE / "revision.json",
        {
            "municipio": INE,
            "revisiones": [
                {
                    "candidate_id": _cid("aprobado"),
                    "review": "aprobado",
                    "reviewed_by": A.upper(),
                    "reviewed_at": "2026-11-27T14:33:50+01:00",
                    "candidate_sha256": _sha("aprobado"),
                    "review_note": "Aprobación provisional de prueba.",
                }
            ],
        },
    )
    before = _tree(curated)
    assert _import(curated, EXPORTS / "doble.json") == 1
    err = capsys.readouterr().err
    assert f"FALLO {INE}: revision.json ya tiene una revisión heredada de la misma persona: " in err
    assert _cid("aprobado") in err
    assert "retírala a mano" in err
    assert _tree(curated) == before


@pytest.mark.parametrize("with_entries", [True, False])
def test_ca9_alias_que_solo_cambia_en_mayusculas(
    with_entries: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9 (mayúsculas): `Revisora-Sintetica-A.json` frente al alias `revisora-sintetica-a`, con
    entradas (lo detecta la lectura) y vacío (lo detecta la segunda barrera del sink)."""
    curated = tmp_path / "curated"
    directory = curated / INE / "revisiones"
    if not _case_sensitive(directory):
        pytest.skip("el disco no distingue mayúsculas en los nombres de fichero")
    _roster(curated, A, B)
    name = "Revisora-Sintetica-A"
    entries = (
        [
            {
                "candidate_id": _cid("propuesto"),
                "review": "aprobado",
                "reviewed_by": name,
                "reviewed_at": "2026-11-29T10:00:00+01:00",
                "candidate_sha256": _sha("propuesto"),
            }
        ]
        if with_entries
        else []
    )
    _write_json(directory / f"{name}.json", {"municipio": INE, "revisiones": entries})
    before = _tree(curated)
    assert _import(curated, EXPORTS / "doble.json") == 1
    err = capsys.readouterr().err
    assert "coincide sin distinguir mayúsculas" in err
    assert _tree(curated) == before


# --- CA10 -----------------------------------------------------------------------------------


def _other_reviewer(curated: Path, role: str, review: str, at: str) -> None:
    entry: dict[str, Any] = {
        "candidate_id": _cid(role),
        "review": review,
        "reviewed_by": "otra-revisora",
        "reviewed_at": at,
    }
    if review == "aprobado":
        entry["candidate_sha256"] = _sha(role)
    else:
        entry["review_note"] = "Se ve el camino."
    _write_json(
        curated / INE / "revisiones" / "otra-revisora.json",
        {"municipio": INE, "revisiones": [entry]},
    )


def test_ca10_reconcile_antes_de_escribir_y_avisos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. Dado el conjunto resultante (lo existente fusionado con lo importado), cuando
    `reconcile` lo rechaza (`InvalidCandidateReviewError`: tercera revisión sin disputa,
    desempate mal formado, más de tres…), entonces el municipio falla sin escribir con el
    mensaje de `reconcile` (que solo nombra el `candidate_id`). Si no lo rechaza pero el estado
    de un candidato exportado no es el que implica su `modalidad` (por revisiones a mano de otra
    persona), o el `regimen` de la exportación no es el de `revisoras.json`, se importa igual y
    se imprime una línea `aviso <ine>: …` con solo valores cerrados (`candidate_id`, estados,
    modalidades, regímenes)."""
    # Rechazo de reconcile: una revisión a mano posterior a un acuerdo doble = tercera sin disputa.
    curated = tmp_path / "rechazo"
    _roster(curated, A, B)
    _other_reviewer(curated, "aprobado", "rechazado", "2026-12-01T12:30:00+01:00")
    before = _tree(curated)
    assert _import(curated, EXPORTS / "doble.json") == 1
    err = capsys.readouterr().err
    assert f"FALLO {INE}: {_cid('aprobado')}: tercera revisión sin disputa previa" in err
    assert _tree(curated) == before

    # Avisos: régimen distinto y estado que no casa con la modalidad.
    curated = tmp_path / "avisos"
    _roster(curated, A, B)
    _other_reviewer(curated, "rechazado", "rechazado", "2026-11-30T10:00:00+01:00")
    assert _import(curated, EXPORTS / "transicion.json") == 0
    out = capsys.readouterr().out.splitlines()
    assert f"aviso {INE}: régimen de la exportación transicion, revisoras.json doble" in out
    assert (
        f"aviso {INE}: {_cid('aprobado')}: estado proposed modalidad -; la exportación dice simple"
    ) in out
    assert (
        f"aviso {INE}: {_cid('rechazado')}: estado rejected modalidad doble; "
        "la exportación dice simple"
    ) in out
    assert (curated / INE / "revisiones" / f"{A}.json").is_file()
