"""Historia #987 — el despliegue del backoffice lleva `ambito.json` y el Worker lo lee (hija 1 de
#970, ADR 0168).

Las páginas son JavaScript: sus casos de Node (`H987 CA<n>: …`, en
`infra/revision-worker/test/ambito.test.mjs`) se lanzan por nombre con `node --test`. Aquí van el
armado, la comparación con la tabla del ámbito, las mismas formas rotas que el lado de Node y la
documentación. Paquetes SINTÉTICOS en `tmp_path`.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.application import assemble_backoffice_deployment as assemble_module
from parcel_intel.cli import main as cli
from parcel_intel.domain import scope
from parcel_intel.domain.backoffice_scope import (
    BACKOFFICE_SCOPE_MAX_BYTES,
    BACKOFFICE_SCOPE_SCHEMA,
    backoffice_scope,
    backoffice_scope_document,
    backoffice_scope_problems,
    render_backoffice_scope,
)
from tests.fixtures.backoffice.ayudantes import run
from tests.fixtures.backoffice.generar import INE
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 987
PUBLIC = WORKER / "public"
FIXTURES = ROOT / "tests" / "fixtures" / "backoffice_ambito"
CASOS = {3: 4, 5: 4}


def _node(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    assert_node_tests_pass(rf"^H{HISTORIA} CA{criterio}:", len(escritos))


def _arm(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *extra: str,
    worker: Path = WORKER,
    salida: str = "despliegue",
    command: str = "armar-backoffice",
) -> tuple[int, str, str]:
    argv = [
        command,
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--worker",
        str(worker),
        "--salida",
        str(tmp_path / salida),
        *extra,
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _packages(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, _, err = run(capsys, tmp_path)
    assert code == 0, err


def _scope_file(root: Path) -> bytes:
    return (root / "public" / "ambito.json").read_bytes()


def test_ca1_el_despliegue_lleva_ambito_json_con_el_esquema(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dada la tabla del ámbito, cuando se ejecuta `armar-backoffice` (o `preparar-despliegue-backoffice`), entonces el despliegue lleva `public/ambito.json` con esquema `ambito@1`: todas las tandas `publicada` en el orden de `SCOPE_BATCHES` y sus municipios en el de `SCOPE_MUNICIPALITIES`, cada uno con `ine`, `nombre` (nombre del límite del IGN), `provincia`, `comunidad` y `colecciones` (las de los paquetes que el armado ha copiado de ese municipio). Mismas entradas, mismos bytes."""
    _packages(capsys, tmp_path)
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE)
    assert code == 0, err
    raw = _scope_file(tmp_path / "despliegue")
    document = json.loads(raw)
    assert document["esquema"] == BACKOFFICE_SCOPE_SCHEMA == "ambito@1"
    published = [b for b in scope.SCOPE_BATCHES if b.stage is scope.ScopeStage.PUBLISHED]
    assert [t["tanda"] for t in document["tandas"]] == [b.batch_id for b in published]
    assert [t["estado"] for t in document["tandas"]] == ["publicada"] * len(published)
    expected = [
        e for e in scope.SCOPE_MUNICIPALITIES if e.batch_id in {b.batch_id for b in published}
    ]
    shown = [m for t in document["tandas"] for m in t["municipios"]]
    assert [m["ine"] for m in shown] == [e.ine_code for e in expected]
    assert [m["nombre"] for m in shown] == [e.cadastre.name for e in expected]
    assert {m["provincia"] for m in shown} == {"Madrid"}
    assert {m["comunidad"] for m in shown} == {"Comunidad de Madrid"}
    assert {m["ine"]: m["colecciones"] for m in shown}[INE] == ["candidatos"]
    assert all(m["colecciones"] == [] for m in shown if m["ine"] != INE)
    assert all(list(m) == ["ine", "nombre", "provincia", "comunidad", "colecciones"] for m in shown)
    # Mismos bytes: dos armados y la derivación directa dan lo mismo, sin espacios y con salto final.
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE, salida="otro")
    assert code == 0, err
    assert _scope_file(tmp_path / "otro") == raw
    direct = backoffice_scope_document(backoffice_scope((), {INE: frozenset({"candidatos"})}))
    assert render_backoffice_scope(direct) == raw
    assert raw.endswith(b"}\n") and b": " not in raw
    # También lo escribe `preparar-despliegue-backoffice` (sin indicios publicados que generar).
    code, out, err = _arm(
        capsys,
        tmp_path,
        "--municipio",
        INE,
        "--estado",
        str(tmp_path / "sin_estado.json"),
        "--publicado",
        str(tmp_path / "publicado"),
        "--revisables",
        str(tmp_path / "sin_revisables.json"),
        "--cruces",
        str(tmp_path / "cruces"),
        "--paquetes-franjas",
        str(tmp_path / "franjas"),
        "--paquetes-indicios",
        str(tmp_path / "indicios"),
        "--curated",
        str(tmp_path / "curated"),
        salida="preparado",
        command="preparar-despliegue-backoffice",
    )
    assert code == 0, err
    assert _scope_file(tmp_path / "preparado") == raw
    # El ámbito del despliegue entra en la huella.
    assert "huella:" in out


