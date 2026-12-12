"""Historia #775: importar a `curated/franjas/` las decisiones de franjas exportadas del
backoffice (`exportacion_franjas@1`, #773; ADR de #769, hija E; patrón de #566).

Todo por la CLI, con `--curated`, `--revisoras` y las huellas en `tmp_path` (lección de #315:
nunca los valores por defecto), sin red y sin las variables de la guarda de entorno (lección de
#295). Las exportaciones se arman aquí con la forma que da el Worker de #773; los ids y las
huellas salen del mundo sintético de #534.
"""

import argparse
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.backoffice_export import BACKOFFICE_NOTE_TEMPLATE
from parcel_intel.domain.strip_review import reconcile_strips
from parcel_intel.domain.strip_review_import import STRIP_NOT_EXPORTED_REASONS
from tests.network_guard import no_network
from tests.strip_review_support import INE, WIDTH, World, current_fingerprints, make_world, use_case

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
A, B, T = "revisora-a", "revisora-b", "murcialito"
ID1, ID2 = f"{WIDTH}/2804301", f"{WIDTH}/2804303"
SENTINEL = "CENTINELA775"
D0, D1, D2, D3 = (
    "2026-12-03T08:00:00Z",
    "2026-12-03T10:00:00Z",
    "2026-12-03T11:00:00Z",
    "2026-12-04T10:00:00Z",
)
EXPORTED_AT = "2026-12-05T09:00:00Z"


@pytest.fixture(autouse=True)
def _sin_red_ni_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _sha(world: World, strip_id: str) -> str:
    signal, piece = strip_id.split("/", 1)
    return current_fingerprints(world)[(signal, piece)]


def _decision(
    strip_id: str, sha: str, who: str, decision: str, when: str, mode: str, n: int
) -> dict[str, Any]:
    return {
        "franja_id": strip_id,
        "franja_sha256": sha,
        "decision": decision,
        "revisora": who,
        "decidido_en": when,
        "decision_id": f"{n:016x}",
        "modalidad": mode,
    }


def _export(decisions: list[dict[str, Any]], regime: str = "transicion") -> dict[str, Any]:
    ids = {d["franja_id"] for d in decisions}
    return {
        "esquema": "exportacion_franjas@1",
        "municipio": INE,
        "exportado_en": EXPORTED_AT,
        "regimen": regime,
        "decisiones": decisions,
        "resumen": {
            "franjas_con_decisiones": len(ids),
            "franjas_exportadas": len(ids),
            "decisiones_exportadas": len(decisions),
            "no_exportados": {reason: 0 for reason in STRIP_NOT_EXPORTED_REASONS},
        },
    }


