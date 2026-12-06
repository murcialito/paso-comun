"""Historia #566 — importar a `curated/indicios/` las decisiones de indicios del backoffice
(`exportacion_indicios@1`, #564; ADR de #513 §6 y §9; patrón de #418 / ADR 0094).

Todo por la CLI, con `--curated`, `--publicado` y `--revisoras` en `tmp_path` (lección de #315:
nunca los valores por defecto), sin red (`no_network`) y sin las variables de la guarda de
entorno (lección de #295). Las exportaciones salen del propio Worker (`escenarios-exportacion-
indicios.mjs`, el guion de #564) sobre la fixture SINTÉTICA de #563.
"""

import argparse
import hashlib
import json
import re
from collections.abc import Iterator
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.cli import main as cli
from parcel_intel.domain.backoffice_export import BACKOFFICE_NOTE_TEMPLATE
from parcel_intel.domain.indicio_backoffice_export import (
    INDICIO_NOT_EXPORTED_REASONS,
)
from parcel_intel.domain.indicio_package import TRAMO_ID_RE
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_C,
    fingerprint_of,
    reviewables,
)
from tests.infra.nodo_revision import WORKER, node_eval_json, run_node_script
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
INE = "28043"
A, B, T = "revisora-a", "revisora-b", "murcialito"
SENTINEL = "CENTINELA566"
ROLES = (
    "simple",
    "doble",
    "desempate",
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
)
# Los tres escenarios que el Worker exporta usan tramos reales de la fixture (con sus huellas
# reales); el resto, ids y huellas inventados.
REAL = {"simple": ID_A, "doble": ID_B, "desempate": ID_C}


@pytest.fixture(autouse=True)
def _sin_red_ni_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


@cache
def _worker() -> dict[str, Any]:
    tramos = {
        role: {
            "id": REAL.get(role, f"{i + 1:016x}"),
            "sha": fingerprint_of(REAL[role]) if role in REAL else f"{i + 1:x}" * 64,
        }
        for i, role in enumerate(ROLES)
    }
    argument = {"tramos": tramos, "alias": {"a": A, "b": B, "t": T}}
    result: dict[str, Any] = json.loads(
        run_node_script(
            WORKER / "test" / "escenarios-exportacion-indicios.mjs", json.dumps(argument)
        )
    )
    return result


