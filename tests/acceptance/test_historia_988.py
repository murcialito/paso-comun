"""Historia #988 — fase `revision` de tanda, `revision-tanda` y `--tanda` en el armado del
backoffice (hija 2 de #970, ADR 0168).

La tabla del ámbito se sustituye con `monkeypatch.setattr` sobre `SCOPE_BATCHES` y
`SCOPE_MUNICIPALITIES` (`scope.py` lee sus globales en cada llamada). Datos SINTÉTICOS en
`tmp_path`: el escenario de #459 para `revision-tanda` y los paquetes de indicios sintéticos de
#563 para el armado.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import cadastre_codes, scope
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.scope import ScopeBatch, ScopeMunicipality, ScopeStage
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE as INE_ESCENARIO,
)
from tests.acceptance.test_historia_459 import pipeline  # noqa: F401
from tests.fixtures.backoffice.preparar import prepare, ready
from tests.fixtures.backoffice_indicios.generar import INE as INE_PAQUETES
from tests.fixtures.backoffice_indicios.generar import approved_mark, package_files
from tests.infra.nodo_revision import WORKER

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

BATCH = "lote-prueba"
OTHER = "lote-otro"
INE_REVIEW = "28900"
INE_OTHER = "28901"


def _entry(ine: str, name: str) -> scope.CadastreMunicipality:
    return scope.CadastreMunicipality(
        ine_code=ine,
        cadastre_code=ine,
        name=name,
        cadastre_name=name.upper(),
        status=scope.CadastreCodeStatus.VERIFIED,
        evidence="prueba",
    )


def _table(
    monkeypatch: pytest.MonkeyPatch,
    stage: ScopeStage,
    ine: str = INE_REVIEW,
    extra: tuple[tuple[str, ScopeStage, str], ...] = (),
) -> None:
    """Piloto publicado + `lote-prueba` en `stage` con `ine` (+ tandas extra)."""
    # Sin el `lote-1` real (en revisión desde #990): estos tests fijan su propia tabla.
    batches = [
        *(b for b in scope.SCOPE_BATCHES if b.batch_id != "lote-1"),
        ScopeBatch(BATCH, stage, date(2026, 12, 25), "prueba"),
    ]
    entries = [
        *(e for e in scope.SCOPE_MUNICIPALITIES if e.batch_id != "lote-1"),
        ScopeMunicipality(BATCH, _entry(ine, "Sintético")),
    ]
    for batch_id, extra_stage, extra_ine in extra:
        batches.append(ScopeBatch(batch_id, extra_stage, date(2026, 12, 25), "prueba"))
        entries.append(ScopeMunicipality(batch_id, _entry(extra_ine, "Otro")))
    monkeypatch.setattr(scope, "SCOPE_BATCHES", tuple(batches))
    monkeypatch.setattr(scope, "SCOPE_MUNICIPALITIES", tuple(entries))
    monkeypatch.setattr(cadastre_codes, "PREPARATION_CADASTRE_MUNICIPALITIES", ())


def _parse(*argv: str) -> argparse.Namespace:
    return cli._build_parser().parse_args(list(argv))


def _write_review_packages(root: Path, ine: str) -> None:
    for relative, data in package_files().items():
        target = root / ine / relative.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _redistributable_copy(pipeline: dict[str, Path], where: Path) -> dict[str, Path]:  # noqa: F811
    """El escenario de #459 con las capas derivadas copiadas a `where` y marcadas como
    redistribuibles (las del escenario son «solo uso interno» y `publicar-capas` las rechaza)."""
    derived = where / "derived"
    shutil.copytree(pipeline["derived"], derived)
    for layer in ("camino_actual", "vias_pecuarias"):
        path = derived / layer / f"{INE_ESCENARIO}.geojson"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["properties"]["procedencia"]["redistribucion"] = "publicable"
        document["properties"]["nombre_municipio"] = "Colmenar de Oreja"
        path.write_text(json.dumps(document), encoding="utf-8")
    return {**pipeline, "derived": derived}


def _review_argv(pipeline: dict[str, Path], salida: Path, tanda: str = BATCH) -> list[str]:  # noqa: F811
    p = pipeline
    options = {
        "--entrada": p["publicable"],
        "--interno": p["interno"],
        "--comparacion": p["comparacion"],
        "--capas": p["derived"],
        "--curated-historico": p["base"] / "sin_curated_historico",
        "--cache-historico": p["base"] / "sin_cache_historico",
        "--curated-vias": p["base"] / "sin_curated_vias",
        "--tramos": p["tramos"],
        "--zona-edificada": p["zona_edificada"],
        "--planeamiento-trozos": p["planeamiento_trozos"],
        "--red-ign-trozos": p["red_ign_trozos"],
        "--revisiones-indicios": p["base"] / "sin_revisiones",
        "--revisoras": p["base"] / "sin_revisoras.json",
        "--campo": p["base"] / "sin_campo",
        "--salida": salida,
    }
    argv = ["revision-tanda", "--tanda", tanda]
    for key, path in options.items():
        argv += [key, str(path)]
    return argv


def test_ca1_revision_tanda_escribe_todo_bajo_la_salida(
    pipeline: dict[str, Path],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA1. Dada una tanda en `revision` (en tests, una tabla sustituida con `monkeypatch.setattr` sobre `SCOPE_BATCHES` y `SCOPE_MUNICIPALITIES`, con fixtures sintéticas en `tmp_path`), cuando se ejecuta `revision-tanda --tanda <id> --salida <tmp>/revision`, entonces escribe en `<salida>/datos/{discrepancias,vias_pecuarias,camino_actual}/<ine>.geojson` (con su `.procedencia.json`), `<salida>/revisables/`, `<salida>/cruces/`, `<salida>/trozos_retirados/` y `<salida>/paquetes_indicios/<ine>/`, y nada fuera de `<salida>`. Con `--salida` bajo `site/`, `curated/` o `infra/` sale con 1 sin escribir nada."""
    _table(monkeypatch, ScopeStage.REVIEW, ine=INE_ESCENARIO)
    salida = tmp_path / "revision"
    inputs = _redistributable_copy(pipeline, tmp_path / "entradas")
    capsys.readouterr()
    args = _parse(*_review_argv(inputs, salida))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    assert code == 0, err
    ine = INE_ESCENARIO
    for layer in ("discrepancias", "vias_pecuarias", "camino_actual"):
        assert (salida / "datos" / layer / f"{ine}.geojson").is_file(), layer
        assert (salida / "datos" / layer / f"{ine}.geojson.procedencia.json").is_file(), layer
    for directory in ("revisables", "cruces", "trozos_retirados"):
        assert (salida / directory).is_dir(), directory
    assert (salida / "paquetes_indicios" / ine / "indice.json").is_file()
    assert f"{ine}:" in out
    # Nada fuera de la salida: ni en las entradas ni en `site/`, `curated/` o `infra/`.
    assert {p.name for p in tmp_path.iterdir()} == {"entradas", "revision"}
    for name in ("site", "curated"):
        assert not (tmp_path / name).exists()
    for forbidden in ("site/datos/x", "curated/x", "infra/x"):
        target = Path(forbidden).parent / "revision"
        bad = _parse(*_review_argv(inputs, target))
        assert bad.func(bad) == 1
        assert not target.exists()
        assert "nunca bajo site/, curated/ ni infra/" in capsys.readouterr().err


