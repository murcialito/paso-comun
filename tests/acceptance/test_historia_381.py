"""Historia #381: el comando `dossier` monta la ficha de inventario (código, conexiones y
anchura oficial). Fixtures sintéticas coherentes (`tests/fixtures/dossier/ficha.py`), sin red.
"""

import html as html_lib
import shutil
import socket
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.cli import main
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_inventory import NO_DATA_TEXT
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion, ficha

pytestmark = pytest.mark.acceptance

INE = generar.INE
FIXTURE = Path(generar.DIRECTORY)
CANDIDATES = generar.candidates()
APPROVED = CANDIDATES["aprobado"]
APPROVED_ID = APPROVED.candidate_id
REPO = Path(__file__).resolve().parents[2]
SECRET = "valor-secreto-rechazado"


def _run(
    base: Path,
    *,
    layers: tuple[str, ...] = ficha.LAYERS,
    with_code: bool = True,
    trail_name: str = ficha.TRAIL_NAME,
    tramos: tuple[str, ...] = (APPROVED_ID,),
    normative: Path = ficha.NORMATIVE_DIR,
) -> tuple[int, str]:
    comparacion.write_inputs(base, APPROVED)
    shutil.copytree(FIXTURE / "candidatos", base / "candidatos", dirs_exist_ok=True)
    shutil.copytree(FIXTURE / "curated", base / "curated", dirs_exist_ok=True)
    ficha.write_ficha_inputs(base, layers=layers, with_code=with_code, trail_name=trail_name)
    args = ["dossier", "--entrada", str(base / "candidatos"), "--curated", str(base / "curated")]
    args += ["--salida", str(base / "salida")]
    args += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
    args += ficha.ficha_args(base)
    args[args.index("--curated-normativa") + 1] = str(normative)
    for tramo in tramos:
        args += ["--tramo", tramo]
    parsed = main._build_parser().parse_args(args)
    return parsed.func(parsed), str(base / "salida" / INE / f"{APPROVED_ID}.html")