def _write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _tree(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


def _run(
    world: World,
    *entries: Path,
    internal: bool = True,
    extra: tuple[str, ...] = (),
    curated: Path | None = None,
) -> int:
    argv = ["importar-decisiones-franja", "--municipio", INE]
    for entry in entries:
        argv += ["--entrada", str(entry)]
    argv += ["--curated", str(curated or world.curated), "--revisoras", str(world.roster)]
    if internal:
        argv += [
            "--capas",
            str(world.derived),
            "--estrechamiento",
            str(world.width),
            "--ocupacion",
            str(world.occupation),
            "--parcela-franja",
            str(world.parcel_strip),
        ]
    argv += list(extra)
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    return int(args.func(args))


def _index(directory: Path, fingerprints: dict[str, str]) -> Path:
    """`indice_paquetes_franjas@1` mínimo en `<directory>/<ine>/indice.json`."""
    entries = [
        {
            "franja_id": strip_id,
            "senal": strip_id.split("/")[0],
            "pieza": strip_id.split("/")[1],
            "nombre": "Cañada",
            "confianza": "alta",
            "fraccion_afectada": 0.5,
            "franja_sha256": sha,
            "fichero": f"{strip_id}.json",
        }
        for strip_id, sha in sorted(fingerprints.items())
    ]
    document = {"esquema": "indice_paquetes_franjas@1", "municipio": INE, "franjas": entries}
    return _write(directory / INE / "indice.json", document)


def _state(world: World) -> Any:
    listing = use_case(world).execute([INE])[0]
    assert listing.state is not None, listing.error
    return listing.state


def test_ca1_importa_y_revision_franja_lee_el_resultado(tmp_path: Path) -> None:
    """CA1. Dada una `exportacion_franjas@1` válida, cuando se ejecuta `importar-decisiones-franja
    --municipio <ine> --entrada <fichero>`, entonces escribe `curated/franjas/<ine>/revisiones/
    <alias>.json` con `senal`, `pieza`, `review`, `reviewed_by` (= alias = nombre del fichero),
    `reviewed_at` (= `decidido_en` con `+00:00`), `huella_sha256` (= `franja_sha256`) y
    `review_note` (el texto fijo con el `decision_id` en rechazos y desempates).
    `revision-franja` lee el resultado sin cambios."""
    world = make_world(tmp_path)
    export = _export(
        [
            _decision(ID1, _sha(world, ID1), A, "aprobado", D1, "simple", 1),
            _decision(ID2, _sha(world, ID2), A, "rechazado", D2, "simple", 2),
        ]
    )
    assert _run(world, _write(tmp_path / "e.json", export)) == 0
    assert sorted(p.name for p in (world.curated / INE / "revisiones").iterdir()) == [f"{A}.json"]
    document = json.loads((world.curated / INE / "revisiones" / f"{A}.json").read_text("utf-8"))
    assert list(document) == ["municipio", "revisiones"] and document["municipio"] == INE
    approved, rejected = document["revisiones"]
    assert list(approved) == [
        "senal", "pieza", "review", "reviewed_by", "reviewed_at", "huella_sha256"
    ]  # fmt: skip
    assert approved == {
        "senal": WIDTH,
        "pieza": "2804301",
        "review": "aprobado",
        "reviewed_by": A,
        "reviewed_at": "2026-12-03T10:00:00+00:00",
        "huella_sha256": _sha(world, ID1),
    }
    assert rejected["review"] == "rechazado"
    assert rejected["review_note"] == BACKOFFICE_NOTE_TEMPLATE.format(decision_id=f"{2:016x}")
    state = _state(world)
    by_key = {i.indicio.key: i for i in state.indicios}
    assert by_key[ID1].status == "approved" and by_key[ID2].status == "rejected"
    assert state.orphans == ()


def test_ca2_huellas_del_indice_o_de_los_ficheros_internos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Las huellas se comprueban contra el índice de paquetes (`--paquetes-franjas`, ADR
    0127) o contra los ficheros internos de hoy (`--capas`, `--estrechamiento` y
    `--parcela-franja`, en local); las dos fuentes a la vez salen con 1 sin leer. Una huella
    distinta o una pieza que ya no está falla el municipio nombrando los `franja_id` ordenados,
    sin huellas. `--caducadas informar` las salta y las cuenta (#709)."""
    world = make_world(tmp_path)
    real = {ID1: _sha(world, ID1), ID2: _sha(world, ID2)}
    old, gone = "0" * 64, f"{WIDTH}/2804309"
    export = _export(
        [
            _decision(ID1, real[ID1], A, "aprobado", D1, "simple", 1),
            _decision(ID2, old, A, "aprobado", D1, "simple", 2),
            _decision(gone, "1" * 64, A, "aprobado", D1, "simple", 3),
        ]
    )
    path = _write(tmp_path / "e.json", export)
    packages = tmp_path / "paquetes"
    _index(packages, real)
    for label in ("ficheros internos", "índice"):
        use_index = label == "índice"
        extra = ("--paquetes-franjas", str(packages)) if use_index else ()
        capsys.readouterr()
        assert _run(world, path, extra=extra, internal=not use_index) == 1, label
        err = capsys.readouterr().err
        assert f"{ID2}" in err and gone in err and err.index(ID2) < err.index(gone), label
        assert old not in err and real[ID1] not in err, label
        assert not (world.curated / INE).exists(), label
        informar = (*extra, "--caducadas", "informar")
        assert _run(world, path, extra=informar, internal=not use_index) == 0, label
        out = capsys.readouterr().out
        assert "caducadas=1 ausentes=1" in out, label
        assert _state(world).indicios  # sigue leyéndose
        document = json.loads((world.curated / INE / "revisiones" / f"{A}.json").read_text("utf-8"))
        assert [e["pieza"] for e in document["revisiones"]] == ["2804301"], label
        # Para el siguiente: curated vacío
        import shutil

        shutil.rmtree(world.curated)
    # Las dos fuentes a la vez: sale con 1 sin leer (la entrada ni existe).
    capsys.readouterr()
    code = _run(
        world,
        tmp_path / "no-existe.json",
        extra=("--paquetes-franjas", str(packages)),
    )
    assert code == 1
    assert "se excluyen" in capsys.readouterr().err


def _mutated(base: dict[str, Any], path: list[str | int], value: Any) -> dict[str, Any]:
    document = json.loads(json.dumps(base))
    target: Any = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return document  # type: ignore[no-any-return]


def test_ca3_validacion_entera_antes_de_escribir_sin_repetir_valores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. La validación es entera antes de escribir y no repite valores: tope de 2.000.000
    bytes, UTF-8, claves cerradas (una `nota` se rechaza), sin `@`, referencias catastrales ni
    localizadores, solo `aprobado`/`rechazado`, `franja_id` con `STRIP_ID_RE`, `modalidad`
    coherente y `resumen` que cuadra. `importar-decisiones-indicios` rechaza un
    `exportacion_franjas@1` por su esquema, y a la inversa."""
    world = make_world(tmp_path)
    good = _export([_decision(ID1, _sha(world, ID1), A, "aprobado", D1, "simple", 1)])
    cases: dict[str, bytes | dict[str, Any]] = {
        "nota": _mutated(good, ["decisiones", 0, "nota"], SENTINEL),
        "clave de más": _mutated(good, [SENTINEL], 1),
        "decision": _mutated(good, ["decisiones", 0, "decision"], SENTINEL),
        "franja_id": _mutated(good, ["decisiones", 0, "franja_id"], f"otra/{SENTINEL}"),
        "arroba": _mutated(good, ["decisiones", 0, "revisora"], f"{SENTINEL}@x"),
        "catastral": _mutated(good, ["resumen", SENTINEL], "0123456VK1234A0001XX"),
        "modalidad": _mutated(good, ["decisiones", 0, "modalidad"], "doble"),
        "resumen": _mutated(good, ["resumen", "decisiones_exportadas"], 9),
        "esquema": _mutated(good, ["esquema"], "exportacion_indicios@1"),
        "no utf-8": b"\xff\xfe" + SENTINEL.encode(),
        "grande": b" " * 2_000_001,
    }
    for label, content in cases.items():
        path = tmp_path / "bad.json"
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            _write(path, content)
        capsys.readouterr()
        assert _run(world, path) == 1, label
        err = capsys.readouterr().err
        assert SENTINEL not in err, label
        assert not world.curated.exists(), label

    # Esquemas cruzados.
    good_path = _write(tmp_path / "good.json", good)
    args = cli._build_parser().parse_args(
        [
            "importar-decisiones-indicios",
            "--municipio",
            INE,
            "--entrada",
            str(good_path),
            "--curated",
            str(tmp_path / "ci"),
            "--publicado",
            str(tmp_path / "pub"),
            "--revisoras",
            str(world.roster),
        ]
    )
    capsys.readouterr()
    assert args.func(args) == 1
    assert "esquema no reconocido (se espera exportacion_indicios@1)" in capsys.readouterr().err
    indicios = tmp_path / "indicios.json"
    _write(indicios, {**good, "esquema": "exportacion_indicios@1"})
    assert _run(world, indicios) == 1
    assert "esquema no reconocido (se espera exportacion_franjas@1)" in capsys.readouterr().err
    assert not world.curated.exists()


def test_ca4_guardas_todo_o_nada_y_reimportacion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Las guardas son las de los otros importadores: se niega con `CI` o `GITHUB_ACTIONS`
    salvo con `GITHUB_REPOSITORY` exactamente `murcialito/paso-comun-datos`; también si
    `--curated` es o está dentro de `candidatos`, `indicios` o `campo`. Todo o nada por
    municipio (sustitución de `revisiones/` con vuelta atrás). Reimportar el mismo fichero da
    los mismos bytes, y la fusión por (alias, `franja_id`) es la de `merge_by_instant`."""
    world = make_world(tmp_path)
    path = _write(
        tmp_path / "e.json",
        _export([_decision(ID1, _sha(world, ID1), A, "aprobado", D1, "simple", 1)]),
    )
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.setenv(name, "")
        capsys.readouterr()
        assert _run(world, tmp_path / "no-existe.json") == 1
        out, err = capsys.readouterr()
        assert out == "" and err.strip() == cli.IMPORT_STRIP_DECISIONS_REFUSAL
        monkeypatch.setenv("GITHUB_REPOSITORY", "murcialito/paso-comun-datos")
        assert _run(world, path) == 0  # el workflow del repo privado
        monkeypatch.delenv("GITHUB_REPOSITORY")
        monkeypatch.delenv(name)
        shutil_rm = world.curated
        import shutil

        shutil.rmtree(shutil_rm)
    for forbidden in ("candidatos", "indicios", "campo"):
        for target in (tmp_path / forbidden, tmp_path / forbidden / "franjas"):
            capsys.readouterr()
            assert _run(world, path, curated=target) == 1
            assert forbidden in capsys.readouterr().err
            assert not target.exists()

    # Reimportar da los mismos bytes; una entrada posterior se conserva; otra anterior se actualiza.
    assert _run(world, path) == 0
    first = _tree(world.curated)
    assert _run(world, path) == 0
    assert _tree(world.curated) == first
    later = _write(
        tmp_path / "later.json",
        _export([_decision(ID1, _sha(world, ID1), A, "rechazado", D3, "simple", 3)]),
    )
    earlier = _write(
        tmp_path / "earlier.json",
        _export(
            [_decision(ID1, _sha(world, ID1), A, "rechazado", D1.replace("10", "08"), "simple", 4)]
        ),
    )
    capsys.readouterr()
    assert _run(world, later) == 0 and "actualizadas=1" in capsys.readouterr().out
    after_later = _tree(world.curated)
    assert _run(world, earlier) == 0
    assert "conservadas=1" in capsys.readouterr().out
    assert _tree(world.curated) == after_later

    # Todo o nada: un fallo al escribir deja `revisiones/` como estaba.
    import os

    real_replace = os.replace
    calls = {"n": 0}

    def failing(src: Any, dst: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("boom")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing)
    newer = _write(
        tmp_path / "newer.json",
        _export([_decision(ID2, _sha(world, ID2), A, "aprobado", D3, "simple", 5)]),
    )
    capsys.readouterr()
    assert _run(world, newer) == 1
    monkeypatch.setattr(os, "replace", real_replace)
    assert _tree(world.curated) == after_later
    assert sorted(p.name for p in (world.curated / INE).iterdir()) == ["revisiones"]


def test_ca5_resumen_y_cuerpo_pr_decisiones(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. `--resumen` escribe un `resumen_importacion@1` con importador `franjas` e ids
    `franjas/<senal>/<pieza>`, y `cuerpo-pr-decisiones` lo acepta."""
    world = make_world(tmp_path)
    export = _export(
        [
            _decision(ID1, _sha(world, ID1), A, "aprobado", D1, "simple", 1),
            _decision(ID2, "0" * 64, A, "aprobado", D1, "simple", 2),
        ]
    )
    summary = tmp_path / "out" / "resumen.json"
    assert (
        _run(
            world,
            _write(tmp_path / "e.json", export),
            extra=("--caducadas", "informar", "--resumen", str(summary)),
        )
        == 0
    )
    document = json.loads(summary.read_text("utf-8"))
    assert document["formato"] == "resumen_importacion@1"
    assert document["importador"] == "franjas"
    (municipality,) = document["municipios"]
    assert municipality["nuevas"] == 1 and municipality["caducadas"] == [f"franjas/{ID2}"]
    body = tmp_path / "cuerpo.md"
    args = cli._build_parser().parse_args(
        ["cuerpo-pr-decisiones", "--resumen", str(summary), "--commit", "a" * 40]
        + ["--salida", str(body)]
    )
    capsys.readouterr()
    assert args.func(args) == 0, capsys.readouterr().err
    assert f"franjas/{ID2}" in body.read_text("utf-8")


def test_ca6_desempate_con_tres_revisoras_da_approved_desempate(tmp_path: Path) -> None:
    """CA6. **Caso no trivial obligatorio:** un desempate (tres revisoras, régimen doble) se
    importa y `reconcile_strips` da `approved` con modalidad `desempate`."""
    world = make_world(tmp_path)
    world.write_roster([A, B])
    sha = _sha(world, ID1)
    export = _export(
        [
            _decision(ID1, sha, A, "aprobado", D1, "desempate", 1),
            _decision(ID1, sha, B, "rechazado", D2, "desempate", 2),
            _decision(ID1, sha, T, "aprobado", D3, "desempate", 3),
        ],
        regime="doble",
    )
    assert _run(world, _write(tmp_path / "e.json", export)) == 0
    assert sorted(p.stem for p in (world.curated / INE / "revisiones").iterdir()) == sorted(
        [A, B, T]
    )
    listing = use_case(world).execute([INE])[0]
    assert listing.state is not None
    item = next(i for i in listing.state.indicios if i.indicio.key == ID1)
    assert (item.status, item.mode) == ("approved", "desempate")
    again = reconcile_strips(
        INE, [i.indicio for i in listing.state.indicios], use_case(world)._reviews.reviews(INE)
    )
    assert next(i for i in again.indicios if i.indicio.key == ID1).mode == "desempate"
    note = json.loads((world.curated / INE / "revisiones" / f"{T}.json").read_text("utf-8"))
    assert note["revisiones"][0]["review_note"] == BACKOFFICE_NOTE_TEMPLATE.format(
        decision_id=f"{3:016x}"
    )


def test_motivos_de_no_exportados_iguales_a_los_del_worker() -> None:
    """Las razones de `no_exportados` son las de `MOTIVOS_INDICIOS` del Worker (#773)."""
    text = (ROOT / "infra" / "revision-worker" / "src" / "colecciones.js").read_text("utf-8")
    block = re.search(r"MOTIVOS_INDICIOS = Object\.freeze\(\[(.*?)\]\)", text, re.S)
    assert block is not None
    assert tuple(re.findall(r'"([a-z_]+)"', block.group(1))) == STRIP_NOT_EXPORTED_REASONS