def _arm_argv(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "armar-backoffice",
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / "indicios"),
        "--paquetes-indicios-revision",
        str(tmp_path / "revision"),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / "despliegue"),
        "--curated",
        str(tmp_path / "sin_curated"),
        *extra,
    ]


def _arm(capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str) -> tuple[int, str, str]:
    capsys.readouterr()
    args = _parse(*_arm_argv(tmp_path, *extra))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _prepare_packages(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Paquetes de indicios del piloto (28043) y de la tanda en revisión (28900), sintéticos."""
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())
    for relative, data in package_files().items():
        target = tmp_path / "indicios" / INE_PAQUETES / relative.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    _write_review_packages(tmp_path / "revision", INE_REVIEW)


def test_ca2_armar_con_tanda_mete_sus_paquetes_marcados_revision(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dada esa tanda con sus paquetes, cuando se ejecuta `armar-backoffice --tanda <id>`, entonces sus municipios entran en `ambito.json` con `estado: "revision"` y `colecciones: ["indicios"]`, y sus paquetes en `public/paquetes-indicios/<ine>/`, junto a los del piloto. Sin `--tanda`, no entra nada de la tanda (ni en `ambito.json`)."""
    _table(monkeypatch, ScopeStage.REVIEW)
    _prepare_packages(monkeypatch, tmp_path)
    code, out, err = _arm(capsys, tmp_path, "--municipio-indicios", INE_PAQUETES, "--tanda", BATCH)
    assert code == 0, err
    root = tmp_path / "despliegue" / "public"
    document = json.loads((root / "ambito.json").read_text(encoding="utf-8"))
    by_batch = {t["tanda"]: t for t in document["tandas"]}
    assert by_batch[BATCH]["estado"] == "revision"
    assert by_batch[BATCH]["municipios"] == [
        {
            "ine": INE_REVIEW,
            "nombre": "Sintético",
            "provincia": "Madrid",
            "comunidad": "Comunidad de Madrid",
            "colecciones": ["indicios"],
        }
    ]
    pilot = {m["ine"]: m for m in by_batch["piloto"]["municipios"]}
    assert pilot[INE_PAQUETES]["colecciones"] == ["indicios"]
    assert (root / "paquetes-indicios" / INE_REVIEW / "indice.json").is_file()
    assert (root / "paquetes-indicios" / INE_PAQUETES / "indice.json").is_file()
    assert f"revision {INE_REVIEW}:" in out
    # Sin `--tanda`: nada de la tanda, ni en `ambito.json` ni en los paquetes.
    shutil.rmtree(tmp_path / "despliegue")
    code, _, err = _arm(capsys, tmp_path, "--municipio-indicios", INE_PAQUETES)
    assert code == 0, err
    text = (root / "ambito.json").read_text(encoding="utf-8")
    assert BATCH not in text and INE_REVIEW not in text and "Sintético" not in text
    assert not (root / "paquetes-indicios" / INE_REVIEW).exists()


def _municipality_options(commands: frozenset[str]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for name, leaf in cli._leaf_parsers(cli._build_parser()):
        if name not in commands:
            continue
        for action in leaf._actions:
            for option in action.option_strings:
                if option == "--ine" or option.startswith("--municipio"):
                    found.append((name, option))
    return found


def _call_with_municipality(command: str, option: str, ine: str) -> int:
    """Lanza la hoja con `option ine`, rellenando los obligatorios con valores de prueba (la
    guarda corta antes de leer nada)."""
    parser = cli._build_parser()
    leaf = dict(cli._leaf_parsers(parser))[command]
    extra: list[str] = []
    for action in leaf._actions:
        if action.required and action.option_strings and option not in action.option_strings:
            value = (
                BATCH if action.option_strings[0] == "--tanda" else "x"
            )  # #1043: `--tanda` obligatoria
            extra += [action.option_strings[0], *([] if action.nargs == 0 else [value])]
    args = parser.parse_args([*command.split(), *extra, option, ine])
    return int(leaf.get_default("func")(args))


@pytest.mark.parametrize("stage", [ScopeStage.PREPARATION, ScopeStage.PUBLISHED])
@pytest.mark.parametrize("command", sorted(cli.REVIEW_DEPLOYMENT_COMMANDS))
def test_ca3_tanda_que_no_esta_en_revision_sale_con_2(
    command: str,
    stage: ScopeStage,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dada una tanda en `preparacion` o `publicada`, cuando se pasa a `--tanda` de `armar-backoffice`, `preparar-despliegue-backoffice` o `revision-tanda`, entonces sale con 2 y el mensaje fijo `REVIEW_SCOPE_REFUSED`."""
    _table(monkeypatch, stage)
    for name in ("armar-backoffice", "preparar-despliegue-backoffice", "revision-tanda"):
        if name != command:
            continue
        args = _parse(command, "--tanda", BATCH, "--salida", str(tmp_path / "salida"))
        capsys.readouterr()
        assert args.func(args) == 2
        assert capsys.readouterr().err.strip() == cli.REVIEW_SCOPE_REFUSED.format(
            tanda=BATCH, estado=stage.value
        )
        assert not (tmp_path / "salida").exists()


@pytest.mark.parametrize("stage", [ScopeStage.PREPARATION, ScopeStage.REVIEW])
@pytest.mark.parametrize(
    ("command", "option"), _municipality_options(cli.REVIEW_DEPLOYMENT_COMMANDS)
)
def test_ca3_municipio_de_una_tanda_sin_publicar_por_municipio_sale_con_2(
    command: str,
    option: str,
    stage: ScopeStage,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dado un municipio de una tanda en `preparacion` o en `revision`, cuando se pasa por `--municipio*` a cualquiera de ellos, entonces sale con 2 (la guarda de #963 no cambia)."""
    if stage is ScopeStage.REVIEW and command in cli.REVIEW_TANDA_MUNICIPALITY_COMMANDS:
        # #1043 (ADR 0175): en `trasladar-tanda`, `--municipio` acota la tanda en `revision`.
        pytest.skip("el municipio de una tanda en revisión es lo que acota este comando")
    _table(monkeypatch, stage)
    capsys.readouterr()
    assert _call_with_municipality(command, option, INE_REVIEW) == 2
    assert capsys.readouterr().err.strip() == cli.UNPUBLISHED_SCOPE_REFUSED.format(
        ine=INE_REVIEW, tanda=BATCH
    )


@pytest.mark.parametrize(("command", "option"), _municipality_options(cli.PUBLISHING_COMMANDS))
def test_ca4_una_tanda_en_revision_sigue_rechazada_por_los_comandos_que_publican(
    command: str,
    option: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA4. Dada una tanda en `revision`, cuando se lanza cualquier comando de `PUBLISHING_COMMANDS` con uno de sus municipios (`publicar-*`, `paquete-*`, `importar-*`, `revision-*`, `datos-privados subir-paquetes`, etc.), entonces sale con 2: `unpublished_codes` sigue devolviendo todo lo que no es `publicada`. Test parametrizado sobre todas las hojas de `PUBLISHING_COMMANDS` con opción de municipio."""
    _table(monkeypatch, ScopeStage.REVIEW)
    assert scope.unpublished_codes([INE_REVIEW]) == ((INE_REVIEW, BATCH),)
    capsys.readouterr()
    assert _call_with_municipality(command, option, INE_REVIEW) == 2
    assert capsys.readouterr().err.strip() == cli.UNPUBLISHED_SCOPE_REFUSED.format(
        ine=INE_REVIEW, tanda=BATCH
    )


def test_ca5_cada_hoja_esta_en_una_sola_clase_y_solo_las_de_revision_tienen_tanda() -> None:
    """CA5. Dado el CLI, cuando se recorre el árbol de subcomandos, entonces cada hoja está en uno y solo uno de `INTERNAL_COMMANDS`, `PUBLISHING_COMMANDS` y `REVIEW_DEPLOYMENT_COMMANDS`; las de `REVIEW_DEPLOYMENT_COMMANDS` tienen `--tanda` restringida a tandas en revisión y la guarda de `--municipio*`, y las de `PUBLISHING_COMMANDS` siguen sin `--tanda`."""
    sets = (
        cli.INTERNAL_COMMANDS,
        cli.PUBLISHING_COMMANDS,
        cli.REVIEW_DEPLOYMENT_COMMANDS,
        cli.REVIEW_CLOSURE_COMMANDS,  # #1081 (ADR 0179)
    )
    leaves = dict(cli._leaf_parsers(cli._build_parser()))
    for name in leaves:
        assert [name in group for group in sets].count(True) == 1, name
    assert set(leaves) == set().union(*sets)
    assert cli.REVIEW_DEPLOYMENT_COMMANDS == {
        "armar-backoffice",
        "preparar-despliegue-backoffice",
        "revision-tanda",
        "datos-privados subir-paquetes-revision",  # #989
        "trasladar-tanda",  # #1043
    }
    for name, leaf in leaves.items():
        options = {o for a in leaf._actions for o in a.option_strings}
        if name in cli.PUBLISHING_COMMANDS:
            assert "--tanda" not in options, name
        if name in cli.REVIEW_DEPLOYMENT_COMMANDS:
            assert "--tanda" in options, name
            assert getattr(leaf.get_default("func"), "__wrapped__", None) is not None, name


def _prepare_argv(tmp_path: Path, *extra: str, name: str = "") -> list[str]:
    return [
        "preparar-despliegue-backoffice",
        "--tandas-revision",
        "--paquetes-indicios-revision",
        str(tmp_path / "revision"),
        "--publicado",
        str(tmp_path / "pub"),
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / "indicios"),
        "--paquetes-franjas",
        str(tmp_path / "franjas"),
        "--cruces",
        str(tmp_path / "cruces"),
        "--revisables",
        str(tmp_path / "sin_revisables"),
        "--curated",
        str(tmp_path / "sin_curated"),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / f"despliegue{name}"),
        "--resumen",
        str(tmp_path / f"resumen{name}.json"),
        *extra,
    ]


def _prepare(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    args = _parse(*argv)
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_ca6_preparar_con_tandas_revision_ignora_los_ine_sobrantes_y_falla_si_falta_uno(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado `preparar-despliegue-backoffice --tandas-revision --paquetes-indicios-revision <dir>`, cuando el directorio trae paquetes de todas las tandas en revisión y además de un INE que no está en ninguna, entonces arma las tandas en revisión, no copia los del INE sobrante y el resumen lo cuenta en `ignorados_revision`; si falta el directorio de un municipio de una tanda en revisión, sale con 4 y el despliegue anterior queda intacto. El resumen lleva `municipios_revision` (ordenados). Sin `--tandas-revision`, el resumen y el despliegue son los de hoy byte a byte."""
    _table(monkeypatch, ScopeStage.REVIEW, extra=((OTHER, ScopeStage.REVIEW, INE_OTHER),))
    _prepare_packages(monkeypatch, tmp_path)
    shutil.rmtree(tmp_path / "indicios")  # solo los de revisión
    _write_review_packages(tmp_path / "revision", INE_OTHER)
    _write_review_packages(tmp_path / "revision", "28777")  # INE que no está en ninguna tanda
    code, out, err = _prepare(capsys, _prepare_argv(tmp_path))
    assert code == 0, err
    root = tmp_path / "despliegue" / "public" / "paquetes-indicios"
    assert sorted(p.name for p in root.iterdir()) == [INE_REVIEW, INE_OTHER]
    summary = json.loads((tmp_path / "resumen.json").read_text(encoding="utf-8"))
    assert summary["municipios_revision"] == [INE_REVIEW, INE_OTHER]
    assert summary["ignorados_revision"] == 1
    ambito = json.loads(
        (tmp_path / "despliegue" / "public" / "ambito.json").read_text(encoding="utf-8")
    )
    assert {t["tanda"]: t["estado"] for t in ambito["tandas"]} == {
        "piloto": "publicada",
        BATCH: "revision",
        OTHER: "revision",
    }
    # Falta el directorio de un municipio en revisión: 4, y el despliegue anterior intacto.
    before = _tree(tmp_path / "despliegue")
    shutil.rmtree(tmp_path / "revision" / INE_OTHER)
    code, _, err = _prepare(capsys, _prepare_argv(tmp_path))
    assert code == 4, err
    assert _tree(tmp_path / "despliegue") == before


def test_ca6_sin_tandas_revision_el_resumen_y_el_despliegue_son_los_de_hoy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6 (cola). Sin `--tandas-revision`, el resumen y el despliegue son los de hoy byte a byte: una tanda en `revision` en la tabla no cambia nada."""
    ready(capsys, tmp_path, monkeypatch)
    code, out_a, err = prepare(capsys, tmp_path, name="A")
    assert code == 0, err
    _table(monkeypatch, ScopeStage.REVIEW)
    _write_review_packages(tmp_path / "revision", INE_REVIEW)
    code, out_b, err = prepare(capsys, tmp_path, name="B")
    assert code == 0, err
    assert _tree(tmp_path / "despliegueA") == _tree(tmp_path / "despliegueB")
    summary = (tmp_path / "resumenA.json").read_bytes()
    assert summary == (tmp_path / "resumenB.json").read_bytes()
    assert b"revision" not in summary and out_a == out_b


def test_ca7_documentacion_comandos_adr_y_runbook() -> None:
    """CA7. Dada la documentación, cuando se termina, entonces `docs/comandos.md` documenta `revision-tanda` y los cambios de `armar-backoffice` y `preparar-despliegue-backoffice`, el ADR 0166 lleva la nota «Ampliado por el ADR 0168 (fase `revision`)» y `docs/runbook-backoffice.md` dice cómo se arma en local una tanda en revisión."""
    docs = Path(__file__).resolve().parents[2] / "docs"
    commands = (docs / "comandos.md").read_text(encoding="utf-8")
    assert "main revision-tanda --tanda <id>" in commands
    for fragment in (
        "REVIEW_DEPLOYMENT_COMMANDS",
        "--tandas-revision",
        "--paquetes-indicios-revision",
        "ignorados_revision",
        "municipios_revision",
    ):
        assert fragment in commands, fragment
    armar = next(
        line
        for line in commands.splitlines()
        if line.startswith("uv run python -m parcel_intel.cli.main armar-backoffice ")
    )
    assert "--tanda <id>" in armar
    adr = (docs / "adr" / "0166-ambito-por-tandas.md").read_text(encoding="utf-8")
    assert "Ampliado por el ADR 0168 (fase `revision`)" in adr
    runbook = (docs / "runbook-backoffice.md").read_text(encoding="utf-8")
    assert "Armar en local una tanda en revisión" in runbook
    assert "revision-tanda --tanda <id>" in runbook and "armar-backoffice" in runbook