def _html(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def test_ca1_la_ficha_lleva_trazado_conexiones_y_anchura(tmp_path: Path) -> None:
    """Dado un tramo aprobado vigente de 28043 con capas publicadas (fixture de `site/datos`
    con `vias_pecuarias` y `camino_actual`), cuando se ejecuta `dossier --tramo <id>`,
    entonces el HTML lleva la sección «Ficha de inventario» con el trazado del candidato, sus
    conexiones (las de `ComputeInventoryConnectionsUseCase` para ese trazado y municipio) y
    la anchura oficial (la de `ComputeInventoryOfficialWidthUseCase` con
    `livestock_matches`), y pasa `check_dossier`."""
    code, path = _run(tmp_path)
    assert code == 0
    text = _html(path)
    assert "Ficha de inventario" in text
    stretch = tuple(tuple(line) for line in APPROVED.stretch.lines)
    expected = ComputeInventoryConnectionsUseCase(
        PublishedTrailGeometrySource(tmp_path / "publicado")
    ).execute(INE, stretch)
    assert expected.connections and expected.livestock_matches
    for connection in expected.connections:
        assert html_lib.escape(connection.description) in text
    assert "Anchura oficial" in text and "Ley 3/1995" in text and "75 metros" in text
    assert "Longitud" in text and "200,0 m" in text
    assert check_dossier(text) == ()


def test_ca2_codigo_asignado_y_sin_codigo(tmp_path: Path) -> None:
    """Dado un tramo con código asignado en `curated/candidatos/<ine>/inventario.json` y otro
    sin él, cuando se generan, entonces el primero muestra su código
    (`reconcile_inventory(...).assigned`) y el segundo «sin dato en las fuentes consultadas»;
    el `candidate_id` no aparece en la ficha."""
    _, with_code = _run(tmp_path / "con")
    _, without = _run(tmp_path / "sin", with_code=False)
    assert ficha.CODE in _html(with_code)
    assert ficha.CODE not in _html(without)
    assert NO_DATA_TEXT in _html(without)
    assert APPROVED_ID not in _html(with_code) and APPROVED_ID not in _html(without)


def test_ca3_capa_que_falta_y_nombres_retirados(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio donde falta una de las dos capas publicadas, cuando se genera,
    entonces la ficha sale con lo que haya y el comando imprime en stderr qué capa faltaba
    (`missing_layers`) y cuántos nombres de vía se retiraron (`names_withheld`), sin repetir
    ningún nombre."""
    code, path = _run(tmp_path / "a", layers=("vias_pecuarias",))
    err = capsys.readouterr().err
    assert code == 0 and "Ficha de inventario" in _html(path)
    assert f"aviso {APPROVED_ID}: capas no publicadas: camino_actual" in err
    name = f"Cañada {SECRET} 99999A00109101"  # con forma de referencia catastral: se retira
    code, path = _run(tmp_path / "b", trail_name=name)
    err = capsys.readouterr().err
    assert code == 0 and "nombres de vía retirados: " in err
    assert SECRET not in err and SECRET not in _html(path)


def test_ca4_sin_ninguna_capa(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Dado un municipio sin ninguna de las dos capas publicadas, … entonces ese tramo falla
    con su motivo (campo y motivo, nunca el valor), no se escribe y el lote sigue."""
    proposed = CANDIDATES["propuesto"].candidate_id
    code, path = _run(tmp_path, layers=(), tramos=(proposed, APPROVED_ID))
    err = capsys.readouterr().err
    assert code == 1 and not Path(path).exists()
    assert f"fallido {APPROVED_ID}: ficha de inventario" in err
    assert "ninguna capa publicada" in err
    assert "resumen: 0 generados, 2 fallidos" in err


def test_ca4_capa_publicada_rota(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """… un fichero publicado roto …"""
    comparacion.write_inputs(tmp_path, APPROVED)
    ficha.write_ficha_inputs(tmp_path)
    (tmp_path / "publicado" / "vias_pecuarias" / f"{INE}.geojson").write_text(SECRET)
    shutil.copytree(FIXTURE / "candidatos", tmp_path / "candidatos")
    shutil.copytree(FIXTURE / "curated", tmp_path / "curated", dirs_exist_ok=True)
    args = ["dossier", "--entrada", str(tmp_path / "candidatos")]
    args += ["--curated", str(tmp_path / "curated"), "--salida", str(tmp_path / "salida")]
    args += ["--comparacion", str(tmp_path / "comparacion"), "--cache", str(tmp_path / "raw")]
    args += [*ficha.ficha_args(tmp_path), "--tramo", APPROVED_ID]
    parsed = main._build_parser().parse_args(args)
    assert parsed.func(parsed) == 1
    err = capsys.readouterr().err
    assert f"fallido {APPROVED_ID}: ficha de inventario" in err and SECRET not in err
    assert not (tmp_path / "salida").exists()


def test_ca4_inventario_no_valido(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """… un `inventario.json` no válido …"""
    base = tmp_path
    comparacion.write_inputs(base, APPROVED)
    shutil.copytree(FIXTURE / "candidatos", base / "candidatos")
    shutil.copytree(FIXTURE / "curated", base / "curated")
    ficha.write_ficha_inputs(base, with_code=False)
    target = base / "curated" / INE / "inventario.json"
    target.write_text(f'{{"municipio": "{INE}", "codigos": "{SECRET}"}}', encoding="utf-8")
    args = ["dossier", "--entrada", str(base / "candidatos"), "--curated", str(base / "curated")]
    args += ["--salida", str(base / "salida")]
    args += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
    args += [*ficha.ficha_args(base), "--tramo", APPROVED_ID]
    parsed = main._build_parser().parse_args(args)
    assert parsed.func(parsed) == 1
    err = capsys.readouterr().err
    assert f"fallido {APPROVED_ID}: inventario de candidatos no válido" in err
    assert SECRET not in err and not (base / "salida").exists()


def test_ca4_anchuras_no_validas_y_catalogo_sin_cita(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """… un fichero curado de anchuras no válido o un catálogo normativo sin la cita del
    art. 4 …"""
    base = tmp_path / "anchuras"
    comparacion.write_inputs(base, APPROVED)
    shutil.copytree(FIXTURE / "candidatos", base / "candidatos")
    shutil.copytree(FIXTURE / "curated", base / "curated")
    ficha.write_ficha_inputs(base)
    broken = base / "anchuras" / INE
    broken.mkdir(parents=True)
    (broken / "anchuras.json").write_text(SECRET, encoding="utf-8")
    args = ["dossier", "--entrada", str(base / "candidatos"), "--curated", str(base / "curated")]
    args += ["--salida", str(base / "salida")]
    args += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
    args += [*ficha.ficha_args(base), "--tramo", APPROVED_ID]
    parsed = main._build_parser().parse_args(args)
    assert parsed.func(parsed) == 1
    err = capsys.readouterr().err
    assert "ficha de inventario: anchura oficial" in err and SECRET not in err
    assert not (base / "salida").exists()
    # Catálogo normativo sin la cita: un directorio vacío no tiene catálogo.
    empty = tmp_path / "sin_catalogo"
    empty.mkdir()
    code, path = _run(tmp_path / "b", normative=empty)
    err = capsys.readouterr().err
    assert code == 1 and "catálogo normativo" in err and not Path(path).exists()


def test_ca5_opciones_por_defecto_sin_red_y_solo_escribe_en_salida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado el comando, cuando se ejecuta, entonces solo lee `site/datos/{vias_pecuarias,
    camino_actual}`, `curated/candidatos`, `curated/vias_pecuarias` y `curated/normativa`
    además de lo que ya leía; no llama a red ni a un LLM y no escribe fuera de `--salida`.
    Las rutas nuevas son opciones con valor por defecto."""
    parsed = main._build_parser().parse_args(["dossier", "--tramo", APPROVED_ID])
    assert parsed.publicado == Path("site/datos")
    assert parsed.curated_anchuras == Path("curated/vias_pecuarias")
    assert parsed.curated_normativa == Path("curated/normativa")

    def _no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("el comando no debe usar red")

    monkeypatch.setattr(socket, "socket", _no_network)
    monkeypatch.setattr(socket, "create_connection", _no_network)
    site_before = sorted(p for p in (REPO / "site").rglob("*") if p.is_file())
    curated_before = sorted(p for p in (REPO / "curated").rglob("*") if p.is_file())
    code, _ = _run(tmp_path)
    assert code == 0
    assert sorted(p for p in (REPO / "site").rglob("*") if p.is_file()) == site_before
    assert sorted(p for p in (REPO / "curated").rglob("*") if p.is_file()) == curated_before
    written = sorted(p for p in (tmp_path / "salida").rglob("*") if p.is_file())
    assert [p.name for p in written] == [f"{APPROVED_ID}.html"]


def test_ca6_los_tests_de_192_y_193_comparten_la_fixture() -> None:
    """Dado los tests existentes de #192 y #193, cuando se ejecutan, entonces siguen en verde
    con una fixture compartida coherente por construcción, no con dobles vacíos."""
    for number in (192, 193, 419):
        text = (REPO / "tests" / "acceptance" / f"test_historia_{number}.py").read_text("utf-8")
        assert "ficha.write_ficha_inputs" in text, number
    unit = (REPO / "tests" / "application" / "test_generate_dossier.py").read_text("utf-8")
    assert "ficha.write_ficha_inputs" in unit


def test_ca7_claude_md_documenta_la_ficha() -> None:
    """Dado `CLAUDE.md`, cuando se lee la entrada del comando `dossier`, entonces dice que el
    dossier lleva la ficha de inventario y qué lee para rellenarla."""
    text = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    start = text.index("main dossier --tramo")
    entry = text[start : start + 2500]
    for fragment in (
        "Ficha de inventario",
        "--publicado",
        "--curated-anchuras",
        "--curated-normativa",
        "inventario.json",
    ):
        assert fragment in entry, fragment
