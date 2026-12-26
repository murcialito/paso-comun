"""`candidatas-reglas` (historia #1048): el comando local de reglas candidatas."""

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from parcel_intel.cli import main
from tests.network_guard import no_network
from tests.rule_mining_support import INE, document, write_pilot

NO_ID = re.compile(r"[0-9a-f]{16}")


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)


def _cli(*argv: str) -> int:
    args = main._build_parser().parse_args(["candidatas-reglas", *argv])
    with no_network():
        code: int = args.func(args)
    return code


def _confidence(index: int, properties: dict[str, object]) -> None:
    properties["confianza"] = "baja" if index < 6 else "alta"


def _setup(root: Path) -> list[str]:
    decisions = {i: "rechazado" for i in range(6)} | {i: "aprobado" for i in range(6, 12)}
    write_pilot(root, document(14, _confidence), decisions)
    return [
        "--municipio",
        INE,
        "--publicado",
        str(root / "pub"),
        "--curated",
        str(root / "curated"),
        "--revisoras",
        str(root / "no-hay-revisoras.json"),
        "--revisables",
        str(root / "no-hay-revisables"),
    ]


def _tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_el_comando_es_interno_y_admite_tanda() -> None:
    assert "candidatas-reglas" in main.INTERNAL_COMMANDS
    args = main._build_parser().parse_args(["candidatas-reglas", "--ambito", "--tanda", "piloto"])
    assert args.tanda == ["piloto"] and args.ambito


def test_escribe_el_informe_por_defecto_y_solo_imprime_recuentos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _setup(tmp_path)
    assert _cli(*argv) == 0
    report = tmp_path / "data" / "derived" / "candidatas_reglas" / "informe.json"
    assert (
        json.loads(report.read_text(encoding="utf-8"))["formato"] == "informe_candidatas_reglas@1"
    )
    out = capsys.readouterr().out
    assert "objetivo rechazado: casos=6 resto=6 candidatas=1" in out
    assert "regla cruce_cauce@1 actual: no_medible (sin_senal)" in out
    assert NO_ID.search(out) is None and str(tmp_path / "pub") not in out


def test_no_escribe_nada_fuera_del_informe(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    before = _tree(tmp_path)
    assert _cli(*argv, "--salida", str(tmp_path / "out" / "informe.json")) == 0
    after = _tree(tmp_path)
    assert set(after) - set(before) == {"out/informe.json"}
    assert {k: v for k, v in after.items() if k in before} == before


def test_dos_ejecuciones_dan_los_mismos_bytes(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    one, two = tmp_path / "uno.json", tmp_path / "dos.json"
    assert _cli(*argv, "--salida", str(one)) == 0 and _cli(*argv, "--salida", str(two)) == 0
    assert one.read_bytes() == two.read_bytes()


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
def test_se_niega_con_ci_definida_aunque_este_vacia_sin_leer_nada(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variable: str,
) -> None:
    monkeypatch.setenv(variable, "")
    code = _cli(
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "no-existe"),
        "--salida",
        str(tmp_path / "informe.json"),
    )
    assert code == 1 and not (tmp_path / "informe.json").exists()
    assert "se niega con CI definida" in capsys.readouterr().err
    assert not (tmp_path / "data").exists()


def test_salida_bajo_site_o_curated_sale_con_1_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _setup(tmp_path)
    (tmp_path / "site").mkdir()
    (tmp_path / "curated").mkdir(exist_ok=True)
    (tmp_path / "enlace").symlink_to(tmp_path / "site", target_is_directory=True)
    before = _tree(tmp_path)
    for bad in (
        tmp_path / "site" / "informe.json",
        tmp_path / "curated" / "informe.json",
        tmp_path / "data" / ".." / "site" / "x" / "informe.json",
        tmp_path / "enlace" / "informe.json",
        Path("site/informe.json"),
        tmp_path / "curated" / "indicios" / "informe.json",
    ):
        assert _cli(*argv, "--salida", str(bad)) == 1
    assert _tree(tmp_path) == before
    assert "site/ ni curated/" in capsys.readouterr().err


def test_salida_bajo_lo_publicado_o_lo_curado_que_se_lee_tambien_sale_con_1(
    tmp_path: Path,
) -> None:
    argv = _setup(tmp_path)
    assert _cli(*argv, "--salida", str(tmp_path / "pub" / "informe.json")) == 1


def test_un_municipio_que_falla_sale_con_1_y_no_escribe(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    out = tmp_path / "out.json"
    assert _cli(*argv, "--municipio", "x", "--salida", str(out)) == 1
    assert not out.exists()


def test_sin_municipio_ni_ambito_sale_con_1(tmp_path: Path) -> None:
    assert _cli("--salida", str(tmp_path / "informe.json")) == 1


def test_los_umbrales_se_aplican_y_se_dejan_en_el_informe(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    out = tmp_path / "informe.json"
    assert (
        _cli(*argv, "--salida", str(out), "--soporte-minimo", "7", "--precision-minima", "0.9") == 0
    )
    document_ = json.loads(out.read_text(encoding="utf-8"))
    assert document_["umbrales"]["soporte_minimo"] == 7
    assert document_["umbrales"]["precision_minima"] == 0.9
    assert document_["objetivos"][0]["candidatas"] == []
    assert document_["objetivos"][0]["motivo_vacio"] == "pocos_casos"


@pytest.mark.parametrize(
    "option",
    [["--soporte-minimo", "0"], ["--precision-minima", "0"], ["--precision-minima", "1.5"]],
)
def test_umbrales_no_validos_los_rechaza_el_parser(option: list[str]) -> None:
    with pytest.raises(SystemExit):
        main._build_parser().parse_args(["candidatas-reglas", *option])


def test_el_fichero_de_entorno_no_se_toca(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    assert "CI" not in os.environ
    before = _tree(tmp_path)
    assert _cli(*argv, "--salida", str(tmp_path / "x" / "informe.json")) == 0
    assert all(_tree(tmp_path)[k] == v for k, v in before.items())
