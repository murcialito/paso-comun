"""Comando `catalogo-archivo` (historia #623). Sin red; `--curated` siempre en `tmp_path`
o en las fixtures (lección de #540: nunca el valor por defecto)."""

import json
import shutil
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "archivo"


def _run(capsys: pytest.CaptureFixture[str], curated: Path, *argv: str) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(["catalogo-archivo", "--curated", str(curated), *argv])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_valor_por_defecto_de_curated() -> None:
    args = cli._build_parser().parse_args(["catalogo-archivo", "--ambito"])
    assert args.curated == Path("curated/archivo")


def test_ambito_en_el_orden_del_hito(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = _run(capsys, FIXTURES, "--ambito")
    assert code == 0 and err == ""
    heads = [line.split(":")[0] for line in out.splitlines() if not line.startswith(" ")]
    assert heads == ["28043", "28013", "28052", "28019", "28170", "28180", "28157"]
    assert "28019: 5 fichas (mesta 1, chancilleria 3, ensenada 1)" in out


def test_municipio_repetido_y_ambito_no_duplican(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = _run(capsys, FIXTURES, "--ambito", "--municipio", "28043")
    assert code == 0
    assert out.count("28043: 6 fichas") == 1


def test_una_ficha_en_singular(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    document = json.loads((FIXTURES / "28043" / "pares.json").read_text("utf-8"))
    document["fichas"] = document["fichas"][:1]
    (tmp_path / "28043").mkdir()
    (tmp_path / "28043" / "pares.json").write_text(json.dumps(document), encoding="utf-8")
    code, out, _ = _run(capsys, tmp_path, "--municipio", "28043")
    assert code == 0
    assert out.splitlines()[0] == "28043: 1 ficha (mesta 1, chancilleria 0, ensenada 0)"
    assert "observaciones" not in out


def test_fallo_no_frena_el_lote_ni_repite_valores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    path = tmp_path / "28043" / "pares.json"
    path.write_text(path.read_text("utf-8").replace("6323643", "99999999Z", 1), encoding="utf-8")
    code, out, err = _run(capsys, tmp_path, "--municipio", "28043", "--municipio", "28019")
    assert code == 1
    assert err.startswith("FALLO 28043: ficha 1: id_ficha: contiene una forma de DNI")
    assert "99999999Z" not in err and "99999999Z" not in out
    assert "28019: 5 fichas" in out
    # 28043 falló: su ficha compartida no se compara.
    assert "INCOHERENCIA" not in err