def _tree(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


def _digest(directory: Path) -> str:
    sha = hashlib.sha256()
    for name, data in _tree(directory).items():
        sha.update(name.encode() + b"\0" + data + b"\0")
    return sha.hexdigest()


def _setup(tmp_path: Path, *roster: str) -> Path:
    """Árbol publicado y régimen en `tmp_path`; devuelve la raíz de `curated/indicios`."""
    write_published(tmp_path / "pub")
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": list(roster), "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    return tmp_path / "curated" / "indicios"


def _write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _run(
    tmp_path: Path,
    curated: Path,
    *entries: Path,
    municipios: tuple[str, ...] = (INE,),
    extra: tuple[str, ...] = (),
) -> int:
    argv = ["importar-decisiones-indicios"]
    for code in municipios:
        argv += ["--municipio", code]
    for entry in entries:
        argv += ["--entrada", str(entry)]
    argv += [
        "--curated",
        str(curated),
        "--publicado",
        str(tmp_path / "pub"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
        *extra,
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    return int(args.func(args))


def _listing(tmp_path: Path, curated: Path, capsys: pytest.CaptureFixture[str]) -> str:
    args = cli._build_parser().parse_args(
        [
            "revision-indicios",
            "--municipio",
            INE,
            "--publicado",
            str(tmp_path / "pub"),
            "--curated",
            str(curated),
            "--revisoras",
            str(tmp_path / "revisoras.json"),
        ]
    )
    capsys.readouterr()
    code = int(args.func(args))
    out, err = capsys.readouterr()
    assert code == 0, err
    return out


def _export_file(tmp_path: Path, role: str = "simple", name: str = "e.json") -> Path:
    return _write(tmp_path / name, _worker()[role]["exportacion"])


def test_ca1_importa_y_el_lector_de_565_da_el_estado_de_la_modalidad(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un `exportacion_indicios@1` válido (generado con los escenarios de
    `infra/revision-worker/test/escenarios-exportacion-indicios.mjs` de #564), cuando el
    fundador ejecuta `importar-decisiones-indicios --municipio <ine> --entrada <fichero>`,
    entonces escribe `curated/indicios/<ine>/revisiones/<alias>.json` con `reviewed_by` = alias,
    `reviewed_at` = `decidido_en` con `+00:00`, `huella_sha256` = `tramo_sha256`, `indicio` = el
    de la feature publicada actual, y `review_note` = el texto fijo con el `decision_id` en todo
    `rechazado` y en el desempate; el resultado lo lee el lector de #565 y `revision-indicios`
    da el estado que dice la `modalidad`."""
    expected = {
        "simple": ("aprobado", "simple", (A,), ()),
        "doble": ("aprobado", "doble", (A, B), ()),
        "desempate": ("rechazado", "desempate", (A, B, T), ("rechazado",)),
    }
    published = {item.tramo_id: item.indicio for item in reviewables()}
    for role, (status, mode, aliases, _) in expected.items():
        curated = _setup(tmp_path / role, *((A, B) if role != "simple" else ()))
        export = _worker()[role]["exportacion"]
        path = _export_file(tmp_path / role, role)
        assert _run(tmp_path / role, curated, path) == 0, role
        files = sorted(p.stem for p in (curated / INE / "revisiones").iterdir())
        assert files == sorted(aliases), role
        decisions = {d["revisora"]: d for d in export["decisiones"]}
        tramo = REAL[role]
        for alias in aliases:
            document = json.loads(
                (curated / INE / "revisiones" / f"{alias}.json").read_text("utf-8")
            )
            assert list(document) == ["municipio", "revisiones"] and document["municipio"] == INE
            (entry,) = document["revisiones"]
            decision = decisions[alias]
            assert entry["tramo"] == tramo and entry["indicio"] == published[tramo]
            assert entry["reviewed_by"] == alias
            assert entry["reviewed_at"] == decision["decidido_en"].replace("Z", "+00:00")
            assert entry["huella_sha256"] == decision["tramo_sha256"] == fingerprint_of(tramo)
            if decision["decision"] == "rechazado" or mode == "desempate":
                assert entry["review_note"] == BACKOFFICE_NOTE_TEMPLATE.format(
                    decision_id=decision["decision_id"]
                )
            else:
                assert "review_note" not in entry
        reviews = CuratedIndicioReviewFiles(curated, tmp_path / role / "revisoras.json").reviews(
            INE
        )
        assert len(reviews.reviews) == len(aliases)
        out = _listing(tmp_path / role, curated, capsys)
        line = next(x for x in out.splitlines() if x.startswith(f"  {tramo} "))
        assert f"{status} revision={mode}" in line, (role, line)


def _import_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], data: bytes, *extra: str
) -> tuple[str, Path]:
    curated = _setup(tmp_path)
    path = tmp_path / "mala.json"
    path.write_bytes(data)
    before = _tree(curated)
    capsys.readouterr()
    assert _run(tmp_path, curated, path) == 1
    assert _tree(curated) == before == {}
    return capsys.readouterr().err, path


def _mutated(path: list[str | int], value: object) -> bytes:
    document = json.loads(json.dumps(_worker()["doble"]["exportacion"]))
    target: Any = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return json.dumps(document).encode("utf-8")


def test_ca2_fichero_no_valido_se_rechaza_entero_sin_repetir_valores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un fichero no válido (más de 2.000.000 bytes, no UTF-8, clave duplicada o fuera
    de lista —también `nota`—, un `@` fuera del valor de `esquema`, forma de referencia catastral
    o localizador, decisión `dudoso`, instante mal formado, `tramo_id` que no cumple
    `TRAMO_ID_RE`, `modalidad` incoherente, `resumen` que no cuadra, municipio que no casa),
    cuando se importa, entonces se rechaza entero antes de escribir nada, nombrando campo y
    posición sin repetir el valor."""
    valid = json.dumps(_worker()["doble"]["exportacion"]).encode("utf-8")
    cases: dict[str, tuple[bytes, str]] = {
        "tamaño": (valid + b" " * 2_000_000, "pasa de 2000000 bytes"),
        "utf8": (b"\xff" + valid, "no es UTF-8"),
        "duplicada": (
            valid.replace(b'"municipio"', b'"municipio": "28043", "municipio"', 1),
            "una clave JSON está repetida",
        ),
        "clave de más": (_mutated(["extra"], SENTINEL), "1 claves desconocidas"),
        "nota": (
            _mutated(["decisiones", 0, "nota"], SENTINEL),
            "decisión 1: 1 claves desconocidas",
        ),
        "arroba": (_mutated(["decisiones", 0, "revisora"], f"{SENTINEL}@x.org"), "contiene una @"),
        "referencia": (
            _mutated(["decisiones", 0, "revisora"], "1234567VK1234S0001WX"),
            "referencia catastral",
        ),
        "dudoso": (_mutated(["decisiones", 0, "decision"], "dudoso"), "decisión 1: decision no"),
        "instante": (
            _mutated(["decisiones", 1, "decidido_en"], SENTINEL),
            "decisión 2: decidido_en no tiene la forma",
        ),
        "tramo_id": (
            _mutated(["decisiones", 0, "tramo_id"], f"{SENTINEL}-0"),
            "decisión 1: tramo_id no cumple",
        ),
        "modalidad": (
            _mutated(["decisiones", 0, "modalidad"], "simple"),
            "modalidades distintas",
        ),
        "resumen": (
            _mutated(["resumen", "decisiones_exportadas"], 9),
            "decisiones_exportadas no cuadra",
        ),
    }
    for name, (data, message) in cases.items():
        folder = tmp_path / re.sub(r"\W", "_", name)
        err, _ = _import_failure(folder, capsys, data)
        assert message in err, (name, err)
        assert SENTINEL not in err, name
        assert err.startswith("FALLO entrada 1:"), name
    # Municipio que no casa con --municipio.
    folder = tmp_path / "municipio"
    curated = _setup(folder)
    path = _write(folder / "e.json", json.loads(valid))
    capsys.readouterr()
    assert _run(folder, curated, path, municipios=("28044",)) == 1
    assert "municipio no coincide con --municipio" in capsys.readouterr().err
    assert _tree(curated) == {}


def test_ca3_huella_distinta_o_tramo_que_ya_no_esta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dada una decisión cuya huella no es la actual o sobre un `tramo_id` que ya no está
    en el fichero publicado (o sin fichero publicado), cuando se importa, entonces falla el
    municipio nombrando los `tramo_id` afectados, ordenados, sin huellas ni valores, y pide
    volver a armar, decidir y exportar."""
    document = json.loads(json.dumps(_worker()["doble"]["exportacion"]))
    stale_sha = "e" * 64
    for decision in document["decisiones"]:
        decision["tramo_sha256"] = stale_sha
    curated = _setup(tmp_path)
    path = _write(tmp_path / "caducada.json", document)
    capsys.readouterr()
    assert _run(tmp_path, curated, path) == 1
    err = capsys.readouterr().err
    assert f"FALLO {INE}: huella distinta de la del fichero publicado: {ID_B}; " in err
    assert err.rstrip().endswith("vuelve a armar el backoffice, decidir y exportar")
    assert stale_sha not in err and fingerprint_of(ID_B) not in err
    assert _tree(curated) == {}

    # Un tramo que ya no está publicado: se quita del fichero publicado.
    folder = tmp_path / "ausente"
    curated = _setup(folder)
    published = folder / "pub" / "discrepancias" / f"{INE}.geojson"
    data = json.loads(published.read_text("utf-8"))
    data["features"] = [f for f in data["features"] if f["id"] != ID_B]
    published.write_text(json.dumps(data), encoding="utf-8")
    path = _export_file(folder, "doble")
    capsys.readouterr()
    assert _run(folder, curated, path) == 1
    assert f"tramos que ya no están publicados: {ID_B}; vuelve a armar" in capsys.readouterr().err
    assert _tree(curated) == {}

    # Sin fichero publicado.
    folder = tmp_path / "sin_fichero"
    curated = _setup(folder)
    (folder / "pub" / "discrepancias" / f"{INE}.geojson").unlink()
    path = _export_file(folder, "doble")
    capsys.readouterr()
    assert _run(folder, curated, path) == 1
    err = capsys.readouterr().err
    assert f"tramos que ya no están publicados: {ID_B}; vuelve a armar" in err
    assert _tree(curated) == {}


def test_ca4_reimportacion_fusion_y_todo_o_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada una reimportación, cuando se fusiona por (alias, tramo), entonces nueva / sin
    cambios / actualizada / conservada (con aviso) / fallo con el mismo instante y distinta,
    como el ADR 0094 §5; el mismo fichero dos veces da los mismos bytes y no reescribe; un fallo
    deja `revisiones/` como estaba (todo o nada por municipio, zonas temporales siempre
    borradas, `.revisiones-anterior/` sin destino = fallo que pide devolverlo a mano)."""
    curated = _setup(tmp_path, A, B)
    path = _export_file(tmp_path, "doble")
    capsys.readouterr()
    assert _run(tmp_path, curated, path) == 0
    assert "nuevas=2 actualizadas=0 sin_cambios=0 conservadas=0" in capsys.readouterr().out
    first = _tree(curated)
    mtimes = {p.name: p.stat().st_mtime_ns for p in (curated / INE / "revisiones").iterdir()}
    assert _run(tmp_path, curated, path) == 0
    out = capsys.readouterr().out
    assert "0 ficheros" in out and "sin_cambios=2" in out
    assert _tree(curated) == first
    assert {
        p.name: p.stat().st_mtime_ns for p in (curated / INE / "revisiones").iterdir()
    } == mtimes
    assert sorted(p.name for p in (curated / INE).iterdir()) == ["revisiones"]

    document = json.loads(path.read_text("utf-8"))
    original_instant = next(d for d in document["decisiones"] if d["revisora"] == A)["decidido_en"]
    day_later = (
        datetime.fromisoformat(original_instant.replace("Z", "+00:00")) + timedelta(days=1)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    two_days = (
        datetime.fromisoformat(original_instant.replace("Z", "+00:00")) + timedelta(days=2)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    def altered(instant: str, decision: str | None = None) -> Path:
        copy = json.loads(json.dumps(document))
        copy["exportado_en"] = two_days
        for d in copy["decisiones"]:
            if d["revisora"] == A:
                d["decidido_en"] = instant
            if decision is not None:
                d["decision"] = decision
        return _write(tmp_path / "otra.json", copy)

    # actualizada: la exportada es posterior a la guardada.
    assert _run(tmp_path, curated, altered(day_later)) == 0
    assert "actualizadas=1" in capsys.readouterr().out
    # conservada: ahora la guardada es posterior a la exportada original, con aviso.
    assert _run(tmp_path, curated, path) == 0
    out = capsys.readouterr().out
    assert "conservadas=1" in out
    assert f"aviso {INE}: {ID_B}: revisiones/{A}.json tiene una entrada posterior" in out
    # fallo: mismo instante y distinta -> sin escribir.
    before = _tree(curated)
    assert _run(tmp_path, curated, altered(day_later, "rechazado")) == 1
    err = capsys.readouterr().err
    assert "entrada de revisiones/ distinta con el mismo instante que la exportada" in err
    assert _tree(curated) == before

    # `.revisiones-anterior/` sin destino: falla pidiendo devolverlo a mano.
    folder = tmp_path / "cortada"
    curated = _setup(folder, A, B)
    (curated / INE / ".revisiones-anterior").mkdir(parents=True)
    before = _tree(curated)
    assert _run(folder, curated, _export_file(folder, "doble")) == 1
    assert "devuélvelo a mano" in capsys.readouterr().err
    assert _tree(curated) == before


def test_ca5_se_niega_con_ci_o_bajo_candidatos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado `CI` o `GITHUB_ACTIONS` definidas (aunque vacías), cuando se ejecuta, entonces
    se niega con el texto fijo y sale con 1 sin leer nada; dado `--curated` igual a un
    directorio `candidatos` o dentro de él, entonces sale con 1 sin escribir."""
    curated = _setup(tmp_path, A, B)
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.setenv(name, "")
        capsys.readouterr()
        # La entrada no existe: si se leyera, el mensaje sería otro.
        assert _run(tmp_path, curated, tmp_path / "no-existe.json") == 1
        out, err = capsys.readouterr()
        assert out == "" and err.strip() == cli.IMPORT_INDICIO_DECISIONS_REFUSAL
        monkeypatch.delenv(name)
    path = _export_file(tmp_path, "doble")
    for forbidden in (
        tmp_path / "curated" / "candidatos",
        tmp_path / "curated" / "candidatos" / "indicios",
    ):
        capsys.readouterr()
        assert _run(tmp_path, forbidden, path) == 1
        assert "candidatos" in capsys.readouterr().err
        assert not forbidden.exists()
    assert _tree(curated) == {}


def test_ca6_los_candidatos_no_cambian_y_los_esquemas_no_se_mezclan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dados los candidatos, cuando se importan decisiones de indicios, entonces ningún
    fichero bajo `curated/candidatos/` cambia (se comprueba por sha256 del árbol antes y
    después) y los tests de `importar-decisiones`, `revision-candidatos` y `publicar-candidatos`
    pasan sin tocar sus aserciones; `importar-decisiones` rechaza un `exportacion_indicios@1` y
    `importar-decisiones-indicios` un `exportacion@1`, por esquema."""
    curated = _setup(tmp_path, A, B)
    candidates = tmp_path / "curated" / "candidatos"
    _write(candidates / INE / "revision.json", {"municipio": INE, "revisiones": []})
    _write(candidates / INE / "revisiones" / f"{A}.json", {"municipio": INE, "revisiones": []})
    (candidates / "revisoras.json").write_bytes((tmp_path / "revisoras.json").read_bytes())
    before = _digest(candidates)
    assert _run(tmp_path, curated, _export_file(tmp_path, "doble")) == 0
    assert _digest(candidates) == before
    assert (curated / INE / "revisiones" / f"{A}.json").is_file()

    # Esquemas cruzados.
    capsys.readouterr()
    legacy = ROOT / "tests" / "fixtures" / "backoffice" / "exportaciones" / "doble.json"
    assert _run(tmp_path, curated, legacy) == 1
    assert "esquema no reconocido (se espera exportacion_indicios@1)" in capsys.readouterr().err
    args = cli._build_parser().parse_args(
        [
            "importar-decisiones",
            "--municipio",
            INE,
            "--entrada",
            str(_export_file(tmp_path, "doble", "indicios.json")),
            "--curated",
            str(tmp_path / "otro-candidatos"),
            "--entrada-candidatos",
            str(tmp_path / "interno"),
        ]
    )
    assert int(args.func(args)) == 1
    assert "esquema no reconocido (se espera exportacion@1)" in capsys.readouterr().err
    assert not (tmp_path / "otro-candidatos").exists()
    assert _digest(candidates) == before


def test_ca7_constantes_iguales_a_las_del_worker() -> None:
    """CA7. Dadas las constantes, cuando se comparan con `node_eval_json` (lección de #463),
    entonces la regex del `tramo_id` y `MOTIVOS_INDICIOS` del Worker (#564) son `TRAMO_ID_RE` y
    `INDICIO_NOT_EXPORTED_REASONS` de Python."""
    worker = node_eval_json(
        'import { MOTIVOS_INDICIOS, TRAMO_ID_RE } from "./src/colecciones.js";'
        "process.stdout.write(JSON.stringify({m: MOTIVOS_INDICIOS, r: TRAMO_ID_RE.source,"
        " f: TRAMO_ID_RE.flags}));"
    )
    assert isinstance(worker, dict)
    assert worker["m"] == list(INDICIO_NOT_EXPORTED_REASONS)
    assert (worker["r"], worker["f"]) == (TRAMO_ID_RE.pattern, "")


def test_ca8_lo_comun_vive_en_review_import_y_los_mensajes_de_candidatos_no_cambian() -> None:
    """CA8. Dado que la lógica común con los candidatos se extrae (coherencia de la `modalidad` y
    fusión por instante) a `domain/review_import.py` sobre un `Protocol`, cuando corren los tests
    de #418, entonces pasan sin tocar sus aserciones y los mensajes de candidatos son byte a
    byte los de antes."""
    from datetime import UTC, datetime

    from parcel_intel.domain import backoffice_export, indicio_backoffice_export, review_import
    from parcel_intel.domain.backoffice_export import (
        BackofficeExport,
        ExportedDecision,
        ExportSummary,
        InvalidBackofficeExportError,
    )

    assert vars(backoffice_export)["merge_by_instant"] is vars(review_import)["merge_by_instant"]
    assert vars(backoffice_export)["check_export_mode"] is vars(review_import)["check_export_mode"]
    assert (
        vars(indicio_backoffice_export)["merge_by_instant"]
        is vars(review_import)["merge_by_instant"]
    )
    assert (
        vars(indicio_backoffice_export)["check_export_mode"]
        is vars(review_import)["check_export_mode"]
    )
    assert hasattr(review_import.ExportedReviewDecision, "_is_protocol")
    # Fuente: el cuerpo ya no repite la tabla de modalidades.
    source = (ROOT / "src" / "parcel_intel" / "domain" / "backoffice_export.py").read_text("utf-8")
    assert "desempate sin disputa previa" not in source

    def decision(who: str, hour: int, mode: str = "doble") -> ExportedDecision:
        return ExportedDecision(
            "a1b2c3d4e5f60718",
            "a" * 64,
            "aprobado",
            who,
            datetime(2026, 12, 1, hour, tzinfo=UTC),
            "d000000000000001",
            mode,  # type: ignore[arg-type]
        )

    reasons = tuple((r, 0) for r in backoffice_export.NOT_EXPORTED_REASONS)
    with pytest.raises(InvalidBackofficeExportError) as error:
        BackofficeExport(
            INE,
            datetime(2026, 12, 2, tzinfo=UTC),
            "doble",
            (decision("a", 9), decision("b", 10, "simple")),
            ExportSummary(1, 1, 2, reasons),
        )
    assert str(error.value) == (
        "a1b2c3d4e5f60718: las decisiones del candidato tienen modalidades distintas"
    )


def test_ca9_runbook_y_claude_md_documentan_el_comando_y_ningun_workflow_lo_ejecuta() -> None:
    """CA9. Dado el repo, entonces `docs/runbook-backoffice.md` documenta exportar e importar
    indicios y `CLAUDE.md` el comando; ningún workflow ni agente autónomo lo ejecuta."""
    runbook = (ROOT / "docs" / "runbook-backoffice.md").read_text("utf-8")
    assert "importar-decisiones-indicios" in runbook
    assert "/api/indicios/exportar" in runbook
    assert "exportacion_indicios@1" in runbook
    claude = (ROOT / "docs" / "comandos.md").read_text("utf-8")
    assert "importar-decisiones-indicios" in claude
    for workflow in sorted((ROOT / ".github").rglob("*.yml")):
        assert "importar-decisiones-indicios" not in workflow.read_text("utf-8"), workflow.name
    for agent in sorted((ROOT / ".claude" / "agents").glob("*.md")):
        text = agent.read_text("utf-8")
        assert "importar-decisiones-indicios" not in text, agent.name


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca10_colmenar_real_pendiente_local(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. [integración local] Dados los indicios reales de Colmenar de Oreja, cuando el
    fundador genera los paquetes (#563), arma y despliega el backoffice con la ficha (hermana de
    interfaz), decide, exporta e importa, entonces se revisan indicios de extremo a extremo hasta
    `curated/` y `revision-indicios` lo lista; queda `pendiente-local` en la issue. Se pasa con
    `uv run pytest -m "acceptance and integration" tests/acceptance/test_historia_566.py`
    teniendo la exportación en `data/raw/backoffice/exportacion_indicios_28043.json`."""
    export = ROOT / "data" / "raw" / "backoffice" / f"exportacion_indicios_{INE}.json"
    published = ROOT / "site" / "datos" / "discrepancias" / f"{INE}.geojson"
    if not export.is_file() or not published.is_file():
        pytest.skip("falta la exportación real o el fichero publicado de 28043")
    curated = tmp_path / "curated" / "indicios"
    args = cli._build_parser().parse_args(
        [
            "importar-decisiones-indicios",
            "--municipio",
            INE,
            "--entrada",
            str(export),
            "--curated",
            str(curated),
            "--publicado",
            str(ROOT / "site" / "datos"),
            "--revisoras",
            str(ROOT / "curated" / "candidatos" / "revisoras.json"),
        ]
    )
    assert int(args.func(args)) == 0
    listing = cli._build_parser().parse_args(
        [
            "revision-indicios",
            "--municipio",
            INE,
            "--curated",
            str(curated),
            "--publicado",
            str(ROOT / "site" / "datos"),
            "--revisoras",
            str(ROOT / "curated" / "candidatos" / "revisoras.json"),
        ]
    )
    capsys.readouterr()
    assert int(listing.func(listing)) == 0
    out = capsys.readouterr().out
    assert "aprobado" in out or "rechazado" in out