def test_ca2_un_municipio_fuera_del_ambito_sale_con_1_sin_escribir_nada(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dado un `--municipio`, `--municipio-indicios` o `--municipio-franjas` que no está en una tanda incluida en el despliegue, cuando se arma, entonces sale con 1 sin escribir nada (todo o nada) y el mensaje dice «fuera del ámbito del despliegue». Dado un Worker de origen que ya trae `public/ambito.json`, igual."""
    _packages(capsys, tmp_path)
    for option in ("--municipio", "--municipio-indicios", "--municipio-franjas"):
        code, _, err = _arm(capsys, tmp_path, "--municipio", INE, option, "28999")
        assert code == 1 and "fuera del ámbito del despliegue" in err, option
        assert "28999" in err
        assert not (tmp_path / "despliegue").exists(), option
    # `preparar-despliegue-backoffice` lo rechaza antes de generar nada.
    code, _, err = _arm(
        capsys,
        tmp_path,
        "--municipio",
        "28999",
        "--publicado",
        str(tmp_path / "publicado"),
        command="preparar-despliegue-backoffice",
    )
    assert code == cli.PREPARE_EXIT_ARMING and "fuera del ámbito del despliegue" in err
    assert not (tmp_path / "despliegue").exists()
    # Un Worker de origen con su propio `ambito.json`: igual, sin tocar el despliegue anterior.
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE)
    assert code == 0, err
    before = _scope_file(tmp_path / "despliegue")
    worker = tmp_path / "worker"
    shutil.copytree(WORKER, worker, ignore=shutil.ignore_patterns("node_modules"))
    (worker / "public" / "ambito.json").write_text("{}", encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE, worker=worker)
    assert code == 1 and "ambito.json" in err
    assert _scope_file(tmp_path / "despliegue") == before


def test_ca3_el_worker_no_lleva_listas_de_municipios_y_las_paginas_cargan_el_ambito() -> None:
    """CA3. Dado el código del Worker, cuando se buscan en `infra/revision-worker/public/js/` las constantes `MUNICIPIOS`, `AMBITO_TANDAS`, `MUNICIPIOS_INDICIOS` y `MUNICIPIOS_AMBITO` o un literal de cinco dígitos entre comillas, entonces no hay ninguno; las cinco páginas cargan `/ambito.json` antes de pedir nada y se comportan como hoy con el `ambito.json` del piloto (las colas, la portada y la página de municipio dan los mismos municipios y peticiones que con las listas fijas)."""
    constants = re.compile(r"\b(MUNICIPIOS|AMBITO_TANDAS|MUNICIPIOS_INDICIOS|MUNICIPIOS_AMBITO)\b")
    literal = re.compile(r"""["'`][0-9]{5}["'`]""")
    modules = sorted((PUBLIC / "js").glob("*.js"))
    assert len(modules) > 40
    for module in modules:
        text = module.read_text(encoding="utf-8")
        assert not constants.search(text), module.name
        assert not literal.search(text), module.name
    # Las constantes del Worker son las del esquema de Python.
    config = (PUBLIC / "js" / "config.js").read_text(encoding="utf-8")
    assert f'AMBITO_ESQUEMA = "{BACKOFFICE_SCOPE_SCHEMA}"' in config
    assert f"AMBITO_MAX_BYTES = {BACKOFFICE_SCOPE_MAX_BYTES}" in config
    assert 'RUTA_AMBITO = "/ambito.json"' in config
    _node(3)


def _mismatches(public: Path) -> list[str]:
    """CA4: lo que no casa entre `ambito.json` desplegado y la tabla del ámbito."""
    document = json.loads((public / "ambito.json").read_text(encoding="utf-8"))
    included = {b.batch_id for b in scope.SCOPE_BATCHES if b.stage is scope.ScopeStage.PUBLISHED}
    expected = [e.ine_code for e in scope.SCOPE_MUNICIPALITIES if e.batch_id in included]
    in_file = [m["ine"] for t in document["tandas"] for m in t["municipios"]]
    found = [f"sobra {ine}" for ine in in_file if ine not in expected]
    found += [f"falta {ine}" for ine in expected if ine not in in_file]
    found += [
        f"tanda no incluida {t['tanda']}" for t in document["tandas"] if t["tanda"] not in included
    ]
    for directory in sorted(public.glob("paquetes*")):
        found += [
            f"{directory.name}/{child.name} sin ámbito"
            for child in sorted(directory.iterdir())
            if child.is_dir() and child.name not in in_file
        ]
    return found


def test_ca4_el_despliegue_armado_casa_con_el_ambito(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Dado el despliegue armado, cuando se compara con el ámbito, entonces un test falla si `ambito.json` lleva un municipio que no está en `domain/scope.py` o en una tanda no incluida, si falta uno de una tanda publicada, o si hay un directorio `public/paquetes*/<ine>/` cuyo INE no está en `ambito.json`."""
    _packages(capsys, tmp_path)
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE)
    assert code == 0, err
    public = tmp_path / "despliegue" / "public"
    assert _mismatches(public) == []
    document = json.loads((public / "ambito.json").read_text(encoding="utf-8"))
    # Un municipio de más, uno de menos, una tanda de más y un directorio sin ámbito: cada uno se ve.
    document["tandas"][0]["municipios"].append(
        {"ine": "99999", "nombre": "X", "provincia": "Y", "comunidad": "Z", "colecciones": []}
    )
    removed = document["tandas"][0]["municipios"].pop(1)["ine"]
    document["tandas"].append({"tanda": "otra", "estado": "revision", "municipios": []})
    (public / "ambito.json").write_text(json.dumps(document), encoding="utf-8")
    (public / "paquetes-indicios" / "28888").mkdir(parents=True)
    found = _mismatches(public)
    assert "sobra 99999" in found and f"falta {removed}" in found
    assert "tanda no incluida otra" in found
    assert "paquetes-indicios/28888 sin ámbito" in found


@pytest.mark.parametrize(
    "case",
    json.loads((FIXTURES / "formas_rotas.json").read_text(encoding="utf-8"))["casos"],
    ids=lambda c: c["caso"],
)
def test_ca5_el_armado_rechaza_cada_forma_rota(
    case: dict[str, object],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA5. Dado un `ambito.json` con una clave fuera de la lista blanca (a cualquier nivel), un `ine` que no son cinco dígitos, un `nombre` vacío, de más de 80 caracteres o con caracteres de control, un `estado` fuera de `publicada`/`revision`, una colección desconocida, un INE repetido, más de 64 KiB o sin `esquema: "ambito@1"`, cuando lo valida el armado (Python) y cuando lo carga el Worker (JS), entonces los dos lo rechazan con los mismos motivos: el armado sale con 1 y la página muestra un mensaje fijo de error de ámbito y no pide paquetes. Las mismas formas rotas se prueban en los dos lados."""
    reasons = case["motivos"]
    assert isinstance(reasons, list)
    document = case["documento"]
    size = case.get("bytes") or len(json.dumps(document).encode("utf-8"))
    assert isinstance(size, int)
    assert backoffice_scope_problems(document, size) == reasons
    if not reasons or case.get("bytes"):
        return
    _packages(capsys, tmp_path)
    monkeypatch.setattr(assemble_module, "backoffice_scope_document", lambda _scope: document)
    code, _, err = _arm(capsys, tmp_path, "--municipio", INE)
    assert code == 1
    assert all(f"ámbito: {reason}" in err for reason in reasons)
    assert not (tmp_path / "despliegue").exists()


def test_ca5_el_worker_rechaza_las_mismas_formas_rotas() -> None:
    """CA5 (lado JS). Las formas rotas de `tests/fixtures/backoffice_ambito/formas_rotas.json` y sus motivos son los mismos en `ambito.js`; con un ámbito que no vale la página muestra el mensaje fijo y no pide paquetes."""
    _node(5)


def test_ca6_adr_y_documentacion() -> None:
    """CA6. Dada la documentación, cuando se termina, entonces existe `docs/adr/0168-...md` tal cual el borrador de #970, y `docs/comandos.md` (`armar-backoffice`, `preparar-despliegue-backoffice`), `infra/revision-worker/README.md` y `docs/runbook-backoffice.md` dicen que el ámbito llega como `ambito.json`."""
    adrs = sorted((ROOT / "docs" / "adr").glob("0168-*.md"))
    assert len(adrs) == 1
    adr = adrs[0].read_text(encoding="utf-8")
    assert adr.startswith("# ADR 0168 — Ámbito del backoffice como dato (`ambito.json`)")
    for heading in (
        "## Contexto",
        "## Decisión",
        "## Alternativas descartadas",
        "## Consecuencias",
    ):
        assert heading in adr
    commands = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    for command in ("armar-backoffice", "preparar-despliegue-backoffice"):
        blocks = [
            b for b in commands.split("\n\n") if f"main {command}" in b or f"# {command}" in b
        ]
        assert any("ambito.json" in b for b in blocks), command
    for name in ("infra/revision-worker/README.md", "docs/runbook-backoffice.md"):
        assert "ambito.json" in (ROOT / name).read_text(encoding="utf-8"), name
