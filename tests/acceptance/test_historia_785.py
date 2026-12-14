# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #785: importar las decisiones sobre trozos retirados a
`curated/franjas/<ine>/retirados/` con `importar-decisiones-franja` (ADR 0138 §6).

Todo sintético y sin red, por la CLI y con `--curated`, `--revisoras` y las huellas en `tmp_path`.
El mundo es el de #783 (una pieza con señal de parcela media y dos trozos retirados dentro de
ella); las huellas salen del índice de `paquete-franjas --retirados`.
"""

import argparse
import json
import os
import re
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.backoffice_export import BACKOFFICE_NOTE_TEMPLATE
from parcel_intel.domain.withdrawn_strip_review import (
    WITHDRAWN_STRIP_ID_RE,
    reconcile_withdrawn_strips,
)
from tests.acceptance.test_historia_775 import _decision, _export, _tree, _write
from tests.acceptance.test_historia_783 import IN_X2, NO_WIDTH, _index, _trozo, _world
from tests.acceptance.test_historia_783 import _run as _packages
from tests.network_guard import no_network
from tests.strip_publication_support import (
    make_publication_world,
    published_of,
    run,
    site_of,
    withdrawn_of,
    write_withdrawn,
)
from tests.strip_review_support import INE, World, parcel_strip_report, width_text

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
A, B, T = "revisora-a", "revisora-b", "murcialito"
PIECE = "2804302-2"
STRIP = f"parcela_en_franja/{PIECE}"
R1, R2 = f"retirado/{PIECE}/1", f"retirado/{PIECE}/2"
SECOND = ((465310.0, 4441010.0), (465390.0, 4441010.0))
D1, D2, D3 = "2026-12-03T10:00:00Z", "2026-12-03T11:00:00Z", "2026-12-04T10:00:00Z"


@pytest.fixture(autouse=True)
def _sin_red_ni_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _with_strips(world: World, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    """Deja dos trozos en la pieza con señal y devuelve las huellas del índice de paquetes."""
    write_withdrawn(world, (_trozo(IN_X2), _trozo(SECOND)))
    status, _, err, out = _packages(world, capsys)
    assert status == 0, err
    entries = _index(out)["franjas"]
    return {e["franja_id"]: e["franja_sha256"] for e in entries}


def _run(
    world: World,
    *entries: Path,
    packages: Path | None = None,
    extra: tuple[str, ...] = (),
    curated: Path | None = None,
) -> int:
    argv = ["importar-decisiones-franja", "--municipio", INE]
    for entry in entries:
        argv += ["--entrada", str(entry)]
    argv += ["--curated", str(curated or world.curated), "--revisoras", str(world.roster)]
    if packages is not None:
        argv += ["--paquetes-franjas", str(packages)]
    else:
        argv += [
            "--capas", str(world.derived),
            "--estrechamiento", str(world.width),
            "--ocupacion", str(world.occupation),
            "--parcela-franja", str(world.parcel_strip),
            "--retirados", str(withdrawn_of(world)),
            "--publicado", str(published_of(world)),
        ]  # fmt: skip
    args: argparse.Namespace = cli._build_parser().parse_args([*argv, *extra])
    return int(args.func(args))


def _document(world: World, directory: str, who: str) -> dict[str, Any]:
    path = world.curated / INE / directory / f"{who}.json"
    loaded: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return loaded


def _mixed(shas: dict[str, str]) -> dict[str, Any]:
    return _export(
        [
            _decision(STRIP, shas[STRIP], A, "aprobado", D1, "simple", 1),
            _decision(R1, shas[R1], A, "aprobado", D1, "simple", 2),
            _decision(R2, shas[R2], A, "rechazado", D2, "simple", 3),
        ]
    )


@pytest.mark.parametrize("source", ["ficheros internos", "índice"])
def test_ca1_franjas_a_revisiones_y_trozos_a_retirados(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str
) -> None:
    """CA1. Dada una `exportacion_franjas@1` con franjas y trozos retirados, cuando se importa, entonces las franjas van a `revisiones/<alias>.json` como en #775 y los trozos a `retirados/<alias>.json` (`{municipio, retirados: [{pieza, trozo, review, reviewed_by, reviewed_at, huella_sha256, review_note}]}`), en la misma PR que fusiona el fundador (ADR 0078, 0127)."""
    world = _world(tmp_path)
    shas = _with_strips(world, capsys)
    assert {STRIP, R1, R2} <= set(shas)
    packages = world.root / "paquetes" if source == "índice" else None
    path = _write(tmp_path / "e.json", _mixed(shas))
    assert _run(world, path, packages=packages) == 0, capsys.readouterr().err
    franjas = _document(world, "revisiones", A)
    assert [e["senal"] + "/" + e["pieza"] for e in franjas["revisiones"]] == [STRIP]
    withdrawn = _document(world, "retirados", A)
    assert list(withdrawn) == ["municipio", "retirados"] and withdrawn["municipio"] == INE
    approved, rejected = withdrawn["retirados"]
    assert list(approved) == [
        "pieza", "trozo", "review", "reviewed_by", "reviewed_at", "huella_sha256"
    ]  # fmt: skip
    assert approved == {
        "pieza": PIECE,
        "trozo": 1,
        "review": "aprobado",
        "reviewed_by": A,
        "reviewed_at": "2026-12-03T10:00:00+00:00",
        "huella_sha256": shas[R1],
    }
    assert list(rejected) == [*approved, "review_note"][:5] + ["huella_sha256", "review_note"]
    assert (rejected["trozo"], rejected["review"]) == (2, "rechazado")
    assert rejected["review_note"] == BACKOFFICE_NOTE_TEMPLATE.format(decision_id=f"{3:016x}")
    # Una exportación solo de trozos no crea `revisiones/`
    shutil.rmtree(world.curated)
    only = _export([_decision(R1, shas[R1], A, "aprobado", D1, "simple", 2)])
    assert _run(world, _write(tmp_path / "t.json", only), packages=packages) == 0
    assert not (world.curated / INE / "revisiones").exists()
    assert (world.curated / INE / "retirados" / f"{A}.json").is_file()


