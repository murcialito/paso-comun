"""CLI del BOCM histórico (historia #807): formato del fichero curado en CI y ejemplo sintético."""

import sys
from pathlib import Path

import pytest

from parcel_intel.cli import main

ROOT_DIR = Path(__file__).resolve().parents[2]
CURATED = ROOT_DIR / "curated" / "bocm_historico" / "hallazgos.json"
EXAMPLE = ROOT_DIR / "tests" / "fixtures" / "bocm_historico" / "hallazgos_ejemplo.json"


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", ["parcel_intel.cli.main", *argv])
    with pytest.raises(SystemExit) as exit_info:
        main.main()
    code = exit_info.value.code
    return code if isinstance(code, int) else 1


def test_ejemplo_sintetico_valida_solo_formato(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Sin revisados: el revisados.json real cita ids que el ejemplo sintético no tiene (#810).
    argv = ("--fichero", str(EXAMPLE), "--revisados", str(tmp_path / "no.json"), "--solo-formato")
    assert _run(monkeypatch, "bocm-historico-validar", *argv) == 0


def test_fichero_curado_valida_solo_formato_si_existe(monkeypatch: pytest.MonkeyPatch) -> None:
    if not CURATED.exists():
        pytest.skip("curated/bocm_historico/hallazgos.json aún no existe")
    assert (
        _run(monkeypatch, "bocm-historico-validar", "--fichero", str(CURATED), "--solo-formato")
        == 0
    )


def test_fichero_inexistente_sale_con_1(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        _run(
            monkeypatch,
            "bocm-historico-validar",
            "--fichero",
            str(tmp_path / "no.json"),
            "--solo-formato",
        )
        == 1
    )
    assert "no existe" in capsys.readouterr().err


def test_desde_posterior_a_hasta(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert (
        _run(
            monkeypatch,
            "bocm-historico",
            "--raiz",
            str(tmp_path),
            "--desde",
            "1990",
            "--hasta",
            "1989",
        )
        == 1
    )


def test_criba_municipio_fuera_del_ambito(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert (
        _run(
            monkeypatch,
            "bocm-historico-criba",
            "--raiz",
            str(tmp_path),
            "--salida",
            str(tmp_path / "c.jsonl"),
            "--municipio",
            "28079",
        )
        == 1
    )