def test_ca2_publicar_y_revision_dan_los_mismos_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. **Caso no trivial obligatorio (CA3 de #770):** con un trozo aprobado y otro rechazado importados, `revision-franja`, `publicar-franja` y `publicar-discrepancias` dan los mismos bytes que sin ellos (`site/` y textos de la ficha de la vía, #730)."""
    world = make_publication_world(tmp_path)
    world.write_width(width_text({**NO_WIDTH, "2804303": ("indicio", 0.1, 0.1)}))
    world.write_parcel_strip(parcel_strip_report({PIECE: 0.3}))
    shas = _with_strips(world, capsys)
    # Una franja ya aprobada, que `publicar-franja` publica.
    from tests.strip_publication_support import approve

    world.write_reviews(T, [approve(world, T, "parcela_en_franja", PIECE)])

    def snapshot() -> tuple[dict[str, bytes], str]:
        code, _, err = run(world, capsys, withdrawn=False)
        assert code == 0, err
        args = cli._build_parser().parse_args(
            ["revision-franja", "--municipio", INE, "--curated", str(world.curated),
             "--revisoras", str(world.roster), "--capas", str(world.derived),
             "--estrechamiento", str(world.width), "--ocupacion", str(world.occupation),
             "--parcela-franja", str(world.parcel_strip)]
        )  # fmt: skip
        capsys.readouterr()
        assert args.func(args) == 0
        return _tree(site_of(world)), capsys.readouterr().out

    before = snapshot()
    assert before[0], "publicar-franja no escribió nada"
    shutil.rmtree(site_of(world))
    export = _export(
        [
            _decision(R1, shas[R1], A, "aprobado", D1, "simple", 2),
            _decision(R2, shas[R2], A, "rechazado", D2, "simple", 3),
        ]
    )
    assert _run(world, _write(tmp_path / "e.json", export)) == 0, capsys.readouterr().err
    assert (world.curated / INE / "retirados" / f"{A}.json").is_file()
    assert snapshot() == before
    # `publicar-discrepancias` y las fichas no tienen forma de leerlo: solo `paquete-franjas`
    # (cola del backoffice), el lector de `retirados/` y el importador mencionan el directorio.
    readers = sorted(
        str(p.relative_to(ROOT / "src"))
        for p in (ROOT / "src").rglob("*.py")
        if "WITHDRAWN_STRIP_REVIEWS_DIRECTORY" in p.read_text("utf-8")
        or "CuratedWithdrawnStripReviewFiles" in p.read_text("utf-8")
    )
    literals = sorted(
        str(p.relative_to(ROOT / "src"))
        for p in (ROOT / "src").rglob("*.py")
        if re.search(r"[\"']retirados[\"']", p.read_text("utf-8"))
    )
    # Excepciones: el sink y el lector del registro (clave del JSON), la constante del dominio
    # (`WITHDRAWN_STRIP_REVIEWS_DIRECTORY`) y el aviso del importador (nombre del directorio).
    assert literals == [
        "parcel_intel/adapters/curated_strips/review_sink.py",
        "parcel_intel/adapters/curated_strips/withdrawn_files.py",
        "parcel_intel/application/import_strip_decisions.py",
        "parcel_intel/domain/withdrawn_strip_review.py",
    ]
    assert readers == [
        "parcel_intel/adapters/curated_strips/__init__.py",
        "parcel_intel/adapters/curated_strips/review_sink.py",
        "parcel_intel/adapters/curated_strips/withdrawn_files.py",
        "parcel_intel/cli/main.py",
        "parcel_intel/domain/withdrawn_strip_review.py",
    ]
    main = (ROOT / "src/parcel_intel/cli/main.py").read_text("utf-8")
    users = [m.start() for m in re.finditer("CuratedWithdrawnStripReviewFiles\\(", main)]
    names = {re.findall(r"\ndef (\w+)\(", main[:i])[-1] for i in users}
    assert names == {"build_strip_packages_use_case", "build_import_strip_decisions"}


def test_ca3_huellas_caducadas_y_ausentes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Las huellas de los trozos se comprueban contra el índice de paquetes (`--paquetes-franjas`) o, en local, contra los ficheros internos (`--retirados` y `--publicado` además de los de #775). Una huella distinta o un trozo que ya no está falla el municipio nombrando los ids ordenados, sin huellas; `--caducadas informar` los salta y los cuenta."""
    world = _world(tmp_path)
    shas = _with_strips(world, capsys)
    gone = f"retirado/{PIECE}/7"
    export = _export(
        [
            _decision(R1, "0" * 64, A, "aprobado", D1, "simple", 1),
            _decision(gone, "1" * 64, A, "aprobado", D1, "simple", 2),
            _decision(R2, shas[R2], A, "aprobado", D1, "simple", 3),
        ]
    )
    path = _write(tmp_path / "e.json", export)
    for packages in (None, world.root / "paquetes"):
        label = "índice" if packages else "ficheros internos"
        capsys.readouterr()
        assert _run(world, path, packages=packages) == 1, label
        err = capsys.readouterr().err
        assert R1 in err and gone in err and err.index(R1) < err.index(gone), label
        assert "0" * 64 not in err and shas[R2] not in err and "1" * 64 not in err, label
        assert not (world.curated / INE).exists(), label
        assert _run(world, path, packages=packages, extra=("--caducadas", "informar")) == 0, label
        assert "caducadas=1 ausentes=1" in capsys.readouterr().out, label
        document = _document(world, "retirados", A)
        assert [e["trozo"] for e in document["retirados"]] == [2], label
        shutil.rmtree(world.curated)
    # Con las dos fuentes a la vez, sale con 1 sin leer.
    capsys.readouterr()
    code = _run(
        world, tmp_path / "no.json", packages=world.root / "paquetes", extra=("--retirados", "x")
    )
    assert code == 1 and "se excluyen" in capsys.readouterr().err
    # Un fichero de trozos de otra publicación: falla con su motivo fijo, sin escribir.
    write_withdrawn(world, (_trozo(IN_X2),), fingerprint="f" * 64)
    ok = _write(
        tmp_path / "ok.json", _export([_decision(R1, shas[R1], A, "aprobado", D1, "simple", 1)])
    )
    assert _run(world, ok) == 1
    assert "publicar-discrepancias" in capsys.readouterr().err and not world.curated.exists()


def test_ca4_registro_sin_localizacion_y_todo_o_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. El registro no lleva km, líneas, coordenadas ni motivos: solo `pieza` y el ordinal `trozo`. La validación (claves cerradas, sin `@`, referencias ni localizadores en la nota) y las guardas son las de #775. Todo o nada por municipio sobre `revisiones/` y `retirados/` a la vez."""
    world = _world(tmp_path)
    shas = _with_strips(world, capsys)
    assert _run(world, _write(tmp_path / "e.json", _mixed(shas))) == 0
    text = (world.curated / INE / "retirados" / f"{A}.json").read_text("utf-8")
    assert not re.search(r"km|linea|line|coord|motivo|longitud|via|\d{6}\.\d", text)
    assert set(json.loads(text)["retirados"][0]) <= {
        "pieza", "trozo", "review", "reviewed_by", "reviewed_at", "huella_sha256", "review_note",
    }  # fmt: skip
    assert WITHDRAWN_STRIP_ID_RE.fullmatch(R1)
    # Validación de #775: una clave de más, un id mal formado y una arroba rechazan el fichero entero
    base = _mixed(shas)
    mutations: tuple[Callable[[dict[str, Any]], object], ...] = (
        lambda d: d["decisiones"][1].update({"nota": "x"}),
        lambda d: d["decisiones"][1].update({"franja_id": f"retirado/{PIECE}/0"}),
        lambda d: d["decisiones"][1].update({"franja_id": f"retirado/{PIECE}/10000"}),
        lambda d: d["decisiones"][1].update({"revisora": "a@b.es"}),
        lambda d: d["decisiones"][1].update({"franja_id": f"retirado/{PIECE}/1/km"}),
    )
    for mutate in mutations:
        fresh = tmp_path / "otra"
        document = json.loads(json.dumps(base))
        mutate(document)
        capsys.readouterr()
        code = _run(world, _write(fresh / "m.json", document), curated=fresh / "curated")
        assert code == 1 and not (fresh / "curated").exists()
    # Todo o nada: un trozo caducado frena también la franja válida de la misma exportación
    stale = json.loads(json.dumps(base))
    stale["decisiones"][2]["franja_sha256"] = "2" * 64
    before = _tree(world.curated)
    shutil.rmtree(world.curated)
    assert _run(world, _write(tmp_path / "s.json", stale)) == 1
    assert not world.curated.exists()
    assert before  # el caso anterior sí escribió
    # Una guarda de #775: no escribe bajo curated/campo
    assert _run(world, tmp_path / "e.json", curated=tmp_path / "campo") == 1


def test_ca4_el_sink_sustituye_los_dos_directorios_o_ninguno(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4 (sink). Si falla la sustitución del segundo directorio, el primero vuelve a como estaba."""
    from datetime import UTC, datetime

    from parcel_intel.adapters.curated_strips.review_sink import (
        PREVIOUS_DIRECTORY,
        WITHDRAWN_PREVIOUS_DIRECTORY,
        CuratedStripReviewerFilesWriter,
    )
    from parcel_intel.domain.strip_review import StripReview
    from parcel_intel.domain.strip_review_import import (
        StripReviewerFile,
        WithdrawnStripReviewerFile,
    )
    from parcel_intel.domain.withdrawn_strip_review import WithdrawnStripReview
    from parcel_intel.ports.errors import StripReviewSinkError

    at = datetime(2026, 12, 3, 10, tzinfo=UTC)
    franja = StripReviewerFile(
        A, (StripReview("parcela_en_franja", PIECE, "approved", A, at, "a" * 64, None),)
    )
    trozo = WithdrawnStripReviewerFile(
        A, (WithdrawnStripReview(PIECE, 1, "approved", A, at, "b" * 64, None),)
    )
    writer = CuratedStripReviewerFilesWriter(tmp_path)
    base = tmp_path / INE
    (base / "revisiones").mkdir(parents=True)
    (base / "revisiones" / "otra.json").write_text("{}", encoding="utf-8")
    # Un resto de una ejecución cortada de `retirados/` frena antes de tocar nada
    (base / WITHDRAWN_PREVIOUS_DIRECTORY).mkdir()
    with pytest.raises(StripReviewSinkError):
        writer.write_reviewer_files(INE, [franja], [trozo])
    assert _tree(base / "revisiones") == {"otra.json": b"{}"}
    assert not (base / PREVIOUS_DIRECTORY).exists()
    shutil.rmtree(base / WITHDRAWN_PREVIOUS_DIRECTORY)
    # Falla el tercer `os.replace` (el de `retirados/`) y `revisiones/` vuelve a como estaba

    real, calls = os.replace, []

    def failing(src: Any, dst: Any) -> None:
        calls.append(src)
        if len(calls) == 3:
            raise OSError("simulado")
        real(src, dst)

    monkeypatch.setattr(os, "replace", failing)
    with pytest.raises(StripReviewSinkError):
        writer.write_reviewer_files(INE, [franja], [trozo])
    monkeypatch.undo()
    assert _tree(base / "revisiones") == {"otra.json": b"{}"}
    assert sorted(p.name for p in base.iterdir()) == ["revisiones"]
    writer.write_reviewer_files(INE, [franja], [trozo])
    assert sorted(p.name for p in (base / "revisiones").iterdir()) == sorted(
        [f"{A}.json", "otra.json"]
    )
    assert (base / "retirados" / f"{A}.json").is_file()
    assert sorted(p.name for p in base.iterdir()) == ["retirados", "revisiones"]


def test_ca5_resumen_y_cuerpo_de_la_pr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA5. `--resumen` da ids `franjas/retirado/<pieza>/<k>` y `cuerpo-pr-decisiones` los acepta y los presenta como «registro interno, no publica nada»."""
    world = _world(tmp_path)
    shas = _with_strips(world, capsys)
    export = _export(
        [
            _decision(STRIP, shas[STRIP], A, "aprobado", D1, "simple", 1),
            _decision(R1, "0" * 64, A, "aprobado", D1, "simple", 2),
            _decision(f"retirado/{PIECE}/9", "1" * 64, A, "aprobado", D1, "simple", 3),
        ]
    )
    summary = tmp_path / "out" / "resumen.json"
    code = _run(
        world,
        _write(tmp_path / "e.json", export),
        extra=("--caducadas", "informar", "--resumen", str(summary)),
    )
    assert code == 0, capsys.readouterr().err
    (municipality,) = json.loads(summary.read_text("utf-8"))["municipios"]
    assert municipality["caducadas"] == [f"franjas/{R1}"]
    assert municipality["ausentes"] == [f"franjas/retirado/{PIECE}/9"]
    body = tmp_path / "cuerpo.md"
    args = cli._build_parser().parse_args(
        ["cuerpo-pr-decisiones", "--resumen", str(summary), "--commit", "a" * 40]
        + ["--salida", str(body)]
    )
    capsys.readouterr()
    assert args.func(args) == 0, capsys.readouterr().err
    text = body.read_text("utf-8")
    assert f"franjas/{R1}" in text and f"franjas/retirado/{PIECE}/9" in text
    assert text.count("registro interno, no publica nada") == 2


def test_ca6_reimportar_da_los_mismos_bytes_y_el_desempate_se_reconcilia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Reimportar el mismo fichero da los mismos bytes; un desempate (tres revisoras, régimen doble) de un trozo se importa y la reconciliación de la hija A (#783) da `approved` con modalidad `desempate`."""
    from parcel_intel.adapters.curated_strips.withdrawn_files import (
        CuratedWithdrawnStripReviewFiles,
    )
    from parcel_intel.application.trail_piece_refs import trail_piece_refs
    from parcel_intel.domain.withdrawn_strip_review import associate_withdrawn_strips
    from tests.strip_review_support import use_case

    world = _world(tmp_path)
    world.write_roster([A, B])
    shas = _with_strips(world, capsys)
    export = _export(
        [
            _decision(R1, shas[R1], A, "aprobado", D1, "desempate", 1),
            _decision(R1, shas[R1], B, "rechazado", D2, "desempate", 2),
            _decision(R1, shas[R1], T, "aprobado", D3, "desempate", 3),
        ],
        regime="doble",
    )
    path = _write(tmp_path / "e.json", export)
    assert _run(world, path) == 0, capsys.readouterr().err
    first = _tree(world.curated)
    assert sorted(first) == sorted(
        [INE, f"{INE}/retirados", *(f"{INE}/retirados/{who}.json" for who in (A, B, T))]
    )
    assert _run(world, path) == 0
    assert _tree(world.curated) == first
    assert "retirados" in "".join(first) and "revisiones" not in "".join(first)
    # La reconciliación de #783 sobre lo importado
    uc = use_case(world)
    listing = uc.execute([INE])[0]
    assert listing.state is not None
    from parcel_intel.adapters.withdrawn_pieces_files import JsonWithdrawnPiecesReader

    stored = JsonWithdrawnPiecesReader(withdrawn_of(world)).read(INE)
    assert stored is not None
    refs = trail_piece_refs(uc._pieces, uc._layers, INE)
    association = associate_withdrawn_strips(
        INE, stored, refs, [i.indicio for i in listing.state.indicios]
    )
    reviews = CuratedWithdrawnStripReviewFiles(world.curated, world.roster).reviews(INE)
    state = reconcile_withdrawn_strips(INE, association.strips, reviews)
    item = next(i for i in state.strips if i.strip.key == R1)
    assert (item.status, item.mode) == ("approved", "desempate")
    note = _document(world, "retirados", T)["retirados"][0]["review_note"]
    assert note == BACKOFFICE_NOTE_TEMPLATE.format(decision_id=f"{3:016x}")


def test_ca4_un_resto_obsoleto_del_segundo_directorio_no_se_usa_en_el_rollback(
    tmp_path: Path,
) -> None:
    """CA4 (sink). Si falla el preparado del primer directorio, un `.retirados-anterior/` obsoleto no sustituye al `retirados/` presente."""
    from datetime import UTC, datetime

    from parcel_intel.adapters.curated_strips.review_sink import (
        STAGING_DIRECTORY,
        WITHDRAWN_PREVIOUS_DIRECTORY,
        CuratedStripReviewerFilesWriter,
    )
    from parcel_intel.domain.strip_review import StripReview
    from parcel_intel.domain.strip_review_import import (
        StripReviewerFile,
        WithdrawnStripReviewerFile,
    )
    from parcel_intel.domain.withdrawn_strip_review import WithdrawnStripReview
    from parcel_intel.ports.errors import StripReviewSinkError

    at = datetime(2026, 12, 3, 10, tzinfo=UTC)
    franja = StripReviewerFile(
        A, (StripReview("parcela_en_franja", PIECE, "approved", A, at, "a" * 64, None),)
    )
    trozo = WithdrawnStripReviewerFile(
        A, (WithdrawnStripReview(PIECE, 1, "approved", A, at, "b" * 64, None),)
    )
    base = tmp_path / INE
    (base / "retirados").mkdir(parents=True)
    (base / "retirados" / "actual.json").write_text("{}", encoding="utf-8")
    (base / WITHDRAWN_PREVIOUS_DIRECTORY).mkdir()
    (base / WITHDRAWN_PREVIOUS_DIRECTORY / "viejo.json").write_text("{}", encoding="utf-8")
    (base / STAGING_DIRECTORY).write_text("un fichero", encoding="utf-8")  # el preparado falla
    with pytest.raises(StripReviewSinkError):
        CuratedStripReviewerFilesWriter(tmp_path).write_reviewer_files(INE, [franja], [trozo])
    assert sorted(p.name for p in (base / "retirados").iterdir()) == ["actual.json"]
